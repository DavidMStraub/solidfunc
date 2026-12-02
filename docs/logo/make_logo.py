"""Generate the solidfunc logo: an extruded lambda in oblique projection.

Usage: python make_logo.py docs/logo

The lockups use IBM Plex Mono SemiBold. To make them font-independent, outline
the text afterwards:

    inkscape lockup.svg --export-text-to-path --export-plain-svg \
        --export-filename=lockup.svg
"""

import math
import sys

# Lambda profile, y up, CCW.
LAMBDA = [
    (0, 0),
    (17, 0),
    (33.5, 31.5),
    (48, 0),
    (65, 0),
    (25, 80),
    (8, 80),
    (25.4, 45.2),
]
ANG = math.radians(35)

FRONT = "#D63A7A"
LIGHT = {"top": "#3E5570", "side": "#263646", "ink": "#1F2A36"}
DARK = {"top": "#8CA6C2", "side": "#5C7693", "ink": "#E6EBF0"}


def offset(depth):
    return depth * math.cos(ANG), depth * math.sin(ANG)


def side_quads(depth):
    dx, dy = offset(depth)
    n = len(LAMBDA)
    quads = []
    for i in range(n):
        (x0, y0), (x1, y1) = LAMBDA[i], LAMBDA[(i + 1) % n]
        nx, ny = y1 - y0, -(x1 - x0)  # outward normal for CCW polygon
        if nx * dx + ny * dy <= 1e-9:
            continue  # faces away from the viewer
        facing_up = ny / math.hypot(nx, ny) > 0.5
        quad = [(x0, y0), (x1, y1), (x1 + dx, y1 + dy), (x0 + dx, y0 + dy)]
        key = (x0 + x1) / 2 * dx + (y0 + y1) / 2 * dy  # paint farther faces first
        quads.append((key, quad, facing_up))
    quads.sort(key=lambda q: q[0])
    return quads


def pts(poly, ox, oy, s):
    return " ".join(f"{ox + x * s:.2f},{oy - y * s:.2f}" for x, y in poly)


def mark(
    ox,
    oy,
    s,
    depth=20,
    front=FRONT,
    top=LIGHT["top"],
    side=LIGHT["side"],
    gap=0.0,
    uid="m",
):
    """Draw the mark with the front face's lower-left corner at (ox, oy).

    With gap > 0 the sides are cut back from the front face by that width, so
    the mark still reads when everything is one colour.
    """
    out, sides = [], []
    for _, quad, up in side_quads(depth):
        c = top if up else side
        sides.append(
            f'<polygon points="{pts(quad, ox, oy, s)}" fill="{c}" stroke="{c}" '
            f'stroke-width="{0.6 * s:.2f}" stroke-linejoin="round"/>'
        )
    front_pts = pts(LAMBDA, ox, oy, s)
    if gap:
        out.append(
            f'<mask id="{uid}" maskUnits="userSpaceOnUse" '
            'x="-1000" y="-1000" width="3000" height="3000">'
            f'<rect x="-1000" y="-1000" width="3000" height="3000" fill="white"/>'
            f'<polygon points="{front_pts}" fill="black" stroke="black" '
            f'stroke-width="{2 * gap:.2f}" stroke-linejoin="miter"/></mask>'
        )
        out.append(f'<g mask="url(#{uid})">' + "".join(sides) + "</g>")
    else:
        out.extend(sides)
    out.append(f'<polygon points="{front_pts}" fill="{front}"/>')
    return "\n".join(out)


def svg(w, h, body, px=None):
    size = f' width="{px[0]}" height="{px[1]}"' if px else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.2f} {h:.2f}"{size}>'
        f"\n{body}\n</svg>\n"
    )


def square(depth, pad, **kw):
    dx, dy = offset(depth)
    w, h = 65 + dx, 80 + dy
    size = max(w, h) + 2 * pad
    return svg(
        size,
        size,
        mark((size - w) / 2, size - (size - h) / 2, 1, depth, **kw),
        (512, 512),
    )


def icon():
    return square(20, 12)


def favicon():
    # Shallower extrusion and almost no margin, so the lambda fills 16-32 px.
    return square(13, 2)


def mono_icon(color="#1F2A36"):
    return square(20, 12, front=color, top=color, side=color, gap=3.5, uid="mono")


def lockup(dark=False):
    pal = DARK if dark else LIGHT
    s, depth = 0.85, 20
    dx, dy = offset(depth)
    mark_w, mark_h = (65 + dx) * s, (80 + dy) * s
    pad, gap = 12, 18
    text_x = pad + mark_w + gap
    W, H = text_x + 335, mark_h + 2 * pad
    base = pad + mark_h  # bottom of the mark
    # Centre the wordmark (ascender top to baseline, 46.5 units for IBM Plex
    # Mono SemiBold at 62) on the lambda's front face.
    baseline = base - (80 * s / 2 - 46.5 / 2)
    word = (
        f'<text x="{text_x:.1f}" y="{baseline:.1f}" '
        'font-family="IBM Plex Mono" font-weight="600" '
        f'font-size="62" letter-spacing="-1.5" fill="{pal["ink"]}">solid'
        f'<tspan fill="{FRONT}">func</tspan></text>'
    )
    body = mark(pad, base, s, depth, top=pal["top"], side=pal["side"]) + "\n" + word
    return svg(W, H, body, (round(W * 2), round(H * 2)))


if __name__ == "__main__":
    out = sys.argv[1]
    files = {
        "icon": icon(),
        "favicon": favicon(),
        "icon-mono": mono_icon(),
        "lockup": lockup(),
        "lockup-dark": lockup(dark=True),
    }
    for name, text in files.items():
        open(f"{out}/{name}.svg", "w").write(text)
