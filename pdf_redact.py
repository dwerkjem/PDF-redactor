#!/usr/bin/env python3
# /// script
# requires-python = ">=3.13"
# dependencies = ["pymupdf>=1.27,<2"]
# ///
"""
pdf_redact.py - review and genuinely remove sensitive text from a PDF.

Deletes underlying text objects rather than drawing boxes over them, strips
metadata, then re-extracts text from its own output and rescans to prove the
removal worked.

Usage (installed):
    uv run pdf-redact in.pdf out.pdf            # interactive
    uv run pdf-redact in.pdf out.pdf --names    # + name guesses
    uv run pdf-redact in.pdf out.pdf --auto     # no prompts
    uv run pdf-redact in.pdf out.pdf --dry-run

Usage (standalone, no checkout needed - deps come from the header above):
    uv run pdf_redact.py in.pdf out.pdf
    uv run pdf_redact.py --scan-text notes.txt   # text mode, pymupdf unused

Interactive keys:
    y  redact this          n  keep this
    t  redact all of this label     s  keep all of this label
    a  redact everything remaining  k  keep everything remaining
    +  add your own string          q  abort

HIGH confidence items are pre-selected and shown for confirmation.
MEDIUM and LOW default to keep, so silence means nothing is removed.

Exit code 1 if verification finds surviving text.
"""

import argparse
import os
import re
import sys

PATTERNS = [
    # HIGH: format is distinctive, false positives are rare.
    ("SSN", "HIGH",
     r"\b(?!000|666|9\d\d)\d{3}[-. ]?(?!00)\d{2}[-. ]?(?!0000)\d{4}\b"),
    ("CARD", "HIGH", r"\b(?:\d{4}[- ]?){3}\d{4}\b"),
    ("MEDICARE_MBI", "HIGH",
     r"\b[1-9][A-Za-z][A-Za-z0-9]\d[A-Za-z][A-Za-z0-9]\d[A-Za-z]{2}\d{2}\b"),
    ("BANK_ACCT", "HIGH",
     r"(?i)\b(?:acct|account|routing|aba|iban)\D{0,12}\b\d{8,17}\b"),
    ("SECRET_KEY", "HIGH",
     r"(?i)\b(?:api[_-]?key|token|secret|passwd|password)\b\W{0,4}\S{8,}"),
    ("EMAIL", "HIGH", r"[\w.+-]+@[\w-]+\.[\w.]{2,}"),

    # MEDIUM: real pattern, but context decides.
    ("PHONE", "MEDIUM",
     r"(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}(?!\d)"),
    ("STREET", "MEDIUM",
     r"\b\d{1,6}\s+(?:[A-Z][A-Za-z]+\s){1,3}"
     r"(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Blvd|Way|Ct|Court|Pl)\b\.?"),
    ("ZIP", "MEDIUM", r"\b\d{5}(?:-\d{4})?\b"),
    ("IP_ADDR", "MEDIUM", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    ("VIN", "MEDIUM", r"\b[A-HJ-NPR-Z0-9]{17}\b"),
    ("CASE_NO", "MEDIUM",
     r"(?i)\b(?:case|claim|policy|member|record|file)\s*(?:#|no\.?|number)?\s*[:#]?\s*[A-Z0-9-]{5,}"),

    # LOW: guesses, only with --names. Expect noise.
    ("NAME_GUESS", "LOW",
     r"\b(?:[A-Z][a-z]{2,}\s+){0,2}[A-Z][a-z]{2,}\b"),
    ("MONEY", "LOW", r"\$[\d,]+(?:\.\d{2})?"),
]

COMPILED = [(lab, sev, re.compile(p)) for lab, sev, p in PATTERNS]

STOPWORDS = {
    "The", "This", "That", "There", "These", "Those", "What", "When", "Where",
    "Which", "Why", "How", "Because", "Before", "After", "Since", "While",
    "Both", "Every", "Still", "Also", "Only", "Same", "Above", "Below", "Each",
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December", "Monday", "Tuesday",
    "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Section",
    "Page", "Total", "Target", "Note", "Ongoing", "Timeline", "Income",
}

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def c(code, s):
    return f"\033[{code}m{s}\033[0m" if USE_COLOR else s


SEV_STYLE = {"HIGH": lambda s: c("1;31", s),
             "MEDIUM": lambda s: c("33", s),
             "LOW": lambda s: c("2;37", s)}


def flatten(text):
    return re.sub(r"\s+", " ", text)


def name_ok(s):
    words = s.split()
    return not all(w in STOPWORDS for w in words) and len(s) > 3


def gather(pages, use_names):
    """pages: list of page text. Returns list of candidate dicts."""
    cands = {}
    for pno, text in enumerate(pages):
        flat = flatten(text)
        for lab, sev, rx in COMPILED:
            if sev == "LOW" and not use_names:
                continue
            for m in rx.finditer(text):
                s = m.group(0).strip()
                if not s:
                    continue
                if lab == "NAME_GUESS" and not name_ok(s):
                    continue
                key = (lab, s)
                if key not in cands:
                    i = flat.find(s)
                    ctx = flat[max(0, i - 45):i + len(s) + 45] if i >= 0 else s
                    cands[key] = {"label": lab, "sev": sev, "text": s,
                                  "pages": set(), "ctx": ctx.strip()}
                cands[key]["pages"].add(pno + 1)

    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return sorted(cands.values(),
                  key=lambda d: (order[d["sev"]], d["label"], d["text"]))


HELP = """
  y  redact this            n  keep this
  t  redact all this label  s  keep all this label
  a  redact all remaining   k  keep all remaining
  +  add your own string    q  abort
"""


def review(cands):
    """Interactive loop. Returns set of strings to redact."""
    approved = {c_["text"] for c_ in cands if c_["sev"] == "HIGH"}
    extras = set()
    bulk = None
    label_rule = {}

    if not sys.stdin.isatty():
        print("stdin is not a terminal, falling back to HIGH only.")
        return approved

    print(f"\n{len(cands)} candidate(s). HIGH is pre-selected, "
          f"everything else defaults to keep.")
    print(HELP)

    for i, cd in enumerate(cands, 1):
        lab, s = cd["label"], cd["text"]
        if bulk == "all":
            approved.add(s)
            continue
        if bulk == "none":
            approved.discard(s)
            continue
        if lab in label_rule:
            (approved.add if label_rule[lab] else approved.discard)(s)
            continue

        mark = c("32", "[selected]") if s in approved else ""
        print(f"\n{c('1', f'[{i}/{len(cands)}]')} "
              f"{SEV_STYLE[cd['sev']](cd['sev'])} {c('1;36', lab)} "
              f"{c('1', s)} {mark}")
        print(f"  pages {sorted(cd['pages'])}")
        print(f"  {c('2', '...' + cd['ctx'] + '...')}")

        default = "Y/n" if s in approved else "y/N"
        while True:
            try:
                ans = input(f"  redact? [{default}] ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\naborted")
                sys.exit(130)

            if ans == "":
                ans = "y" if s in approved else "n"
            if ans == "?":
                print(HELP)
                continue
            if ans == "q":
                print("aborted, nothing written")
                sys.exit(130)
            if ans == "+":
                extra = input("  string to remove: ").strip()
                if extra:
                    extras.add(extra)
                    print(f"  added {extra!r}")
                continue
            if ans in ("y", "n", "t", "s", "a", "k"):
                break
            print("  y n t s a k + q ?")

        if ans == "y":
            approved.add(s)
        elif ans == "n":
            approved.discard(s)
        elif ans == "t":
            label_rule[lab] = True
            approved.add(s)
        elif ans == "s":
            label_rule[lab] = False
            approved.discard(s)
        elif ans == "a":
            bulk = "all"
            approved.add(s)
        elif ans == "k":
            bulk = "none"
            approved.discard(s)

    print("\nAdd any strings the patterns missed. Blank line when done.")
    print("  places, employers, relatives, unique amounts")
    while True:
        try:
            extra = input("  + ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not extra:
            break
        extras.add(extra)

    return approved | extras


def text_mode(path, use_names, auto):
    text = open(path, encoding="utf-8", errors="replace").read()
    cands = gather([text], use_names)
    if not cands:
        print("No pattern matches.")
        return 0
    chosen = ({c_["text"] for c_ in cands if c_["sev"] == "HIGH"}
              if auto else review(cands))
    if not chosen:
        print("Nothing selected.")
        return 0
    for s in sorted(chosen, key=len, reverse=True):
        text = text.replace(s, "[REDACTED]")
    sys.stdout.write(text)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", nargs="?")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--scan-text", metavar="FILE",
                    help="operate on a text file; needs no pymupdf")
    ap.add_argument("--names", action="store_true",
                    help="also guess at proper nouns and dollar amounts (noisy)")
    ap.add_argument("--auto", action="store_true",
                    help="no prompts, redact HIGH confidence only")
    ap.add_argument("--also", action="append", default=[], metavar="STR")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.scan_text:
        return text_mode(args.scan_text, args.names, args.auto)
    if not (args.src and args.dst):
        ap.error("need SRC and DST, or --scan-text FILE")

    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError:
            sys.exit("need pymupdf:  uv sync   (or: uv run pdf_redact.py ...)")

    doc = pymupdf.open(args.src)
    pages = [p.get_text() for p in doc]

    if len("".join(pages).strip()) < 100:
        print(c("1;31", "WARNING: little or no extractable text."))
        print("This is likely a scan, or a form whose values live in field")
        print("widgets. Redaction here will silently do nothing. Flatten:")
        print("  pdftoppm -r 200 -png in.pdf page   # edit in GIMP")
        print("  img2pdf page-*.png -o out.pdf")
        return 1

    cands = gather(pages, args.names)
    if not cands and not args.also:
        print("Nothing matched.")
        return 0

    if args.dry_run:
        for cd in cands:
            print(f"{cd['sev']:6} {cd['label']:<12} pages {sorted(cd['pages'])}  {cd['text']}")
        print(f"\n{len(cands)} candidate(s). Dry run, nothing written.")
        return 0

    chosen = ({cd["text"] for cd in cands if cd["sev"] == "HIGH"}
              if args.auto else review(cands))
    chosen |= set(args.also)

    if not chosen:
        print("Nothing selected, nothing written.")
        return 0

    print(f"\nRedacting {len(chosen)} distinct string(s).")

    missed = []
    for pno in range(doc.page_count):
        page = doc[pno]
        for s in chosen:
            rects = page.search_for(s)
            if rects:
                for r in rects:
                    page.add_redact_annot(r, fill=(0, 0, 0))
            elif s in pages[pno]:
                missed.append((pno + 1, s))
        page.apply_redactions()

    doc.set_metadata({})
    doc.del_xml_metadata()   # set_metadata leaves the XMP packet intact
    doc.set_toc([])
    doc.save(args.dst, garbage=4, deflate=True, clean=True)
    doc.close()

    out = pymupdf.open(args.dst)
    outtext = "".join(p.get_text() for p in out)
    out.close()
    survivors = sorted({s for s in chosen if s in outtext})

    print(f"Wrote {args.dst}")
    if missed:
        print(c("33", "\nNot located on page (text split across spans?):"))
        for pno, s in missed:
            print(f"  page {pno}: {s}")
    if survivors:
        print(c("1;31", "\nVERIFY FAILED. Still extractable:"))
        for s in survivors:
            print(f"  {s}")
        print("\nFlatten instead: pdftoppm -png, edit, img2pdf")
        return 1

    print(c("32", "Verified: none of the selected strings survive."))
    return 0


if __name__ == "__main__":
    sys.exit(main())