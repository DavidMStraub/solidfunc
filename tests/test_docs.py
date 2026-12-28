"""Run the code on the documentation pages, and check that the reference is complete."""

import re
from pathlib import Path

import pytest
import solidfunc as sf
from solidfunc import assembly

DOCS = Path(__file__).resolve().parent.parent / "docs"
CODE = re.compile(r"(<!-- skip-test -->\n)?```python\n(.*?)```", re.DOTALL)
PAGES = {
    str(page.relative_to(DOCS)): code
    for page in sorted(DOCS.rglob("*.md"))
    if (code := [c for skip, c in CODE.findall(page.read_text("utf-8")) if not skip])
}


@pytest.mark.parametrize("page", PAGES)
def test_code_on_page_runs(
    page: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    names: dict[str, object] = {}
    for code in PAGES[page]:
        exec(compile(code, page, "exec"), names)


@pytest.mark.skipif(not DOCS.exists(), reason="the documentation is not here")
def test_reference_lists_every_public_name() -> None:
    pages = (DOCS / "reference").glob("*.md")
    listed = re.findall(
        r"^::: solidfunc\.(\S+)$",
        "\n".join(page.read_text("utf-8") for page in pages),
        re.MULTILINE,
    )
    public = {name for name in sf.__all__ if name != "__version__"}
    public |= {f"assembly.{name}" for name in assembly.__all__}
    assert sorted(listed) == sorted(public | {"view.show"})
