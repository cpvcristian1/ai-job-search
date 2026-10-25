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

import json
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "portals.json"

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


def _first(job, names):
    for name in names:
        if not name:
            continue
        value = job.get(name)
        if value not in (None, "", [], {}):
            return value
    return None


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


def normalize_skills(value):
    """Skills as a list of strings, whatever shape the source used."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, str):
        parts = re.split(r"[,;|]", value)
        return [p.strip() for p in parts if p.strip()]
    if isinstance(value, dict):
        value = list(value.keys())
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if isinstance(item, dict):
                item = item.get("name") or item.get("title") or item.get("skill")
            if item is None:
                continue
            text = str(item).strip()
            if text:
                out.append(text)
        return out
    return [str(value).strip()]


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
        location = job.get("location")
        if isinstance(location, dict):
            location = location.get("name")
        return wanted in str(location or "").lower()
    field = portal.get("remote_field")
    value = job.get(field) if field else None
    if isinstance(value, str):
        wanted = (portal.get("remote_value") or "remote").lower()
        return wanted in value.lower()
    if value is None:
        # No flag. A place on the posting means it is not a remote role;
        # nothing at all means the board did not say.
        location = job.get("location")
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
            # No mapping for this field: a source that already uses our
            # name is used as-is.
            return job.get(key)
        if source not in job:
            # A few sources name the same thing differently; try the
            # canonical name as a fallback before giving up.
            return job.get(key)
        return job.get(source)

    title = pick("title")
    if not title:
        return None
    location = pick("location")
    if isinstance(location, (list, tuple)):
        location = ", ".join(str(x) for x in location if x)
    company = pick("company")
    return {
        "source": portal.get("id"),
        "id": str(job.get("id") or job.get("slug") or job.get("guid") or title)[:120],
        "title": fix_mojibake(str(title).strip()),
        "company": fix_mojibake(str(company).strip()) if company else None,
        "url": (str(pick("url")).strip() if pick("url") else None),
        "location": (fix_mojibake(str(location).strip()) if location else None),
        "remote": _is_remote(portal, job),
        "posted_date": normalize_date(pick("posted_date")),
        "skills": normalize_skills(pick("skills")),
    }


# ------------------------------------------------------------------ fetchers


def _open(url, opener=None, timeout=DEFAULT_TIMEOUT):
    if opener is not None:
        return opener(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, */*"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _fetch_json(portal, query, limit, opener=None):
    url = portal.get("url", "")
    if "{query}" in url:
        url = url.replace("{query}", urllib.parse.quote_plus(query or ""))
    if "{limit}" in url:
        url = url.replace("{limit}", str(limit))
    try:
        body = _open(url, opener=opener)
    except (urllib.error.URLError, OSError) as exc:
        raise PortalError(f"{portal.get('id')}: no se pudo leer {url} ({exc})")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise PortalError(f"{portal.get('id')}: respuesta no JSON ({exc})")
    return data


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
        command = command.replace("{out_file}", str(out_file))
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
            if result.returncode != 0:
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


def fetch_portal(portal, query="", limit=25, opener=None, runner=None):
    """Return the normalised offers of one portal.

    `opener` (a callable url -> bytes) and `runner` (argv -> stdout) exist
    so the tests can run the whole path without the network.
    """
    kind = portal.get("type", "api")
    if kind == "cli":
        data = _fetch_cli(portal, query, limit, runner=runner)
    elif kind == "rss":
        data = _fetch_rss(portal, query, limit, opener=opener)
    elif kind == "ats":
        data = _fetch_ats(portal, limit, runner=runner)
    else:
        data = _fetch_json(portal, query, limit, opener=opener)
    items = _extract_list(data, portal)
    terms = [t for t in re.split(r"\s+", (query or "").lower()) if len(t) > 1]
    # A source that takes the query itself does not need it applied again.
    applies_query = kind in ("cli",) or "{query}" in (portal.get("url") or "")
    offers = []
    for item in items[: limit * 3 if not applies_query else limit]:
        offer = normalize_job(item, portal)
        if not offer:
            continue
        if not applies_query and not _matches_query(offer, terms):
            continue
        offers.append(offer)
        if len(offers) >= limit:
            break
    return offers


def fetch_all(query="", limit=25, only_enabled=True, path=None, opener=None, runner=None, portals=None):
    """Fetch every enabled portal. Returns (offers, errors).

    A portal that fails does not stop the run: its error is returned so the
    caller can show which source was down.
    """
    offers = []
    errors = []
    if portals is None:
        portals = load_registry(path)
    for portal in portals:
        if only_enabled and not portal.get("enabled", True):
            continue
        try:
            offers.extend(fetch_portal(portal, query=query, limit=limit,
                                       opener=opener, runner=runner))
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
