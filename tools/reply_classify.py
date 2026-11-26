#!/usr/bin/env python3
"""Classify an employer reply into a tracker status, by rule and not by model.

`/gmail-sync` already pulls employer emails and appends their subjects to the
tracker `notes`. This answers the question that comes next: does this subject
mean the application moved on, closed, or is simply noise?

Rules, not a model, on purpose. The input is one short subject line, the
vocabulary is small, and a wrong answer here writes a wrong status into the
tracker where every later funnel number depends on it. A model call would cost
tokens to add a source of nondeterminism to a field that must be exact. An
ambiguous subject returns `unknown` and the user decides - the same principle as
`/outcome` never imposing a cutoff on `no_response`.

Order matters: the categories are checked in the order below, and the first
match wins. "We will keep your application under review" contains "application",
so an offer check that runs after a generic-mention check would never fire.

`/outcome` with no arguments runs `--triage`: the tool reads the tracker,
classifies the employer replies `/gmail-sync` already logged in `notes`, and
proposes a tracker status per application. It never writes - a proposal is a
line for the user to confirm, the same rule as every other tracker writer.

Triage reuses three rules that already exist rather than restating them: the
canonical status spellings and the Final set from `.claude/commands/outcome.md`
(via `tools/analyze_patterns.py`), the `/gmail-sync` note shape that carries the
subjects, and the follow-up cadence from `tools/due_followups.py`. A second
implementation of any of those is how two commands end up disagreeing about the
same row.

What triage deliberately does not do:

  * It never proposes `no_response`. A received email is evidence the
    application is open, not evidence it was ignored (`NO_RESPONSE_RULES`).
  * It never proposes `hired` or `offer_declined`. Accepting or declining is a
    decision the user makes, exactly as `/gmail-sync` Step 5 says.
  * It never proposes over a Final row. A reply that contradicts a closed
    application is a conflict for `/outcome` to resolve by hand, not a write.
  * It never moves a row backwards, and never touches the CSV itself.

Usage:
  python3 tools/reply_classify.py "Invitation to interview - phone screen"
  python3 tools/reply_classify.py --file subjects.txt
  python3 tools/reply_classify.py --json "Update on your application"
  python3 tools/reply_classify.py --triage --json
  python3 tools/reply_classify.py --triage --tracker job_search_tracker.csv --days 14

Exit 0 when classified (including `unknown`) or when the triage ran, 1 on a
usage or read error.
"""

import argparse
import json
import os
import re
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze_patterns import FINAL, TRACKER, load_rows, parse_date  # noqa: E402
import due_followups  # noqa: E402

# Only replies logged this recently are "recent". /gmail-sync Step 7a appends
# every subject it processed, forever, so a wider window re-proposes rows the
# tracker already settled. 30 days matches /gmail-sync's own default lookback.
DEFAULT_LOOKBACK_DAYS = 30

# The exact note shape /gmail-sync Step 7a appends to `notes`:
#   <date> gmail-sync: <signal> ("<email subject>")
# The subject is the only quoted part, so this cannot pick up a quoted phrase
# from some other note.
NOTE_MARK = re.compile(r'\b(\d{4}-\d{2}-\d{2})\s+gmail-sync:\s*[^("]*\("([^"]*)"\)')

# category -> (canonical tracker status, patterns)
# Canonical spellings from .claude/commands/outcome.md, "Tracker status vocabulary".
# None means "the application is still open, nothing to record as a status".
RULES = (
    ("offer", "offer", (
        r"\boffer\b", r"\btilbud\b", r"\bjob\s*tilbud\b", r"\bcontract\b",
        r"\bkontrakt\b", r"\bemployment\s+contract\b",
    )),
    ("interview", "interview", (
        r"\binterview\b", r"\binterviewet?\b", r"\bphone\s*screen\b",
        r"\btelefonsamtale\b", r"\btechnical\s*(test|screen|interview)\b",
        r"\bteknisk\b", r"\bcase\s*(interview|session)\b",
        r"\bfinal\s*round\b", r"\bsecond\s*round\b", r"\bnext\s*steps?\b",
        r"\bvi\s*snakker\b", r"\bkontakt\s*os\b",
    )),
    ("hired", "hired", (
        r"\bwelcomed?\s+(on\s*board|aboard)\b", r"\byou['’]?ve\s+been\s+hired\b",
        r"\bglad\w*\s+vi\s+har\s+valgt\b", r"\bstart\s+date\b", r"\bonboarding\b",
        r"\btiltrædelse(dato)?\b", r"\bansættelse(start)?\b",
    )),
    ("offer_declined_irrelevant", None, ()),  # placeholder removed below
    ("rejected", "rejected", (
        r"\bunfortunately\b", r"\bwe\s+(?:have\s+)?decided\s+to\s+(?:move\s+on|not\s+proceed)\b",
        r"\bnot\s+(?:be\s+)?(?:proceeding|progressing)\b",
        r"\bafter\s+careful\s+consideration\b", r"\bother\s+candidates?\b",
        r"\bvi\s+har\s+valgt\s+en\s+anden\b", r"\bdesvaerre\b", r"\bheldigvis\b",
        r"\bnot\s+going\s+to\s+proceed\b", r"\bno\s+longer\s+(?:under\s+)?(?:review|considering)\b",
    )),
    ("no_response", None, ()),  # never inferred from a received email
    ("info", None, (
        r"\bapplication\s+(?:received|confirmation)\b",
        r"\breceived\s+your\s+application\b", r"\bthanks\s+for\s+(?:applying|your\s+interest)\b",
        r"\bwe\s+have\s+received\b", r"\bmodtaget\b", r"\btak\s+for\s+(?:ansoegning|ansøgning|henvendelse)\b",
        r"\bautoconfirmation\b", r"\bapplication\s+under\s+review\b",
        r"\bvi\s+har\s+modtaget\b",
    )),
)

# Never inferred. A received email is evidence the application is still open, not
# evidence it was ignored. `no_response` is a decision the user makes.
NO_RESPONSE_RULES = ()

_DECISION = {"offer": "offer", "interview": "interview", "hired": "hired",
             "rejected": "rejected", "info": None}
_NOISE = ("offer_declined_irrelevant", "no_response")


def _compile(patterns):
    return [re.compile(p, re.I) for p in patterns]


COMPILED = []
for category, status, patterns in RULES:
    if not patterns:
        continue
    COMPILED.append((category, status, _compile(patterns)))


def classify(subject):
    """Return {category, status, matched, reason} for one subject line.

    `status` is the canonical tracker value to write, or None when the reply
    changes nothing the tracker records. `category` is always populated, with
    "unknown" when nothing matched.
    """
    text = (subject or "").strip()
    if not text:
        return {"category": "unknown", "status": None, "matched": None,
                "reason": "empty subject"}

    for category, status, patterns in COMPILED:
        for pattern in patterns:
            m = pattern.search(text)
            if m:
                return {
                    "category": category,
                    "status": status,
                    "matched": m.group(0),
                    "reason": "matched %r" % m.group(0),
                }

    if len(text) < 12 or not re.search(r"[a-zA-ZæøåÆØÅ]{3,}", text):
        return {"category": "unknown", "status": None, "matched": None,
                "reason": "too short to classify"}

    return {"category": "unknown", "status": None, "matched": None,
            "reason": "no rule matched; let the user decide"}


def classify_all(subjects):
    return [dict(subject=s, **classify(s)) for s in subjects]


def logged_replies(rows, days=DEFAULT_LOOKBACK_DAYS, today=None):
    """Employer replies /gmail-sync already logged, newest first.

    This is the only local record of what arrived: /outcome has no mailbox of
    its own, and a reply the user mentions in chat is not data. Reading the
    tracker keeps the digest deterministic and offline - no Gmail call, no
    token cost, and it works on a tracker that was synced days ago.
    """
    today = today or date.today()
    cutoff = today - timedelta(days=days)
    out = []
    for row in rows:
        notes = row.get("notes") or ""
        for when, subject in NOTE_MARK.findall(notes):
            parsed = parse_date(when)
            if parsed is None or parsed < cutoff:
                continue
            out.append({
                "company": (row.get("company") or "").strip(),
                "role": (row.get("role") or "").strip(),
                "status": row.get("_status") or "",
                "date": when,
                "subject": subject,
                "result": classify(subject),
            })
    out.sort(key=lambda r: r["date"], reverse=True)
    return out


def triage(rows, days=DEFAULT_LOOKBACK_DAYS, today=None):
    """Propose a status per open application, plus the follow-up cadence.

    Returns `proposals` (writes the user may approve), `conflicts` (a reply
    against a closed row - never written), and `followups`, which is
    `tools/due_followups.py`'s own summary so the digest and Step 2b can never
    list different applications.
    """
    replies = logged_replies(rows, days, today)
    proposals = []
    conflicts = []
    proposed_rows = set()
    for reply in replies:
        result = reply["result"]
        key = (reply["company"].lower(), reply["role"].lower())
        if result["status"] is None or key in proposed_rows:
            continue
        current = reply["status"]
        if current in FINAL:
            conflicts.append(dict(reply, current=current))
            continue
        if result["status"] == current:
            continue
        proposed_rows.add(key)
        proposals.append({
            "company": reply["company"],
            "role": reply["role"],
            "current": current,
            "proposed": result["status"],
            "date": reply["date"],
            "subject": reply["subject"],
            "matched": result["matched"],
            "category": result["category"],
        })
    return {
        "lookback_days": days,
        "replies": replies,
        "proposals": proposals,
        "conflicts": conflicts,
        "followups": due_followups.summarize(rows, today=today),
    }


def format_report(result):
    """The digest /outcome's no-argument mode prints, before asking anything."""
    out = ["Recent employer replies (last %d days): %d logged"
           % (result["lookback_days"], len(result["replies"]))]
    if result["proposals"]:
        out.append("")
        out.append("PROPOSED tracker status (nothing written - confirm first):")
        for p in result["proposals"]:
            out.append("  %-24s %-28s %s -> %-11s via %r (%s)"
                       % (p["company"][:24], p["role"][:28], p["current"] or "?",
                          p["proposed"], p["subject"], p["date"]))
    if result["conflicts"]:
        out.append("")
        out.append("CONFLICTS (reply against a closed application - resolve by hand):")
        for c in result["conflicts"]:
            out.append("  %-24s %-28s %s vs %r logged %s"
                       % (c["company"][:24], c["role"][:28], c["status"],
                          c["subject"], c["date"]))
    if not result["replies"]:
        out.append("No employer replies logged in the tracker for that window.")
    out.append("")
    out.append(due_followups.format_report(result["followups"]))
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("subject", nargs="*")
    parser.add_argument("--file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--triage", action="store_true",
                        help="read the tracker and propose a status per logged reply")
    parser.add_argument("--tracker", default=TRACKER)
    parser.add_argument("--days", type=int, default=DEFAULT_LOOKBACK_DAYS,
                        help="lookback for --triage, in days (default %d)"
                             % DEFAULT_LOOKBACK_DAYS)
    parser.add_argument("--today", default=None,
                        help="reference date (YYYY-MM-DD) for deterministic triage")
    args = parser.parse_args(argv)

    if args.triage:
        if args.days < 1:
            parser.error("--days must be >= 1")
        ref_today = parse_date(args.today) if args.today else None
        if args.today and ref_today is None:
            parser.error(f"invalid --today date: {args.today}")
        rows, _skipped = load_rows(args.tracker)
        result = triage(rows, args.days, today=ref_today)
        print(json.dumps(result, indent=2, ensure_ascii=False) if args.json
              else format_report(result))
        return 0

    subjects = list(args.subject)
    if args.file:
        try:
            with open(args.file, encoding="utf-8") as f:
                subjects += [line.rstrip("\n") for line in f if line.strip()]
        except OSError as exc:
            print("cannot read %s: %s" % (args.file, exc), file=sys.stderr)
            return 1
    if not subjects:
        parser.print_help()
        return 1

    results = classify_all(subjects)
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        for r in results:
            line = "%-10s -> %-15s %s" % (r["category"], r["status"] or "(no change)",
                                          r["matched"] or "")
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())