#!/usr/bin/env python3
"""Which open applications are due a follow-up, and which have had enough.

Reads the tracker and returns the rows `/outcome`'s Step 2b needs, with the two
derived columns it documents: days quiet, and follow-ups sent.

Row loading, status normalisation and date parsing are reused from
tools/analyze_patterns.py rather than reimplemented, so both tools agree on what
"final", "drafted" and a parseable date mean. A second implementation of those
rules is how two commands end up disagreeing about the same row.

Threshold default is 10 days, deliberately earlier than `/gmail-sync`'s 30-day
staleness flag: that one is an alarm about a row being forgotten, this one is a
nudge while a reply is still plausible.

Usage:
  python3 tools/due_followups.py
  python3 tools/due_followups.py --json
  python3 tools/due_followups.py --threshold 14

Exit 0 when the tracker parses, 1 on a usage or read error.
"""

import argparse
import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze_patterns import FINAL, TRACKER, load_rows, parse_date  # noqa: E402

DEFAULT_THRESHOLD = 10
MAX_FOLLOWUPS = 2

# Step 2b's own rule: at most twice, then stop offering.
_FOLLOWUP_MARK = re.compile(r"followed\s+up\s+(\d{4}-\d{2}-\d{2})", re.I)
_DATED_NOTE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def followups_sent(row):
    """Count `followed up YYYY-MM-DD` markers in notes."""
    return len(_FOLLOWUP_MARK.findall(row.get("notes") or ""))


def last_contact_date(row):
    """Most recent of the row's date and any dated marker in notes.

    A follow-up resets the quiet clock: the employer is not silent about a
    message the user sent three days ago.
    """
    candidates = []
    primary = parse_date(row.get("date"))
    if primary:
        candidates.append(primary)
    text = row.get("notes") or ""
    for token in _FOLLOWUP_MARK.findall(text) + _DATED_NOTE.findall(text):
        parsed = parse_date(token)
        if parsed:
            candidates.append(parsed)
    return max(candidates) if candidates else None


def due_candidates(rows, threshold=DEFAULT_THRESHOLD, today=None):
    """Rows worth chasing now.

    Excluded, by rule: anything Final (closed, nothing to chase) and `drafted`
    (nothing was sent, so nobody is late replying). Rows with no parseable date
    are returned with `days_quiet: None` so the caller reports them as unknown
    rather than as not-yet-due.
    """
    today = today or date.today()
    out = []
    for row in rows:
        status = row["_status"]
        if status in FINAL or status == "drafted":
            continue
        last = last_contact_date(row)
        quiet = (today - last).days if last else None
        sent = followups_sent(row)
        entry = {
            "company": row.get("company") or "",
            "role": row.get("role") or "",
            "status": status,
            "channel": (row.get("channel") or "").strip(),
            "contact_person": (row.get("contact_person") or "").strip(),
            "last_contact": last.isoformat() if last else None,
            "days_quiet": quiet,
            "followups_sent": sent,
            "due": bool(quiet is not None and quiet >= threshold and sent < MAX_FOLLOWUPS),
            "exhausted": sent >= MAX_FOLLOWUPS,
        }
        out.append(entry)
    out.sort(key=lambda e: (-(e["days_quiet"] if e["days_quiet"] is not None else -1),
                            e["company"].lower()))
    return out


def summarize(rows, threshold=DEFAULT_THRESHOLD, today=None):
    candidates = due_candidates(rows, threshold, today)
    due = [c for c in candidates if c["due"]]
    exhausted = [c for c in candidates if c["exhausted"]]
    unknown = [c for c in candidates if c["days_quiet"] is None]
    return {
        "open": len(candidates),
        "due": due,
        "exhausted": exhausted,
        "unknown_date": unknown,
        "threshold": threshold,
        "max_followups": MAX_FOLLOWUPS,
    }


def format_report(result):
    if not result["open"]:
        return "No open applications. Nothing is due a follow-up."
    out = ["Open applications: %d (threshold %d days, max %d follow-ups)"
           % (result["open"], result["threshold"], result["max_followups"])]
    if result["due"]:
        out.append("")
        out.append("DUE a follow-up:")
        for c in result["due"]:
            out.append("  %-24s %-28s quiet %dd  sent %d  [%s]"
                       % (c["company"][:24], c["role"][:28], c["days_quiet"],
                          c["followups_sent"], c["channel"] or "channel unknown"))
    else:
        out.append("")
        out.append("Nothing due a follow-up right now.")
    if result["exhausted"]:
        out.append("")
        out.append("Had two follow-ups already - do NOT offer a third:")
        for c in result["exhausted"]:
            out.append("  %-24s %-28s quiet %dd" % (c["company"][:24], c["role"][:28], c["days_quiet"]))
    if result["unknown_date"]:
        out.append("")
        out.append("Unknown quiet time (no parseable date in the row or notes):")
        for c in result["unknown_date"]:
            out.append("  %-24s %-28s" % (c["company"][:24], c["role"][:28]))
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tracker", default=TRACKER)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    args = parser.parse_args(argv)
    if args.threshold < 1:
        parser.error("--threshold must be >= 1")
    rows, _skipped = load_rows(args.tracker)
    result = summarize(rows, args.threshold)
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json
          else format_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())