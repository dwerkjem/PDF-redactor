"""Interactive review loop: defaults, per-item keys, bulk keys, extras."""

import pytest

import pdf_redact
from pdf_redact import review


class _Tty:
    def isatty(self):
        return True


def cand(label, text, sev, page=1):
    return {"label": label, "sev": sev, "text": text,
            "pages": {page}, "ctx": text}


def run(monkeypatch, cands, answers, tty=True):
    """Drive review() with a scripted list of answers; then EOF."""
    it = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(pdf_redact.sys, "stdin", _Tty() if tty else object())
    return review(cands)


HIGH = cand("EMAIL", "bob@example.com", "HIGH")
MED = cand("ZIP", "90210", "MEDIUM")


def test_non_interactive_stdin_falls_back_to_high_only(monkeypatch, capsys):
    class _NotTty:
        def isatty(self):
            return False
    monkeypatch.setattr(pdf_redact.sys, "stdin", _NotTty())
    assert review([HIGH, MED]) == {"bob@example.com"}
    assert "not a terminal" in capsys.readouterr().out


def test_blank_answers_keep_the_shown_defaults(monkeypatch):
    # HIGH is pre-selected, MEDIUM is not; empty input accepts both defaults.
    assert run(monkeypatch, [HIGH, MED], ["", ""]) == {"bob@example.com"}


def test_n_drops_a_preselected_high(monkeypatch):
    assert run(monkeypatch, [HIGH, MED], ["n", ""]) == set()


def test_y_adds_a_medium(monkeypatch):
    assert run(monkeypatch, [HIGH, MED], ["", "y"]) == {"bob@example.com", "90210"}


def test_t_redacts_the_rest_of_that_label_only(monkeypatch):
    cands = [cand("ZIP", "90210", "MEDIUM"),
             cand("ZIP", "10001", "MEDIUM"),
             cand("IP_ADDR", "10.0.0.1", "MEDIUM")]
    # answer only for the first ZIP and the unrelated IP; ZIP rule covers the rest
    assert run(monkeypatch, cands, ["t", "n"]) == {"90210", "10001"}


def test_s_keeps_the_rest_of_that_label(monkeypatch):
    cands = [cand("EMAIL", "a@x.com", "HIGH"),
             cand("EMAIL", "b@x.com", "HIGH"),
             cand("ZIP", "90210", "MEDIUM")]
    assert run(monkeypatch, cands, ["s", "y"]) == {"90210"}


def test_a_redacts_everything_remaining(monkeypatch):
    cands = [MED, cand("ZIP", "10001", "MEDIUM"), cand("IP_ADDR", "10.0.0.1", "MEDIUM")]
    assert run(monkeypatch, cands, ["a"]) == {"90210", "10001", "10.0.0.1"}


def test_k_keeps_everything_remaining(monkeypatch):
    cands = [HIGH, cand("EMAIL", "b@x.com", "HIGH"), MED]
    assert run(monkeypatch, cands, ["k"]) == set()


def test_q_aborts_without_returning(monkeypatch):
    with pytest.raises(SystemExit) as e:
        run(monkeypatch, [HIGH], ["q"])
    assert e.value.code == 130


def test_eof_at_a_prompt_aborts(monkeypatch):
    with pytest.raises(SystemExit) as e:
        run(monkeypatch, [HIGH], [])
    assert e.value.code == 130


def test_plus_adds_a_string_and_reprompts(monkeypatch):
    # '+' consumes two inputs (the key, then the string) and asks again.
    got = run(monkeypatch, [HIGH], ["+", "Acme Corp", ""])
    assert got == {"bob@example.com", "Acme Corp"}


def test_blank_string_after_plus_is_ignored(monkeypatch):
    assert run(monkeypatch, [HIGH], ["+", "   ", ""]) == {"bob@example.com"}


def test_unknown_key_reprompts(monkeypatch, capsys):
    assert run(monkeypatch, [HIGH], ["zzz", "n"]) == set()
    assert "y n t s a k + q ?" in capsys.readouterr().out


def test_question_mark_prints_help(monkeypatch, capsys):
    run(monkeypatch, [HIGH], ["?", ""])
    assert "redact all remaining" in capsys.readouterr().out


def test_trailing_extras_prompt_collects_strings(monkeypatch):
    got = run(monkeypatch, [HIGH], ["", "Mercy General", "Jane Roe", ""])
    assert got == {"bob@example.com", "Mercy General", "Jane Roe"}


def test_answers_are_case_insensitive(monkeypatch):
    assert run(monkeypatch, [HIGH, MED], ["N", "Y"]) == {"90210"}
