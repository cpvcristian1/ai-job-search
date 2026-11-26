#!/usr/bin/env python3
"""Verify that a generated PDF has the expected pages and extractable text.

Text-layer extraction tries pypdf (BSD, optional `pip install pypdf`) first,
then Poppler `pdftotext` if pypdf is missing, raises, or returns zero
extractable characters. Poppler remains the fallback.

`--contains` compares after `normalize_text()` has folded both sides: whitespace,
Unicode normalization form (NFC), and the typographic substitutions LaTeX makes to
the source text. The fold is comparison-time only - the `--dump-text` output stays
the raw text layer an ATS parser actually sees.

`--ascii-dates` is the one check that deliberately does NOT fold: it scans the raw
layer for a year joined to a Unicode dash - the en-dash LaTeX makes from `--`, which
a Workday import dropped along with the date (`05-cv-templates.md`, "Date fields
must be ASCII ranges") - and fails naming each hit with its code point.

`--source` is the reverse check: every word in the *rendered* text layer must
appear in the source document it was compiled from. It catches content that
markup transformed or dropped - a Typst line that started with `-` and became
a list item, a LaTeX comment that ate the rest of a line, a font that mangles
a glyph - which compile cleanly, render without an error, and leave the words
out of the PDF.
"""

import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

try:  # sibling style: `python tools/<tool>.py` and `sys.path.insert(0, .../tools)`
    from _utf8 import force_utf8_output
except ImportError:  # package style: `from tools import <tool>` needs the repo root on the path
    from tools._utf8 import force_utf8_output


class VerificationError(Exception):
    """Raised when a generated PDF does not satisfy its checks."""


def run_tool(command):
    try:
        return subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
    except FileNotFoundError as exc:
        raise VerificationError(
            f"required command '{command[0]}' was not found. "
            "Install pypdf (`pip install pypdf`) or poppler-utils "
            "(macOS: brew install poppler, Debian/Ubuntu: apt install poppler-utils, "
            "Windows: choco install poppler)"
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip() or (exc.stdout or "").strip()
        detail = detail or "command failed"
        raise VerificationError(f"{command[0]} could not read the PDF: {detail}") from exc


def parse_page_count(pdfinfo_output):
    match = re.search(r"^Pages:\s+(\d+)\s*$", pdfinfo_output, re.MULTILINE)
    if not match:
        raise VerificationError("pdfinfo output did not contain a page count")
    return int(match.group(1))


# Typographic substitutions the moderncv/cover.cls templates produce from plain
# source text, mapped back to what a user types into --contains. LaTeX ligatures
# ' into U+2019 and -- into U+2013, so "Master's degree" and "2016-2024" are
# absent from the text layer of a CV that plainly contains them (#385). Applied
# to both sides of the comparison; the extracted dump is never rewritten.
TYPOGRAPHIC_FOLDS = str.maketrans(
    {
        "\u2018": "'",  # ` -> quoteleft
        "\u2019": "'",  # ' -> quoteright (the possessive apostrophe)
        "\u201c": '"',  # `` -> quotedblleft
        "\u201d": '"',  # '' -> quotedblright
        "\u2013": "-",  # -- -> endash (the \cventry date-range case)
        "\u2014": "-",  # --- -> emdash
        "\u00a0": " ",  # ~ -> no-break space
    }
)


def normalize_text(text):
    """Fold a string for comparison: NFC, typographic punctuation, whitespace.

    NFC covers the pdflatex text layer, which without T1 font encoding stores
    accented letters decomposed (`e` + U+0300) while a user types them
    precomposed (U+00E8); both forms fold to the same string (#384). The fold
    applies to what is compared, never to what is dumped: the date-range rule in
    `05-cv-templates.md` still needs the raw en-dash visible in `--dump-text`.
    """
    text = unicodedata.normalize("NFC", text).translate(TYPOGRAPHIC_FOLDS)
    return " ".join(text.split())


def contains_text(haystack, needle):
    """True when `needle` appears in `haystack`, ignoring whitespace differences.

    Both sides are folded first. If the folded comparison fails, the check
    retries with every whitespace character removed on both sides, because
    extractors disagree on where a space belongs: pypdf renders "Team" as
    "T eam" when the glyph gap crosses its threshold, and Poppler's -layout
    mode puts a space between a date and a name that were adjacent in the
    source. Both are extraction artifacts, not document defects, and both
    otherwise make a correct document fail a check it should pass.
    """
    haystack = normalize_text(haystack)
    needle = normalize_text(needle)
    if needle in haystack:
        return True
    return "".join(needle.split()) in "".join(haystack.split())


# Dash-like code points a year must never be joined to in a date range. U+2013 is
# what LaTeX makes from `--` and what the documented Workday import dropped; the
# rest are the other Unicode dashes and the minus sign, which a parser that splits
# a range only on U+002D treats the same way.
NON_ASCII_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_YEAR = r"(?:19|20)\d{2}"
# Horizontal whitespace only between the year and the dash: `\s*` also matched
# a newline, so a year ending one line joined a dash opening the next (a bullet,
# a wrapped prose line) and an ASCII date was reported as U+2013.
NON_ASCII_DATE_RANGE = re.compile(
    rf"{_YEAR}[^\S\n]*[{NON_ASCII_DASHES}]|[{NON_ASCII_DASHES}][^\S\n]*{_YEAR}"
)


def find_non_ascii_date_ranges(text):
    """Return (line, dash) for every year joined to a non-ASCII dash in raw text.

    Works on the raw text layer, never on `normalize_text()` output: the fold
    maps U+2013 back to `-` so `--contains "2016-2024"` can match what the
    template renders, which is exactly why `--contains` cannot see this defect.
    A year on either side of the dash is enough ("Mar 2016 - Jul 2016",
    "2016 - Present"), so the check is locale-agnostic; a numeric range with
    no year ("EUR 600k-1M") is not a date and is left alone.
    """
    hits = []
    for match in NON_ASCII_DATE_RANGE.finditer(text):
        dash = next(c for c in match.group(0) if c in NON_ASCII_DASHES)
        line_start = text.rfind("\n", 0, match.start()) + 1
        line_end = text.find("\n", match.end())
        line = text[line_start : line_end if line_end != -1 else len(text)]
        hits.append((" ".join(line.split()), dash))
    return hits


def _extract_pypdf(pdf_path):
    """Return (text, pages) or None if pypdf is unavailable, raises, or yields no text."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    try:
        reader = PdfReader(str(pdf_path))
        pages = len(reader.pages)
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return None
    # Harden: treat empty/degraded extraction as failure so we fall back
    if len(normalize_text(text)) == 0:
        return None
    return text, pages


def _extract_pdftotext(pdf_path):
    text = run_tool(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf_path), "-"])
    # Always call pdfinfo here so the fallback path returns a page count
    # even when the caller did not request --pages (same Poppler package).
    pages = parse_page_count(run_tool(["pdfinfo", str(pdf_path)]))
    return text, pages


def extract_text_layer(pdf_path):
    """Extract ATS-readable text. Returns (text, pages, extractor_name)."""
    pypdf_result = _extract_pypdf(pdf_path)
    if pypdf_result is not None:
        text, pages = pypdf_result
        return text, pages, "pypdf"
    text, pages = _extract_pdftotext(pdf_path)
    return text, pages, "pdftotext"


WORD_RE = re.compile(r"[0-9A-Za-zÀ-ɏ]+")

# Generated content the source cannot contain: the cover letter's date is
# rendered by the template at compile time, so the month name never appears
# in the .typ file.
MONTHS = {
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday",
}


def _compact(text):
    """Lowercase text with every whitespace character removed."""
    return re.sub(r"\s+", "", text).casefold()


def source_words(path):
    """Return the compact, lowercased text of a source document.

    Comments are dropped and Typst/LaTeX escape characters are removed, so a
    word that only exists because of markup is not counted as present.
    """
    text = Path(path).read_text(encoding="utf-8")
    text = re.sub(r"(?m)^\s*(//|%|<!--).*$", " ", text)
    text = re.sub(r"\\([\[\]#$*_@&%{}])", r"\1", text)
    return _compact(text)


def words_missing_from_source(extracted_text, source_path):
    """Return the PDF words that do not appear in the source document.

    Direction matters: every word in the *rendered* text must come from the
    source. The reverse check would flag the template's own code, and this
    direction catches what actually goes wrong - a Typst line that became a
    list item, a LaTeX comment that ate the rest of a line, a font that
    mangles a glyph. All of them render cleanly, compile without an error,
    and drop words that the source plainly contains.

    The comparison ignores whitespace, because extractors disagree about where
    a space belongs: pypdf renders "Team" as "T eam" when a glyph gap
    crosses its threshold, and that is an extractor artifact, not a document
    defect.
    """
    source = source_words(source_path)
    missing = []
    for token in re.split(r"\s+", extracted_text):
        word = _compact(token)
        if len(word) < 3:
            continue
        if not any(ch.isalpha() for ch in word):
            continue
        # A token ending in "-" is a hyphenation fragment: the typesetter split
        # the word at the line break ("prior-" + "ity").
        if word.endswith("-"):
            continue
        if word in MONTHS:
            continue
        if word in source:
            continue
        # Trailing punctuation belongs to the sentence, not to the word.
        stripped = word.rstrip(",.;:!?)]}")
        if stripped and stripped != word and stripped in source:
            continue
        missing.append(token)
    return missing


_FRAGMENT_LINE_RE = re.compile(r"\S\s{4,}\S")
_GARBLED_CID_RE = re.compile(r"\(cid:\d+\)|\ufffd")


def detect_pdf_ats_risks(pdf_path: Path) -> dict:
    """Inspect a PDF's extractable text layer and metadata for ATS parsing risks.

    Detects image-only PDFs (< 80 extractable chars/page), multi-column/table
    fragmentation, garbled font encodings ((cid:NNN) / U+FFFD), non-ASCII dashes
    in date ranges, and the `autojob-cv-v1` metadata marker for round-trip checks.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise VerificationError(f"PDF does not exist: {pdf_path}")

    has_autojob_metadata = False
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        meta = reader.metadata or {}
        meta_blob = " ".join(str(v) for v in meta.values() if v)
        has_autojob_metadata = "autojob-cv-v1" in meta_blob.lower()
    except Exception:
        pass

    try:
        extracted_text, pages, extractor = extract_text_layer(pdf_path)
    except VerificationError:
        return {
            "pages": 1,
            "char_count": 0,
            "chars_per_page": 0.0,
            "extractor": "none",
            "is_image_pdf": True,
            "has_complex_layout": False,
            "garbled_tokens": 0,
            "non_ascii_dates": [],
            "has_autojob_metadata": has_autojob_metadata,
            "extracted_text": "",
        }

    normalized = normalize_text(extracted_text)
    char_count = len(normalized)
    safe_pages = max(1, int(pages or 1))
    chars_per_page = round(char_count / safe_pages, 1)
    is_image_pdf = chars_per_page < 80.0

    lines = [ln.strip() for ln in extracted_text.splitlines() if ln.strip()]
    short_lines = sum(1 for ln in lines if len(ln) < 18)
    wide_gap_lines = sum(1 for ln in lines if _FRAGMENT_LINE_RE.search(ln))
    short_ratio = (short_lines / len(lines)) if lines else 0.0
    gap_ratio = (wide_gap_lines / len(lines)) if lines else 0.0
    garbled_tokens = len(_GARBLED_CID_RE.findall(extracted_text))
    has_complex_layout = (len(lines) >= 12 and short_ratio > 0.35 and gap_ratio > 0.15) or gap_ratio > 0.35

    non_ascii_dates = [
        {"line": line, "dash": dash, "codepoint": f"U+{ord(dash):04X}"}
        for line, dash in find_non_ascii_date_ranges(extracted_text)
    ]

    return {
        "pages": safe_pages,
        "char_count": char_count,
        "chars_per_page": chars_per_page,
        "extractor": extractor,
        "is_image_pdf": is_image_pdf,
        "has_complex_layout": has_complex_layout,
        "garbled_tokens": garbled_tokens,
        "non_ascii_dates": non_ascii_dates,
        "has_autojob_metadata": has_autojob_metadata,
        "extracted_text": extracted_text,
    }


def verify_pdf(
    pdf_path,
    expected_pages=None,
    min_chars=1,
    required_text=(),
    dump_text=None,
    ascii_dates=False,
    source_path=None,
):
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise VerificationError(f"PDF does not exist: {pdf_path}")

    extracted_text, actual_pages, extractor = extract_text_layer(pdf_path)

    # Write dump *before* the checks so a failed verification still leaves a .txt
    if dump_text is not None:
        dump_path = Path(dump_text)
        try:
            dump_path.parent.mkdir(parents=True, exist_ok=True)
            dump_path.write_text(
                extracted_text if extracted_text.endswith("\n") else extracted_text + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            raise VerificationError(
                f"could not write --dump-text to {dump_path}: {exc}"
            ) from exc

    if expected_pages is not None and actual_pages != expected_pages:
        raise VerificationError(
            f"expected {expected_pages} page(s), found {actual_pages} (extractor: {extractor})"
        )

    normalized = normalize_text(extracted_text)
    if len(normalized) < min_chars:
        raise VerificationError(
            f"text layer has {len(normalized)} character(s); expected at least {min_chars} "
            f"(extractor: {extractor})"
        )

    for required in required_text:
        if not contains_text(normalized, required):
            raise VerificationError(
                f"text layer is missing required text: {required!r} (extractor: {extractor})"
            )

    if ascii_dates:
        hits = find_non_ascii_date_ranges(extracted_text)
        if hits:
            listed = "; ".join(f"U+{ord(dash):04X} in {line[:80]!r}" for line, dash in hits)
            raise VerificationError(
                f"{len(hits)} date range(s) joined by a non-ASCII dash - an ATS that splits "
                f"ranges on U+002D drops the date; write the date argument with a single "
                f"ASCII hyphen (05-cv-templates.md, 'Date fields must be ASCII ranges'): "
                f"{listed} (extractor: {extractor})"
            )

    if source_path is not None:
        missing = words_missing_from_source(extracted_text, source_path)
        if missing:
            listed = ", ".join(repr(word) for word in missing[:10])
            more = f" (+{len(missing) - 10} more)" if len(missing) > 10 else ""
            raise VerificationError(
                f"{len(missing)} word(s) in the text layer do not appear in the "
                f"source file {source_path}: {listed}{more}. A word that is rendered "
                f"but not written means the markup changed it - an unescaped '#', "
                f"'$' or '@' in the body, or a line that started with '-' and "
                f"became a list item (extractor: {extractor})"
            )
    return extractor, extracted_text, actual_pages


def build_parser():
    parser = argparse.ArgumentParser(
        description="Verify a PDF's page count and ATS-readable text layer."
    )
    parser.add_argument("pdf", type=Path, help="PDF file to verify")
    parser.add_argument("--pages", type=int, help="required exact page count")
    parser.add_argument(
        "--min-chars",
        type=int,
        default=1,
        help="minimum non-whitespace text-layer characters (default: 1)",
    )
    parser.add_argument(
        "--contains",
        action="append",
        default=[],
        help=(
            "text that must appear in the text layer; both sides are folded for "
            "whitespace, NFC, and LaTeX's typographic substitutions (curly "
            "apostrophes/quotes, en/em dashes, no-break spaces), and a "
            "whitespace-insensitive retry covers extractor spacing artifacts; "
            "repeatable"
        ),
    )
    parser.add_argument(
        "--dump-text",
        type=Path,
        help="write the extracted text layer to this path (UTF-8)",
    )
    parser.add_argument(
        "--ascii-dates",
        action="store_true",
        help=(
            "fail if the raw text layer has a year joined to a Unicode dash (the "
            "en-dash LaTeX makes from --), which ATS date parsers drop; this check "
            "never folds, unlike --contains"
        ),
    )
    parser.add_argument(
        "--source",
        type=Path,
        help=(
            "source document the PDF was compiled from; every word in the text "
            "layer must appear in it, which catches content that the markup "
            "changed or dropped (an unescaped '#', a line that became a list item)"
        ),
    )
    return parser


def main(argv=None):
    force_utf8_output()
    args = build_parser().parse_args(argv)
    try:
        extractor, text, pages = verify_pdf(
            args.pdf,
            args.pages,
            args.min_chars,
            args.contains,
            dump_text=args.dump_text,
            ascii_dates=args.ascii_dates,
            source_path=args.source,
        )
    except VerificationError as exc:
        print(f"Error: {args.pdf}: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {args.pdf} (extractor: {extractor}, pages: {pages})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
