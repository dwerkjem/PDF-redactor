import pytest

pymupdf = pytest.importorskip("pymupdf")

SAMPLE_LINES = [
    "Patient intake form - Acme Clinic",
    "Name: Alexander Hamilton",
    "SSN: 123-45-6789",
    "Email: bob@example.com",
    "Phone: 555-867-5309",
    "Address: 123 Elm Street, 90210",
    "Balance due: $1,240.00",
]


@pytest.fixture
def make_pdf(tmp_path):
    """Build a text PDF on disk and return its path."""
    def _make(lines=SAMPLE_LINES, name="in.pdf"):
        doc = pymupdf.open()
        page = doc.new_page()
        for i, line in enumerate(lines):
            page.insert_text((72, 72 + 18 * i), line, fontsize=11)
        doc.set_metadata({"title": "Intake", "author": "Alexander Hamilton"})
        doc.set_xml_metadata(
            "<x:xmpmeta xmlns:x='adobe:ns:meta/'>"
            "<dc:creator>Alexander Hamilton</dc:creator></x:xmpmeta>")
        path = tmp_path / name
        doc.save(path)
        doc.close()
        return path
    return _make


@pytest.fixture
def pdf_text():
    """Extract all text from a written PDF."""
    def _text(path):
        doc = pymupdf.open(path)
        try:
            return "".join(p.get_text() for p in doc)
        finally:
            doc.close()
    return _text


@pytest.fixture
def run_cli(monkeypatch):
    """Invoke main() with argv, returning its exit status."""
    import pdf_redact

    def _run(*argv):
        monkeypatch.setattr(pdf_redact.sys, "argv", ["pdf-redact", *map(str, argv)])
        return pdf_redact.main()
    return _run
