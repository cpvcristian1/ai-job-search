#!/usr/bin/env python3
"""Query local company-wise LeetCode coding problems KB for Slide 7."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KB_PATH = ROOT / "data" / "leetcode-company-kb.json"

_LEGAL_SUFFIXES = re.compile(
    r"\b(inc|llc|ltd|corp|corporation|co|s\.?l\.?|s\.?a\.?|gmbh|bv|ab|ag|"
    r"technologies|technology|tech|labs|platforms|services|solutions|group|"
    r"holdings|spain|espana|europe|emea|international|global)\b",
    re.IGNORECASE,
)

_ALIASES = {
    "aws": "amazon",
    "amazon web services": "amazon",
    "facebook": "meta",
    "alphabet": "google",
    "x": "twitter",
    "msft": "microsoft",
    "booking": "booking com",
    "cabify": "cabify",
    "glovo": "glovo",
}

_CACHE: dict[str, tuple[float, dict]] = {}


def normalize_company(name: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
    if not clean:
        return ""
    if clean in _ALIASES:
        return _ALIASES[clean]
    stripped = re.sub(r"\s+", " ", _LEGAL_SUFFIXES.sub(" ", clean)).strip()
    if stripped in _ALIASES:
        return _ALIASES[stripped]
    return stripped or clean


def load_kb(kb_path: Path | None = None) -> dict:
    path = Path(kb_path) if kb_path else DEFAULT_KB_PATH
    if not path.is_file():
        return {}
    mtime = path.stat().st_mtime
    cache_key = str(path)
    cached = _CACHE.get(cache_key)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("companies"), dict):
            _CACHE[cache_key] = (mtime, data)
            return data
    except (OSError, ValueError):
        pass
    return {}


def query_company_coding(
    company: str = "",
    difficulty: str = "",
    topic: str = "",
    limit: int = 8,
    kb_path: Path | None = None,
) -> dict:
    lim = max(1, min(20, int(limit or 8)))
    kb = load_kb(kb_path)
    companies = kb.get("companies") if isinstance(kb.get("companies"), dict) else {}
    if not companies:
        return {
            "ok": True,
            "available": False,
            "company": company,
            "matched_company": "",
            "window": "",
            "total_companies": 0,
            "count": 0,
            "problems": [],
            "hint": "Sincroniza la KB local con: python tools/sync_leetcode_kb.py --limit-companies 120",
        }

    norm = normalize_company(company)
    entry = None
    if norm:
        entry = companies.get(norm)
        if entry is None:
            for k, val in companies.items():
                if norm in k or k in norm:
                    entry = val
                    break

    if entry is None:
        return {
            "ok": True,
            "available": True,
            "company": company,
            "matched_company": "",
            "window": "",
            "total_companies": len(companies),
            "count": 0,
            "problems": [],
            "sample_companies": [v.get("name", k) for k, v in list(companies.items())[:12]],
        }

    diff_filter = str(difficulty or "").strip().upper()
    topic_filter = str(topic or "").strip().lower()
    probs = list(entry.get("problems") or [])
    if diff_filter in ("EASY", "MEDIUM", "HARD"):
        probs = [p for p in probs if str(p.get("difficulty") or "").upper() == diff_filter]
    if topic_filter:
        probs = [
            p for p in probs
            if any(topic_filter in str(t).lower() for t in (p.get("topics") or []))
            or topic_filter in str(p.get("title") or "").lower()
        ]

    selected = probs[:lim]
    return {
        "ok": True,
        "available": True,
        "company": company,
        "matched_company": str(entry.get("name") or norm),
        "window": str(entry.get("window") or ""),
        "total_companies": len(companies),
        "count": len(selected),
        "problems": selected,
    }
