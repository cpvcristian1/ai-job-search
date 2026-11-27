#!/usr/bin/env python3
"""Fetch job offers from the portal catalogue and normalise them.

Every source has its own field names, so `portals.json` carries a `fields`
map per portal: our name -> their name. This module turns any of them into
one offer shape:

    {"source", "id", "title", "company", "url", "location", "remote",
     "posted_date", "skills"}

`remote` is a boolean the app can filter on. A board that only lists remote
work says so with `"remote": "always"`; a board that flags each posting says
so with `"remote": "field"`. A geo restriction ("Worldwide", "EMEA", "US
only") stays in `location` - it is the reader's call, not the fetcher's.

The module is import-safe and offline-testable: `fetch_portal` takes an
optional `opener`, so the tests feed it fixtures instead of the network.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import html as html_lib
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "portals.json"
PORTAL_CACHE_DIR = ROOT / "job_scraper" / ".portal_cache"
STALE_MAX_AGE_SECONDS = 7 * 86400

USER_AGENT = "Mozilla/5.0 (compatible; ai-job-search/1.0; local use)"
DEFAULT_TIMEOUT = 30


class PortalError(Exception):
    """A portal could not be read. The message says which one and why."""


# ------------------------------------------------------------------ registry


def load_registry(path=None):
    """Return the list of portals from the catalogue."""
    path = Path(path) if path else REGISTRY_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PortalError(f"no existe el catálogo de portales: {path}")
    except ValueError as exc:
        raise PortalError(f"catálogo de portales ilegible ({path}): {exc}")
    portals = data.get("portals") if isinstance(data, dict) else data
    if not isinstance(portals, list):
        raise PortalError(f"catálogo de portales mal formado: {path}")
    return portals


def get_portal(portal_id, path=None):
    for portal in load_registry(path):
        if portal.get("id") == portal_id:
            return portal
    raise PortalError(f"portal desconocido: {portal_id}")


def save_registry(portals, path=None):
    """Write the catalogue back, keeping the note and the version."""
    path = Path(path) if path else REGISTRY_PATH
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = {}
    if not isinstance(existing, dict):
        existing = {}
    existing["portals"] = portals
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ helpers


def _get_by_path(obj, path):
    """Retrieve a value from a dict, supporting dotted paths like 'attributes.title'."""
    if not isinstance(obj, dict) or not path:
        return None
    if path in obj:
        return obj[path]
    parts = path.split(".")
    curr = obj
    for p in parts:
        if isinstance(curr, dict) and p in curr:
            curr = curr[p]
        else:
            return None
    return curr


def normalize_date(value):
    """Return an ISO date (YYYY-MM-DD) or None.

    Sources publish three shapes: an ISO timestamp, a date, and a Unix
    epoch in seconds (Arbeitnow). All three are the same fact to a reader.
    """
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return normalize_date(int(text))
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _clean_skill_token(raw, from_html=False):
    text = str(raw or "").strip()
    if not text:
        return ""
    had_html = from_html or bool(re.search(r"<[a-zA-Z/][^>]*>", text))
    if had_html:
        text = re.sub(r"<[^>]+>", " ", text)
        text = html_lib.unescape(text)
    text = " ".join(text.split())
    if not text:
        return ""
    if had_html and (len(text) > 40 or len(text.split()) > 4):
        return ""
    return text


def normalize_skills(value):
    """Skills as a list of clean strings, stripping HTML prose from feeds like Get on Board."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, str):
        had_html = bool(re.search(r"<[a-zA-Z/][^>]*>", value))
        if had_html:
            # Extract <li> items if present; otherwise split stripped text
            li_items = re.findall(r"<li[^>]*>(.*?)</li>", value, flags=re.IGNORECASE | re.DOTALL)
            raw_parts = li_items if li_items else re.split(r"[,;|]", re.sub(r"<[^>]+>", ",", value))
        else:
            raw_parts = re.split(r"[,;|]", value)
        cleaned = [_clean_skill_token(p, from_html=had_html) for p in raw_parts]
        return [c for c in cleaned if c]
    if isinstance(value, dict):
        value = list(value.keys())
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if isinstance(item, dict):
                item = item.get("name") or item.get("title") or item.get("skill")
            if item is None:
                continue
            text = _clean_skill_token(item)
            if text:
                out.append(text)
        return out
    one = _clean_skill_token(value)
    return [one] if one else []


def _is_remote(portal, job):
    """True, False, or None when the posting does not say.

    None is not the same as False: a board that lists a place ("EINDHOVEN")
    with no remote flag is not remote, but a board that says nothing at all
    is unknown, and the app must not present unknown as "presencial".
    """
    mode = portal.get("remote", "field")
    if mode == "always":
        return True
    if mode == "never":
        return False
    if mode == "location_contains":
        # No boolean on the posting: the place string itself says it
        # ("Remote - Worldwide", "Remote (EMEA)").
        wanted = (portal.get("remote_value") or "remote").lower()
        location = _get_by_path(job, "location")
        if isinstance(location, dict):
            location = location.get("name")
        return wanted in str(location or "").lower()
    field = portal.get("remote_field")
    value = _get_by_path(job, field) if field else None
    if isinstance(value, str):
        wanted = (portal.get("remote_value") or "remote").lower()
        return wanted in value.lower()
    if value is None:
        # No flag. A place on the posting means it is not a remote role;
        # nothing at all means the board did not say.
        location = _get_by_path(job, "location")
        if isinstance(location, dict):
            location = location.get("name")
        if not location:
            return None
        return False
    return bool(value)


def fix_mojibake(text):
    """Repair text that was encoded twice ("â€™" instead of "’").

    Older feeds store UTF-8 bytes as if they were cp1252 characters, and
    the name of the company then reads as noise in the offer list. The
    repair only applies when it produces valid UTF-8, so a text that is
    already correct is never touched.
    """
    if not text or not isinstance(text, str):
        return text
    if not any(marker in text for marker in ("Ã", "â€", "Â")):
        return text
    try:
        repaired = text.encode("cp1252", "strict").decode("utf-8", "strict")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
    return repaired


def normalize_job(job, portal):
    """Turn one source job into the shared offer shape."""
    if not isinstance(job, dict):
        return None
    fields = portal.get("fields") or {}

    def pick(key):
        source = fields.get(key)
        if not source:
            return _get_by_path(job, key)
        val = _get_by_path(job, source)
        if val is not None:
            return val
        return _get_by_path(job, key)

    title = pick("title")
    if not title:
        return None
    location = pick("location")
    if not location:
        location = job.get("cities") or job.get("countries") or job.get("regions")
    if isinstance(location, (list, tuple)):
        loc_parts = []
        for x in location:
            if isinstance(x, dict):
                val = x.get("name") or x.get("city") or x.get("country")
                if val:
                    loc_parts.append(str(val))
            elif x:
                loc_parts.append(str(x))
        location = ", ".join(loc_parts)
    company = pick("company")
    raw_url = pick("url") or job.get("url") or job.get("apply_url")
    out = {
        "source": portal.get("id"),
        "id": str(job.get("id") or job.get("public_slug") or job.get("slug") or job.get("guid") or title)[:120],
        "title": fix_mojibake(str(title).strip()),
        "company": fix_mojibake(str(company).strip()) if company else None,
        "url": (str(raw_url).strip() if raw_url else None),
        "location": (fix_mojibake(str(location).strip()) if location else None),
        "remote": _is_remote(portal, job),
        "posted_date": normalize_date(pick("posted_date")),
        "skills": normalize_skills(pick("skills")),
    }
    desc_raw = pick("description")
    if desc_raw:
        desc_txt = html_lib.unescape(re.sub(r"<[^>]+>", " ", str(desc_raw)))
        desc_txt = " ".join(desc_txt.split())[:1500]
        if desc_txt:
            out["description"] = desc_txt
    for extra_key in ("salary", "workplace", "seniority", "years", "ats", "regions"):
        if job.get(extra_key) is not None:
            out[extra_key] = job.get(extra_key)
    if out.get("salary") is None and (job.get("salary_min") is not None or job.get("salary_max") is not None):
        try:
            s_min = job.get("salary_min") if job.get("salary_min") is not None else job.get("salary_max")
            s_max = job.get("salary_max") if job.get("salary_max") is not None else job.get("salary_min")
            s_min_i = int(round(float(s_min)))
            s_max_i = int(round(float(s_max)))
            if 10_000 <= s_min_i <= 1_000_000 and s_min_i <= s_max_i <= 1_000_000:
                out["salary"] = {
                    "min": s_min_i,
                    "max": s_max_i,
                    "currency": str(job.get("salary_currency") or "USD").upper(),
                    "period": "year",
                }
        except (TypeError, ValueError):
            pass
    return out


# ------------------------------------------------------------------ fetchers


def _open(url, opener=None, timeout=DEFAULT_TIMEOUT):
    if opener is not None:
        return opener(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _cache_path_for(url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    return PORTAL_CACHE_DIR / f"{digest}.json"


def _fetch_single_json(url, portal_id, opener=None):
    cache_file = _cache_path_for(url) if opener is None else None
    try:
        body = _open(url, opener=opener)
    except (urllib.error.URLError, OSError) as exc:
        if cache_file and cache_file.is_file():
            try:
                if (time.time() - cache_file.stat().st_mtime) <= STALE_MAX_AGE_SECONDS:
                    return json.loads(cache_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        raise PortalError(f"{portal_id}: no se pudo leer {url} ({exc})")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise PortalError(f"{portal_id}: respuesta no JSON ({exc})")

    if cache_file and isinstance(data, (dict, list)):
        try:
            PORTAL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return data


def _fetch_json(portal, query, limit, opener=None):
    base_url = portal.get("url", "")
    if "{query}" in base_url:
        base_url = base_url.replace("{query}", urllib.parse.quote_plus(query or ""))
    if "{limit}" in base_url:
        base_url = base_url.replace("{limit}", str(limit))

    pag = portal.get("pagination") if isinstance(portal.get("pagination"), dict) else None
    if not pag:
        clean_url = base_url.replace("{page}", "1").replace("{offset}", "0")
        return _fetch_single_json(clean_url, portal.get("id"), opener=opener)

    pag_type = pag.get("type", "page")
    start = int(pag.get("start", 1 if pag_type == "page" else 0))
    step = int(pag.get("step", 20 if pag_type == "offset" else 1))
    max_pages = max(1, int(pag.get("max_pages", 3)))

    combined_items = []
    seen_sigs = set()
    for p_idx in range(max_pages):
        val = start + p_idx * step
        url = base_url.replace("{page}", str(val)).replace("{offset}", str(val))
        try:
            page_data = _fetch_single_json(url, portal.get("id"), opener=opener)
        except PortalError:
            if p_idx == 0:
                raise
            break
        try:
            items = _extract_list(page_data, portal)
        except PortalError:
            if p_idx == 0:
                raise
            break
        if not items:
            break
        added_this_page = 0
        for it in items:
            sig = (it.get("id") or it.get("slug") or it.get("url") or it.get("title") or it.get("name")) if isinstance(it, dict) else None
            if sig and sig in seen_sigs:
                continue
            if sig:
                seen_sigs.add(sig)
            combined_items.append(it)
            added_this_page += 1
        if added_this_page == 0 or len(combined_items) >= limit:
            break

    key = portal.get("list_key")
    if key:
        return {key: combined_items}
    return combined_items


def _fetch_rss(portal, query, limit, opener=None):
    url = portal.get("url", "")
    try:
        body = _open(url, opener=opener)
    except (urllib.error.URLError, OSError) as exc:
        raise PortalError(f"{portal.get('id')}: no se pudo leer {url} ({exc})")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise PortalError(f"{portal.get('id')}: RSS inválido ({exc})")
    items = []
    for item in root.iter("item"):
        entry = {}
        for child in item:
            tag = child.tag.split("}")[-1]
            entry[tag] = (child.text or "").strip()
        # WWR puts the company in <category> and the location in the title
        # suffix, but the title itself is the clean field.
        items.append(entry)
        if len(items) >= limit:
            break
    return items


def _fetch_cli(portal, query, limit, runner=None):
    command = portal.get("command", "")
    if not command:
        raise PortalError(f"{portal.get('id')}: sin comando")
    command = command.replace("{query}", shlex.quote(query or ""))
    command = command.replace("{limit}", str(limit))
    command = command.replace(
        "{location}", shlex.quote(portal.get("location") or "Remote")
    )
    argv = shlex.split(command)
    if runner is not None:
        out = runner(argv)
    else:
        try:
            result = subprocess.run(
                argv, cwd=str(ROOT), capture_output=True, text=True, timeout=180
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise PortalError(f"{portal.get('id')}: fallo al ejecutar ({exc})")
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()[:200]
            raise PortalError(f"{portal.get('id')}: comando falló ({detail})")
        out = result.stdout
    try:
        return json.loads(out)
    except ValueError as exc:
        raise PortalError(f"{portal.get('id')}: salida no JSON ({exc})")


def _fetch_ats(portal, limit, runner=None):
    """Run the ATS scanner, which writes its jobs to a JSON file.

    The scanner owns the board list and the polite pacing; this module only
    reads what it produced.
    """
    command = portal.get("command", "")
    if not command:
        raise PortalError(f"{portal.get('id')}: sin comando")
    with tempfile.TemporaryDirectory() as tmp:
        out_file = Path(tmp) / "jobs.json"
        command = command.replace("{boards_file}", portal.get("boards_file", "ats_portals.json"))
        command = command.replace("{out_file}", out_file.as_posix())
        argv = shlex.split(command)
        if runner is not None:
            runner(argv)
        else:
            try:
                result = subprocess.run(
                    argv, cwd=str(ROOT), capture_output=True, text=True, timeout=300
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise PortalError(f"{portal.get('id')}: fallo al ejecutar ({exc})")
            # ats_scan exits 2 on partial failure when some boards succeed and still writes out_file
            if result.returncode not in (0, 2):
                detail = (result.stderr or result.stdout or "").strip()[:200]
                raise PortalError(f"{portal.get('id')}: comando falló ({detail})")
        if not out_file.exists():
            raise PortalError(f"{portal.get('id')}: el escáner no escribió {out_file.name}")
        return json.loads(out_file.read_text(encoding="utf-8"))


def _extract_list(data, portal):
    key = portal.get("list_key")
    if key:
        items = data.get(key) if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise PortalError(f"{portal.get('id')}: '{key}' no es una lista")
    elif isinstance(data, list):
        items = data
    else:
        raise PortalError(f"{portal.get('id')}: no se encontró la lista de ofertas")
    skip = int(portal.get("skip") or 0)
    return items[skip:]


def _matches_query(offer, terms):
    """True when any search term appears in the offer's text.

    The boards that publish a full feed (RemoteOK, Remotive, Jobicy,
    Himalayas) take no query parameter, so the query is applied here. Without
    it, a search for "radar" returns a feed of sales roles.
    """
    if not terms:
        return True
    haystack = " ".join(
        str(offer.get(field) or "")
        for field in ("title", "company", "location")
    ).lower()
    haystack += " " + " ".join(offer.get("skills") or []).lower()
    return any(term in haystack for term in terms)


def _fetch_hn_whoishiring(portal, query="", limit=25, opener=None):
    """Fetch recent comments from the latest monthly 'Ask HN: Who is hiring?' thread via Algolia."""
    from datetime import timedelta
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
    q_clean = (query or "").strip()
    q_enc = urllib.parse.quote(q_clean)

    def _get_hits(url):
        try:
            raw = _open(url, opener=opener)
            data = json.loads(raw.decode("utf-8", "replace"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise PortalError(f"{portal.get('id')}: error HN Algolia ({exc})")
        return data.get("hits") if isinstance(data, dict) else []

    story_url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        "?tags=story,author_whoishiring&hitsPerPage=5"
    )
    step1_hits = _get_hits(story_url) or []

    # Backward compatibility with single-response mock openers returning comments directly
    hits = []
    require_story_title = True
    if any(isinstance(h, dict) and h.get("comment_text") for h in step1_hits):
        hits = step1_hits
    else:
        story_id = None
        for h in step1_hits:
            if not isinstance(h, dict):
                continue
            title = html_lib.unescape(str(h.get("title") or "")).strip()
            if re.match(r"^Ask HN:\s*Who is hiring\?", title, flags=re.IGNORECASE):
                oid = str(h.get("objectID") or "").strip()
                if oid:
                    story_id = oid
                    break
        if story_id:
            q_part = f"query={q_enc}&" if q_enc else ""
            comment_url = (
                f"https://hn.algolia.com/api/v1/search_by_date?{q_part}"
                f"tags=comment,story_{urllib.parse.quote(story_id)}&hitsPerPage=50"
            )
            hits = _get_hits(comment_url) or []
            require_story_title = False
        else:
            q_fb = q_enc or "remote"
            fallback_url = (
                f"https://hn.algolia.com/api/v1/search_by_date?query={q_fb}"
                f"&tags=comment&numericFilters=created_at_i>{cutoff}&hitsPerPage=50"
            )
            hits = _get_hits(fallback_url) or []

    out = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        if require_story_title:
            story_title = html_lib.unescape(str(hit.get("story_title") or "")).strip()
            if not re.match(r"^Ask HN:\s*Who is hiring\?", story_title, flags=re.IGNORECASE):
                continue
        txt_raw = html_lib.unescape(re.sub(r"<[^>]+>", " ", str(hit.get("comment_text") or "")))
        txt_clean = re.sub(r"\s+", " ", txt_raw).strip()
        if len(txt_clean) < 25:
            continue
        first_line = txt_raw.splitlines()[0].strip() if txt_raw.splitlines() else txt_clean[:120]
        parts = [p.strip() for p in first_line.split("|") if p.strip()]
        company = parts[0][:80] if parts else "HN Company"
        title = parts[1][:120] if len(parts) > 1 else first_line[:100]
        loc = parts[2][:80] if len(parts) > 2 else ("Remote" if "remote" in first_line.lower() else "")
        oid = str(hit.get("objectID") or "")
        out.append({
            "title": title,
            "company": company,
            "url": f"https://news.ycombinator.com/item?id={oid}" if oid else "https://news.ycombinator.com/jobs",
            "location": loc,
            "remote": "remote" in txt_clean.lower() or "remoto" in txt_clean.lower(),
            "posted_date": normalize_date(hit.get("created_at")),
            "description": txt_clean[:2500],
            "skills": [],
        })
        if len(out) >= limit:
            break
    return out


def _fetch_github_hiring(portal, query="", limit=25, opener=None):
    """Fetch open GitHub hiring issues from public repositories (no API key required)."""
    q_extra = (query or "software").strip()
    search_q = urllib.parse.quote(f"is:issue is:open archived:false hiring {q_extra}")
    per_page = max(1, min(30, int(limit or 25)))
    url = f"https://api.github.com/search/issues?q={search_q}&sort=updated&order=desc&per_page={per_page}"
    try:
        raw = _open(url, opener=opener)
        data = json.loads(raw.decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PortalError(f"{portal.get('id')}: error GitHub Hiring ({exc})")
    items = data.get("items") if isinstance(data, dict) else []
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        repo_url = str(item.get("repository_url") or "")
        repo_parts = [p for p in repo_url.split("/") if p]
        company = "/".join(repo_parts[-2:]) if len(repo_parts) >= 2 else "GitHub Org"
        labels = [str(lb.get("name") or "").strip() for lb in (item.get("labels") or []) if isinstance(lb, dict)]
        body = str(item.get("body") or "").strip()
        low = (title + " " + " ".join(labels) + " " + body[:500]).lower()
        out.append({
            "title": title[:140],
            "company": company,
            "url": str(item.get("html_url") or ""),
            "location": "Remote" if ("remote" in low or "remoto" in low) else "",
            "remote": "remote" in low or "remoto" in low,
            "posted_date": normalize_date(item.get("updated_at") or item.get("created_at")),
            "description": body[:2500],
            "skills": [x for x in labels if x][:10],
        })
        if len(out) >= limit:
            break
    return out


def _fetch_jobspy_optional(portal, query="", limit=25):
    """Optional JobSpy connector (Indeed Spain / Google / LinkedIn); skips silently if absent."""
    try:
        from jobspy import scrape_jobs  # type: ignore
    except ImportError:
        return []
    sites = portal.get("sites") or ["indeed"]
    country = str(portal.get("country") or "Spain")
    hours_old = int(portal.get("hours_old") or 72)
    try:
        df = scrape_jobs(
            site_name=sites,
            search_term=(query or "software engineer"),
            location=str(portal.get("location") or "Spain"),
            results_wanted=min(30, int(limit or 20)),
            hours_old=hours_old,
            country_indeed=country,
            linkedin_fetch_description=True,
        )
        rows = df.to_dict(orient="records") if hasattr(df, "to_dict") else []
    except Exception:
        return []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        title = str(r.get("title") or "").strip()
        if not title:
            continue
        out.append({
            "title": title,
            "company": str(r.get("company") or "").strip(),
            "url": str(r.get("job_url") or r.get("job_url_direct") or "").strip(),
            "location": str(r.get("location") or "").strip(),
            "remote": bool(r.get("is_remote")),
            "posted_date": normalize_date(r.get("date_posted")),
            "description": str(r.get("description") or "").strip()[:3000],
            "salary": {
                "min": r.get("min_amount"),
                "max": r.get("max_amount"),
                "currency": str(r.get("currency") or "EUR"),
            } if (r.get("min_amount") or r.get("max_amount")) else None,
            "skills": [],
        })
    return out[:limit]


def _fetch_github_markdown(portal, query="", limit=25, opener=None):
    """Parse Markdown pipe tables or HTML <tr> tables from a GitHub job list README."""
    url = str(portal.get("url") or "").strip()
    if not url:
        raise PortalError(f"{portal.get('id')}: falta URL en github_markdown")
    try:
        raw = _open(url, opener=opener)
        text = raw.decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PortalError(f"{portal.get('id')}: error GitHub Markdown ({exc})")

    def _clean_cell(cell_html):
        # Extract first href if present before stripping tags/markdown links
        m_href = re.search(r'href=["\'](https?://[^"\']+)["\']', cell_html, flags=re.IGNORECASE)
        if not m_href:
            m_href = re.search(r'\[[^\]]*\]\((https?://[^)\s]+)\)', cell_html)
        href = m_href.group(1).strip() if m_href else ""
        plain = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', cell_html)
        plain = html_lib.unescape(re.sub(r"<[^>]+>", " ", plain))
        plain = re.sub(r"[*_`↳🔥🎓🛂🇺🇸]+", " ", plain)
        plain = re.sub(r"\s+", " ", plain).strip()
        return plain, href

    out = []
    last_company = ""
    # Strategy A: HTML <tr> rows (used by SimplifyJobs / modern GitHub lists)
    tr_blocks = re.findall(r"<tr[^>]*>(.*?)</tr>", text, flags=re.IGNORECASE | re.DOTALL)
    for tr in tr_blocks:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.IGNORECASE | re.DOTALL)
        if len(tds) < 3:
            continue
        comp_txt, comp_href = _clean_cell(tds[0])
        role_txt, role_href = _clean_cell(tds[1])
        loc_txt, _ = _clean_cell(tds[2])
        link_url = role_href or comp_href
        for td in tds[3:]:
            _, h = _clean_cell(td)
            if h and ("simplify" not in h.lower() or not link_url):
                link_url = h if "simplify.jobs" not in h.lower() else (link_url or h)
        if not comp_txt and last_company:
            comp_txt = last_company
        elif comp_txt:
            last_company = comp_txt
        if not role_txt or not link_url:
            continue
        if role_txt.lower() in ("role", "position", "title") and comp_txt.lower() == "company":
            continue
        out.append({
            "title": role_txt[:140],
            "company": comp_txt[:100] or "GitHub List",
            "url": link_url,
            "location": loc_txt[:120],
            "remote": "remote" in loc_txt.lower() or "remoto" in loc_txt.lower(),
            "posted_date": None,
            "description": f"{comp_txt} - {role_txt} ({loc_txt})".strip(),
            "skills": [],
        })
        if len(out) >= limit * 2:
            break

    # Strategy B: Markdown pipe tables | Company | Role | Location | Link |
    if not out:
        for line in text.splitlines():
            s = line.strip()
            if not s.startswith("|") or s.count("|") < 3:
                continue
            if re.match(r"^\|[\s:\-|]+$", s):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 3:
                continue
            comp_txt, comp_href = _clean_cell(cells[0])
            role_txt, role_href = _clean_cell(cells[1])
            loc_txt, _ = _clean_cell(cells[2])
            if role_txt.lower() in ("role", "position", "title") or comp_txt.lower() in ("company", "empresa"):
                continue
            link_url = role_href or comp_href
            for c in cells[3:]:
                _, h = _clean_cell(c)
                if h:
                    link_url = h
                    break
            if not comp_txt and last_company:
                comp_txt = last_company
            elif comp_txt:
                last_company = comp_txt
            if not role_txt or not link_url:
                continue
            out.append({
                "title": role_txt[:140],
                "company": comp_txt[:100] or "GitHub List",
                "url": link_url,
                "location": loc_txt[:120],
                "remote": "remote" in loc_txt.lower() or "remoto" in loc_txt.lower(),
                "posted_date": None,
                "description": f"{comp_txt} - {role_txt} ({loc_txt})".strip(),
                "skills": [],
            })
            if len(out) >= limit * 2:
                break

    return out[:limit]


def _fetch_hacker_job_dataset(portal, query="", limit=60, opener=None):
    """Fetch structured monthly HN 'Who is Hiring?' JSONL dataset from hacker-job/hacker-job."""
    index_url = str(portal.get("url") or "https://raw.githubusercontent.com/hacker-job/hacker-job/main/data/jobs/index.json").strip()
    base_prefix = index_url.rsplit("/", 1)[0]
    try:
        raw_idx = _open(index_url, opener=opener)
        idx_doc = json.loads(raw_idx.decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PortalError(f"{portal.get('id')}: error hacker-job index ({exc})")

    # Support either index.json ({"months": ["2026-11", ...]}) or direct JSONL payload in tests
    jsonl_text = ""
    if isinstance(idx_doc, dict) and isinstance(idx_doc.get("months"), list) and idx_doc["months"]:
        latest_month = str(idx_doc["months"][0]).strip()
        month_url = f"{base_prefix}/{urllib.parse.quote(latest_month)}.json"
        try:
            raw_month = _open(month_url, opener=opener)
            jsonl_text = raw_month.decode("utf-8", "replace")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise PortalError(f"{portal.get('id')}: error hacker-job mes {latest_month} ({exc})")
    elif isinstance(idx_doc, dict) and idx_doc.get("id"):
        jsonl_text = raw_idx.decode("utf-8", "replace")

    out = []
    for line in jsonl_text.splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            row = json.loads(s)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        company = str(row.get("company") or "").strip()
        roles = [str(r).strip() for r in (row.get("roles") or []) if str(r).strip()]
        text = str(row.get("text") or "").strip()
        title = " / ".join(roles[:2]) if roles else (text.splitlines()[0][:120] if text else "")
        if not title:
            continue
        oid = str(row.get("id") or "").strip()
        m_url = re.search(r"https?://[^\s\)\]>\"']+", text)
        apply_url = m_url.group(0).rstrip(".,;:") if m_url else (
            f"https://news.ycombinator.com/item?id={oid}" if oid else "https://news.ycombinator.com/jobs"
        )
        sal = None
        if row.get("salary_min") or row.get("salary_max"):
            sal = {
                "min": row.get("salary_min"),
                "max": row.get("salary_max"),
                "currency": str(row.get("salary_currency") or "USD"),
            }
        rem_type = str(row.get("remote_type") or "").strip().lower()
        loc = str(row.get("location") or "").strip()
        if not loc and isinstance(row.get("remote_regions"), list) and row["remote_regions"]:
            loc = ", ".join(str(x) for x in row["remote_regions"][:3])
        is_rem = rem_type == "remote" or "remote" in rem_type
        out.append({
            "title": title[:140],
            "company": company if company and company.lower() != "unknown" else "HN Startup",
            "url": apply_url,
            "location": loc,
            "remote": is_rem,
            "workplace": rem_type or ("remote" if is_rem else None),
            "posted_date": normalize_date(row.get("ts")),
            "skills": [str(x).strip() for x in (row.get("tech_stack") or []) if str(x).strip()][:15],
            "salary": sal,
            "description": text[:2500],
        })
        if len(out) >= limit * 2:
            break
    return out[:limit]


def _fetch_telegram_channel(portal, query="", limit=60, opener=None):
    """Fetch job announcements from a public Telegram web preview (`https://t.me/s/<channel>`)."""
    base_url = str(portal.get("url") or "").strip().split("?", 1)[0]
    if not base_url:
        raise PortalError(f"{portal.get('id')}: falta URL en telegram_channel")
    max_pages = max(1, int(portal.get("max_pages") or 3))
    default_comp = str(portal.get("default_company") or "Telegram Channel").strip()
    default_loc = str(portal.get("default_location") or "España (Remoto)").strip()
    is_always_remote = str(portal.get("remote") or "").lower() == "always"

    out = []
    seen_urls = set()
    next_url = base_url
    visited_urls = set()

    for _ in range(max_pages):
        if not next_url or next_url in visited_urls or len(out) >= limit:
            break
        visited_urls.add(next_url)
        try:
            raw = _open(next_url, opener=opener)
            page_html = raw.decode("utf-8", "replace")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if out:
                break
            raise PortalError(f"{portal.get('id')}: error Telegram web ({exc})")

        blocks = page_html.split('<div class="tgme_widget_message_wrap')[1:]
        for blk in reversed(blocks):
            m_txt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blk, re.DOTALL)
            if not m_txt:
                continue
            inner_html = m_txt.group(1)
            links = [
                html_lib.unescape(u).strip()
                for u in re.findall(r'href=["\'](https?://[^"\']+)["\']', inner_html, flags=re.IGNORECASE)
                if "t.me/" not in u.lower()
            ]
            if not links:
                links = [
                    u.strip()
                    for u in re.findall(r'https?://[^\s<>"\'\)]+', inner_html)
                    if "t.me/" not in u.lower()
                ]
            if not links:
                continue
            job_url = links[0]
            if job_url in seen_urls:
                continue

            plain = html_lib.unescape(re.sub(r"<br\s*/?>", " ", inner_html))
            plain = re.sub(r"<[^>]+>", " ", plain)
            plain = re.sub(r"\s+", " ", plain).strip()
            title = re.sub(r"\s*[-–—]\s*https?://\S+\s*$", "", plain).strip()
            title = re.sub(r"https?://\S+", "", title).strip(" -–—|")
            if not title or len(title) < 4:
                continue

            m_dt = re.search(r'<time[^>]+datetime=["\']([^"\']+)["\']', blk, flags=re.IGNORECASE)
            posted = normalize_date(m_dt.group(1)) if m_dt else None

            seen_urls.add(job_url)
            out.append({
                "title": title[:140],
                "company": default_comp,
                "url": job_url,
                "location": default_loc,
                "remote": is_always_remote or ("remot" in plain.lower()),
                "posted_date": posted,
                "description": plain[:2000],
                "skills": [],
            })
            if len(out) >= limit:
                break

        before_ids = [int(m) for m in re.findall(r'\?before=(\d+)', page_html)]
        if before_ids and len(out) < limit:
            next_url = f"{base_url}?before={min(before_ids)}"
        else:
            next_url = ""

    return out[:limit]


def fetch_portal(portal, query="", limit=25, opener=None, runner=None):
    """Return the normalised offers of one portal.

    When `limit` is None or <= 0, uses the portal's `default_limit` (or 500) so
    full-catalog syncs don't get choked at 25 offers.
    """
    effective_limit = int(limit) if (limit is not None and int(limit) > 0) else int(portal.get("default_limit") or 500)
    kind = portal.get("adapter") or portal.get("type", "api")
    if kind == "hn_whoishiring":
        data = _fetch_hn_whoishiring(portal, query, effective_limit, opener=opener)
    elif kind == "github_hiring":
        data = _fetch_github_hiring(portal, query, effective_limit, opener=opener)
    elif kind == "github_markdown":
        data = _fetch_github_markdown(portal, query, effective_limit, opener=opener)
    elif kind == "hacker_job_dataset":
        data = _fetch_hacker_job_dataset(portal, query, effective_limit, opener=opener)
    elif kind == "telegram_channel":
        data = _fetch_telegram_channel(portal, query, effective_limit, opener=opener)
    elif kind == "jobspy":
        data = _fetch_jobspy_optional(portal, query, effective_limit)
    elif kind == "cli":
        data = _fetch_cli(portal, query, effective_limit, runner=runner)
    elif kind == "rss":
        data = _fetch_rss(portal, query, effective_limit, opener=opener)
    elif kind == "ats":
        data = _fetch_ats(portal, effective_limit, runner=runner)
    else:
        data = _fetch_json(portal, query, effective_limit, opener=opener)
    items = _extract_list(data, portal)
    terms = [t for t in re.split(r"\s+", (query or "").lower()) if len(t) > 1]
    # A source that takes the query itself does not need it applied again.
    applies_query = kind in ("cli", "hn_whoishiring", "github_hiring", "jobspy") or "{query}" in (portal.get("url") or "")
    offers = []
    source_items = items[:effective_limit] if applies_query else items
    for item in source_items:
        offer = normalize_job(item, portal)
        if not offer:
            continue
        if not applies_query and not _matches_query(offer, terms):
            continue
        offers.append(offer)
    # Sort newest-first before applying limit so stale feeds don't eclipse fresh postings
    if len(offers) > effective_limit:
        offers.sort(key=lambda o: str(o.get("posted_date") or ""), reverse=True)
    return offers[:effective_limit]


def fetch_all(query="", limit=25, only_enabled=True, path=None, opener=None, runner=None, portals=None):
    """Fetch every enabled portal concurrently. Returns (offers, errors).

    A portal that fails does not stop the run: its error is returned so the
    caller can show which source was down.
    """
    offers = []
    errors = []
    if portals is None:
        portals = load_registry(path)
    selected = [
        p for p in portals
        if not (only_enabled and not p.get("enabled", True))
    ]
    if not selected:
        return offers, errors
    if len(selected) == 1:
        try:
            offers.extend(fetch_portal(selected[0], query=query, limit=limit,
                                       opener=opener, runner=runner))
        except PortalError as exc:
            errors.append(str(exc))
        return offers, errors

    max_workers = min(6, len(selected))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [
            pool.submit(fetch_portal, portal, query=query, limit=limit,
                        opener=opener, runner=runner)
            for portal in selected
        ]
        for fut in futures:
            try:
                offers.extend(fut.result())
            except PortalError as exc:
                errors.append(str(exc))
    return offers, errors


def main(argv=None):
    try:
        from _utf8 import force_utf8_output
    except ImportError:  # package style: `from tools import portal_fetch`
        from tools._utf8 import force_utf8_output
    force_utf8_output()

    argv = list(sys.argv[1:] if argv is None else argv)
    query = ""
    limit = 25
    only_enabled = True
    portal_id = None
    while argv:
        arg = argv.pop(0)
        if arg in ("-q", "--query"):
            query = argv.pop(0)
        elif arg == "--limit":
            limit = int(argv.pop(0))
        elif arg == "--all":
            only_enabled = False
        elif arg == "--portal":
            portal_id = argv.pop(0)
        else:
            print(f"uso: portal_fetch.py [-q consulta] [--limit N] [--all] [--portal id]")
            return 2
    if portal_id:
        try:
            portals = [get_portal(portal_id)]
        except PortalError as exc:
            print(f"aviso: {exc}", file=sys.stderr)
            return 1
        only_enabled = False
    else:
        portals = load_registry()
    offers, errors = fetch_all(query=query, limit=limit, only_enabled=only_enabled, portals=portals)
    for error in errors:
        print(f"aviso: {error}", file=sys.stderr)
    print(json.dumps(offers, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
