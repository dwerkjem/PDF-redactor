"""Pattern detection and candidate gathering."""

import pdf_redact
from pdf_redact import flatten, gather, name_ok


def labels(cands):
    return {(c["label"], c["text"]) for c in cands}


def test_high_confidence_patterns_are_found():
    text = ("SSN 123-45-6789 card 4111 1111 1111 1111 "
            "mail bob@example.com api_key: hunter2secret")
    found = labels(gather([text], use_names=False))
    assert ("SSN", "123-45-6789") in found
    assert ("CARD", "4111 1111 1111 1111") in found
    assert ("EMAIL", "bob@example.com") in found
    assert any(lab == "SECRET_KEY" for lab, _ in found)


def test_invalid_ssn_prefixes_are_rejected():
    # 000, 666 and 9xx area numbers are never issued.
    found = labels(gather(["000-12-3456 666-12-3456 900-12-3456"], use_names=False))
    assert not any(lab == "SSN" for lab, _ in found)


def test_severity_is_assigned_per_label():
    cands = gather(["call 555-867-5309 at 10.0.0.1"], use_names=False)
    sev = {c["label"]: c["sev"] for c in cands}
    assert sev["PHONE"] == "MEDIUM"
    assert sev["IP_ADDR"] == "MEDIUM"


def test_low_severity_requires_names_flag():
    text = "Prepared by Alexander Hamilton for $1,200.00"
    assert not any(c["sev"] == "LOW" for c in gather([text], use_names=False))

    low = {c["label"] for c in gather([text], use_names=True) if c["sev"] == "LOW"}
    assert low == {"NAME_GUESS", "MONEY"}


def test_name_guesses_skip_stopwords():
    assert name_ok("Alexander Hamilton")
    assert not name_ok("September")          # single stopword
    assert not name_ok("The Total")          # every word a stopword
    assert not name_ok("Bo")                 # too short


def test_candidates_are_deduped_and_track_pages():
    pages = ["contact bob@example.com", "no matches here", "again bob@example.com"]
    cands = [c for c in gather(pages, use_names=False) if c["label"] == "EMAIL"]
    assert len(cands) == 1
    assert cands[0]["pages"] == {1, 3}


def test_results_sort_high_then_medium_then_low():
    text = "bob@example.com 555-867-5309 $10.00"
    sevs = [c["sev"] for c in gather([text], use_names=True)]
    assert sevs == sorted(sevs, key=["HIGH", "MEDIUM", "LOW"].index)


def test_context_snippet_is_whitespace_flattened():
    text = "the value\n\n   is    bob@example.com   here"
    ctx = gather([text], use_names=False)[0]["ctx"]
    assert "  " not in ctx
    assert "bob@example.com" in ctx


def test_flatten_collapses_all_whitespace():
    assert flatten("a\n\tb   c") == "a b c"


def test_pattern_table_severities_are_known():
    assert {sev for _, sev, _ in pdf_redact.PATTERNS} <= {"HIGH", "MEDIUM", "LOW"}
