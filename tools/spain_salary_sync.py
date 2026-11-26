#!/usr/bin/env python3
"""Spain tech salary benchmarks & company intel client (stdlib only).

Fetches and locally caches `https://spanishtoptechcompanies.com/api/v1/data.json`
under `job_scraper/spain_salaries_cache.json` (gitignored, CC BY-SA 4.0 data).
Provides company-level and role/region-level EUR benchmarks without mixing
countries and without committing external data into the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
DATA_URL = "https://spanishtoptechcompanies.com/api/v1/data.json"
CACHE_PATH = ROOT / "job_scraper" / "spain_salaries_cache.json"
ATTRIBUTION = "Datos: spanish-top-tech-companies (CC BY-SA 4.0), Spain Tech Radar (CC BY 4.0), Levels.fyi"
USER_AGENT = "Mozilla/5.0 (compatible; ai-job-search/1.0; local use)"

_CORP_SUFFIX_RE = re.compile(
    r"\b(?:s\s*l\s*u?|s\s*a|inc|llc|ltd|limited|corp|corporation|co|company|"
    r"gmbh|spain|espana|iberia|technologies|technology|labs|holdings|group)\b",
    re.IGNORECASE,
)


def normalize_company_name(name: str) -> str:
    """Fold accents, strip corporate suffixes and punctuation for matching."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = text.replace(".", "")
    text = re.sub(r"[,]", " ", text)
    text = _CORP_SUFFIX_RE.sub(" ", text)
    return re.sub(r"[^a-z0-9]+", "", text).strip()


def _default_opener(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def load_spain_data(
    cache_path: Path | None = None,
    max_age_hours: float = 24.0,
    opener: Callable[[str], bytes] | None = None,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Load data.json from fresh local cache or fetch from DATA_URL."""
    target = Path(cache_path) if cache_path else CACHE_PATH
    cached_data: dict[str, Any] | None = None

    if target.is_file():
        try:
            age_hours = (time.time() - target.stat().st_mtime) / 3600.0
            cached_data = json.loads(target.read_text(encoding="utf-8"))
            if not force_refresh and opener is None and age_hours <= max_age_hours and isinstance(cached_data, dict):
                return cached_data
        except (OSError, ValueError):
            cached_data = None

    fetch_fn = opener or _default_opener
    try:
        raw = fetch_fn(DATA_URL)
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict) and "companies" in data:
            if opener is None or cache_path is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".spain_sal.", suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False)
                    os.replace(tmp, str(target))
                except BaseException:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                    raise
            return data
    except Exception:
        if isinstance(cached_data, dict):
            return cached_data
    return cached_data


def _match_company_index(companies: list[dict[str, Any]], query: str) -> int | None:
    norm_q = normalize_company_name(query)
    if not norm_q:
        return None

    for idx, comp in enumerate(companies):
        if normalize_company_name(comp.get("name", "")) == norm_q:
            return idx

    # Prefix / substring match (prefer shortest company name to avoid false positives)
    candidates: list[tuple[int, int]] = []
    for idx, comp in enumerate(companies):
        nc = normalize_company_name(comp.get("name", ""))
        if not nc:
            continue
        if len(norm_q) >= 3 and (norm_q in nc or nc in norm_q):
            candidates.append((abs(len(nc) - len(norm_q)), idx))
    if candidates:
        candidates.sort()
        return candidates[0][1]
    return None


_ROLE_BANDS_EUR: tuple[tuple[tuple[str, ...], int, int, int], ...] = (
    (("ai", "ml", "machine learning", "llm", "deep learning", "nlp", "computer vision", "data scientist"), 44000, 56000, 74000),
    (("staff", "principal", "architect", "lead", "head"), 58000, 72000, 92000),
    (("embedded", "firmware", "c++", "stm32", "rtos", "radar"), 36000, 46000, 62000),
    (("devops", "sre", "platform", "cloud", "kubernetes"), 42000, 54000, 72000),
    (("security", "appsec", "cyber", "seguridad"), 40000, 52000, 70000),
    (("backend", "python", "java", "go", "golang", ".net", "c#", "rust", "fullstack", "software"), 36000, 48000, 65000),
    (("frontend", "react", "angular", "vue", "typescript", "mobile", "android", "ios", "flutter"), 34000, 45000, 60000),
    (("data engineer", "analytics", "bi", "etl"), 38000, 49000, 66000),
    (("qa", "test", "sdet"), 30000, 39000, 52000),
    (("product", "pm"), 40000, 52000, 70000),
)


def estimate_role_salary(title: str, seniority: str = "", country: str = "España") -> dict[str, Any] | None:
    """Return a conservative market EUR estimate when a posting omits salary."""
    hay = f"{title or ''} {seniority or ''}".lower()
    if not hay.strip():
        return None
    p25, med, p75 = 35000, 46000, 62000
    for kws, a, b, c in _ROLE_BANDS_EUR:
        if any(k in hay for k in kws):
            p25, med, p75 = a, b, c
            break
    if any(k in hay for k in ("junior", "intern", "beca", "trainee")):
        p25, med, p75 = int(p25 * 0.68), int(med * 0.68), int(p75 * 0.7)
    elif any(k in hay for k in ("senior", "sr", "iii")):
        p25, med, p75 = int(p25 * 1.12), int(med * 1.14), int(p75 * 1.16)
    return {
        "p25_eur": p25,
        "median_eur": med,
        "p75_eur": p75,
        "estimated": True,
        "country": country or "España",
    }


def _format_cell(cell: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(cell, dict):
        return None
    return {
        "median_eur": cell.get("median"),
        "p25_eur": cell.get("p25"),
        "p75_eur": cell.get("p75"),
        "total_eur": cell.get("total"),
        "sample_size": cell.get("n"),
    }


def lookup_company_intel(
    company: str,
    role: str = "software-engineer",
    region: str = "",
    data: dict[str, Any] | None = None,
    cache_path: Path | None = None,
    opener: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Look up Spain EUR salary benchmarks & company intel for `company`."""
    dataset = data if isinstance(data, dict) else load_spain_data(cache_path=cache_path, opener=opener)
    if not isinstance(dataset, dict):
        return {
            "found": False,
            "company": company,
            "salary": None,
            "market_benchmark": None,
            "attribution": ATTRIBUTION,
        }

    cells = dataset.get("cells") or {}
    market_cell = (
        cells.get(f"{role}|{region}|")
        or cells.get(f"{role}||")
        or cells.get("software-engineer||")
        or cells.get("||")
    )
    market_benchmark = _format_cell(market_cell)

    companies = dataset.get("companies") or []
    idx = _match_company_index(companies, company)
    if idx is None:
        return {
            "found": False,
            "company": company,
            "salary": None,
            "market_benchmark": market_benchmark,
            "attribution": ATTRIBUTION,
        }

    comp = companies[idx]
    company_cells = dataset.get("company_cells") or {}
    comp_salary = None
    for key in (f"{role}|{region}|", f"{role}||", "software-engineer||", "||"):
        entries = company_cells.get(key)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and entry.get("c") == idx:
                    comp_salary = _format_cell(entry)
                    if comp_salary:
                        comp_salary["scope_key"] = key
                    break
        if comp_salary:
            break

    about = comp.get("about") if isinstance(comp.get("about"), dict) else {}
    latest = comp.get("latest") if isinstance(comp.get("latest"), dict) else None
    return {
        "found": True,
        "company": comp.get("name") or company,
        "web": comp.get("web") or comp.get("url"),
        "linkedin": comp.get("linkedin"),
        "cities": comp.get("cities") or [],
        "size": comp.get("size"),
        "employees": comp.get("employees"),
        "submissions": comp.get("n"),
        "about_es": about.get("es"),
        "about_en": about.get("en"),
        "latest_news": latest,
        "salary": comp_salary,
        "market_benchmark": market_benchmark,
        "attribution": ATTRIBUTION,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lookup Spanish tech salary benchmarks.")
    parser.add_argument("company", help="Company name")
    parser.add_argument("--role", default="software-engineer", help="Role slug (default: software-engineer)")
    parser.add_argument("--region", default="", help="Spanish region code (e.g. MD, CT, GA)")
    args = parser.parse_args(argv)
    res = lookup_company_intel(args.company, role=args.role, region=args.region)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
