#!/usr/bin/env python3
"""Native Multi-Source Portal Sync & Periodic Refresh Engine for AutoJob.

Collects full catalogs and profile-derived multi-queries across all enabled
portals in `portals.json` (plus `ats_portals.json` via `tools/ats_scan.py`),
deduplicates canonically with `tools/job_key.py`, merges atomically into
`job_scraper/seen_jobs.json`, and persists state to `job_scraper/sync_status.json`.

Stdlib only. Can run standalone via CLI (`python tools/portal_sync.py --full`)
or inside the background daemon of `.opencode/dashboard/server.py`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import job_key
import notifications
import portal_fetch

SEEN_CANDIDATES_REL = (
    Path(".claude/skills/job-scraper/job_scraper/seen_jobs.json"),
    Path("job_scraper/seen_jobs.json"),
)
SYNC_STATUS_REL = Path("job_scraper/sync_status.json")
DEFAULT_INTERVAL_HOURS = 4.0
DEFAULT_QUERIES = ("AI Engineer", "Software Engineer", "Python", "C++")


def resolve_seen_jobs_path(root: Path | None = None) -> Path:
    """Return the active seen_jobs.json path matching server.py resolution order."""
    base = Path(root) if root else ROOT
    for rel in SEEN_CANDIDATES_REL:
        cand = base / rel
        if cand.exists():
            return cand
    return base / SEEN_CANDIDATES_REL[1]


def derive_profile_queries(root: Path | None = None, max_queries: int = 4) -> list[str]:
    """Build clean search terms for query-based CLIs/APIs from master_resume or profile."""
    base = Path(root) if root else ROOT
    queries: list[str] = []

    def _add(q: str) -> None:
        clean = " ".join(str(q or "").split()).strip()
        if not clean or len(clean) < 2 or "[" in clean:
            return
        if all(clean.lower() != x.lower() for x in queries):
            queries.append(clean)

    master_path = base / "profile" / "master_resume.json"
    if master_path.is_file():
        try:
            master = json.loads(master_path.read_text(encoding="utf-8"))
            if isinstance(master, dict):
                _add(master.get("target_title") or "")
                headline = str((master.get("contact") or {}).get("headline") or "")
                for part in re.split(r"[|/,·]+", headline):
                    p = part.strip()
                    if 4 <= len(p) <= 36:
                        _add(p)
                for sk_group in master.get("skills") or []:
                    if isinstance(sk_group, dict) and sk_group.get("enabled", True):
                        for item in (sk_group.get("items") or [])[:2]:
                            _add(str(item))
        except (OSError, ValueError):
            pass

    for fallback in DEFAULT_QUERIES:
        if len(queries) >= max_queries:
            break
        _add(fallback)
    return queries[:max_queries]


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp_path, str(path))
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def read_sync_status(root: Path | None = None, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return latest sync_status.json merged with scheduler preferences."""
    base = Path(root) if root else ROOT
    st_path = base / SYNC_STATUS_REL
    status: dict[str, Any] = {}
    if st_path.is_file():
        try:
            loaded = json.loads(st_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                status = loaded
        except (OSError, ValueError):
            status = {}

    cfg = settings or {}
    interval_h = float(cfg.get("auto_sync_interval_hours") or status.get("interval_hours") or DEFAULT_INTERVAL_HOURS)
    auto_enabled = bool(cfg["auto_sync_enabled"]) if "auto_sync_enabled" in cfg else bool(status.get("auto_sync_enabled", True))
    status["interval_hours"] = interval_h
    status["auto_sync_enabled"] = auto_enabled

    last_at = status.get("last_sync_at")
    if last_at and not status.get("next_sync_at") and auto_enabled:
        try:
            dt = datetime.fromisoformat(str(last_at).replace("Z", "+00:00"))
            status["next_sync_at"] = (dt + timedelta(hours=interval_h)).isoformat()
        except ValueError:
            pass
    return status


def is_sync_due(root: Path | None = None, settings: dict[str, Any] | None = None) -> bool:
    """True if auto_sync is enabled and elapsed time exceeds interval_hours."""
    st = read_sync_status(root, settings=settings)
    if not st.get("auto_sync_enabled", True):
        return False
    last_at = st.get("last_sync_at")
    if not last_at:
        return True
    try:
        dt = datetime.fromisoformat(str(last_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        elapsed_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        return elapsed_h >= float(st.get("interval_hours") or DEFAULT_INTERVAL_HOURS)
    except ValueError:
        return True


def _is_query_portal(portal: dict[str, Any]) -> bool:
    kind = str(portal.get("type") or "api").lower()
    url = str(portal.get("url") or "")
    return kind == "cli" or "{query}" in url


def _prune_stale_seen(seen: dict[str, Any], prune_stale_days: int, today_dt: datetime) -> int:
    """Drop stale unactioned (`status == 'new'`) postings not seen within `prune_stale_days`."""
    if not prune_stale_days or prune_stale_days <= 0:
        return 0
    cutoff = (today_dt.date() - timedelta(days=int(prune_stale_days)))
    to_delete: list[str] = []
    for k, entry in seen.items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("status") or "new").lower() != "new":
            continue
        last_raw = str(entry.get("last_seen") or entry.get("first_seen") or entry.get("posted_date") or "").strip()[:10]
        if not last_raw:
            continue
        try:
            last_dt = datetime.strptime(last_raw, "%Y-%m-%d").date()
        except ValueError:
            continue
        if last_dt < cutoff:
            to_delete.append(k)
    for k in to_delete:
        seen.pop(k, None)
    return len(to_delete)


def _append_trend_snapshot(base: Path, row: dict[str, Any]) -> None:
    """Append daily trend metrics to `job_scraper/trends_daily.jsonl` (job-board-aggregator pattern)."""
    trends_path = base / "job_scraper" / "trends_daily.jsonl"
    try:
        trends_path.parent.mkdir(parents=True, exist_ok=True)
        with trends_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def sync_all_portals(
    root: Path | None = None,
    queries: list[str] | None = None,
    only_enabled: bool = True,
    interval_hours: float | None = None,
    auto_sync_enabled: bool | None = None,
    opener: Any = None,
    runner: Any = None,
    portals: list[dict[str, Any]] | None = None,
    prune_stale_days: int = 30,
) -> dict[str, Any]:
    """Fetch every configured source (full feeds + multi-query CLIs) and persist to seen_jobs.json."""
    t0 = time.monotonic()
    base = Path(root) if root else ROOT
    registry = portals if portals is not None else portal_fetch.load_registry(base / "portals.json")
    selected = [p for p in registry if not (only_enabled and not p.get("enabled", True))]

    query_list = [str(q).strip() for q in (queries or derive_profile_queries(base)) if str(q).strip()]
    if not query_list:
        query_list = list(DEFAULT_QUERIES)

    tasks: list[tuple[dict[str, Any], str]] = []
    for p in selected:
        if _is_query_portal(p):
            # LinkedIn CLIs can take ~15-30s each; run top 2 queries for CLI, all for fast APIs
            limit_qs = query_list[:2] if str(p.get("type")) == "cli" else query_list
            for q in limit_qs:
                tasks.append((p, q))
        else:
            tasks.append((p, ""))

    fetched_offers: list[dict[str, Any]] = []
    errors: list[str] = []
    source_fetched_counts: dict[str, int] = {}
    portal_health: dict[str, dict[str, Any]] = {}

    def _run_one(item: tuple[dict[str, Any], str]) -> tuple[str, str, list[dict[str, Any]], str | None, int]:
        p, q = item
        pid = str(p.get("id") or "unknown")
        pname = str(p.get("name") or pid)
        s_t0 = time.monotonic()
        try:
            res = portal_fetch.fetch_portal(p, query=q, limit=0, opener=opener, runner=runner)
            return pid, pname, res, None, int(round((time.monotonic() - s_t0) * 1000))
        except portal_fetch.PortalError as exc:
            return pid, pname, [], str(exc), int(round((time.monotonic() - s_t0) * 1000))
        except Exception as exc:
            return pid, pname, [], f"{pid}: {exc}", int(round((time.monotonic() - s_t0) * 1000))

    if tasks:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
            for pid, pname, res, err, lat_ms in pool.map(_run_one, tasks):
                h = portal_health.setdefault(pid, {
                    "id": pid,
                    "name": pname,
                    "status": "ok",
                    "count": 0,
                    "latency_ms": lat_ms,
                    "error": "",
                })
                h["latency_ms"] = max(int(h.get("latency_ms") or 0), lat_ms)
                if err:
                    errors.append(err)
                    h["status"] = "error" if h["count"] == 0 else "degraded"
                    h["error"] = str(err)[:180]
                else:
                    source_fetched_counts[pid] = source_fetched_counts.get(pid, 0) + len(res)
                    h["count"] += len(res)
                    if h["count"] == 0 and h["status"] == "ok":
                        h["status"] = "empty"
                    elif h["count"] > 0 and h["status"] == "empty":
                        h["status"] = "ok"
                    fetched_offers.extend(res)

    seen_path = resolve_seen_jobs_path(base)
    existing_doc: dict[str, Any] = {"seen": {}}
    if seen_path.is_file():
        try:
            loaded = json.loads(seen_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("seen"), dict):
                existing_doc = loaded
        except (OSError, ValueError):
            existing_doc = {"seen": {}}

    seen: dict[str, Any] = existing_doc["seen"]
    url_to_key: dict[str, str] = {}
    for k, v in seen.items():
        if isinstance(v, dict) and v.get("url"):
            url_to_key[str(v["url"]).strip()] = k

    today = datetime.now(timezone.utc).date().isoformat()
    new_added = 0
    updated_existing = 0
    newly_added_offers: list[dict[str, Any]] = []

    for off in fetched_offers:
        if not isinstance(off, dict):
            continue
        title = str(off.get("title") or "").strip()
        if not title:
            continue
        company = str(off.get("company") or "").strip()
        url = str(off.get("url") or "").strip()
        portal_id = str(off.get("source") or "unknown").strip()

        existing_key = url_to_key.get(url) if url else None
        if not existing_key:
            cand_key = job_key.make_key(company or portal_id, title, url)
            if cand_key in seen:
                old_url = str((seen[cand_key] or {}).get("url") or "").strip()
                if not url or not old_url or old_url == url:
                    existing_key = cand_key
                else:
                    # Distinct posting with slug collision -> disambiguate with portal+hash
                    import hashlib
                    suffix = hashlib.sha1(url.encode("utf-8")).hexdigest()[:6]
                    cand_key = f"{cand_key}-{suffix}"
            key = existing_key or cand_key
        else:
            key = existing_key

        if key in seen and isinstance(seen[key], dict):
            entry = seen[key]
            updated_existing += 1
            entry["last_seen"] = today
            for fld in ("skills", "salary", "workplace", "seniority", "years", "ats", "regions", "description"):
                val = off.get(fld)
                if val and not entry.get(fld):
                    entry[fld] = val
            if off.get("location") and not entry.get("location"):
                entry["location"] = off["location"]
            if off.get("remote") is True and entry.get("remote") is None:
                entry["remote"] = True
            if not entry.get("portal") or entry.get("portal") == "unknown":
                entry["portal"] = portal_id
        else:
            new_added += 1
            entry = {
                "title": title,
                "company": company or None,
                "url": url or None,
                "discovered_at": today,
                "first_seen": off.get("posted_date") or today,
                "posted_date": off.get("posted_date"),
                "last_seen": today,
                "deadline": None,
                "location": off.get("location"),
                "remote": bool(off.get("remote")),
                "fit": None,
                "status": "new",
                "portal": portal_id,
                "source": "portal_sync",
                "skills": off.get("skills") or [],
            }
            for fld in ("salary", "workplace", "seniority", "years", "ats", "regions", "description"):
                if off.get(fld) is not None:
                    entry[fld] = off.get(fld)
            seen[key] = entry
            newly_added_offers.append({"key": key, **entry})
            if url:
                url_to_key[url] = key

    now_dt = datetime.now(timezone.utc)
    pruned_stale = _prune_stale_seen(seen, prune_stale_days=prune_stale_days, today_dt=now_dt)

    _atomic_write_json(seen_path, {"seen": seen})
    if newly_added_offers:
        try:
            notifications.notify_sync_highlights(base, newly_added_offers, settings=settings, opener=opener)
        except Exception:
            pass

    by_portal: dict[str, int] = {}
    for entry in seen.values():
        if isinstance(entry, dict):
            p = str(entry.get("portal") or entry.get("source") or "unknown")
            by_portal[p] = by_portal.get(p, 0) + 1

    prev = read_sync_status(base)
    eff_interval = float(interval_hours if interval_hours is not None else (prev.get("interval_hours") or DEFAULT_INTERVAL_HOURS))
    eff_auto = bool(auto_sync_enabled if auto_sync_enabled is not None else prev.get("auto_sync_enabled", True))
    status_payload = {
        "ok": True,
        "last_sync_at": now_dt.isoformat(),
        "next_sync_at": (now_dt + timedelta(hours=eff_interval)).isoformat() if eff_auto else None,
        "duration_sec": round(time.monotonic() - t0, 2),
        "queries_used": query_list,
        "total_fetched": len(fetched_offers),
        "new_added": new_added,
        "updated_existing": updated_existing,
        "pruned_stale": pruned_stale,
        "total_seen": len(seen),
        "fetched_by_portal": source_fetched_counts,
        "portal_health": portal_health,
        "by_portal": dict(sorted(by_portal.items(), key=lambda kv: (-kv[1], kv[0]))),
        "errors": errors,
        "interval_hours": eff_interval,
        "auto_sync_enabled": eff_auto,
        "seen_jobs_path": str(seen_path),
    }
    _atomic_write_json(base / SYNC_STATUS_REL, status_payload)
    _append_trend_snapshot(base, {
        "date": now_dt.date().isoformat(),
        "total_seen": len(seen),
        "new_added": new_added,
        "pruned_stale": pruned_stale,
        "by_portal": status_payload["by_portal"],
    })
    return status_payload


def main(argv: list[str] | None = None) -> int:
    try:
        from _utf8 import force_utf8_output
    except ImportError:
        from tools._utf8 import force_utf8_output
    force_utf8_output()

    parser = argparse.ArgumentParser(description="Synchronize all configured job sources into seen_jobs.json")
    parser.add_argument("--full", action="store_true", help="Run full catalog + profile multi-query sync")
    parser.add_argument("--query", action="append", help="Extra search query (can be repeated)")
    parser.add_argument("--all-portals", action="store_true", help="Include disabled portals too")
    parser.add_argument("--status", action="store_true", help="Print current sync_status.json and exit")
    args = parser.parse_args(argv)

    if args.status:
        print(json.dumps(read_sync_status(ROOT), ensure_ascii=False, indent=2))
        return 0

    res = sync_all_portals(
        root=ROOT,
        queries=args.query or None,
        only_enabled=not args.all_portals,
    )
    print(json.dumps({
        "ok": res["ok"],
        "duration_sec": res["duration_sec"],
        "total_fetched": res["total_fetched"],
        "new_added": res["new_added"],
        "total_seen": res["total_seen"],
        "fetched_by_portal": res["fetched_by_portal"],
        "errors": res["errors"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
