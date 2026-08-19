"""End-to-end CLI behaviour: PDF redaction, verification, text mode."""

import pytest

import pdf_redact

pymupdf = pytest.importorskip("pymupdf")


def test_auto_removes_high_confidence_text_and_verifies(
        run_cli, make_pdf, pdf_text, tmp_path, capsys):
    src, dst = make_pdf(), tmp_path / "out.pdf"

    assert run_cli(src, dst, "--auto") == 0

    out = pdf_text(dst)
    assert "123-45-6789" not in out
    assert "bob@example.com" not in out
    assert "Verified" in capsys.readouterr().out


def test_auto_leaves_medium_and_low_alone(run_cli, make_pdf, pdf_text, tmp_path):
    src, dst = make_pdf(), tmp_path / "out.pdf"
    run_cli(src, dst, "--auto")

    out = pdf_text(dst)
    assert "555-867-5309" in out      # MEDIUM
    assert "Alexander Hamilton" in out  # LOW, and --names was not passed


def test_also_redacts_arbitrary_strings(run_cli, make_pdf, pdf_text, tmp_path):
    src, dst = make_pdf(), tmp_path / "out.pdf"

    assert run_cli(src, dst, "--auto", "--also", "Acme Clinic") == 0
    assert "Acme Clinic" not in pdf_text(dst)


def test_output_metadata_and_toc_are_stripped(run_cli, make_pdf, tmp_path):
    src, dst = make_pdf(), tmp_path / "out.pdf"
    run_cli(src, dst, "--auto")

    doc = pymupdf.open(dst)
    try:
        assert not doc.get_toc()
        assert not any(doc.metadata.get(k) for k in ("title", "author"))
    finally:
        doc.close()


def test_output_xmp_metadata_is_stripped(run_cli, make_pdf, tmp_path):
    """set_metadata() alone leaves the XMP packet, which can name the author."""
    src, dst = make_pdf(), tmp_path / "out.pdf"

    doc = pymupdf.open(src)
    try:
        assert "Alexander Hamilton" in doc.get_xml_metadata()   # present going in
    finally:
        doc.close()

    run_cli(src, dst, "--auto")

    doc = pymupdf.open(dst)
    try:
        assert doc.get_xml_metadata() == ""
    finally:
        doc.close()


def test_dry_run_writes_nothing(run_cli, make_pdf, tmp_path, capsys):
    src, dst = make_pdf(), tmp_path / "out.pdf"

    assert run_cli(src, dst, "--dry-run") == 0
    assert not dst.exists()

    out = capsys.readouterr().out
    assert "123-45-6789" in out
    assert "Dry run, nothing written" in out


def test_names_flag_widens_the_dry_run_report(run_cli, make_pdf, tmp_path, capsys):
    src, dst = make_pdf(), tmp_path / "out.pdf"

    run_cli(src, dst, "--dry-run")
    without = capsys.readouterr().out
    run_cli(src, dst, "--dry-run", "--names")
    with_names = capsys.readouterr().out

    assert "MONEY" not in without
    assert "MONEY" in with_names


def test_pdf_without_extractable_text_is_refused(run_cli, make_pdf, tmp_path, capsys):
    src, dst = make_pdf(lines=["hi"]), tmp_path / "out.pdf"

    assert run_cli(src, dst, "--auto") == 1
    assert not dst.exists()
    assert "little or no extractable text" in capsys.readouterr().out


def test_clean_pdf_reports_nothing_matched(run_cli, make_pdf, tmp_path, capsys):
    lines = ["Lorem ipsum dolor sit amet, consectetur adipiscing elit sed."] * 4
    src, dst = make_pdf(lines=lines), tmp_path / "out.pdf"

    assert run_cli(src, dst, "--auto") == 0
    assert "Nothing matched" in capsys.readouterr().out
    assert not dst.exists()


def test_nothing_selected_writes_nothing(run_cli, make_pdf, tmp_path, capsys, monkeypatch):
    src, dst = make_pdf(), tmp_path / "out.pdf"
    monkeypatch.setattr(pdf_redact, "review", lambda cands: set())

    assert run_cli(src, dst) == 0
    assert not dst.exists()
    assert "Nothing selected" in capsys.readouterr().out


def test_verification_failure_exits_nonzero(run_cli, make_pdf, tmp_path, capsys, monkeypatch):
    """If redaction silently fails, the rescan must catch it and exit 1."""
    src, dst = make_pdf(), tmp_path / "out.pdf"
    monkeypatch.setattr(pymupdf.Page, "apply_redactions", lambda self, *a, **k: None)

    assert run_cli(src, dst, "--auto") == 1

    out = capsys.readouterr().out
    assert "VERIFY FAILED" in out
    assert "123-45-6789" in out


def test_missing_arguments_is_a_usage_error(run_cli):
    with pytest.raises(SystemExit) as e:
        run_cli("only-one.pdf")
    assert e.value.code == 2
