#!/usr/bin/env python3
"""Rejection patterns and per-channel advance rates from the tracker.

The tracker already holds every application the user has ever sent. What is
missing is arithmetic over it: which channel actually converts, which companies
reject, whether rejections cluster in a sector or a month.

Three rules this file exists to honour, all of them consequences of decisions
already made elsewhere in the repo:

  * The status vocabulary is `/outcome`'s. Canonical spellings only; the legacy
    space forms are read as the same value and never written back. See
    `.claude/commands/outcome.md` "Tracker status vocabulary".

  * `drafted` rows are excluded from every statistic except the status
    breakdown. Nothing was sent, so they cannot be evidence about how a channel
    performs. Same rule as `/html-report` Step 2.

  * A stage is "reached" when the current status implies it **or** the archive
    `outcome.md` checkboxes show it. Current status alone structurally
    undercounts: a candidate who interviewed and was later rejected reads as
    though nobody ever interviewed. Also `/html-report` Step 2's rule, for the
    same reason.

The rejection rate deliberately does not reuse the Rejected/Closed *bucket*
that the HTML report groups by. That bucket includes `offer_declined` and
`withdrawn`, which are a success and a withdrawal, not a rejection, and it
includes open rows that have no outcome yet.

Nothing here infers a value. An unparseable date is counted as unknown, never
guessed, and the report says how much it did not understand.

Usage:
  python3 tools/analyze_patterns.py
  python3 tools/analyze_patterns.py --json
  python3 tools/analyze_patterns.py --min-sample 10

Exit 0 when the tracker parses, 1 on a usage or read error.
"""

import argparse
import csv
import json
import os
import re
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKER = os.path.join(ROOT, "job_search_tracker.csv")
ARCHIVES = os.path.join(ROOT, "documents", "applications")

DEFAULT_MIN_SAMPLE = 10

# From .claude/commands/outcome.md, "Tracker status vocabulary".
CANONICAL = ("drafted", "applied", "interview", "offer", "hired",
             "rejected", "no_response", "offer_declined", "withdrawn")
FINAL = ("hired", "rejected", "no_response", "offer_declined", "withdrawn")

# Same values, the way a tracker written by an older /outcome spelled them.
LEGACY = {"no response": "no_response", "offer declined": "offer_declined"}

# Rejection rate: true rejections only, over rows that actually reached an end.
REJECTIONS = ("rejected", "no_response")

# Status -> the highest stage that status implies was reached.
STAGE_RANK = {
    "drafted": 0,
    "applied": 1,
    "interview": 2,
    "offer": 3,
    "hired": 4,
    "rejected": 1,       # unknown how far they got; see outcome.md merge
    "no_response": 1,
    "offer_declined": 3, # an offer was received, whatever happened after
    "withdrawn": 1,      # the user left; says nothing about employer stages
}

STAGES = ("Applied", "Interview", "Offer", "Hired")

_CHECKED = re.compile(r"^\s*[-*]\s*\[(x|X)\]\s*(.+?)\s*$")
_UNCHECKED = re.compile(r"^\s*[-*]\s*\[ \]\s*(.+?)\s*$")
# Stage headings as documents/README.md writes them, matched loosely because a
# user's archive may have picked up trailing punctuation.
_PHRASES = (
    (2, re.compile(r"phone\s*screen|screening|intro(ductory)?\s*(call|interview)|"
                   r"telefon(samtale)?", re.I)),
    (2, re.compile(r"technical|teknisk", re.I)),
    (2, re.compile(r"case", re.I)),
    (2, re.compile(r"final", re.I)),
    # Offer only. Matching bare "tilbud"/"offer" here is what separates an offer
    # that arrived from an interview that was merely called an offer round.
    (3, re.compile(r"offer|tilbud", re.I)),
)


def normalize_status(value):
    """Map a status cell to a canonical value, or '' when unrecognised."""
    text = (value or "").strip().lower()
    if not text:
        return ""
    text = LEGACY.get(text, text)
    if text in CANONICAL:
        return text
    if text in FINAL:  # canonical by construction, kept for readability
        return text
    return ""


def parse_date(value):
    """Return a date or None. Never guesses an unrecognised format."""
    text = (value or "").strip()[:10]
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def stages_from_archive(text):
    """Highest stage the outcome.md checkboxes show as reached.

    A ticked box is positive evidence. An unticked box is not: an archive that
    stops at "Final round" left unticked may simply not have been updated, so it
    is read as "unknown", never as "did not reach it". Only ticks raise the mark.
    """
    highest = 0
    for line in text.splitlines():
        m = _CHECKED.match(line)
        if not m:
            continue
        label = m.group(2)
        for rank, pattern in _PHRASES:
            if pattern.search(label):
                highest = max(highest, rank)
                break
        if highest >= 2:
            break
    return highest


def reached_stage(status, archive_highest):
    """max(status-implied stage, archive-implied stage)."""
    return max(STAGE_RANK.get(status, 0), archive_highest)


def load_rows(path=TRACKER):
    """Read the tracker. Returns (rows, skipped) where rows carry _status etc."""
    if not os.path.exists(path):
        raise SystemExit("no tracker at %s - run /setup first" % path)
    rows, skipped = [], []
    with open(path, encoding="utf-8", newline="") as f:
        for raw in csv.DictReader(f):
            status = normalize_status(raw.get("status"))
            if not status:
                skipped.append(raw)
                continue
            raw["_status"] = status
            raw["_date"] = parse_date(raw.get("date"))
            raw["_sector"] = (raw.get("sector") or "").strip()
            raw["_channel"] = (raw.get("channel") or "").strip().lower()
            raw["_company"] = (raw.get("company") or "").strip()
            raw["_archive"] = _find_archive(raw)
            rows.append(raw)
    return rows, skipped


def _find_archive(row):
    """Locate this row's archive folder by company+role, as /html-report does."""
    company = re.sub(r"[^a-z0-9]+", "", (row.get("company") or "").lower())
    role = re.sub(r"[^a-z0-9]+", "", (row.get("role") or "").lower())
    if not company or not role or not os.path.isdir(ARCHIVES):
        return None
    try:
        names = os.listdir(ARCHIVES)
    except OSError:
        return None
    for name in names:
        slug = re.sub(r"[^a-z0-9]+", "", name.lower())
        if company in slug and role[:20] and role[:20] in slug:
            return os.path.join(ARCHIVES, name)
    return None


def _archive_highest(row):
    folder = row.get("_archive")
    if not folder:
        return 0
    path = os.path.join(folder, "outcome.md")
    try:
        with open(path, encoding="utf-8") as f:
            return stages_from_archive(f.read())
    except OSError:
        return 0


def analyze(rows, skipped=0, min_sample=DEFAULT_MIN_SAMPLE):
    """Every statistic /patterns reports. Pure function of loaded rows."""
    sent = [r for r in rows if r["_status"] != "drafted"]
    drafts = len(rows) - len(sent)

    breakdown = {}
    for r in rows:
        breakdown[r["_status"]] = breakdown.get(r["_status"], 0) + 1

    # Channel advance rate. Denominator is rows actually sent, so a channel with
    # 40 drafts and 2 sends reads as 2, not 42.
    channels = {}
    for r in sent:
        name = r["_channel"] or "unspecified"
        c = channels.setdefault(name, {"sent": 0, "interview": 0, "offer": 0,
                                       "hired": 0, "rejected": 0, "final": 0})
        c["sent"] += 1
        stage = reached_stage(r["_status"], _archive_highest(r))
        if stage >= 2:
            c["interview"] += 1
        if stage >= 3:
            c["offer"] += 1
        if r["_status"] == "hired":
            c["hired"] += 1
        if r["_status"] in REJECTIONS:
            c["rejected"] += 1
        if r["_status"] in FINAL:
            c["final"] += 1

    for c in channels.values():
        c["interview_rate"] = _rate(c["interview"], c["sent"])
        c["rejection_rate"] = _rate(c["rejected"], c["final"])

    # Where the rejections concentrate.
    by_company, by_sector, by_month = {}, {}, {}
    for r in sent:
        bucket = by_company.setdefault(r["_company"] or "unspecified",
                                       {"sent": 0, "rejected": 0, "hired": 0, "interview": 0})
        bucket["sent"] += 1
        if r["_status"] in REJECTIONS:
            bucket["rejected"] += 1
        if r["_status"] == "hired":
            bucket["hired"] += 1
        if reached_stage(r["_status"], _archive_highest(r)) >= 2:
            bucket["interview"] += 1

        sector = r["_sector"] or "unspecified"
        sb = by_sector.setdefault(sector, {"sent": 0, "rejected": 0, "hired": 0})
        sb["sent"] += 1
        if r["_status"] in REJECTIONS:
            sb["rejected"] += 1
        if r["_status"] == "hired":
            sb["hired"] += 1

        month = r["_date"].strftime("%Y-%m") if r["_date"] else "unknown"
        mb = by_month.setdefault(month, {"sent": 0, "rejected": 0, "hired": 0})
        mb["sent"] += 1
        if r["_status"] in REJECTIONS:
            mb["rejected"] += 1
        if r["_status"] == "hired":
            mb["hired"] += 1

    # Funnel, with the archive merge applied per row.
    funnel = {"Applied": len(sent), "Interview": 0, "Offer": 0, "Hired": 0}
    for r in sent:
        stage = reached_stage(r["_status"], _archive_highest(r))
        if stage >= 2:
            funnel["Interview"] += 1
        if stage >= 3:
            funnel["Offer"] += 1
        if stage >= 4:
            funnel["Hired"] += 1

    # Rejection rate over rows with an outcome. Interview and Offer are still
    # unresolved, so they stay out of the denominator along with Active.
    resolved = [r for r in sent if r["_status"] in FINAL]
    rejections = [r for r in resolved if r["_status"] in REJECTIONS]

    undated = sum(1 for r in rows if r["_date"] is None)

    return {
        "totals": {
            "rows": len(rows),
            "sent": len(sent),
            "drafted_excluded": drafts,
            "resolved": len(resolved),
            "skipped_unknown_status": skipped,
            "rows_without_date": undated,
        },
        "status_breakdown": dict(sorted(breakdown.items(), key=lambda kv: -kv[1])),
        "rejection_rate": _rate(len(rejections), len(resolved)),
        "rejections": len(rejections),
        "resolved": len(resolved),
        "funnel": funnel,
        "channels": dict(sorted(channels.items(), key=lambda kv: -kv[1]["sent"])),
        "by_company": dict(sorted(by_company.items(), key=lambda kv: -kv[1]["sent"])),
        "by_sector": dict(sorted(by_sector.items(), key=lambda kv: -kv[1]["sent"])),
        "by_month": dict(sorted(by_month.items(), key=lambda kv: -kv[1]["sent"])),
        "low_sample": len(sent) < min_sample,
        "min_sample": min_sample,
    }


def _rate(part, whole):
    if not whole:
        return None
    return round(part / whole * 100, 1)


def format_report(result):
    t = result["totals"]
    out = []
    out.append("Applications: %d rows, %d sent, %d drafted (excluded from every stat)"
               % (t["rows"], t["sent"], t["drafted_excluded"]))
    if t["skipped_unknown_status"]:
        out.append("WARNING: %d rows had a status this tool does not know and were skipped "
                   "verbatim - they are NOT counted as anything below" % t["skipped_unknown_status"])
    if t["rows_without_date"]:
        out.append("NOTE: %d rows have no parseable date, so month analysis shows them as 'unknown'"
                   % t["rows_without_date"])
    out.append("")
    out.append("Status breakdown: " + ", ".join(
        "%s %d" % (k, v) for k, v in result["status_breakdown"].items()))
    rr = result["rejection_rate"]
    out.append("Rejection rate: %s (%d rejections over %d resolved)"
               % (("%s%%" % rr) if rr is not None else "n/a",
                  result["rejections"], result["resolved"]))
    if rr is None:
        out.append("  offer_declined and withdrawn are excluded from the numerator, and open "
                   "rows are excluded from the denominator - nothing has resolved yet")
    out.append("")
    out.append("Funnel (archive-merged, so earlier stages are not undercounted):")
    f = result["funnel"]
    for name in STAGES:
        pct = _rate(f[name], f["Applied"]) if f["Applied"] else None
        out.append("  %-10s %3d%s" % (name, f[name], "  (%s%% of sent)" % pct if pct is not None else ""))
    if result["channels"]:
        out.append("")
        out.append("By channel:")
        out.append("  %-14s %5s %10s %10s" % ("channel", "sent", "interview", "rejected"))
        for name, c in result["channels"].items():
            out.append("  %-14s %5d %9s%% %9s%%"
                       % (name, c["sent"],
                          c["interview_rate"] if c["interview_rate"] is not None else "-",
                          c["rejection_rate"] if c["rejection_rate"] is not None else "-"))
    if result["by_sector"] and len(result["by_sector"]) > 1:
        out.append("")
        out.append("By sector:")
        for name, s in result["by_sector"].items():
            out.append("  %-28s sent %3d  hired %d  rejected %d"
                       % (name, s["sent"], s["hired"], s["rejected"]))
    worst = [(n, v) for n, v in result["by_company"].items()
             if v["sent"] >= 3 and v["rejected"] > v["hired"]]
    if worst:
        out.append("")
        out.append("Rejection clusters (3+ applications, more rejections than hires):")
        for name, v in sorted(worst, key=lambda kv: -kv[1]["rejected"])[:5]:
            out.append("  %-28s sent %3d  rejected %d  interviewed %d"
                       % (name, v["sent"], v["rejected"], v["interview"]))
    if result["low_sample"]:
        out.append("")
        out.append("WARNING: only %d applications sent (below the %d threshold). "
                   "Percentages here describe a handful of rows, not a pattern - "
                   "do not retune targeting on this."
                   % (t["sent"], result["min_sample"]))
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tracker", default=TRACKER)
    parser.add_argument("--json", action="store_true", help="JSON on stdout")
    parser.add_argument("--min-sample", type=int, default=DEFAULT_MIN_SAMPLE)
    args = parser.parse_args(argv)
    if args.min_sample < 1:
        parser.error("--min-sample must be >= 1")
    rows, skipped = load_rows(args.tracker)
    result = analyze(rows, skipped, args.min_sample)
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json
          else format_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())