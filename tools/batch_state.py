#!/usr/bin/env python3
"""Batch state for /batch: which postings are done, running, or still pending.

`/rank` handles one small batch and keeps its selection in the conversation. A
longer run does not survive an interruption: kill the terminal at item 14 of 40
and the only record of what happened was in a scrollback buffer nobody is going
to scroll. This keeps it in a file.

The state file is a TSV, not JSON, because it is written and read by humans too
when something goes wrong halfway through.

Three subcommands, all operating on the same file:

  init      create the queue from pending `seen_jobs.json` entries
  next      claim the next pending item, marking it running
  finish    record an item's outcome (scored / skipped / failed)
  status    print counts, and the items still pending

Item keys are `seen_jobs.json` keys, so `finish` can hand the work to
`tools/rank_state.py apply` without re-deriving anything.

Usage:
  python3 tools/batch_state.py init [--limit N] [--focus TEXT]
  python3 tools/batch_state.py next
  python3 tools/batch_state.py finish <key> --outcome scored|skipped|failed [--note TEXT]
  python3 tools/batch_state.py status

Exit 0 on success, 1 on a usage error or a missing state file.
"""

import argparse
import csv
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "job_scraper", "batch_state.tsv")
SEEN = os.path.join(ROOT, "job_scraper", "seen_jobs.json")

OUTCOMES = ("scored", "skipped", "failed")

# A claimed item older than this is treated as interrupted rather than running,
# so a crash mid-item does not wedge the queue permanently.
STALE_CLAIM_SECONDS = 30 * 60

FIELDS = ("key", "title", "company", "url", "state", "outcome", "note", "claimed_at", "finished_at")


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def read_rows(path=STATE):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_rows(rows, path=STATE):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t",
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in FIELDS})
    os.replace(tmp, path)


def _is_stale(row, now=None):
    if row.get("state") != "running":
        return False
    claimed = row.get("claimed_at") or ""
    try:
        age = time.time() - time.mktime(time.strptime(claimed[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return True
    return age > STALE_CLAIM_SECONDS


def pending_candidates(limit=None, focus=None):
    """`seen_jobs.json` entries eligible for ranking, in state-file order.

    Eligibility mirrors /rank's own rules rather than inventing a parallel set:
    status new or ranked, a scoreable entry, optionally a focus substring.
    """
    try:
        with open(SEEN, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise SystemExit("cannot read %s: %s" % (SEEN, exc))
    except ValueError as exc:
        raise SystemExit("%s is not valid JSON: %s" % (SEEN, exc))
    seen = data.get("seen") if isinstance(data, dict) else None
    if not isinstance(seen, dict):
        seen = {}
    out = []
    for key, entry in seen.items():
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        if status not in ("new", "ranked"):
            continue
        if entry.get("rank_score") is not None:
            continue
        title = entry.get("title") or ""
        if focus and focus.lower() not in title.lower():
            continue
        out.append((key, title, entry.get("company") or "", entry.get("url") or ""))
        if limit and len(out) >= limit:
            break
    return out


def init(limit=None, focus=None, path=STATE):
    """Create or extend the queue. Existing rows are kept, never rebuilt."""
    existing = {row["key"] for row in read_rows(path)}
    rows = read_rows(path)
    added = 0
    for key, title, company, url in pending_candidates(limit, focus):
        if key in existing:
            continue
        rows.append({"key": key, "title": title, "company": company, "url": url,
                     "state": "pending", "outcome": "", "note": "",
                     "claimed_at": "", "finished_at": ""})
        added += 1
    write_rows(rows, path)
    return {"added": added, "total": len(rows)}


def claim_next(path=STATE):
    """Take the first pending item. Returns None when the queue is drained."""
    rows = read_rows(path)
    now = _now()
    for row in rows:
        if row.get("state") == "running" and _is_stale(row):
            row["state"] = "pending"
            row["note"] = "reclaimed: claim went stale"
    for row in rows:
        if row.get("state") == "pending":
            row["state"] = "running"
            row["claimed_at"] = now
            write_rows(rows, path)
            return dict(row)
    write_rows(rows, path)
    return None


def finish(key, outcome, note="", path=STATE):
    rows = read_rows(path)
    for row in rows:
        if row["key"] == key:
            row["state"] = "done"
            row["outcome"] = outcome
            row["note"] = note
            row["finished_at"] = _now()
            write_rows(rows, path)
            return dict(row)
    raise SystemExit("key not in the queue: %s" % key)


def summarize(path=STATE):
    rows = read_rows(path)
    counts = {"pending": 0, "running": 0, "done": 0}
    outcomes = {o: 0 for o in OUTCOMES}
    for row in rows:
        state = row.get("state") or "pending"
        counts[state] = counts.get(state, 0) + 1
        if state == "done" and row.get("outcome") in outcomes:
            outcomes[row["outcome"]] += 1
    return {
        "total": len(rows),
        "states": counts,
        "outcomes": outcomes,
        "stale_claims": sum(1 for r in rows if _is_stale(r)),
        "remaining": [r for r in rows if r.get("state") in ("pending", "running")],
    }


def format_status(summary):
    if not summary["total"]:
        return "No batch queue. Run: python3 tools/batch_state.py init"
    out = ["Batch queue: %d items" % summary["total"]]
    for state, count in summary["states"].items():
        out.append("  %-8s %d" % (state, count))
    done = [k for k, v in summary["outcomes"].items() if v]
    if done:
        out.append("  outcomes: " + ", ".join("%s %d" % (k, summary["outcomes"][k]) for k in done))
    if summary["stale_claims"]:
        out.append("  %d claim(s) went stale and will be reclaimed on the next `next`"
                   % summary["stale_claims"])
    if summary["remaining"]:
        out.append("")
        out.append("Remaining:")
        for row in summary["remaining"][:20]:
            out.append("  %-8s %s - %s" % (row.get("state", "?"), row.get("company", ""),
                                           row.get("title", "")))
        if len(summary["remaining"]) > 20:
            out.append("  ... and %d more" % (len(summary["remaining"]) - 20))
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--limit", type=int)
    p.add_argument("--focus")
    sub.add_parser("next")
    p = sub.add_parser("finish")
    p.add_argument("key")
    p.add_argument("--outcome", required=True, choices=OUTCOMES)
    p.add_argument("--note", default="")
    sub.add_parser("status")
    parser.add_argument("--state", default=STATE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    path = args.state
    if args.cmd == "init":
        result = init(args.limit, args.focus, path)
        print("Added %d item(s); queue is now %d." % (result["added"], result["total"]))
    elif args.cmd == "next":
        row = claim_next(path)
        if row is None:
            print("Nothing pending.")
        else:
            print(json.dumps(row, ensure_ascii=False, indent=2))
    elif args.cmd == "finish":
        print(json.dumps(finish(args.key, args.outcome, args.note, path), ensure_ascii=False, indent=2))
    else:
        print(format_status(summarize(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())