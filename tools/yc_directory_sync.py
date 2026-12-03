#!/usr/bin/env python3
"""Open Y Combinator Company Directory Sync & Query Helper for AutoJob (stdlib only).

Consumes the public open-source YC dataset (`yc-oss.github.io/api/companies/hiring.json`
or `all.json`), normalizes records, caches atomically under
`job_scraper/yc_companies_cache.json`, and exposes filtering/pagination + integration
with `spontaneous_engine.py`'s 4-layer safety exclusion model.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

YC_HIRING_URL = "https://yc-oss.github.io/api/companies/hiring.json"
YC_ALL_URL = "https://yc-oss.github.io/api/companies/all.json"
DEFAULT_CACHE_REL = Path("job_scraper") / "yc_companies_cache.json"
DEFAULT_TTL_HOURS = 24
USER_AGENT = "Mozilla/5.0 (compatible; AutoJob/1.0; local use)"

_SEASON_ORDER = {
    "winter": 1,
    "w": 1,
    "spring": 2,
    "sp": 2,
    "summer": 3,
    "s": 3,
    "fall": 4,
    "autumn": 4,
    "f": 4,
}

_EU_REMOTE_TOKENS = (
    "remote",
    "spain",
    "espana",
    "españa",
    "madrid",
    "barcelona",
    "valencia",
    "sevilla",
    "bilbao",
    "malaga",
    "europe",
    "emea",
    "united kingdom",
    "london",
    "germany",
    "berlin",
    "munich",
    "france",
    "paris",
    "netherlands",
    "amsterdam",
    "portugal",
    "lisbon",
    "ireland",
    "dublin",
    "switzerland",
    "zurich",
    "sweden",
    "poland",
    "italy",
    "denmark",
    "belgium",
    "austria",
    "finland",
    "estonia",
)


def extract_domain(url: str) -> str:
    """Return normalized lowercase domain without leading `www.`, or empty string."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urllib.parse.urlsplit(raw).hostname or "").strip().lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host if "." in host else ""


def _parse_batch_rank(batch: str) -> int:
    text = str(batch or "").strip()
    m = re.match(r"^(Winter|Spring|Summer|Fall|Autumn)\s+(\d{4})$", text, re.IGNORECASE)
    if m:
        season = _SEASON_ORDER.get(m.group(1).lower(), 0)
        return int(m.group(2)) * 10 + season
    m2 = re.match(r"^(W|Sp|S|F)(\d{2})$", text, re.IGNORECASE)
    if m2:
        season = _SEASON_ORDER.get(m2.group(1).lower(), 0)
        yr = 2000 + int(m2.group(2))
        return yr * 10 + season
    return 0


def _default_opener(url: str, timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def normalize_yc_company(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw `yc-oss` company object into AutoJob's compact schema."""
    name = str(raw.get("name") or "").strip()
    slug = str(raw.get("slug") or "").strip()
    website = str(raw.get("website") or "").strip()
    domain = extract_domain(website)
    batch = str(raw.get("batch") or "").strip()
    all_loc = str(raw.get("all_locations") or "").strip()
    regions = [str(r).strip() for r in (raw.get("regions") or []) if str(r).strip()]
    industries = [str(i).strip() for i in (raw.get("industries") or []) if str(i).strip()]
    tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()]
    industry = str(raw.get("industry") or (industries[0] if industries else "") or "Software").strip()
    subindustry = str(raw.get("subindustry") or "").strip()

    loc_blob = f"{all_loc} {' '.join(regions)}".lower()
    is_remote = "remote" in loc_blob
    is_eu_or_spain = any(tok in loc_blob for tok in _EU_REMOTE_TOKENS)

    team_raw = raw.get("team_size")
    try:
        team_size = int(team_raw) if team_raw is not None else 0
    except (TypeError, ValueError):
        team_size = 0

    yc_url = str(raw.get("url") or (f"https://www.ycombinator.com/companies/{slug}" if slug else "")).strip()
    waas_url = f"https://www.workatastartup.com/companies/{slug}" if slug else ""
    cid = slug or domain or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or str(raw.get("id") or "yc")

    return {
        "id": cid,
        "name": name or cid,
        "slug": slug,
        "domain": domain,
        "website": website or (f"https://{domain}" if domain else ""),
        "yc_url": yc_url,
        "waas_url": waas_url,
        "batch": batch,
        "batch_rank": _parse_batch_rank(batch),
        "industry": industry,
        "subindustry": subindustry,
        "industries": industries,
        "all_locations": all_loc,
        "regions": regions,
        "is_hiring": bool(raw.get("isHiring")),
        "is_remote": is_remote,
        "is_eu_or_spain": is_eu_or_spain,
        "team_size": team_size,
        "one_liner": str(raw.get("one_liner") or "").strip(),
        "tags": tags[:10],
        "status": str(raw.get("status") or "Active").strip(),
        "top_company": bool(raw.get("top_company")),
    }


def _cache_path(root: Path | None = None) -> Path:
    base = Path(root) if root else ROOT
    return base / DEFAULT_CACHE_REL


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".yc_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_cache_payload(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("companies"), list):
            return data
    except (OSError, ValueError):
        pass
    return None


def _is_fresh(synced_at: str, ttl_hours: int) -> bool:
    if not synced_at:
        return False
    try:
        dt = datetime.fromisoformat(synced_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - dt < timedelta(hours=max(1, ttl_hours))
    except ValueError:
        return False


def sync_yc_directory(
    *,
    include_all: bool = False,
    force: bool = False,
    ttl_hours: int = DEFAULT_TTL_HOURS,
    root: Path | None = None,
    opener: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Fetch & normalize the open YC directory from `yc-oss.github.io`, caching locally."""
    cpath = _cache_path(root)
    cached_data = _read_cache_payload(cpath)
    if (
        not force
        and cached_data is not None
        and _is_fresh(str(cached_data.get("synced_at") or ""), ttl_hours)
        and (not include_all or cached_data.get("source_mode") == "all")
    ):
        return {
            "ok": True,
            "cached": True,
            "synced_at": cached_data.get("synced_at"),
            "source_url": cached_data.get("source_url"),
            "total": len(cached_data.get("companies") or []),
            "companies": cached_data.get("companies") or [],
        }

    url = YC_ALL_URL if include_all else YC_HIRING_URL
    fetch_fn = opener or _default_opener
    try:
        raw_bytes = fetch_fn(url)
        raw_list = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        if cached_data is not None:
            return {
                "ok": True,
                "cached": True,
                "stale_fallback": True,
                "warning": str(exc),
                "synced_at": cached_data.get("synced_at"),
                "source_url": cached_data.get("source_url"),
                "total": len(cached_data.get("companies") or []),
                "companies": cached_data.get("companies") or [],
            }
        return {"ok": False, "error": f"No se pudo descargar directorio YC: {exc}", "total": 0, "companies": []}

    if not isinstance(raw_list, list):
        return {"ok": False, "error": "Formato inesperado del directorio YC", "total": 0, "companies": []}

    normalized = [normalize_yc_company(row) for row in raw_list if isinstance(row, dict) and row.get("name")]
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "synced_at": now_iso,
        "source_url": url,
        "source_mode": "all" if include_all else "hiring",
        "total": len(normalized),
        "companies": normalized,
    }
    _atomic_write_json(cpath, payload)
    return {
        "ok": True,
        "cached": False,
        "synced_at": now_iso,
        "source_url": url,
        "total": len(normalized),
        "companies": normalized,
    }


def load_yc_companies(
    *,
    root: Path | None = None,
    auto_sync: bool = False,
    opener: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Load cached YC companies; optionally run `sync_yc_directory` when missing."""
    cpath = _cache_path(root)
    cached = _read_cache_payload(cpath)
    if cached is not None:
        return {
            "ok": True,
            "cached": True,
            "synced_at": cached.get("synced_at"),
            "source_url": cached.get("source_url"),
            "total": len(cached.get("companies") or []),
            "companies": cached.get("companies") or [],
        }
    if auto_sync:
        return sync_yc_directory(include_all=False, force=True, root=root, opener=opener)
    return {"ok": True, "cached": False, "synced_at": None, "total": 0, "companies": []}


def query_yc_companies(
    companies: list[dict[str, Any]],
    *,
    q: str = "",
    batch: str = "",
    industry: str = "",
    country: str = "",
    hiring_only: bool = False,
    eu_remote_only: bool = False,
    verified_contacts: dict[str, dict[str, Any]] | None = None,
    has_email_only: bool = False,
    sort: str = "batch_desc",
    offset: int = 0,
    limit: int = 40,
) -> dict[str, Any]:
    """Filter, enrich with cached verified contacts, facet, sort, and paginate YC companies."""
    q_low = (q or "").strip().lower()
    batch_low = (batch or "").strip().lower()
    ind_low = (industry or "").strip().lower()
    country_low = (country or "").strip().lower()
    vmap = verified_contacts if isinstance(verified_contacts, dict) else {}

    batches_set: dict[str, int] = {}
    industries_set: set[str] = set()
    countries_set: set[str] = set()
    hiring_now = 0
    eu_remote_count = 0
    verified_inboxes = 0

    enriched_all: list[dict[str, Any]] = []
    for raw in companies or []:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        dom = str(item.get("domain") or "").lower()
        intel = vmap.get(dom) if dom else None
        if isinstance(intel, dict):
            item["contact_intel"] = intel
            if intel.get("emails"):
                verified_inboxes += 1
        if item.get("is_hiring"):
            hiring_now += 1
        if item.get("is_eu_or_spain"):
            eu_remote_count += 1
        b = str(item.get("batch") or "").strip()
        if b:
            batches_set[b] = max(batches_set.get(b, 0), int(item.get("batch_rank") or 0))
        ind = str(item.get("industry") or "").strip()
        if ind:
            industries_set.add(ind)
        for reg in item.get("regions") or []:
            if reg and len(reg) <= 32:
                countries_set.add(reg)
        enriched_all.append(item)

    filtered: list[dict[str, Any]] = []
    for item in enriched_all:
        if hiring_only and not item.get("is_hiring"):
            continue
        if eu_remote_only and not item.get("is_eu_or_spain"):
            continue
        if batch_low and str(item.get("batch") or "").lower() != batch_low:
            continue
        if ind_low:
            inds = [str(x).lower() for x in ([item.get("industry") or ""] + (item.get("industries") or []))]
            if ind_low not in inds:
                continue
        if country_low:
            loc_hay = f"{item.get('all_locations') or ''} {' '.join(item.get('regions') or [])}".lower()
            if country_low not in loc_hay:
                continue
        if has_email_only:
            intel = item.get("contact_intel") or {}
            if not (intel.get("emails")):
                continue
        if q_low:
            hay = " ".join([
                str(item.get("name") or ""),
                str(item.get("domain") or ""),
                str(item.get("one_liner") or ""),
                str(item.get("industry") or ""),
                str(item.get("subindustry") or ""),
                str(item.get("all_locations") or ""),
                str(item.get("batch") or ""),
                " ".join(str(t) for t in (item.get("tags") or [])),
            ]).lower()
            if q_low not in hay:
                continue
        filtered.append(item)

    if sort == "name_asc":
        filtered.sort(key=lambda c: str(c.get("name") or "").lower())
    elif sort == "hiring_size":
        filtered.sort(key=lambda c: (0 if c.get("is_hiring") else 1, -(int(c.get("team_size") or 0)), -(int(c.get("batch_rank") or 0)), str(c.get("name") or "").lower()))
    else:
        filtered.sort(key=lambda c: (0 if c.get("is_hiring") else 1, -(int(c.get("batch_rank") or 0)), -(int(c.get("team_size") or 0)), str(c.get("name") or "").lower()))

    off_n = max(0, int(offset))
    lim_n = min(100, max(1, int(limit))) if limit else 40
    page = filtered[off_n: off_n + lim_n]

    sorted_batches = [b for b, _ in sorted(batches_set.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {
        "ok": True,
        "total_all": len(enriched_all),
        "total_filtered": len(filtered),
        "offset": off_n,
        "limit": lim_n,
        "has_more": (off_n + len(page)) < len(filtered),
        "stats": {
            "companies": len(enriched_all),
            "hiring_now": hiring_now,
            "eu_remote": eu_remote_count,
            "verified_inboxes": verified_inboxes,
        },
        "facets": {
            "batches": sorted_batches[:40],
            "industries": sorted(industries_set),
            "countries": sorted(countries_set)[:60],
        },
        "companies": page,
    }
