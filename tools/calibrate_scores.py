#!/usr/bin/env python3
"""Do the /rank scores actually predict outcomes?

`/rank` assigns a triage score to every posting it sees. This asks the only
question that matters about those scores: when it scored something highly, did
that turn out to matter?

Input is two files that already exist and are already written by other commands:

  job_scraper/seen_jobs.json   rank_score, rank_verdict, per posting
  job_search_tracker.csv       what actually happened, per application

Rows are joined on company + role, the same fuzzy, lowercased, punctuation-stripped
match `/html-report` uses for its outcome merge. A row that will not match is
counted and reported, never dropped in silence.

It reports. It never writes. Changing scoring weights from this output would be
overfitting to the handful of applications in one search, which is precisely the
failure this command is meant to expose rather than commit.

Every statistic here is null below MIN_SAMPLE rows. A correlation over six rows
is arithmetic, not evidence, and printing a number that invites action is worse
than printing nothing.

Usage:
  python3 tools/calibrate_scores.py
  python3 tools/calibrate_scores.py --json

Exit 0 when both files parse, 1 on a usage or read error.
"""

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze_patterns import FINAL, load_rows, normalize_status  # noqa: E402
from due_followups import TRACKER  # noqa: E402

# ø and æ are single codepoints that NFKD never decomposes, so the shared
# folding table in detect_reposts.py is reused rather than a second copy
# written here.
from detect_reposts import _LETTER_FOLD  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "job_scraper", "seen_jobs.json")

# Below this, no statistic is printed. A search that has produced six scored
# applications cannot support a claim about how the scoring works.
MIN_SAMPLE = 15


def _norm(text):
    # Danish letters fold, so "Søren A/S" and "soren a s" match. Without this
    # every Danish row reads as unmatched and the report is silently empty.
    decomposed = unicodedata.normalize("NFKD", str(text or "").lower().translate(_LETTER_FOLD))
    folded = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", folded)


def _score_of(entry):
    """rank_score as a float, or None when it is absent or not a number."""
    score = entry.get("rank_score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    return float(score)


MIN_ROLE_CHARS = 8


def role_matches(left, right):
    """True when two normalized roles are the same posting.

    A job board writes "Data Analyst", the tracker writes "Data Analyst (M/W)"
    and the posting says "Data Analyst, Copenhagen". Exact equality loses every
    one of those pairs, which would silently empty the report. One key being a
    prefix of the other, past a minimum length, is the same match - and the
    minimum stops "Data" from matching every data role.
    """
    if left == right:
        return True
    if not left or not right:
        return False
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    return len(shorter) >= MIN_ROLE_CHARS and longer.startswith(shorter)


def find_match(scores, company, role):
    """Look up a score for company+role, tolerating title decoration."""
    exact = scores.get(match_key(company, role))
    if exact is not None:
        return exact
    ckey = _norm(company)
    rkey = _norm(role)
    if not ckey or not rkey:
        return None
    for (company_key, role_key), value in scores.items():
        if company_key == ckey and role_matches(role_key, rkey):
            return value
    return None


def match_key(company, role):
    return (_norm(company), _norm(role))


def load_scores(path=STATE):
    """posting key -> {"score": float|None, "verdict": str|None}."""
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
    out = {}
    for entry in seen.values():
        if not isinstance(entry, dict):
            continue
        score = _score_of(entry)
        if score is None:
            continue
        key = match_key(entry.get("company"), entry.get("title"))
        # Keep the highest score when a posting was ranked more than once; the
        # interesting question is whether the best score was predictive.
        previous = out.get(key)
        if previous is None or score > previous["score"]:
            out[key] = {"score": score, "verdict": entry.get("rank_verdict")}
    return out


def join(scores, rows):
    """Pair every scored application with what happened to it."""
    matched, unmatched_rows, matched_scores = [], [], set()
    for row in rows:
        status = row["_status"]
        if status == "drafted":
            continue  # never sent, so no outcome to learn from
        key = match_key(row.get("company"), row.get("role"))
        score = find_match(scores, row.get("company"), row.get("role"))
        if score is None:
            unmatched_rows.append({"company": row.get("company"), "role": row.get("role")})
            continue
        matched_scores.add(key)
        matched.append({
            "company": row.get("company"),
            "role": row.get("role"),
            "score": score["score"],
            "verdict": score.get("verdict"),
            "status": status,
            "final": status in FINAL,
        })
    return matched, unmatched_rows, scores.keys() - matched_scores


def reached(status):
    """0 = nothing beyond applied, 1 = interview or better."""
    return 1 if status in ("interview", "offer", "hired", "offer_declined") else 0


def pearson(pairs):
    """Pearson r over (x, y) pairs. None when it cannot be computed."""
    n = len(pairs)
    if n < 3:
        return None
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    num = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    dx = sum((p[0] - mx) ** 2 for p in pairs) ** 0.5
    dy = sum((p[1] - my) ** 2 for p in pairs) ** 0.5
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 3)


def analyze(matched, unmatched_rows, orphan_scores):
    """Everything /calibrate reports. Pure function of the join."""
    pairs = [(m["score"], reached(m["status"])) for m in matched]
    n = len(matched)
    enough = n >= MIN_SAMPLE

    scored = sorted(matched, key=lambda m: -m["score"])
    top = scored[:max(1, n // 3)] if n else []
    bottom = scored[-max(1, n // 3):] if n else []

    result = {
        "n": n,
        "min_sample": MIN_SAMPLE,
        "enough_data": enough,
        "unmatched_applications": len(unmatched_rows),
        "unmatched_sample": unmatched_rows[:5],
        "scored_never_applied": len(orphan_scores),
        "regression": pearson(pairs) if enough else None,
        "high_band": _band(top) if enough else None,
        "low_band": _band(bottom) if enough else None,
        "by_verdict": _by_verdict(matched),
        "note": None,
    }

    if not enough:
        result["note"] = (
            "%d scored applications is below the %d needed to say anything about "
            "the scoring. Every statistic below is withheld on purpose - a "
            "correlation over this many rows is arithmetic, not evidence. Keep "
            "applying; revisit once the sample is real."
            % (n, MIN_SAMPLE))
    return result


def _band(items):
    if not items:
        return None
    got = sum(reached(m["status"]) for m in items)
    return {
        "n": len(items),
        "score_min": round(min(m["score"] for m in items), 2),
        "score_max": round(max(m["score"] for m in items), 2),
        "reached_interview": got,
        "rate": round(got / len(items) * 100, 1),
    }


def _by_verdict(matched):
    buckets = {}
    for m in matched:
        verdict = (m.get("verdict") or "unlabelled").strip().lower()
        b = buckets.setdefault(verdict, {"n": 0, "reached_interview": 0})
        b["n"] += 1
        b["reached_interview"] += reached(m["status"])
    for b in buckets.values():
        b["rate"] = round(b["reached_interview"] / b["n"] * 100, 1)
    return dict(sorted(buckets.items(), key=lambda kv: -kv[1]["n"]))


def format_report(result):
    out = ["Scored applications joined to outcomes: %d" % result["n"]]
    if result["unmatched_applications"]:
        out.append("  %d application(s) had no stored rank_score - counted here, never guessed"
                   % result["unmatched_applications"])
    if result["scored_never_applied"]:
        out.append("  %d scoring(s) never reached an application (expected: /rank ranks more than it applies to)"
                   % result["scored_never_applied"])
    out.append("")

    if not result["enough_data"]:
        out.append(result["note"])
        if result["by_verdict"]:
            out.append("")
            out.append("Descriptive counts only, NOT a verdict on the scoring:")
            for verdict, b in result["by_verdict"].items():
                out.append("  %-18s n=%d  reached interview %d" % (verdict, b["n"], b["reached_interview"]))
        return "\n".join(out)

    r = result["regression"]
    out.append("Correlation score -> reached interview: %s"
               % (r if r is not None else "not computable (no spread)"))
    for label, key in (("Top third by score", "high_band"), ("Bottom third by score", "low_band")):
        b = result[key]
        if not b:
            continue
        out.append("  %-22s score %.1f-%.1f  n=%d  reached interview %d (%.0f%%)"
                   % (label, b["score_min"], b["score_max"], b["n"],
                      b["reached_interview"], b["rate"]))
    out.append("")
    if result["high_band"] and result["low_band"]:
        hi, lo = result["high_band"], result["low_band"]
        if hi["rate"] <= lo["rate"]:
            out.append("The top-scored band did no better than the bottom band. That is a "
                       "signal about the scoring, not about you - check whether scores are "
                       "being assigned consistently before changing anything.")
        else:
            out.append("Higher scores did convert better in this sample. %d rows is a small "
                       "sample; treat it as direction, not proof." % result["n"])
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--tracker", default=TRACKER)
    parser.add_argument("--state", default=STATE)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows, _skipped = load_rows(args.tracker)
    scores = load_scores(args.state)
    matched, unmatched, orphans = join(scores, rows)
    result = analyze(matched, unmatched, orphans)
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json
          else format_report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())