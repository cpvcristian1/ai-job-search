#!/usr/bin/env python3
"""Opt-in local sync for company-wise LeetCode problems.

Fetches CSVs on demand from `liquidslr/leetcode-company-wise-problems` (or a
local directory) and builds a compact gitignored JSON index at
`data/leetcode-company-kb.json`. Never vendors raw CSVs into git.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "leetcode-company-kb.json"
REPO_SLUG = "liquidslr/leetcode-company-wise-problems"
TREE_API = f"https://api.github.com/repos/{REPO_SLUG}/git/trees/main?recursive=1"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO_SLUG}/main/"

WINDOW_PRIORITY = (
    ("1. Thirty Days.csv", "30d"),
    ("2. Three Months.csv", "3m"),
    ("3. Six Months.csv", "6m"),
    ("4. More Than Six Months.csv", ">6m"),
    ("5. All.csv", "all"),
)
ALLOWED_DIFFICULTIES = {"EASY", "MEDIUM", "HARD"}


def normalize_company_key(name: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
    return re.sub(r"\s+", " ", clean)


def _safe_leetcode_url(raw: str) -> str:
    url = str(raw or "").strip()
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ("leetcode.com", "www.leetcode.com"):
        return ""
    return url


def parse_problems_csv(csv_text: str, max_problems: int = 8) -> list[dict]:
    reader = csv.DictReader(io.StringIO(csv_text))
    rows: list[dict] = []
    for row in reader:
        title = str(row.get("Title") or "").strip()
        link = _safe_leetcode_url(row.get("Link") or "")
        if not title or not link:
            continue
        diff = str(row.get("Difficulty") or "").strip().upper()
        if diff not in ALLOWED_DIFFICULTIES:
            diff = "MEDIUM"
        try:
            freq = round(float(row.get("Frequency") or 0.0), 1)
        except ValueError:
            freq = 0.0
        try:
            acc = round(float(row.get("Acceptance Rate") or 0.0), 4)
        except ValueError:
            acc = 0.0
        topics = [t.strip() for t in str(row.get("Topics") or "").split(",") if t.strip()][:5]
        rows.append({
            "title": title,
            "difficulty": diff,
            "frequency": freq,
            "acceptance_rate": acc,
            "link": link,
            "topics": topics,
        })
    rows.sort(key=lambda r: (-r["frequency"], r["title"]))
    return rows[: max(1, min(30, int(max_problems)))]


def _http_get_text(url: str, timeout: int = 15) -> str:
    headers = {"User-Agent": "AutoJob-LeetCodeSync/1.0"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def sync_from_local_dir(source_dir: Path, max_per_company: int = 8,
                        only_companies: set[str] | None = None) -> dict:
    companies: dict[str, dict] = {}
    for entry in sorted(source_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        key = normalize_company_key(entry.name)
        if not key:
            continue
        if only_companies and key not in only_companies:
            continue
        for fname, win_code in WINDOW_PRIORITY:
            csv_path = entry / fname
            if csv_path.is_file():
                probs = parse_problems_csv(csv_path.read_text(encoding="utf-8", errors="replace"), max_per_company)
                if probs:
                    companies[key] = {"name": entry.name, "window": win_code, "problems": probs}
                break
    return {
        "source": REPO_SLUG,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "companies": companies,
    }


def sync_from_github(max_per_company: int = 8, limit_companies: int = 120,
                     only_companies: set[str] | None = None) -> dict:
    tree = json.loads(_http_get_text(TREE_API, timeout=20))
    by_company: dict[str, dict[str, str]] = {}
    for item in tree.get("tree", []):
        if item.get("type") != "blob":
            continue
        path = str(item.get("path") or "")
        if "/" not in path or not path.endswith(".csv"):
            continue
        comp_name, fname = path.split("/", 1)
        by_company.setdefault(comp_name, {})[fname] = path

    selected_names = sorted(by_company.keys())
    if only_companies:
        selected_names = [n for n in selected_names if normalize_company_key(n) in only_companies]
    elif limit_companies > 0:
        selected_names = selected_names[:limit_companies]

    companies: dict[str, dict] = {}
    for comp_name in selected_names:
        files = by_company[comp_name]
        for fname, win_code in WINDOW_PRIORITY:
            rel_path = files.get(fname)
            if not rel_path:
                continue
            url = RAW_BASE + urllib.parse.quote(rel_path)
            try:
                probs = parse_problems_csv(_http_get_text(url, timeout=12), max_per_company)
            except Exception:
                probs = []
            if probs:
                companies[normalize_company_key(comp_name)] = {
                    "name": comp_name,
                    "window": win_code,
                    "problems": probs,
                }
                break

    return {
        "source": REPO_SLUG,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "companies": companies,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sync local company-wise LeetCode KB JSON.")
    ap.add_argument("--source-dir", type=Path, default=None, help="Local clone directory instead of GitHub API.")
    ap.add_argument("--companies", type=str, default="", help="Comma-separated company names to sync.")
    ap.add_argument("--limit-companies", type=int, default=120, help="Max companies when syncing from GitHub.")
    ap.add_argument("--max-per-company", type=int, default=8, help="Max problems stored per company.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path.")
    args = ap.parse_args(argv)

    only = {normalize_company_key(c) for c in args.companies.split(",") if c.strip()} or None
    if args.source_dir is not None:
        payload = sync_from_local_dir(args.source_dir, args.max_per_company, only)
    else:
        payload = sync_from_github(args.max_per_company, args.limit_companies, only)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Synced {len(payload['companies'])} companies -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
