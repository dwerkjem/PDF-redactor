"""--scan-text mode: works without pymupdf, writes redacted text to stdout."""

import pdf_redact
from pdf_redact import text_mode


def write(tmp_path, body, name="notes.txt"):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def test_auto_replaces_high_confidence_matches(tmp_path, capsys):
    src = write(tmp_path, "mail bob@example.com ssn 123-45-6789 zip 90210\n")

    assert text_mode(src, use_names=False, auto=True) == 0

    out = capsys.readouterr().out
    assert "bob@example.com" not in out
    assert "123-45-6789" not in out
    assert out.count("[REDACTED]") == 2
    assert "90210" in out          # MEDIUM survives --auto


def test_surrounding_text_is_preserved(tmp_path, capsys):
    assert text_mode(write(tmp_path, "before bob@example.com after"),
                     use_names=False, auto=True) == 0
    assert capsys.readouterr().out == "before [REDACTED] after"


def test_no_matches_reports_and_writes_nothing(tmp_path, capsys):
    assert text_mode(write(tmp_path, "nothing to see here"),
                     use_names=False, auto=True) == 0

    out = capsys.readouterr().out
    assert "No pattern matches." in out
    assert "[REDACTED]" not in out


def test_empty_selection_writes_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(pdf_redact, "review", lambda cands: set())
    assert text_mode(write(tmp_path, "zip 90210"), use_names=False, auto=False) == 0
    assert "Nothing selected." in capsys.readouterr().out


def test_longer_matches_are_replaced_first(tmp_path, capsys, monkeypatch):
    """Overlapping selections must not leave fragments behind."""
    monkeypatch.setattr(pdf_redact, "review",
                        lambda cands: {"Acme", "Acme Clinic Group"})
    # needs one real match so text_mode gets as far as review()
    text_mode(write(tmp_path, "seen at Acme Clinic Group, ref bob@example.com"),
              use_names=False, auto=False)
    assert capsys.readouterr().out == "seen at [REDACTED], ref bob@example.com"


def test_undecodable_bytes_do_not_crash(tmp_path, capsys):
    src = tmp_path / "latin.txt"
    src.write_bytes(b"caf\xe9 bob@example.com")

    assert text_mode(src, use_names=False, auto=True) == 0
    assert "bob@example.com" not in capsys.readouterr().out


def test_scan_text_routes_through_main(run_cli, tmp_path, capsys):
    src = write(tmp_path, "mail bob@example.com")

    assert run_cli("--scan-text", src, "--auto") == 0
    assert "[REDACTED]" in capsys.readouterr().out
