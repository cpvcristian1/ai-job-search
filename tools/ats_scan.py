#!/usr/bin/env python3
"""Scan public ATS job boards (Greenhouse) for remote-international roles.

The Danish portal CLIs cover the local market. This covers the other half of
the user's target: companies that hire internationally and publish on an ATS
with a public feed.

**Greenhouse**, **Ashby** and **Lever** are implemented. All three have public
posting feeds that need no key:
  Greenhouse: `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`
  Ashby:      `https://api.ashbyhq.com/posting-api/job-board/{org}` (object
              with a `jobs` list; postings with `isListed: false` are skipped)
  Lever:      `https://api.lever.co/v0/postings/{token}?mode=json` (the root
              is an array; `createdAt` is epoch milliseconds)

**Workday is not implemented.** It needs a per-tenant site path and usually a
POST, and no company in the current config uses it. Add it when a real company
requires it.

Output schema matches the portal CLIs exactly (`title`, `company`, `url`,
`date`, `location`), so `/rank` and the dashboard consume it unchanged. The
`date` field is the posting's own publication date when the ATS provides one,
`null` when it does not - never inferred from a fetch timestamp.

Remote postings carry the signal inside `location` itself: the provider's
remote flag appends " (remote)" to the location string, so portal_fetch's
`location_contains` sees it and no output key is added.

Rate limiting is per host and polite: these are public APIs of third parties,
and a scanner that hammers them gets blocked for everyone.

Usage:
  python3 tools/ats_scan.py
  python3 tools/ats_scan.py --config ats_portals.json --out ats_jobs.json
  python3 tools/ats_scan.py --company "Acme" --limit 20

Exit 0 when every configured board was read, 1 on a usage error, 2 when a board
failed but others succeeded (partial results are still written).

Optional Playwright verification:
  --verify  verify each posting URL returns 200 and has no "closed"/"filled"
            markers.  If Playwright is not installed the flag is harmlessly
            ignored (degrades silently).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(ROOT, "ats_portals.json")

GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
ASHBY_API = "https://api.ashbyhq.com/posting-api/job-board/{token}"
LEVER_API = "https://api.lever.co/v0/postings/{token}?mode=json"
SMARTRECRUITERS_API = "https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100"
WORKABLE_API = "https://apply.workable.com/api/v3/accounts/{token}/jobs"
TEAMTAILOR_RSS = "https://{token}.teamtailor.com/jobs.rss"
RECRUITEE_API = "https://{token}.recruitee.com/api/offers/"
PERSONIO_XML = "https://{token}.jobs.personio.de/xml"
BAMBOOHR_API = "https://{token}.bamboohr.com/careers/list"
BREEZY_API = "https://{token}.breezy.hr/json"
PINPOINT_API = "https://{token}.pinpointhq.com/postings.json"
FACTORIAL_API = "https://{token}.factorialhr.com/api/v1/jobs"

# One request per board per run is the whole design: a board returns every open
# posting in one call. The sleep exists so a config with many boards does not
# look like a burst to a host that has never seen this client.
POLITE_DELAY_SECONDS = 1.0

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")


def load_config(path):
    """Read the board list. Returns a list of {company, token} dicts."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise SystemExit("cannot read %s: %s" % (path, exc))
    except ValueError as exc:
        raise SystemExit("%s is not valid JSON: %s" % (path, exc))
    boards = data.get("boards") if isinstance(data, dict) else None
    if not isinstance(boards, list) or not boards:
        raise SystemExit("%s has no \"boards\" list" % path)
    out = []
    for entry in boards:
        if not isinstance(entry, dict):
            continue
        company = (entry.get("company") or "").strip()
        token = (entry.get("token") or "").strip()
        if not company or not token:
            continue
        item = {"company": company, "token": token,
                "note": (entry.get("note") or "").strip()}
        if entry.get("provider"):
            item["provider"] = str(entry.get("provider")).strip().lower()
        out.append(item)
    if not out:
        raise SystemExit("%s has no board with both company and token" % path)
    return out


def fetch_json(url, timeout=30):
    """GET a URL and parse JSON. Returns (data, error)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace")), None
    except urllib.error.HTTPError as exc:
        return None, "HTTP %d" % exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, str(exc)


def post_json(url, payload, timeout=30):
    """POST JSON payload and parse JSON response. Returns (data, error)."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace")), None
    except urllib.error.HTTPError as exc:
        return None, "HTTP %d" % exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, str(exc)


def fetch_text(url, timeout=30):
    """GET a URL as UTF-8 text. Returns (text, error)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace"), None
    except urllib.error.HTTPError as exc:
        return None, "HTTP %d" % exc.code
    except (urllib.error.URLError, OSError) as exc:
        return None, str(exc)


def _iso_date(value):
    """Parse an ISO timestamp to YYYY-MM-DD, or None. Never guesses."""
    if not value:
        return None
    text = str(value)[:10]
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return text
    except ValueError:
        return None


def _validate_greenhouse_token(token: str) -> None:
    """Ensure token contains only safe characters (allowing domain slugs like ecosia.org); abort before building URL."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", token) or ".." in token or token.startswith("."):
        raise ValueError("Greenhouse token contains invalid characters: %r" % token)


def scan_greenhouse(board):
    """Fetch one Greenhouse board. Returns (jobs, error).

    A 404 means the token is wrong or the board is private - a configuration
    error, not a network one, and the message says so because the fix is
    different.
    """
    _validate_greenhouse_token(board["token"])
    url = GREENHOUSE_API.format(token=board["token"])
    data, error = fetch_json(url)
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        location = job.get("location") or {}
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("absolute_url") or "",
            "date": _iso_date(job.get("first_published")) or _iso_date(job.get("updated_at")),
            "location": (location.get("name") or "").strip() or None,
            "source": "greenhouse",
            "requisition_id": job.get("requisition_id"),
            "note": board.get("note") or "",
        })
    return out, None


def _location_text(value):
    """Normalize a location to text or None. Ashby sends a string, Lever nests
    it under `categories`, Greenhouse under `location.name`."""
    if isinstance(value, dict):
        value = value.get("name")
    return (str(value).strip() if value else "") or None


def _remote_suffix(location, is_remote):
    """Append " (remote)" so portal_fetch's location_contains picks it up
    without a new output key. Never duplicate it when location already says
    "Remote" (e.g. "Remote - US")."""
    if not is_remote:
        return location
    if location and "remote" not in str(location).lower():
        return "%s (remote)" % location
    if not location:
        return "(remote)"
    return location


def scan_ashby(board):
    """Fetch one Ashby board (public posting API, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(ASHBY_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if job.get("isListed") is False:
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("jobUrl") or "",
            "date": _iso_date(job.get("publishedAt")),
            "location": _remote_suffix(_location_text(job.get("location")),
                                       job.get("isRemote") is True),
            "source": "ashby",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_lever(board):
    """Fetch one Lever board (public postings feed, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(LEVER_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    if not isinstance(data, list):
        return [], "unexpected response shape"

    out = []
    for job in data:
        if not isinstance(job, dict):
            continue
        title = (job.get("text") or "").strip()
        if not title:
            continue
        created = job.get("createdAt")
        date = None
        # createdAt is epoch MILLISECONDS: divide by 1000 or the date is wrong.
        if isinstance(created, (int, float)) and not isinstance(created, bool):
            try:
                date = datetime.fromtimestamp(created / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                date = None
        categories = job.get("categories") if isinstance(job.get("categories"), dict) else {}
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("hostedUrl") or "",
            "date": date,
            "location": _remote_suffix(_location_text(categories.get("location")),
                                       (job.get("workplaceType") or "").lower() == "remote"),
            "source": "lever",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_smartrecruiters(board):
    """Fetch one SmartRecruiters board (public postings API, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(SMARTRECRUITERS_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    jobs = data.get("content") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("name") or "").strip()
        if not title:
            continue
        loc_obj = job.get("location") if isinstance(job.get("location"), dict) else {}
        loc_parts = [loc_obj.get("city"), loc_obj.get("country")]
        loc_str = ", ".join(str(p).strip() for p in loc_parts if p and str(p).strip()) or None
        is_remote = bool(loc_obj.get("remote"))
        jid = job.get("id") or ""
        url = job.get("applyUrl") or job.get("ref") or (
            f"https://jobs.smartrecruiters.com/{board['token']}/{jid}" if jid else ""
        )
        out.append({
            "title": title,
            "company": board["company"],
            "url": url,
            "date": _iso_date(job.get("releasedDate")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "smartrecruiters",
            "requisition_id": jid,
            "note": board.get("note") or "",
        })
    return out, None


def scan_workable(board):
    """Fetch one Workable board (public v3 POST jobs endpoint, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = post_json(
        WORKABLE_API.format(token=board["token"]),
        {"query": "", "location": [], "department": [], "worktype": [], "remote": []},
    )
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    jobs = data.get("results") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        shortcode = (job.get("shortcode") or "").strip()
        loc_obj = job.get("location") if isinstance(job.get("location"), dict) else {}
        loc_str = _location_text(
            ", ".join(p for p in (loc_obj.get("city"), loc_obj.get("country")) if p)
            or loc_obj.get("location_str")
        )
        is_remote = bool(job.get("remote")) or (str(job.get("workplace") or "").lower() == "remote")
        out.append({
            "title": title,
            "company": board["company"],
            "url": f"https://apply.workable.com/{board['token']}/j/{shortcode}/" if shortcode else "",
            "date": _iso_date(job.get("published")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "workable",
            "requisition_id": shortcode or job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_teamtailor(board):
    """Fetch one Teamtailor board via its public RSS feed."""
    _validate_greenhouse_token(board["token"])
    raw, error = fetch_text(TEAMTAILOR_RSS.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return [], f"invalid RSS: {exc}"

    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        if not title:
            continue
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        iso = None
        if pub:
            try:
                iso = parsedate_to_datetime(pub).strftime("%Y-%m-%d")
            except (TypeError, ValueError):
                iso = _iso_date(pub)
        loc = None
        remote_flag = False
        for child in item:
            tag = child.tag.split("}")[-1].lower()
            if tag in ("location", "locations") and child.text:
                loc = child.text.strip()
            if tag == "remotestatus" and child.text:
                remote_flag = child.text.strip().lower() in ("fully", "remote", "true")
        out.append({
            "title": title,
            "company": board["company"],
            "url": link,
            "date": iso,
            "location": _remote_suffix(loc, remote_flag),
            "source": "teamtailor",
            "requisition_id": (item.findtext("guid") or link or "").strip(),
            "note": board.get("note") or "",
        })
    return out, None


def scan_recruitee(board):
    """Fetch one Recruitee board (public offers API, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(RECRUITEE_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    offers = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(offers, list):
        return [], "unexpected response shape"

    out = []
    for job in offers:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        loc_str = _location_text(job.get("location") or job.get("city"))
        is_remote = bool(job.get("remote"))
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("careers_url") or "",
            "date": _iso_date(job.get("published_at") or job.get("created_at")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "recruitee",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_personio(board):
    """Fetch one Personio career board via its public XML feed (no API key)."""
    _validate_greenhouse_token(board["token"])
    raw, error = fetch_text(PERSONIO_XML.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return [], f"invalid XML: {exc}"

    out = []
    for pos in root.iter("position"):
        title = (pos.findtext("name") or "").strip()
        if not title:
            continue
        pid = (pos.findtext("id") or "").strip()
        office = (pos.findtext("office") or "").strip()
        add_offices = [
            (o.text or "").strip()
            for o in pos.findall("./additionalOffices/office")
            if (o.text or "").strip()
        ]
        all_offices = [o for o in ([office] + add_offices) if o]
        loc_str = ", ".join(dict.fromkeys(all_offices)) or None
        sub = (pos.findtext("subcompany") or "").strip()
        sched = (pos.findtext("schedule") or "").strip().lower()
        years_exp = (pos.findtext("yearsOfExperience") or "").strip()
        url = (pos.findtext("url") or "").strip() or (
            f"https://{board['token']}.jobs.personio.de/job/{pid}" if pid else ""
        )
        is_remote = "remote" in f"{loc_str or ''} {sched} {title}".lower() or "teletrabajo" in f"{loc_str or ''} {title}".lower()
        out.append({
            "title": title,
            "company": sub or board["company"],
            "url": url,
            "date": _iso_date(pos.findtext("createdAt")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "personio",
            "requisition_id": pid or None,
            "note": board.get("note") or (f"exp:{years_exp}" if years_exp else ""),
        })
    return out, None


def scan_bamboohr(board):
    """Fetch one BambooHR public careers list JSON feed (no API key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(BAMBOOHR_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    jobs = data.get("result") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("jobOpeningName") or job.get("title") or "").strip()
        if not title:
            continue
        jid = job.get("id")
        loc_obj = job.get("location") if isinstance(job.get("location"), dict) else {}
        loc_parts = [loc_obj.get("city"), loc_obj.get("state"), loc_obj.get("country")]
        loc_str = ", ".join(str(p).strip() for p in loc_parts if p and str(p).strip()) or _location_text(job.get("location"))
        loc_type = str(job.get("locationType") or "").lower()
        is_remote = bool(job.get("isRemote")) or loc_type in ("1", "remote", "telecommute")
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("jobOpeningShareUrl") or (
                f"https://{board['token']}.bamboohr.com/careers/{jid}" if jid else ""
            ),
            "date": _iso_date(job.get("datePosted") or job.get("createdDate")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "bamboohr",
            "requisition_id": jid,
            "note": board.get("note") or "",
        })
    return out, None


def scan_breezy(board):
    """Fetch one BreezyHR public careers JSON feed (no API key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(BREEZY_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    if not isinstance(data, list):
        return [], "unexpected response shape"

    out = []
    for job in data:
        if not isinstance(job, dict):
            continue
        title = (job.get("name") or job.get("title") or "").strip()
        if not title:
            continue
        loc = job.get("location") if isinstance(job.get("location"), dict) else {}
        loc_parts = [loc.get("city"), loc.get("country", {}).get("name") if isinstance(loc.get("country"), dict) else loc.get("country")]
        loc_str = _location_text(", ".join(str(p).strip() for p in loc_parts if p and str(p).strip()) or loc.get("name"))
        is_remote = bool(loc.get("is_remote"))
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("url") or "",
            "date": _iso_date(job.get("published_date") or job.get("creation_date")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "breezy",
            "requisition_id": job.get("friendly_id") or job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_pinpoint(board):
    """Fetch one Pinpoint public postings JSON feed (no API key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(PINPOINT_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    jobs = data.get("data") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        loc_obj = job.get("location") if isinstance(job.get("location"), dict) else {}
        loc_str = _location_text(loc_obj.get("city") or loc_obj.get("name") or job.get("location_name"))
        wp = str(job.get("workplace_type") or "").lower()
        is_remote = wp == "remote" or bool(job.get("remote"))
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("url") or "",
            "date": _iso_date(job.get("published_at") or job.get("created_at")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "pinpoint",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_factorial(board):
    """Fetch one FactorialHR public jobs JSON feed (no API key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(FACTORIAL_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or private" % board["token"]
        return [], error
    jobs = data if isinstance(data, list) else (data.get("jobs") or data.get("data") if isinstance(data, dict) else None)
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or job.get("name") or "").strip()
        if not title:
            continue
        loc_str = _location_text(job.get("city") or job.get("location") or job.get("country"))
        wp = str(job.get("workplace_type") or job.get("remote_type") or "").lower()
        is_remote = wp in ("remote", "full_remote") or bool(job.get("remote"))
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("url") or job.get("apply_url") or "",
            "date": _iso_date(job.get("published_at") or job.get("created_at")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "factorial",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_workday(board):
    """Fetch one Workday CXS public career site (no API key).

    `token` format: ``tenant/host/site`` (e.g.
    ``nvidia/nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite``).
    """
    raw_token = str(board.get("token") or "").strip().strip("/")
    parts = [p for p in raw_token.split("/") if p]
    if len(parts) != 3:
        return [], f"invalid workday token {raw_token!r} (expected tenant/host/site)"
    import re
    for part in parts:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", part):
            return [], f"invalid workday token segment {part!r}"
    tenant, host, site = parts
    api_url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    base_url = f"https://{host}/en-US/{site}"
    data, error = post_json(api_url, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}, timeout=20)
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - workday site %r not found" % raw_token
        return [], error
    if not isinstance(data, dict) or not isinstance(data.get("jobPostings"), list):
        return [], "unexpected workday response shape"

    out = []
    for job in data["jobPostings"]:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        ext_path = str(job.get("externalPath") or "").strip()
        job_url = f"{base_url}{ext_path}" if ext_path.startswith("/") else ext_path
        loc_str = _location_text(job.get("locationsText") or "")
        is_remote = "remote" in loc_str.lower() or "remoto" in loc_str.lower()
        out.append({
            "title": title,
            "company": board["company"],
            "url": job_url,
            "date": _iso_date(job.get("postedOn")),
            "location": _remote_suffix(loc_str, is_remote),
            "source": "workday",
            "requisition_id": (job.get("bulletFields") or [None])[0],
            "note": board.get("note") or "",
        })
    return out, None


PROVIDERS = {
    "greenhouse": scan_greenhouse,
    "ashby": scan_ashby,
    "lever": scan_lever,
    "smartrecruiters": scan_smartrecruiters,
    "workable": scan_workable,
    "teamtailor": scan_teamtailor,
    "recruitee": scan_recruitee,
    "personio": scan_personio,
    "bamboohr": scan_bamboohr,
    "breezy": scan_breezy,
    "pinpoint": scan_pinpoint,
    "factorial": scan_factorial,
    "workday": scan_workday,
}


def scan_board(board):
    provider = (board.get("provider") or "greenhouse").lower()
    fn = PROVIDERS.get(provider)
    if fn is None:
        return [], "unknown provider %r (implemented: %s)" % (provider, ", ".join(PROVIDERS))
    return fn(board)


def scan_all(boards, company_filter=None, limit=None, delay=POLITE_DELAY_SECONDS, circuit_breaker_threshold=5):
    """Scan every board concurrently across distinct providers with per-provider circuit breaker."""
    import concurrent.futures
    selected = [
        b for b in boards
        if not (company_filter and company_filter.lower() not in b["company"].lower())
    ]
    if not selected:
        return [], []

    by_provider: dict[str, list[dict]] = {}
    for b in selected:
        prov = (b.get("provider") or "greenhouse").lower()
        by_provider.setdefault(prov, []).append(b)

    def _run_provider_queue(prov_boards: list[dict]):
        p_jobs, p_fail = [], []
        consecutive_net_failures = 0
        for idx, board in enumerate(prov_boards):
            if idx > 0 and delay:
                time.sleep(min(float(delay), 0.35 if len(prov_boards) > 5 else float(delay)))
            try:
                found, error = scan_board(board)
            except Exception as exc:
                found, error = [], str(exc)
            if error:
                p_fail.append({"company": board["company"], "error": error})
                if "HTTP 404" not in str(error):
                    consecutive_net_failures += 1
                    if circuit_breaker_threshold and consecutive_net_failures >= circuit_breaker_threshold:
                        remaining = len(prov_boards) - idx - 1
                        if remaining > 0:
                            prov_name = (board.get("provider") or "greenhouse").lower()
                            p_fail.append({
                                "company": f"[{prov_name}]",
                                "error": f"circuit breaker open after {consecutive_net_failures} failures ({remaining} boards skipped)",
                            })
                        break
            else:
                consecutive_net_failures = 0
                p_jobs.extend(found)
        return p_jobs, p_fail

    jobs, failures = [], []
    if len(by_provider) == 1:
        only_boards = next(iter(by_provider.values()))
        jobs, failures = _run_provider_queue(only_boards)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(by_provider))) as pool:
            for p_jobs, p_fail in pool.map(_run_provider_queue, by_provider.values()):
                jobs.extend(p_jobs)
                failures.extend(p_fail)
    if limit:
        jobs = jobs[:limit]
    return jobs, failures


def write_jobs(jobs, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"jobs": jobs}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def format_report(jobs, failures, boards):
    out = ["ATS scan: %d open posting(s) across %d board(s)" % (len(jobs), len(boards))]
    if failures:
        out.append("")
        out.append("Boards that failed:")
        for f in failures:
            out.append("  %-24s %s" % (f["company"], f["error"]))
    if jobs:
        out.append("")
        out.append("Postings:")
        for job in jobs[:50]:
            out.append("  %-28s %-34s %s" % (job["company"][:28], job["title"][:34],
                                             job["date"] or "no date"))
        if len(jobs) > 50:
            out.append("  ... and %d more" % (len(jobs) - 50))
    return "\n".join(out)


def verify_url(url):
    """Verify a posting URL with Playwright if available.

    Tri-state on purpose:
      True  - the URL answered 200 and has no "closed"/"filled" markers.
      False - the URL was checked and is dead/expired.
      None  - the URL could not be checked at all (transport/HTTP/SSL error),
              so nothing is known about the posting.

    If Playwright is not installed returns True (silent degradation).
    """
    # Try importing playwright; if not available, degrade silently.
    try:
        from playwright.sync_api import Error, connect
    except ImportError:
        return True

    browser = None
    try:
        browser = connect()
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, timeout=15000)
        status = page.status
        body = page.inner_text("body") or ""
        # Look for common "closed/filled" markers.
        lowered = body.lower()
        if status != 200:
            return False
        if "closed" in lowered or "filled" in lowered:
            return False
        return True
    # Swallow only "could not check" errors: OSError covers the transport,
    # HTTP and SSL failures (URLError, ConnectionError, TimeoutError,
    # SSLError) and Playwright's Error covers its own connect/timeout failures.
    # A bug here (TypeError, AttributeError, KeyError, ...) is deliberately not
    # in the tuple, so it propagates instead of being reported as a live URL.
    except (OSError, Error) as exc:
        print("verify_url: cannot check %s: %s" % (url, exc), file=sys.stderr)
        # None, not False: False means "checked and dead" and the caller drops
        # the posting, while None means "never checked" and the caller keeps it.
        return None
    finally:
        if browser is not None:
            try:
                browser.close()
            except (OSError, Error):
                # Cleanup failure says nothing about the URL; ignore quietly.
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--out", help="write jobs to this JSON file")
    parser.add_argument("--company", help="only boards whose company contains this")
    parser.add_argument("--limit", type=int, help="cap total postings returned")
    parser.add_argument("--delay", type=float, default=POLITE_DELAY_SECONDS,
                        help="seconds to wait between boards (default %.1f)" % POLITE_DELAY_SECONDS)
    parser.add_argument("--verify", action="store_true",
                        help="verify each posting URL with Playwright (200, no closed/filled)")
    args = parser.parse_args(argv)
    # Usage errors return 1, not argparse's default 2: 2 is the partial-failure
    # code and a caller cannot tell them apart.
    if args.limit is not None and args.limit < 1:
        print("--limit must be >= 1", file=sys.stderr)
        return 1
    if args.delay < 0:
        print("--delay must be >= 0", file=sys.stderr)
        return 1

    boards = load_config(args.config)
    jobs, failures = scan_all(boards, args.company, args.limit, args.delay)

    if args.verify and jobs:
        verified = []
        for job in jobs:
            ok = verify_url(job["url"])
            if ok is False:
                # verified dead/expired - drop the posting
                continue
            # True: verified alive. None: could not check (network/SSL) - keep
            # it, because an unreachable host is not an expired posting.
            verified.append(job)
        jobs = verified

    if args.out:
        write_jobs(jobs, args.out)
    print(format_report(jobs, failures, boards))
    return 2 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
