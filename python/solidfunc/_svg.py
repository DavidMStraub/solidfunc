"""Closed outlines from SVG drawings."""

import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from math import (
    atan2,
    ceil,
    copysign,
    cos,
    degrees,
    dist,
    hypot,
    pi,
    radians,
    sin,
    sqrt,
    tan,
)
from os import PathLike
from typing import NamedTuple, TypeAlias

from ._curves import (
    JOIN_TOLERANCE,
    Curve,
    Point2D,
    Profile,
    _Spline,
    _spline_curve,
    arc,
    circle,
    ellipse,
    line,
    path,
    profile,
)
from ._errors import KernelError
from ._frame import Plane

_XY = Plane()
_INKSCAPE = "inkscape in.svg --export-text-to-path --export-plain-svg -o out.svg"

_INCH = 25.4  # millimetres
_PIXEL = _INCH / 96  # by the CSS standard
_POINT = _INCH / 72
_TURN = 2 * pi
_QUARTER = _TURN / 4

#: Points closer than this, in millimetres, are one point. Drawing programs round
#: coordinates, so an outline can miss its own start by a little.
_SNAP = 1e-4
#: An arc is circular if its two radii differ by less than this share.
_ROUND = 1e-6
#: Below this share of the radius, an arc's chord gives no direction.
_LEAST_CHORD = 1e-2
#: The angle one cubic piece of an elliptical arc spans: it is off by less than 1e-7 of
#: the larger radius.
_CUBIC_SPAN = _TURN / 16
#: Straight sides that stand for an arc or a curve in the search for crossings.
_SIDES_PER_TURN = 64
_SIDES_PER_CURVE = 16

#: Units of the size of the page, in millimetres.
_UNITS = {"": _PIXEL, "px": _PIXEL, "pt": _POINT, "pc": 12 * _POINT, "in": _INCH}
_UNITS |= {"mm": 1.0, "cm": 10.0, "q": 0.25}

_GROUPS = {"svg", "g", "a"}
_SHAPES = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line"}
#: Elements that draw nothing where they stand.
_UNDRAWN = {"defs", "symbol", "clipPath", "mask", "marker", "pattern", "filter"}
_UNDRAWN |= {"linearGradient", "radialGradient", "solidcolor", "style", "script"}
_UNDRAWN |= {"title", "desc", "metadata", "view", "cursor", "font", "font-face"}
_UNDRAWN |= {"animate", "animateMotion", "animateTransform", "animateColor", "set"}
#: CSS properties that move or shape an outline, which are read from attributes only.
_GEOMETRY = {"transform", "translate", "rotate", "scale", "zoom", "d", "x", "y", "r"}
_GEOMETRY |= {"cx", "cy", "rx", "ry", "width", "height", "offset-path"}
_IN_SHEET = _GEOMETRY | {"display", "visibility", "fill-rule", "clip-path", "mask"}

_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_SEPARATOR = re.compile(r"[\s,]*")
_LENGTH = re.compile(rf"\s*({_NUMBER.pattern})\s*([a-zA-Z%]*)\s*")
_TRANSFORM = re.compile(r"[\s,]*([a-zA-Z]+)\s*\(([^)]*)\)[\s,]*")
_COUNTS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}


class _Matrix(NamedTuple):
    """An affine map: (x, y) goes to (a x + c y + e, b x + d y + f)."""

    a: float
    b: float
    c: float
    d: float
    e: float
    f: float

    def point(self, p: Sequence[float]) -> Point2D:
        x, y = p
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f

    def after(self, first: "_Matrix") -> "_Matrix":
        a, b = self.a * first.a + self.c * first.b, self.b * first.a + self.d * first.b
        c, d = self.a * first.c + self.c * first.d, self.b * first.c + self.d * first.d
        return _Matrix(a, b, c, d, *self.point((first.e, first.f)))


# Pieces of an outline: as drawn, and then in millimetres on the plane.


@dataclass(frozen=True, slots=True)
class _Bezier:
    """A line, a quadratic, or a cubic, by its control points."""

    poles: tuple[Point2D, ...]


@dataclass(frozen=True, slots=True)
class _Turn:
    """An arc: ``center + u cos t + v sin t`` for t from ``start`` over ``sweep``."""

    center: Point2D
    u: Point2D
    v: Point2D
    start: float
    sweep: float

    def at(self, t: float) -> Point2D:
        c, s = cos(t), sin(t)
        return (
            self.center[0] + self.u[0] * c + self.v[0] * s,
            self.center[1] + self.u[1] * c + self.v[1] * s,
        )


_Piece: TypeAlias = _Bezier | _Turn


@dataclass(slots=True)
class _Outline:
    pieces: list[_Piece]
    closed: bool


@dataclass(frozen=True, slots=True)
class _Style:
    """What an element takes over from its parent."""

    matrix: _Matrix
    visible: bool = True
    even_odd: bool = False


class _Fault(ValueError):
    """What is wrong with an element, before the element is named."""


def import_svg(
    path: str | PathLike[str], /, *, id: str | None = None, plane: Plane = _XY
) -> tuple[Profile, ...]:
    """Read the closed outlines of an SVG drawing as profiles.

    Returns one profile for each separate area, in the order of the drawing.
    An outline inside another of the same SVG path is a hole, by the path's
    fill rule. Separate elements give separate profiles, even where one
    lies on another. How they are painted does not matter: an outline counts
    with or without a fill, and the width of its stroke is ignored.

    ``id`` picks one element or group by its ``id`` attribute and leaves out
    the rest of the drawing. The drawing lies on ``plane``, world XY by
    default, at the size the file states, with y upwards and the lower left
    corner of its page at the plane's origin. Pixels are 1/96 inch.

    Paths, basic shapes, groups, and transforms are read, and hidden elements
    are skipped. Open lines, outlines that cross or touch themselves, text,
    images, ``use``, clipping, masks, and style sheets that change the
    geometry raise ``ValueError``, which names the element. Convert text to
    paths in the drawing program first. Parts of an ellipse become splines,
    within 1e-7 of its larger radius; whole ellipses and circular arcs stay
    exact.
    """
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as error:
        raise ValueError(f"import_svg: not an SVG file: {error}") from error
    if _tag(root) != "svg":
        raise ValueError(f"import_svg: not an SVG file: it holds <{_tag(root)}>")
    lineage = [root] if id is None else _find(root, id)
    if lineage is None:
        raise ValueError(f"import_svg: the drawing has no element with id {id!r}")
    _check_sheets(root)

    profiles: list[Profile] = []
    element = root
    try:
        style = _Style(_page(root))
        for element in lineage:
            # The chosen element is read even if it or a parent is hidden.
            style = replace(_inherit(element, style), visible=True)
        for element, own in _shapes(lineage[-1], style):
            profiles += _areas(_outlines(element), own, plane)
    except _Unread as unread:
        name = _name(root, unread.element)
        raise ValueError(f"import_svg: {name}: {unread}") from None
    except ValueError as fault:
        raise ValueError(f"import_svg: {_name(root, element)}: {fault}") from None
    except KernelError as error:
        raise KernelError(f"import_svg: {_name(root, element)}: {error}") from error
    if not profiles:
        raise ValueError("import_svg: the drawing has no visible outlines")
    return tuple(profiles)


class _Unread(ValueError):
    """An element that can't be read, met while looking for shapes."""

    def __init__(self, element: ElementTree.Element, message: str) -> None:
        super().__init__(message)
        self.element = element


# The document


def _tag(element: ElementTree.Element) -> str:
    """The name of an SVG element, "" for one of another kind."""
    tag = element.tag
    if not isinstance(tag, str):
        return ""  # a comment
    space, brace, name = tag.rpartition("}")
    return name if not brace or space == "{http://www.w3.org/2000/svg" else ""


def _name(root: ElementTree.Element, element: ElementTree.Element) -> str:
    tag = _tag(element)
    if name := element.get("id"):
        return f'<{tag} id="{name}">'
    same = [e for e in root.iter() if _tag(e) == tag]
    where = next(i for i, e in enumerate(same, 1) if e is element)
    return f"<{tag}>" if len(same) == 1 else f"<{tag}> number {where}"


def _find(root: ElementTree.Element, id: str) -> list[ElementTree.Element] | None:
    """The elements from ``root`` down to the one with ``id``."""
    if root.get("id") == id:
        return [root]
    for child in root:
        if below := _find(child, id):
            return [root, *below]
    return None


def _check_sheets(root: ElementTree.Element) -> None:
    for element in root.iter():
        if _tag(element) != "style":
            continue
        text = re.sub(r"/\*.*?\*/", "", "".join(element.itertext()), flags=re.S)
        for block in re.findall(r"\{([^{}]*)\}", text):
            if found := sorted(_IN_SHEET & _declarations(block).keys()):
                raise ValueError(
                    f"import_svg: {_name(root, element)}: a style sheet sets "
                    f"{found[0]!r}; save the drawing with that as an attribute"
                )


def _declarations(text: str) -> dict[str, str]:
    pairs = (d.split(":", 1) for d in text.split(";") if ":" in d)
    return {
        key.strip().lower(): value.replace("!important", "").strip()
        for key, value in pairs
    }


def _property(element: ElementTree.Element, name: str) -> str | None:
    value = _declarations(element.get("style", "")).get(name, element.get(name))
    return None if value is None or value == "inherit" else value.strip()


def _inherit(element: ElementTree.Element, style: _Style) -> _Style:
    inline = _declarations(element.get("style", ""))
    if found := sorted(_GEOMETRY & inline.keys()):
        raise _Fault(f"its style sets {found[0]!r}; it must be an attribute")
    for name in ("clip-path", "mask"):
        if _property(element, name) not in (None, "none", ""):
            raise _Fault(f"{name} is not supported; cut the outline to shape instead")
    if element.get("transform-origin"):
        raise _Fault("transform-origin is not supported")
    matrix = style.matrix
    if transform := element.get("transform"):
        matrix = matrix.after(_transform(transform))
    visibility = _property(element, "visibility")
    rule = _property(element, "fill-rule")
    return _Style(
        matrix,
        style.visible if visibility is None else visibility == "visible",
        style.even_odd if rule is None else rule == "evenodd",
    )


def _shapes(
    element: ElementTree.Element, style: _Style
) -> Iterator[tuple[ElementTree.Element, _Style]]:
    """The visible shapes in ``element``, whose own ``style`` is given."""
    if _tag(element) in _SHAPES:
        if style.visible:
            yield element, style
        return
    for child in element:
        tag = _tag(child)
        if not tag or tag in _UNDRAWN or _property(child, "display") == "none":
            continue
        try:
            own = _inherit(child, style)
        except _Fault as fault:
            raise _Unread(child, str(fault)) from None
        if tag in _GROUPS - {"svg"} or tag in _SHAPES:
            yield from _shapes(child, own)
        elif tag == "text":
            if own.visible and "".join(child.itertext()).strip():
                raise _Unread(
                    child,
                    "text needs a font; convert it to paths first, in Inkscape "
                    f"with Path > Object to Path or: {_INKSCAPE}",
                )
        elif own.visible:
            raise _Unread(child, "not supported; only outlines are read")


# Sizes and transforms


def _length(element: ElementTree.Element, name: str, default: float = 0.0) -> float:
    """A length in the element's own units."""
    text = element.get(name)
    if text is None or text.strip() == "auto":
        return default
    match = _LENGTH.fullmatch(text)
    if not match or match[2].lower() not in _UNITS:
        raise _Fault(f"can't read {name}={text!r}")
    unit = match[2].lower()
    return float(match[1]) * _UNITS[unit] / _PIXEL


def _numbers(text: str) -> list[float]:
    values, at = [], _skip(text, 0)
    while at < len(text):
        match = _NUMBER.match(text, at)
        if not match:
            raise _Fault(f"can't read the number at {text[at : at + 20]!r}")
        values.append(float(match[0]))
        at = _skip(text, match.end())
    return values


def _skip(text: str, at: int) -> int:
    match = _SEPARATOR.match(text, at)
    return match.end() if match else at


def _page(root: ElementTree.Element) -> _Matrix:
    """From the drawing's units to millimetres with y upwards."""

    def size(name: str) -> float | None:
        match = _LENGTH.fullmatch(root.get(name, "100%"))
        if not match or match[2] == "%":
            return None
        if match[2].lower() not in _UNITS:
            raise _Fault(f"can't read {name}={root.get(name)!r}")
        return float(match[1]) * _UNITS[match[2].lower()]

    width, height = size("width"), size("height")
    view = root.get("viewBox")
    if view is None:
        return _Matrix(_PIXEL, 0, 0, -_PIXEL, 0, height or 0.0)
    box = _numbers(view)
    if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
        raise _Fault(f"can't read viewBox={view!r}")
    left, top, across, down = box
    if width is None:
        width = across * (_PIXEL if height is None else height / down)
    if height is None:
        height = down * width / across
    if width <= 0 or height <= 0:
        raise _Fault("the page has no size")
    sx, sy = width / across, height / down
    align, *fit = root.get("preserveAspectRatio", "xMidYMid").split() or ["xMidYMid"]
    dx = dy = 0.0
    if align != "none":
        sx = sy = max(sx, sy) if fit == ["slice"] else min(sx, sy)
        shares = {"Min": 0.0, "Mid": 0.5, "Max": 1.0}
        match = re.fullmatch("x(Min|Mid|Max)Y(Min|Mid|Max)", align)
        if not match:
            raise _Fault(f"can't read preserveAspectRatio={align!r}")
        dx = (width - sx * across) * shares[match[1]]
        dy = (height - sy * down) * shares[match[2]]
    return _Matrix(sx, 0, 0, -sy, dx - sx * left, height - dy + sy * top)


def _transform(text: str) -> _Matrix:
    whole, at = _Matrix(1, 0, 0, 1, 0, 0), 0
    while at < len(text):
        match = _TRANSFORM.match(text, at)
        if not match:
            raise _Fault(f"can't read transform={text!r}")
        whole = whole.after(_one_transform(match[1], _numbers(match[2]), text))
        at = match.end()
    if whole.a * whole.d == whole.b * whole.c:
        raise _Fault("its transform flattens it")
    return whole


def _one_transform(kind: str, v: list[float], text: str) -> _Matrix:
    match kind, len(v):
        case "matrix", 6:
            return _Matrix(*v)
        case "translate", 1 | 2:
            return _Matrix(1, 0, 0, 1, v[0], v[1] if len(v) == 2 else 0)
        case "scale", 1 | 2:
            return _Matrix(v[0], 0, 0, v[-1], 0, 0)
        case "rotate", 1 | 3:
            c, s = cos(radians(v[0])), sin(radians(v[0]))
            x, y = v[1:] or (0.0, 0.0)
            return _Matrix(c, s, -s, c, x - c * x + s * y, y - s * x - c * y)
        case "skewX", 1:
            return _Matrix(1, 0, tan(radians(v[0])), 1, 0, 0)
        case "skewY", 1:
            return _Matrix(1, tan(radians(v[0])), 0, 1, 0, 0)
    raise _Fault(f"can't read transform={text!r}")


# Shapes as outlines, in their own units


def _outlines(element: ElementTree.Element) -> list[_Outline]:
    match _tag(element):
        case "path":
            return _path_outlines(element.get("d", ""))
        case "polygon" | "polyline" as tag:
            v = _numbers(element.get("points", ""))
            if len(v) % 2:
                raise _Fault("its points have an odd number of coordinates")
            points = list(zip(v[::2], v[1::2], strict=True))
            sides: list[_Piece] = [_Bezier(side) for side in pairwise(points)]
            return [_Outline(sides, tag == "polygon")] if points else []
        case "line":
            raise _Fault("a line encloses no area")
        case "rect":
            return _rectangle(element)
    center = _length(element, "cx"), _length(element, "cy")
    if _tag(element) == "circle":
        rx = ry = _length(element, "r")
    else:
        rx, ry = _length(element, "rx", -1.0), _length(element, "ry", -1.0)
        rx, ry = (ry if rx < 0 else rx), (rx if ry < 0 else ry)
    if rx <= 0 or ry <= 0:
        return []  # not drawn, by the SVG standard
    return [_Outline([_Turn(center, (rx, 0.0), (0.0, ry), 0.0, _TURN)], True)]


def _rectangle(element: ElementTree.Element) -> list[_Outline]:
    x, y = _length(element, "x"), _length(element, "y")
    w, h = _length(element, "width"), _length(element, "height")
    if w <= 0 or h <= 0:
        return []
    rx, ry = _length(element, "rx", -1.0), _length(element, "ry", -1.0)
    rx, ry = (max(ry, 0.0) if rx < 0 else rx), (max(rx, 0.0) if ry < 0 else ry)
    rx, ry = min(rx, w / 2), min(ry, h / 2)
    if rx == 0 or ry == 0:
        rx = ry = 0.0
    pieces: list[_Piece] = []
    corners = [(x + w - rx, y + ry), (x + w - rx, y + h - ry)]
    corners += [(x + rx, y + h - ry), (x + rx, y + ry)]
    turns = [
        _Turn(c, (rx, 0.0), (0.0, ry), (i - 1) * _QUARTER, _QUARTER)
        for i, c in enumerate(corners)
    ]
    for i, turn in enumerate(turns):
        if rx:
            pieces.append(turn)
        after = turns[(i + 1) % 4]
        end = turn.at(turn.start + turn.sweep)
        pieces.append(_Bezier((end, after.at(after.start))))
    return [_Outline(pieces, True)]


def _path_outlines(d: str) -> list[_Outline]:
    found: list[_Outline] = []
    pieces: list[_Piece] = []
    here = start = (0.0, 0.0)
    before: Point2D | None = None  # the last control point, for S and T
    last = ""
    for command, v in _commands(d):
        kind, ox, oy = command.upper(), 0.0, 0.0
        if command.islower():
            ox, oy = here
        if kind in "MZ":
            if pieces:
                found.append(_Outline(pieces, kind == "Z"))
                pieces = []
            here = start if kind == "Z" else (v[0] + ox, v[1] + oy)
            start, last = here, kind
            continue
        if not last:
            raise _Fault("its path does not start with M")
        if kind == "A":
            end = v[5] + ox, v[6] + oy
            if piece := _arc(here, end, v[0], v[1], v[2], bool(v[3]), bool(v[4])):
                pieces.append(piece)
            here, last = end, kind
            continue
        if kind == "H":
            points = [(v[0] + ox, here[1])]
        elif kind == "V":
            points = [(here[0], v[0] + oy)]
        else:
            points = [(a + ox, b + oy) for a, b in zip(v[::2], v[1::2], strict=True)]
        if kind in "ST":
            smooth = before is not None and last in ("CS" if kind == "S" else "QT")
            x, y = before if smooth and before else here
            points.insert(0, (2 * here[0] - x, 2 * here[1] - y))
        pieces.append(_Bezier((here, *points)))
        before = points[-2] if len(points) > 1 else None
        here, last = points[-1], kind
    if pieces:
        found.append(_Outline(pieces, False))
    return found


def _commands(d: str) -> Iterator[tuple[str, list[float]]]:
    at = _skip(d, 0)
    while at < len(d):
        command = d[at]
        at = _skip(d, at + 1)
        if command in "Zz":
            yield command, []
            continue
        count = _COUNTS.get(command.upper())
        if count is None:
            raise _Fault(f"can't read its path at {d[at - 1 : at + 20]!r}")
        first = True
        while first or (at < len(d) and _NUMBER.match(d, at)):
            values = []
            for i in range(count):
                # The two flags of an arc need no separator after them.
                flag = command in "Aa" and i in (3, 4)
                text = d[at : at + 1] if flag else ""
                match = None if flag else _NUMBER.match(d, at)
                if match:
                    text = match[0]
                if not text or (flag and text not in "01"):
                    raise _Fault(f"can't read its path at {d[at : at + 20]!r}")
                values.append(float(text))
                at = _skip(d, at + len(text))
            yield command, values
            # More pairs after a move are lines.
            command = {"M": "L", "m": "l"}.get(command, command)
            first = False


def _arc(
    p: Point2D, q: Point2D, rx: float, ry: float, angle: float, large: bool, sweep: bool
) -> _Piece | None:
    """An SVG arc from ``p`` to ``q``, by the conversion in the SVG standard."""
    if p == q:
        return None
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return _Bezier((p, q))
    c, s = cos(radians(angle)), sin(radians(angle))
    dx, dy = (p[0] - q[0]) / 2, (p[1] - q[1]) / 2
    # Half the chord where the ellipse is the unit circle.
    x, y = (c * dx + s * dy) / rx, (c * dy - s * dx) / ry
    size = x * x + y * y
    grow = max(1.0, sqrt(size))
    rx, ry, x, y = rx * grow, ry * grow, x / grow, y / grow
    size = min(size, 1.0)
    away = sqrt((1 - size) / size) * (1 if large != sweep else -1)
    cx, cy = away * y, -away * x
    u, v = (rx * c, rx * s), (-ry * s, ry * c)
    center = (
        (p[0] + q[0]) / 2 + u[0] * cx + v[0] * cy,
        (p[1] + q[1]) / 2 + u[1] * cx + v[1] * cy,
    )
    start, end = atan2(y - cy, x - cx), atan2(-y - cy, -x - cx)
    turn = (end - start) % _TURN
    return _Turn(center, u, v, start, turn if sweep else turn - _TURN)


# Outlines in millimetres


def _ends(piece: _Piece) -> tuple[Point2D, Point2D]:
    if isinstance(piece, _Bezier):
        return piece.poles[0], piece.poles[-1]
    return piece.at(piece.start), piece.at(piece.start + piece.sweep)


def _mapped(piece: _Piece, m: _Matrix) -> _Piece:
    if isinstance(piece, _Bezier):
        return _Bezier(tuple(map(m.point, piece.poles)))
    linear = m._replace(e=0.0, f=0.0)
    u, v = linear.point(piece.u), linear.point(piece.v)
    turn = replace(piece, center=m.point(piece.center), u=u, v=v)
    # Undo the rounding of numbers in the file.
    return replace(turn, v=_perpendicular(turn)) if _is_round(turn) else turn


def _perpendicular(turn: _Turn) -> Point2D:
    """``u`` turned a quarter towards ``v``, which a circular arc has as its ``v``."""
    (ux, uy), (vx, vy) = turn.u, turn.v
    return (-uy, ux) if ux * vy > uy * vx else (uy, -ux)


def _is_round(turn: _Turn) -> bool:
    return dist(turn.v, _perpendicular(turn)) <= _ROUND * hypot(*turn.u)


def _whole(pieces: Sequence[_Piece]) -> _Turn | None:
    """The ellipse that arcs make up, if they go round it once."""
    turns = [p for p in pieces if isinstance(p, _Turn)]
    if len(turns) < len(pieces) or not turns:
        return None
    first, sweep = turns[0], sum(t.sweep for t in turns)
    alike = all(
        dist(getattr(t, side), getattr(first, side)) <= _SNAP
        for t in turns
        for side in ("center", "u", "v")
    )
    if not alike or abs(abs(sweep) - _TURN) * hypot(*first.u) > _SNAP:
        return None
    return replace(first, sweep=copysign(_TURN, sweep))


def _is_straight(poles: Sequence[Point2D]) -> bool:
    """Whether a curve runs straight from its first control point to its last."""
    (x, y), (x2, y2) = poles[0], poles[-1]
    length = hypot(x2 - x, y2 - y)
    if length == 0:
        return False
    ux, uy = (x2 - x) / length, (y2 - y) / length
    along = [(p[0] - x) * ux + (p[1] - y) * uy for p in poles]
    off = max(abs((p[1] - y) * ux - (p[0] - x) * uy) for p in poles)
    return off <= JOIN_TOLERANCE and all(a <= b for a, b in pairwise(along))


def _closed(outline: _Outline, m: _Matrix) -> list[_Piece]:
    """The outline's pieces in millimetres, end to end, without tiny ones."""
    mapped = [_mapped(piece, m) for piece in outline.pieces]
    if whole := _whole(mapped):
        return [whole]
    pieces: list[_Piece] = []
    for piece in mapped:
        if isinstance(piece, _Turn):
            if abs(piece.sweep) * max(hypot(*piece.u), hypot(*piece.v)) <= _SNAP:
                continue
            pieces += [piece] if _is_round(piece) else _cubics(piece)
        elif any(dist(piece.poles[0], p) > _SNAP for p in piece.poles):
            straight = _is_straight(piece.poles)
            ends = _Bezier((piece.poles[0], piece.poles[-1]))
            pieces.append(ends if straight else piece)
    if not pieces:
        return []
    first, last = _ends(pieces[0])[0], _ends(pieces[-1])[1]
    if dist(first, last) > _SNAP:
        if not outline.closed:
            raise _Fault(
                f"the outline is open, from ({first[0]:.6g}, {first[1]:.6g}) to "
                f"({last[0]:.6g}, {last[1]:.6g}) mm; close it in the drawing"
            )
        pieces.append(_Bezier((last, first)))
    elif len(pieces) == 1 and isinstance(turn := pieces[0], _Turn):
        return [replace(turn, sweep=copysign(_TURN, turn.sweep))]
    # Let the pieces meet exactly.
    for i in range(len(pieces)):
        j = (i + 1) % len(pieces)
        piece, after = pieces[i], pieces[j]
        end, start = _ends(piece)[1], _ends(after)[0]
        if end == start:
            continue
        if isinstance(after, _Bezier):
            pieces[j] = _Bezier((end, *after.poles[1:]))
        elif isinstance(piece, _Bezier):
            pieces[i] = _Bezier((*piece.poles[:-1], start))
        else:
            pieces[i] = _stretched(piece, start)
    return pieces


def _stretched(turn: _Turn, end: Point2D) -> _Turn:
    """An arc turned and scaled about its start by a little, to finish at ``end``."""
    first, last = (complex(*p) for p in _ends(turn))
    if abs(last - first) <= _LEAST_CHORD * hypot(*turn.u):
        return turn  # nearly a whole turn: the chord gives no direction
    by = (complex(*end) - first) / (last - first)
    center = first + (complex(*turn.center) - first) * by
    u, v = complex(*turn.u) * by, complex(*turn.v) * by
    made = _Turn(
        (center.real, center.imag), (u.real, u.imag), (v.real, v.imag), 0.0, 0.0
    )
    return replace(made, start=turn.start, sweep=turn.sweep)


def _cubics(turn: _Turn) -> list[_Piece]:
    count = ceil(abs(turn.sweep) / _CUBIC_SPAN)
    step = turn.sweep / count
    k = 4 / 3 * tan(step / 4)
    made: list[_Piece] = []
    for i in range(count):
        a, b = turn.start + i * step, turn.start + (i + 1) * step
        p, q = turn.at(a), turn.at(b)
        # A quarter turn on is the derivative.
        dp, dq = turn.at(a + _QUARTER), turn.at(b + _QUARTER)
        cx, cy = turn.center
        out = p[0] + k * (dp[0] - cx), p[1] + k * (dp[1] - cy)
        back = q[0] - k * (dq[0] - cx), q[1] - k * (dq[1] - cy)
        made.append(_Bezier((p, out, back, q)))
    return made


# Areas


@dataclass(slots=True)
class _Loop:
    pieces: list[_Piece]
    points: list[Point2D]
    low: Point2D
    high: Point2D
    turns: int  # 1 if it runs counterclockwise, -1 if clockwise
    size: float

    def surrounds(self, other: "_Loop") -> bool:
        """Whether ``other``, which crosses nothing, lies inside."""
        x, y = other.points[0]
        if not (self.low[0] < x < self.high[0] and self.low[1] < y < self.high[1]):
            return False
        inside = False
        for (ax, ay), (bx, by) in _sides(self.points):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
        return inside


def _sides(points: list[Point2D]) -> Iterator[tuple[Point2D, Point2D]]:
    return zip(points, points[1:] + points[:1], strict=True)


def _loop(pieces: list[_Piece]) -> _Loop:
    points = [p for piece in pieces for p in _samples(piece)]
    area = sum(a[0] * b[1] - a[1] * b[0] for a, b in _sides(points)) / 2
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    low, high = (min(xs), min(ys)), (max(xs), max(ys))
    return _Loop(pieces, points, low, high, 1 if area > 0 else -1, abs(area))


def _samples(piece: _Piece) -> list[Point2D]:
    """Points along a piece, without its end."""
    if isinstance(piece, _Turn):
        count = max(2, ceil(abs(piece.sweep) / _TURN * _SIDES_PER_TURN))
        return [piece.at(piece.start + piece.sweep * i / count) for i in range(count)]
    if len(piece.poles) == 2:
        return [piece.poles[0]]
    points = []
    for i in range(_SIDES_PER_CURVE):
        poles, t = piece.poles, i / _SIDES_PER_CURVE
        while len(poles) > 1:
            poles = tuple(
                (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                for a, b in pairwise(poles)
            )
        points.append(poles[0])
    return points


def _check_apart(loops: Sequence[_Loop]) -> None:
    """Refuse loops that meet themselves or each other. The kernels don't all notice."""
    edges = []
    for n, loop in enumerate(loops):
        for i, (p, q) in enumerate(_sides(loop.points)):
            edges.append((min(p[0], q[0]), max(p[0], q[0]), n, i, p, q))
    edges.sort()
    near: list[tuple[float, float, int, int, Point2D, Point2D]] = []
    for edge in edges:
        left, _, n, i, p, q = edge
        near = [other for other in near if other[1] >= left]
        low, high = min(p[1], q[1]), max(p[1], q[1])
        for _, _, m, j, r, s in near:
            if max(r[1], s[1]) < low or min(r[1], s[1]) > high:
                continue
            if m == n and abs(i - j) in (1, len(loops[n].points) - 1):
                continue
            if _meet(p, q, r, s):
                what = "an outline crosses or touches itself"
                if m != n:
                    what = "two of its outlines cross or touch"
                raise _Fault(
                    f"{what} near ({p[0]:.4g}, {p[1]:.4g}) mm; unite the shapes in the "
                    "drawing, in Inkscape with Path > Union"
                )
        near.append(edge)


def _meet(p: Point2D, q: Point2D, r: Point2D, s: Point2D) -> bool:
    """Whether two segments whose boxes overlap meet."""

    def side(a: Point2D, b: Point2D, c: Point2D) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return side(p, q, r) * side(p, q, s) <= 0 and side(r, s, p) * side(r, s, q) <= 0


def _areas(outlines: Sequence[_Outline], style: _Style, plane: Plane) -> list[Profile]:
    """A profile for each area that the outlines of one element enclose."""
    closed = [_closed(outline, style.matrix) for outline in outlines]
    loops = [_loop(pieces) for pieces in closed if pieces]
    _check_apart(loops)
    # Drawings hold stray slivers beside real outlines; one alone is a mistake.
    wide = [loop for loop in loops if loop.size > _SNAP * dist(loop.low, loop.high)]
    if loops and not wide:
        raise _Fault("its outline encloses no area")
    loops = wide
    areas: list[tuple[_Loop, list[_Loop]]] = []
    holes: list[_Loop] = []
    for loop in loops:
        around = sum(o.turns for o in loops if o is not loop and o.surrounds(loop))
        within = around + loop.turns
        if style.even_odd:
            around, within = around % 2, within % 2
        if within and not around:
            areas.append((loop, []))
        elif around and not within:
            holes.append(loop)
        # Otherwise both sides are filled, and the loop bounds nothing.
    for hole in holes:
        outer = [area for area in areas if area[0].surrounds(hole)]
        min(outer, key=lambda area: area[0].size)[1].append(hole)
    return [
        profile(
            path([_curve(p, plane) for p in outer.pieces]),
            holes=[path([_curve(p, plane) for p in hole.pieces]) for hole in inner],
        )
        for outer, inner in areas
    ]


def _curve(piece: _Piece, plane: Plane) -> Curve:
    if isinstance(piece, _Bezier):
        poles = piece.poles
        if len(poles) == 2:
            return line(*poles, plane=plane)
        # Not bezier(), which refuses the repeated control points drawings can have.
        knots = (0.0,) * len(poles) + (1.0,) * len(poles)
        return _spline_curve(_Spline("bezier", len(poles) - 1, knots, poles), plane)
    (ux, uy), (vx, vy) = piece.u, piece.v
    if _is_round(piece):
        radius = hypot(ux, uy)
        if abs(piece.sweep) >= _TURN:
            return circle(radius=radius, center=piece.center, plane=plane)
        x, y = piece.at(piece.start)
        side = copysign(1.0, ux * vy - uy * vx)
        return arc(
            center=piece.center,
            radius=radius,
            start_angle_deg=degrees(atan2(y - piece.center[1], x - piece.center[0])),
            sweep_angle_deg=degrees(piece.sweep) * side,
            plane=plane,
        )
    # The image of a circle under a linear map, as two radii and a turn.
    e, f, g, h = (ux + vy) / 2, (ux - vy) / 2, (uy + vx) / 2, (uy - vx) / 2
    return ellipse(
        radius_x=hypot(e, h) + hypot(f, g),
        radius_y=abs(hypot(e, h) - hypot(f, g)),
        center=piece.center,
        rotation_deg=degrees((atan2(h, e) + atan2(g, f)) / 2),
        plane=plane,
    )
