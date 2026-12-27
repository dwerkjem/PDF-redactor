# pdf-redactor

Review and **genuinely remove** sensitive text from a PDF.

Most "redaction" workflows draw a black rectangle over the text. The text is
still in the file, and anyone can select it, copy it, or run `pdftotext` over
it. This tool deletes the underlying text objects instead, strips the document
metadata (document info and XMP) and outline, then re-opens its own output,
re-extracts the text, and rescans it to prove the strings are gone. If
anything survives, it says so and exits non-zero.

Nothing is removed without you choosing it. Detection is a proposal; you
approve each item (or run `--auto`, which approves only the HIGH-confidence
patterns).

---

## Quick start

```sh
uv sync                                   # create .venv, install pymupdf
uv run pdf-redact in.pdf out.pdf          # interactive review
```

Run it straight from the file, with no checkout or install — the dependencies
are declared in the script header (PEP 723), so uv builds a throwaway
environment for it:

```sh
uv run pdf_redact.py in.pdf out.pdf
```

Install it as a tool on your PATH:

```sh
uv tool install .            # then: pdf-redact in.pdf out.pdf
uvx --from . pdf-redact --help   # one-off, nothing installed
```

Requires Python 3.13+ (pinned in `.python-version`; `uv` will fetch it if you
do not have it).

---

## Usage

```
pdf-redact SRC DST [--names] [--auto] [--dry-run] [--also STR]
pdf-redact --scan-text FILE [--names] [--auto]
```

| Flag | Effect |
| --- | --- |
| `--dry-run` | List every candidate with its page numbers and exit. Writes nothing. |
| `--auto` | No prompts. Redacts HIGH-confidence matches only. |
| `--names` | Also propose proper nouns and dollar amounts. Noisy by design. |
| `--also STR` | Always redact this exact string. Repeatable. |
| `--scan-text FILE` | Operate on a plain text file, printing the redacted text to stdout. Does not need pymupdf. |

Start with a dry run to see what it found:

```sh
uv run pdf-redact statement.pdf out.pdf --dry-run
HIGH   SSN          pages [1]  123-45-6789
HIGH   EMAIL        pages [1, 3]  bob@example.com
MEDIUM PHONE        pages [1]  555-867-5309
```

### Interactive keys

| Key | Meaning |
| --- | --- |
| `y` / `n` | Redact / keep this item |
| `t` / `s` | Redact / keep **every** remaining item with this label |
| `a` / `k` | Redact / keep **everything** remaining |
| `+` | Type an extra string to remove |
| `?` | Show the key list |
| `q` | Abort; nothing is written |

Enter accepts the shown default. HIGH items default to redact, everything else
defaults to keep — so holding Enter removes the obvious identifiers and touches
nothing else. After the last item you get a free-text prompt for anything the
patterns missed (employers, hospitals, relatives, distinctive amounts).

If stdin is not a terminal, the review is skipped and only HIGH matches are
redacted.

---

## What it looks for

| Confidence | Labels | Default |
| --- | --- | --- |
| HIGH | `SSN`, `CARD`, `MEDICARE_MBI`, `BANK_ACCT`, `SECRET_KEY`, `EMAIL` | pre-selected |
| MEDIUM | `PHONE`, `STREET`, `ZIP`, `IP_ADDR`, `VIN`, `CASE_NO` | keep |
| LOW | `NAME_GUESS`, `MONEY` (only with `--names`) | keep |

The tiers are about *format distinctiveness*, not about how sensitive the data
is. A phone number is MEDIUM because the pattern also matches order numbers and
timestamps — not because it matters less. Read the dry run.

Name guessing is a capitalisation heuristic filtered through a small stopword
list. Expect it to miss names and to propose headings.

---

## Verification and exit codes

After writing, the output PDF is re-opened, its text re-extracted, and every
approved string searched for again.

| Code | Meaning |
| --- | --- |
| `0` | Written and verified: none of the approved strings are extractable. |
| `1` | Verification failed, or the input had no extractable text. |
| `2` | Usage error. |
| `130` | You aborted (`q`, Ctrl-C, or EOF). |

Two warnings are worth knowing:

- **"Not located on page"** — the string is in the extracted text but
  `search_for` could not find a rectangle for it, usually because the PDF
  splits it across text spans with different fonts or kerning. That instance is
  *not* removed. Check the verification result.
- **"VERIFY FAILED"** — approved text is still extractable from the output. Do
  not distribute that file.

For either case, flatten the document to pixels instead:

```sh
pdftoppm -r 200 -png in.pdf page    # then edit page-*.png in an image editor
img2pdf page-*.png -o out.pdf
```

---

## Limitations

Read these before trusting the output with anything that matters.

- **Scanned PDFs are refused.** If a document has under 100 characters of
  extractable text it is almost certainly images, and redaction would silently
  do nothing. The tool exits 1 and tells you to flatten instead.
- **Text inside images is not touched.** Neither is text in form-field widgets.
- **Attached content is not scanned.** The document info dictionary, the XMP
  packet, and the outline are all cleared, but annotations, embedded files and
  JavaScript are copied through untouched.
- **Exact strings only.** `Bob Jones` and `Jones, Bob` are two candidates. The
  free-text prompt exists for this reason.
- **Redaction is per-string, not per-region.** Anything the patterns do not
  match and you do not type is kept.
- Verification proves the *selected* strings are gone. It cannot tell you that
  you selected the right things.

---

## Development

```sh
uv sync            # install runtime + dev dependencies
uv run pytest      # 47 tests
uv run pytest -q tests/test_cli.py
```

Layout:

```
pdf_redact.py          the whole tool: patterns, review loop, CLI
tests/conftest.py      fixtures: build a text PDF, extract it, invoke main()
tests/test_patterns.py detection, severity, dedupe, page tracking
tests/test_review.py   the interactive loop, key by key
tests/test_cli.py      end-to-end PDF redaction, metadata, verification
tests/test_text_mode.py --scan-text
tests/test_layout.py   kept text stays put; both dependency lists match
```

The end-to-end tests build a PDF with pymupdf, redact it, and re-extract the
text to confirm the strings are actually gone; one test disables
`apply_redactions` to confirm the verification step catches a silent failure.

`uv.lock` is committed — `uv sync` reproduces the exact environment.

PyMuPDF stays below version 2. From 2.0 to 2.3, the newest when this was
written, what's left of a line after a redaction moves, so the black box can
cover the start of the next word. The approved text is still removed. Before raising
the limit, run `tests/test_layout.py` on the new version. The limit is in two
places, `pyproject.toml` and the script header, and a test checks that they
match.
