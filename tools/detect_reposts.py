#!/usr/bin/env python3
"""Find reposts and possible ghost jobs in seen_jobs.json.

A repost is the same role advertised again months later. It is not a new
opportunity, it is the same one coming back around, and presenting it as new
inflates the pipeline with an offer that already closed once.

Two distinct things get confused here and only one of them is a repost:

  repost     same company + same role, two different postings that carry
             *different* identifiers or dates. The portal considers it a new
             vacancy, so the dedup key is genuinely different.

  ghost      the same key resurfacing with a fresh `first_seen`, which is what
             a re-indexed aggregator listing looks like. The dedup in
             `/scrape` Step 4 should have caught this; surfacing it means that
             dedup is not doing its job.

Neither is the `expired` status `/rank` already sets, and neither is a verdict
about whether the employer is hiring. This is arithmetic on stored fields.

Everything degrades to "unknown" rather than guessing. `posted_date` and
`first_seen` were added at different times, so most real entries predate one or
both; an entry with no date cannot be shown to be a repost, only to be
*possibly* one.

Usage:
  python3 tools/detect_reposts.py [path/to/seen_jobs.json]
  python3 tools/detect_reposts.py --json
  python3 tools/detect_reposts.py --min-gap 30

Exit 0 always when the file parses, 1 on a usage or read error.
"""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE = ROOT / "job_scraper" / "seen_jobs.json"

# Same threshold the scraper uses for "fresh" postings. A repost is only
# interesting once it is far enough apart to be a new posting rather than the
# same one indexed twice in a week.
DEFAULT_MIN_GAP_DAYS = 30

_WORD = re.compile(r"[^\w]+", re.UNICODE)
_VOWELS = set("aeiou")

# NFKD folds accents that are written as base letter + combining mark, but the
# Danish and German letters that are single codepoints never decompose: o-slash,
# a-e and o-slash stay whole. Left unhandled, "Kobenhavn" and "København" are two
# different cities to the noise filter below, which is exactly the false split
# this whole module exists to avoid.
_LETTER_FOLD = str.maketrans({
    "\u00f8": "o",   # o with stroke
    "\u00e6": "ae",  # a-e ligature
    "\u0153": "oe",  # o-e ligature
    "\u00df": "ss",  # sharp s
    "\u0111": "d",   # d with stroke
    "\u0142": "l",   # l with stroke
    "\u00fe": "th",  # thorn
    "\u00f0": "d",   # eth
})


def normalize(text):
    """Lowercase, strip accents, collapse non-word characters to single spaces."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text).translate(_LETTER_FOLD))
    folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _WORD.sub(" ", folded.lower()).strip()


def _role_tokens(title):
    """Distinctive words only: employment-type noise is dropped.

    "Data Analyst (m/w/f) Copenhagen" and "Data Analyst" are the same job. The
    parenthetical and the city are how the same vacancy gets typed differently
    across portals, so they must not create a new signature.
    """
    noise = {
        "m", "w", "f", "d", "mw", "wmf", "mfw", "fmd", "dm", "fm", "md",
        "full", "time", "part", "time", "permanent", "fast", "track", "freelance",
        "remote", "hybrid", "onsite", "on", "site", "copenhagen", "denmark",
        "danmark", "hovedstaeden", "ny", "dk", "dkk", "eu", "europe", "emea",
        "nordic", "scandinavia", "senior", "junior", "lead", "head", "chief",
        "graduate", "student", "trainee", "intern", "praktikant", "studentermodstilling",
        "vacancy", "job", "jobbet", "stillingsopslag", "opslag", "stillingsbetegnelse",
        # Nordic city and language words, spelled the way they appear *after*
        # letter folding: "København" arrives here as "kobenhavn".
        "kobenhavn", "koebenhavn", "copenhagen", "aarhus", "arhus", "odense",
        "aalborg", "esbjerg", "malmoe", "malmo", "goteborg", "gothenburg",
        "stockholm", "oslo", "helsinki", "bergen", "trondheim", "billund",
        "dansk", "danish", "dane", "skandinav", "nordic", "baltic",
        "spain", "espana", "madrid", "barcelona", "vigo", "valencia",
        "sevilla", "bilbao", "malaga", "remoto", "hibrido", "presencial",
        "eur", "usd",
    }
    return [t for t in normalize(title).split() if t not in noise and len(t) > 2]


def _company_key(company, portal):
    # Spaces are removed, not collapsed: the same employer reaches different
    # portals as "Sorencorp" and "Soren Corp", and those must be one company.
    name = normalize(company).replace(" ", "")
    return name or ("portal:" + str(portal or ""))


def role_signature(title):
    """A comparable signature for a role title, or "" when there is nothing.

    Sorted tokens so word order does not matter: "Engineer Data" and "Data
    Engineer" are one role. Empty when every token was noise, because a
    signature of "" would group unrelated postings by accident.
    """
    tokens = sorted(set(_role_tokens(title)))
    if not tokens:
        return ""
    return " ".join(tokens)


_LEVEL_NOISE_RE = re.compile(r"\b(?:i{1,3}|iv|v|vi|[1-5]|l[3-8]|e[3-8])\b", re.IGNORECASE)
_REQ_NOISE_RE = re.compile(r"\b(?:req(?:uisition)?\s*#?\s*\d+|job\s*id\s*:?\s*\d+)\b", re.IGNORECASE)
_CORP_NOISE_RE = re.compile(
    r"\b(?:inc|llc|ltd|limited|corp|corporation|co|company|technologies|technology|labs|holdings|group|s\s*l\s*u?|s\s*a)\b",
    re.IGNORECASE,
)


def exact_fingerprint(source, board, external_id):
    """Short stable hash identifying one exact posting on one board."""
    raw = f"{source or ''}|{board or ''}|{external_id or ''}".lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def role_fingerprint(company, title, location_class=""):
    """Short stable hash identifying the same role across reposts and boards."""
    comp_raw = str(company or "").replace(".", "")
    comp = _CORP_NOISE_RE.sub(" ", normalize(comp_raw)).replace(" ", "")
    cleaned_title = _REQ_NOISE_RE.sub(" ", str(title or ""))
    cleaned_title = _LEVEL_NOISE_RE.sub(" ", normalize(cleaned_title))
    sig = " ".join(sorted(set(t for t in cleaned_title.split() if len(t) > 1)))
    raw = f"{comp}|{sig}|{normalize(location_class)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _parse_date(value):
    """Return a date, or None. Never guesses a format it did not recognise."""
    if not value:
        return None
    text = str(value).strip()[:10]
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def load_entries(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise SystemExit("cannot read %s: %s" % (path, exc))
    except ValueError as exc:
        raise SystemExit("%s is not valid JSON: %s" % (path, exc))
    seen = data.get("seen") if isinstance(data, dict) else None
    if not isinstance(seen, dict):
        return {}
    return {k: v for k, v in seen.items() if isinstance(v, dict)}


def _entry_date(entry, *fields):
    for field in fields:
        parsed = _parse_date(entry.get(field))
        if parsed:
            return parsed
    return None


def analyze(entries, min_gap_days=DEFAULT_MIN_GAP_DAYS):
    """Group entries and report reposts plus ghost resurrections.

    Returns {"reposts": [...], "ghosts": [...], "undated": N, "total": N}.
    Pure function of the loaded entries, so the tests need no fixture files.
    """
    groups = {}
    undated = 0
    for key, entry in entries.items():
        signature = role_signature(entry.get("title"))
        if not signature:
            continue
        bucket = (_company_key(entry.get("company"), entry.get("portal")), signature)
        posted = _entry_date(entry, "posted_date", "date")
        first_seen = _entry_date(entry, "first_seen")
        if posted is None and first_seen is None:
            undated += 1
        groups.setdefault(bucket, []).append({
            "key": key,
            "title": entry.get("title"),
            "company": entry.get("company"),
            "url": entry.get("url"),
            "portal": entry.get("portal"),
            "status": entry.get("status"),
            "posted_date": posted,
            "first_seen": first_seen,
            "id": _job_id(entry.get("url") or ""),
        })

    reposts, ghosts = [], []
    for (company, signature), items in groups.items():
        if len(items) < 2:
            continue
        dated = [i for i in items if i["posted_date"]]
        if len(dated) >= 2:
            dated.sort(key=lambda i: i["posted_date"])
            first, last = dated[0], dated[-1]
            gap = (last["posted_date"] - first["posted_date"]).days
            if gap >= min_gap_days:
                reposts.append({
                    "company": company,
                    "role": signature,
                    "occurrences": len(items),
                    "gap_days": gap,
                    "first_posted": first["posted_date"].isoformat(),
                    "last_posted": last["posted_date"].isoformat(),
                    "keys": [i["key"] for i in dated],
                    "same_id": _same_id(dated),
                })
            continue
        # No usable posted_date. A key that comes back with a newer first_seen is
        # either a re-indexed aggregator listing or dedup that failed; both mean
        # this is not a fresh opportunity.
        seen_dates = sorted(i["first_seen"] for i in items if i["first_seen"])
        distinct_keys = {i["key"] for i in items}
        if len(distinct_keys) > 1 and len(seen_dates) >= 2:
            gap = (seen_dates[-1] - seen_dates[0]).days
            if gap >= min_gap_days:
                ghosts.append({
                    "company": company,
                    "role": signature,
                    "occurrences": len(items),
                    "gap_days": gap,
                    "first_seen": seen_dates[0].isoformat(),
                    "last_seen": seen_dates[-1].isoformat(),
                    "keys": sorted(distinct_keys),
                    "note": "no posted_date; distinct keys for one role",
                })

    reposts.sort(key=lambda r: -r["gap_days"])
    ghosts.sort(key=lambda g: -g["gap_days"])
    return {"reposts": reposts, "ghosts": ghosts, "undated": undated, "total": len(entries)}


def _job_id(url):
    """A portal's requisition id from the URL, when there is one."""
    if not url:
        return None
    match = re.search(r"(\d{5,})", str(url))
    return match.group(1) if match else None


def _same_id(items):
    """True when every dated occurrence carries the same requisition id.

    A repost with the same requisition id is a re-listing by the same employer,
    which is weaker evidence of a genuinely new opening than two different ids.
    Two entries sharing one id is the case that counts; an entry with no id at
    all makes the question unanswerable, so it returns False.
    """
    ids = [i["id"] for i in items]
    return bool(ids) and all(ids) and len(set(ids)) == 1


def evaluate_ghost_signal(entry, occurrences=1, today=None):
    """Return transparent ghost-job risk signal with concrete observable evidence.

    Clean-room adaptation of freehire's ghost-job signal: never judges an employer,
    only reports age and repost multiplicity with explicit evidence text.
    """
    if not isinstance(entry, dict):
        return {"level": "none", "age_days": None, "occurrences": 1, "evidence": ""}
    ref = today or date.today()
    posted = _entry_date(entry, "posted_date", "date")
    first_seen = _entry_date(entry, "first_seen")
    anchor = posted or first_seen
    age_days = max(0, (ref - anchor).days) if anchor else None
    occ = max(1, int(occurrences or 1))

    reasons = []
    level = "none"
    if occ >= 3:
        level = "high"
        reasons.append(f"Republicada {occ} veces")
    elif occ == 2:
        level = "watch"
        reasons.append("Vista en 2 publicaciones")

    if age_days is not None:
        if age_days >= 45:
            level = "high"
            reasons.append(f"abierta desde hace {age_days} días")
        elif age_days >= 28:
            if level == "none":
                level = "watch"
            reasons.append(f"abierta hace {age_days} días")

    evidence = " · ".join(reasons)
    if evidence:
        evidence = evidence[0].upper() + evidence[1:]
    return {
        "level": level,
        "age_days": age_days,
        "occurrences": occ,
        "evidence": evidence,
    }


def format_report(result):
    if not result["reposts"] and not result["ghosts"]:
        return ("No reposts or ghost resurrections in %d entries "
                "(%d without any date field)." % (result["total"], result["undated"]))
    lines = []
    for r in result["reposts"]:
        lines.append(
            "REPOST %s - %s: %d postings over %d days (%s to %s)%s"
            % (r["company"], r["role"], r["occurrences"], r["gap_days"],
               r["first_posted"], r["last_posted"],
               " [same requisition id]" if r["same_id"] else " [new requisition id]"))
    for g in result["ghosts"]:
        lines.append("GHOST  %s - %s: %d entries over %d days, %s"
                     % (g["company"], g["role"], g["occurrences"], g["gap_days"], g["note"]))
    lines.append("(%d entries scanned, %d without any date field)"
                 % (result["total"], result["undated"]))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("state", nargs="?", default=str(DEFAULT_STATE))
    parser.add_argument("--json", action="store_true", help="JSON on stdout")
    parser.add_argument("--min-gap", type=int, default=DEFAULT_MIN_GAP_DAYS,
                        help="days apart before two entries count as separate (default %d)"
                             % DEFAULT_MIN_GAP_DAYS)
    args = parser.parse_args(argv)
    if args.min_gap < 0:
        parser.error("--min-gap must be >= 0")
    entries = load_entries(Path(args.state))
    result = analyze(entries, args.min_gap)
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json
          else format_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())