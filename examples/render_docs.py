"""Render the pictures in the documentation from the code on its pages.

A comment ``<!-- render: part -->`` above an image names the variable it shows, as the
code blocks before it leave it. Install PyVista first (``pip install pyvista``), then
run this script from the repository root.
"""

import os
import re
import tempfile
from importlib import import_module
from pathlib import Path
from typing import Any

from solidfunc.view import show

DOCS = Path(__file__).resolve().parent.parent / "docs"
STEP = re.compile(
    r"(?P<skip><!-- skip-test -->\n)?```python\n(?P<code>.*?)```"
    r"|<!-- render: (?P<name>\w+) -->\n!\[[^\]]*\]\((?P<image>[^)]+)\)",
    re.DOTALL,
)


def crop(path: Path, *, margin: int = 30) -> None:
    """Cut the empty border off a picture."""
    image = import_module("PIL.Image")  # Pillow comes with PyVista
    picture = image.open(path).convert("RGB")
    empty = image.new("RGB", picture.size, picture.getpixel((0, 0)))
    box = import_module("PIL.ImageChops").difference(picture, empty).getbbox()
    if box is not None:
        left, top, right, bottom = box
        picture.crop(
            (
                0,
                max(top - margin, 0),
                picture.width,
                min(bottom + margin, picture.height),
            )
        ).save(path)


def render(page: Path) -> None:
    names: dict[str, Any] = {}
    for step in STEP.finditer(page.read_text(encoding="utf-8")):
        if step["name"]:
            target = (page.parent / step["image"]).resolve()
            show(names[step["name"]], chord_tolerance=0.02, screenshot=target)
            crop(target)
            print(f"Wrote {target.relative_to(DOCS.parent)}")
        elif not step["skip"]:
            exec(step["code"], names)


if __name__ == "__main__":
    pages = sorted(DOCS.rglob("*.md"))
    (DOCS / "images").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)  # the pages export files
        for page in pages:
            render(page)
