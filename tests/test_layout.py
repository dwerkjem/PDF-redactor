"""What's kept has to stay where it was, or a black box covers the wrong words."""

import re
import tomllib
from pathlib import Path

import pytest

pymupdf = pytest.importorskip("pymupdf")

ROOT = Path(__file__).resolve().parent.parent
NAME = "Jamie Sample"
LINES = [
    "Reference letter, written for a tenant who is moving out this month",
    f"{NAME} rented from me for two years, and always paid on time.",
    f"I would happily rent to {NAME}, and to nobody else, again.",
    f"This line ends with the name: {NAME}.",
]


def words(path):
    """Every word on every page, with where it starts and ends."""
    doc = pymupdf.open(path)
    try:
        return [(page.number, w[4], w[:4]) for page in doc for w in page.get_text("words")]
    finally:
        doc.close()


def test_kept_words_stay_where_they_were(make_pdf, run_cli, tmp_path):
    src, dst = make_pdf(LINES), tmp_path / "out.pdf"
    before = words(src)
    assert run_cli(src, dst, "--auto", "--also", NAME) == 0

    # Words that share no letters with the name. What's left of the others is
    # punctuation ("Sample," leaves ","), which is a word of its own afterwards.
    kept = [w for w in before if not any(part in w[1] for part in NAME.split())]
    after = [w for w in words(dst) if re.search(r"\w", w[1])]
    assert [w[:2] for w in after] == [w[:2] for w in kept]
    for (_, word, was), (_, _, now) in zip(kept, after):
        assert now == pytest.approx(was, abs=0.1), f"{word!r} moved"


def test_script_header_and_project_ask_for_the_same_packages():
    """`uv run pdf_redact.py` reads the header, `uv sync` reads pyproject.toml."""
    script = (ROOT / "pdf_redact.py").read_text(encoding="utf-8")
    block = re.search(r"^# /// script\n(.*?)^# ///$", script, re.M | re.S).group(1)
    header = tomllib.loads(re.sub(r"^# ?", "", block, flags=re.M))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert header["dependencies"] == project["dependencies"]
    assert header["requires-python"] == project["requires-python"]
