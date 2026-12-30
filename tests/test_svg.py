"""Closed outlines read from SVG drawings."""

from math import pi
from pathlib import Path

import pytest
import solidfunc as sf

SVG = "http://www.w3.org/2000/svg"
LOGOS = Path(__file__).parents[1] / "docs" / "logo"


@pytest.fixture
def read(tmp_path: Path):
    def read(body: str, size: str = "", **options) -> tuple[sf.Profile, ...]:
        file = tmp_path / "drawing.svg"
        size = size or 'width="100mm" height="100mm" viewBox="0 0 100 100"'
        file.write_text(f'<svg xmlns="{SVG}" {size}>{body}</svg>', encoding="utf-8")
        return sf.import_svg(file, **options)

    return read


def solid(profile: sf.Profile) -> sf.Shape:
    return sf.extrude(profile, distance=1)


def area(profile: sf.Profile) -> float:
    return sf.volume(solid(profile))


def box(profile: sf.Profile) -> tuple[float, ...]:
    low, high = sf.bounds(solid(profile))
    return (*low[:2], *high[:2])


def outline(d: str) -> str:
    return f'<path d="{d}"/>'


def test_the_page_lies_on_the_plane(read) -> None:
    (r,) = read('<rect x="10" y="20" width="30" height="5"/>')
    assert box(r) == pytest.approx((10, 75, 40, 80))
    plane = sf.Plane(origin=(0, 0, 7), x_dir=(0, 1, 0), y_dir=(-1, 0, 0))
    (r,) = read('<rect x="10" y="20" width="30" height="5"/>', plane=plane)
    assert r.plane == plane
    assert sf.bounds(solid(r)).min == pytest.approx((-80, 10, 7))


@pytest.mark.parametrize(
    ("size", "want"),
    [
        ('width="96" height="96"', (0, 0, 25.4, 25.4)),
        ('width="96px" height="96px" viewBox="0 0 96 96"', (0, 0, 25.4, 25.4)),
        ('viewBox="0 0 96 96"', (0, 0, 25.4, 25.4)),
        ('width="100%" viewBox="0 0 96 96"', (0, 0, 25.4, 25.4)),
        ('width="1in" height="1in" viewBox="0 0 96 96"', (0, 0, 25.4, 25.4)),
        ('width="9.6cm" viewBox="0 0 96 96"', (0, 0, 96, 96)),
        ('width="72pt" height="6pc" viewBox="0 0 96 96"', (0, 0, 25.4, 25.4)),
        ('width="96mm" height="96mm" viewBox="-10 -20 96 96"', (10, -20, 106, 76)),
        ('width="96mm" height="196mm" viewBox="0 0 96 96"', (0, 50, 96, 146)),
        (
            'width="96mm" height="192mm" viewBox="0 0 96 96" '
            'preserveAspectRatio="none"',
            (0, 0, 96, 192),
        ),
        (
            'width="96mm" height="196mm" viewBox="0 0 96 96" '
            'preserveAspectRatio="xMinYMin meet"',
            (0, 100, 96, 196),
        ),
    ],
)
def test_sizes(read, size: str, want: tuple[float, ...]) -> None:
    (r,) = read('<rect width="96" height="96"/>', size)
    assert box(r) == pytest.approx(want)


@pytest.mark.parametrize(
    ("body", "want"),
    [
        ('<circle cx="50" cy="50" r="10"/>', 100 * pi),
        ('<ellipse cx="50" cy="50" rx="10" ry="4"/>', 40 * pi),
        ('<rect width="20" height="10" rx="3"/>', 200 - (4 - pi) * 9),
        ('<rect width="20" height="10" rx="99" ry="2"/>', 200 - (4 - pi) * 20),
        ('<polygon points="0,0 10,0 10,10"/>', 50),
        ('<polyline points="0 0 10 0 10 10 0 0"/>', 50),
        (outline("M0 0h10v10H0z"), 100),
        (outline("m10-5 10.5.5 0 10-10.5-.5z"), 105),
        (outline("M0 0 10 0 10 10z"), 50),
        (outline("M0 0C0 10 20 10 20 0z"), 120),
        (outline("M0 0Q10 20 20 0z"), 400 / 3),
        (outline("M0 0q10 20 20 0t20 0z"), None),
        (outline("M0 0c0 5 5 10 10 10s10-5 10-10z"), 152.5),
        (outline("M0 10A10 10 0 0 1 20 10z"), 50 * pi),
        (outline("M0 10a10 10 0 1120 0z"), 50 * pi),
        (outline("M0 10a1 1 0 0120 0z"), 50 * pi),
        (outline("M0 10a10 5 0 0 1 20 0z"), 25 * pi),
        (outline("M0 0a10 10 0 0 0 10 10V0z"), 25 * pi),
        (outline("M0 0a10 10 0 0 1 10 10V0z"), 100 - 25 * pi),
        (outline("M10 0a10 4 30 1 0 .001 0z"), None),
        (outline("M0 0A0 5 0 0 1 10 0V10z"), 50),
    ],
)
def test_shapes(read, body: str, want: float | None) -> None:
    if want is None:  # an S from two halves that cross, and a sliver of an ellipse
        if "t20" in body:
            with pytest.raises(ValueError, match="crosses or touches itself"):
                read(body)
            return
        want = 40 * pi
    (made,) = read(body)
    assert area(made) == pytest.approx(want, rel=2e-6)


def test_circles_and_ellipses_stay_whole(read) -> None:
    rounds = [
        '<circle cx="50" cy="50" r="10"/>',
        outline("M40 50a10 10 0 1 0 20 0a10 10 0 1 0 -20 0z"),
        '<ellipse cx="50" cy="50" rx="10" ry="4" transform="rotate(30 50 50)"/>',
        '<circle cx="5" cy="5" r="1" transform="matrix(10 0 0 4 0 30)"/>',
        outline("M40 50a10 4 0 0 1 20 0a10 4 0 0 1 -20 0"),
    ]
    sizes = [100 * pi, 100 * pi, 40 * pi, 40 * pi, 40 * pi]
    for body, want in zip(rounds, sizes, strict=True):
        (made,) = read(body)
        assert area(made) == pytest.approx(want, rel=1e-6)
        assert len(sf.faces(solid(made))) in (3, 4)  # one or two round walls


def test_transforms(read) -> None:
    square = '<rect width="10" height="10" transform="{}"/>'
    for transform, want in {
        "translate(5)": (5, 90, 15, 100),
        "translate(5,6) scale(2)": (5, 74, 25, 94),
        "scale(2,3)": (0, 70, 20, 100),
        "rotate(90) translate(0 -10)": (0, 90, 10, 100),
        "rotate(180, 10, 10)": (10, 80, 20, 90),
        "matrix(1 0 0 1 3 4)": (3, 86, 13, 96),
        "skewX(45)": (0, 90, 20, 100),
    }.items():
        (made,) = read(square.format(transform))
        assert box(made) == pytest.approx(want), transform
    nested = f'<g transform="translate(20)"><g>{square.format("scale(2)")}</g></g>'
    (made,) = read(nested)
    assert box(made) == pytest.approx((20, 80, 40, 100))
    # An arc under a stretch is part of an ellipse.
    (half,) = read(
        f'<g transform="scale(1 2)">{outline("M0 10a10 10 0 0 1 20 0z")}</g>'
    )
    assert area(half) == pytest.approx(100 * pi, rel=1e-7)
    # A mirrored arc bulges the other way.
    (flipped,) = read(
        f'<g transform="scale(1 -1) translate(0 -20)">'
        f"{outline('M0 10a10 10 0 0 1 20 0z')}</g>"
    )
    assert box(flipped) == pytest.approx((0, 80, 20, 90))


def test_holes_follow_the_fill_rule(read) -> None:
    outer, same, against = "M0 0H30V30H0z", "M10 10H20V20H10z", "M10 10V20H20V10z"
    assert area(*read(outline(outer + against))) == pytest.approx(800)
    assert area(*read(outline(outer + same))) == pytest.approx(900)
    for rule in ('fill-rule="evenodd"', 'style="fill:none;fill-rule:evenodd"'):
        (made,) = read(f'<g {rule}><path d="{outer + same}"/></g>')
        assert area(made) == pytest.approx(800)
    island = "M13 13H17V17H13z"
    plate, inner = read(outline(outer + against + island))
    assert (area(plate), area(inner)) == pytest.approx((800, 16))
    two = read(outline(outer + "M40 0H50V10H40z" + against))
    assert [area(p) for p in two] == pytest.approx([800, 100])


def test_elements_stay_apart(read) -> None:
    plate, *holes = read(
        '<rect width="30" height="30" fill="none" stroke="red" stroke-width=".1"/>'
        '<circle cx="8" cy="8" r="2"/><circle cx="22" cy="8" r="2"/>'
    )
    assert len(holes) == 2
    drilled = sf.difference(plate, sf.union(*holes))
    assert drilled is not None
    assert area(drilled) == pytest.approx(900 - 8 * pi)


def test_a_part_of_the_drawing(read) -> None:
    drawing = (
        '<g id="notes"><text>Steel</text><path d="M0 0L5 5"/></g>'
        '<g transform="translate(10)"><g id="plate" style="display:none">'
        '<rect width="4" height="4"/><rect id="b" x="8" width="2" height="4"/></g></g>'
    )
    assert len(read(drawing, id="plate")) == 2
    assert box(*read(drawing, id="b")) == pytest.approx((18, 96, 20, 100))
    with pytest.raises(ValueError, match="no element with id 'hole'"):
        read(drawing, id="hole")
    with pytest.raises(ValueError, match="<text>: text needs a font"):
        read(drawing)


def test_what_is_not_drawn_is_skipped(read) -> None:
    (made,) = read(
        "<title>Plate</title><!-- note --><defs><circle r='3'/></defs>"
        "<x:view xmlns:x='http://example.com'><path d='M0 0L1 1'/></x:view>"
        "<text style='display:none'>hidden</text><text/>"
        "<g visibility='hidden'><line x2='4'/><rect visibility='visible' "
        "width='4' height='4'/></g><rect width='0' height='4'/>"
        "<style>.a{fill:red;stroke-width:2}</style><path d=''/>"
    )
    assert area(made) == pytest.approx(16)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('<path id="p1" d="M0 0L5 5L9 0"/>', '<path id="p1">: the outline is open'),
        ('<line x2="5"/>', "<line>: a line encloses no area"),
        (outline("M0 0L10 10L10 0L0 10z"), "crosses or touches itself"),
        (outline("M0 0H9V9H0zM5 5H15V15H5z"), "two of its outlines cross or touch"),
        (outline("M0 0H10z"), "encloses no area"),
        (outline("M0 0H10V1e"), "can't read its path"),
        (outline("L0 0H10V1z"), "does not start with M"),
        ('<image href="a.png"/>', "<image>: not supported"),
        ('<g/><g><use href="#a"/></g>', "<use>: not supported"),
        ('<g/><g mask="url(#a)"/>', "<g> number 2: mask is not supported"),
        ('<g style="clip-path:url(#a)"/>', "clip-path is not supported"),
        ('<rect style="width:4px"/>', "its style sets 'width'"),
        ("<style>.a { transform: none }</style>", "style sheet sets 'transform'"),
        ('<rect width="5" height="5" transform="scale(0)"/>', "flattens it"),
        ('<rect width="5" height="5" transform="turn(3)"/>', "can't read transform"),
        ('<rect width="50%" height="5"/>', "can't read width='50%'"),
        ("", "no visible outlines"),
    ],
)
def test_refusals_name_the_element(read, body: str, message: str) -> None:
    with pytest.raises(ValueError) as error:
        read(body)
    assert message in str(error.value)


def test_other_files(tmp_path: Path) -> None:
    file = tmp_path / "a.svg"
    for text in ("solid", "<html/>"):
        file.write_text(text)
        with pytest.raises(ValueError, match="not an SVG file"):
            sf.import_svg(file)
    with pytest.raises(FileNotFoundError):
        sf.import_svg(tmp_path / "none.svg")


def test_rounded_coordinates_still_close(read) -> None:
    # The last point misses the first by 0.00001 mm.
    (made,) = read(outline("m0 0h3.33333v10h-3.33332zM20 0h9v9h-9v-8.99999z"))[:1]
    assert area(made) == pytest.approx(33.3333, rel=1e-5)
    (made,) = read(outline("M0 5a5 5 0 0 1 10 0 5 5 0 0 1-9.99999 0"))
    assert area(made) == pytest.approx(25 * pi, rel=1e-3)
    # A sliver that such rounding leaves beside an outline is dropped.
    assert len(read(outline("M0 0h5v5h-5zM1 9h.00001v.00001z"))) == 1


def test_straight_and_uneven_curves(read) -> None:
    straight = "C2 0 7 0 10 0C10 0 10 10 10 10Q5 10 0 10"
    (made,) = read(outline(f"M0 0{straight}z"))
    assert area(made) == pytest.approx(100)
    assert len(sf.faces(solid(made))) == 6
    # Repeated control points, which drawing programs write where a handle is unused.
    (made,) = read(outline("M0 0C0 0 10 0 10 10C10 10 0 10 0 0z"))
    assert area(made) == pytest.approx(60)


def test_the_logo_is_read_whole() -> None:
    parts = sf.import_svg(LOGOS / "icon.svg")
    assert len(parts) == 4
    assert all(area(p) > 1 for p in parts)
    # The same four, and s-o-l-i-d-f-u-n-c, where the i has a dot.
    assert len(sf.import_svg(LOGOS / "lockup.svg")) == 14
    with pytest.raises(ValueError, match="mask is not supported"):
        sf.import_svg(LOGOS / "icon-mono.svg")
