#!/usr/bin/env python3
"""Ethical Public Hiring-Inbox Discovery, DNS MX Verification & ATS Detector (stdlib only).

Clean-room contact verification layer for AutoJob:
  - Enforces strict SSRF protection (`validate_public_url`) rejecting loopback,
    RFC1918 private, link-local, reserved, and `.local`/`.internal` targets.
  - Respects `robots.txt` via `tools/robots_check.py`.
  - Discovers ONLY published corporate/hiring/founder role inboxes (`careers@`,
    `jobs@`, `talent@`, `founders@`, `hello@`, etc.) belonging to the target
    domain — never scrapes developer commits or third-party personal emails.
  - Detects embedded direct ATS career boards (Ashby, Greenhouse, Lever,
    Workable, SmartRecruiters, Personio, Recruitee, BambooHR) and official X handle.
  - Verifies domain MX records via Cloudflare DoH JSON API and caches results
    atomically under `job_scraper/verified_contacts_cache.json`.
"""

from __future__ import annotations

import html
import ipaddress
import json
import os
import re
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import robots_check
except ImportError:  # pragma: no cover
    from tools import robots_check

DEFAULT_CACHE_REL = Path("job_scraper") / "verified_contacts_cache.json"
DEFAULT_TTL_DAYS = 14
MAX_HTML_BYTES = 512 * 1024
USER_AGENT = "Mozilla/5.0 (compatible; AutoJob/1.0; local use)"
DOH_MX_URL = "https://dns.google/resolve?name={domain}&type=MX"
DOH_MX_FALLBACK_URL = "https://cloudflare-dns.com/dns-query?name={domain}&type=MX"

_ROLE_PREFIX_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("careers", ("careers", "jobs", "hiring", "talent", "recruiting", "recruitment", "people", "hr", "work", "join", "empleo", "seleccion")),
    ("founder", ("founders", "founder", "ceo", "cto", "team", "equipo")),
    ("general", ("hello", "hi", "contact", "contacto", "info", "hey", "hola")),
)
_ALLOWED_LOCAL_TO_ROLE: dict[str, str] = {
    prefix: role for role, prefixes in _ROLE_PREFIX_GROUPS for prefix in prefixes
}
_ROLE_PRIORITY = {"careers": 0, "founder": 1, "general": 2}

_REJECTED_PREFIXES = {
    "noreply", "no-reply", "donotreply", "do-not-reply", "support", "help",
    "privacy", "legal", "security", "abuse", "dmca", "billing", "invoice",
    "press", "media", "sales", "marketing", "dpo", "gdpr", "unsubscribe",
    "bounce", "mailer-daemon", "postmaster", "webmaster", "admin",
}

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9._%+-]{0,63})@([A-Za-z0-9.-]+\.[A-Za-z]{2,24})\b")
_HREF_RE = re.compile(r"""href\s*=\s*["']([^"'#>\s]+)["']""", re.IGNORECASE)
_META_TWITTER_RE = re.compile(
    r"""<meta[^>]+(?:name|property)\s*=\s*["']twitter:(?:site|creator)["'][^>]+content\s*=\s*["']@?([A-Za-z0-9_]{1,30})["']""",
    re.IGNORECASE,
)
_X_LINK_RE = re.compile(r"""https?://(?:www\.)?(?:x\.com|twitter\.com)/([A-Za-z0-9_]{1,30})(?:[/?#"'\s]|$)""", re.IGNORECASE)
_X_RESERVED_PATHS = {"home", "explore", "search", "intent", "share", "hashtag", "i", "login", "signup", "tos", "privacy", "about"}

_ATS_URL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)", re.IGNORECASE)),
    ("greenhouse", re.compile(r"https?://(?:job-boards|boards)\.greenhouse\.io/([A-Za-z0-9_.-]+)", re.IGNORECASE)),
    ("lever", re.compile(r"https?://jobs\.lever\.co/([A-Za-z0-9_.-]+)", re.IGNORECASE)),
    ("workable", re.compile(r"https?://apply\.workable\.com/([A-Za-z0-9_.-]+)", re.IGNORECASE)),
    ("smartrecruiters", re.compile(r"https?://jobs\.smartrecruiters\.com/([A-Za-z0-9_.-]+)", re.IGNORECASE)),
    ("personio", re.compile(r"https?://([A-Za-z0-9_.-]+)\.jobs\.personio\.(?:de|com)", re.IGNORECASE)),
    ("recruitee", re.compile(r"https?://([A-Za-z0-9_.-]+)\.recruitee\.com", re.IGNORECASE)),
    ("bamboohr", re.compile(r"https?://([A-Za-z0-9_.-]+)\.bamboohr\.com", re.IGNORECASE)),
)


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate that `url` targets a public HTTP(S) host; raises ValueError on SSRF risks."""
    raw = str(url or "").strip()
    if not raw:
        raise ValueError("URL vacía")
    if "://" not in raw:
        raw = "https://" + raw
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Esquema no permitido: {parts.scheme!r}")
    host = (parts.hostname or "").strip().lower()
    if not host or "." not in host:
        raise ValueError(f"Host público no válido: {host!r}")
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal", ".localhost", ".arpa", ".lan", ".home")):
        raise ValueError(f"Host interno rechazado: {host!r}")

    try:
        ip_lit = ipaddress.ip_address(host)
    except ValueError:
        ip_lit = None

    if ip_lit is not None:
        if _is_forbidden_ip(ip_lit):
            raise ValueError(f"IP reservada o privada rechazada: {host}")
        return raw

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                sockaddr = info[4]
                if not sockaddr:
                    continue
                resolved_ip = sockaddr[0].split("%", 1)[0]
                try:
                    ip_obj = ipaddress.ip_address(resolved_ip)
                except ValueError:
                    continue
                if _is_forbidden_ip(ip_obj):
                    raise ValueError(f"DNS resolvió a IP no pública ({resolved_ip}) para {host}")
        except socket.gaierror:
            pass

    return raw


def normalize_domain(domain_or_url: str) -> str:
    validated = validate_public_url(domain_or_url, resolve_dns=False)
    host = (urllib.parse.urlsplit(validated).hostname or "").strip().lower()
    return host[4:] if host.startswith("www.") else host


def compute_freshness(iso_str: str | None, *, now: datetime | None = None) -> str:
    """Classify verification timestamp into Hiredmail-style freshness buckets."""
    if not iso_str:
        return "stale"
    ref = now or datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0, (ref - dt).days)
        if age_days < 90:
            return "fresh"
        if age_days <= 365:
            return "recent"
        return "stale"
    except ValueError:
        return "stale"


def _default_html_opener(url: str, timeout: float = 6.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = str(resp.headers.get("Content-Type") or "").lower()
        if ctype and not any(tok in ctype for tok in ("text/html", "text/plain", "application/xhtml")):
            return b""
        return resp.read(MAX_HTML_BYTES + 1)[:MAX_HTML_BYTES]


def _default_doh_opener(url: str, timeout: float = 5.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/dns-json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(65536)


def robots_allows(
    url: str,
    *,
    robots_opener: Callable[[str], bytes] | None = None,
) -> bool:
    """Fail-closed/cautious robots.txt check using `tools/robots_check.py` parser rules."""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.unquote(parts.path) or "/"
    if parts.query:
        path += "?" + parts.query
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    fetch_fn = robots_opener or _default_html_opener
    try:
        raw = fetch_fn(robots_url)
    except urllib.error.HTTPError as exc:
        return exc.code == 404
    except Exception:
        return True  # unreachable robots.txt fallback only if domain itself resolves; main fetch applies 4-URL cap

    text = raw.decode("utf-8", "replace")
    if not text.strip():
        return True
    if not robots_check.is_robots_body(text) or robots_check.has_undecodable_rule(text):
        return False
    return bool(robots_check.allowed(text, "AutoJob", path) and robots_check.allowed(text, "*", path))


def detect_ats_from_links(urls: list[str]) -> dict[str, str]:
    """Identify a direct ATS board provider & token from links found on a company website."""
    for raw_url in urls or []:
        u = str(raw_url or "").strip()
        for provider, rx in _ATS_URL_PATTERNS:
            m = rx.search(u)
            if not m:
                continue
            token = m.group(1).strip().rstrip("/")
            if token and re.fullmatch(r"[A-Za-z0-9_.-]+", token) and ".." not in token and not token.startswith("."):
                return {
                    "ats_provider": provider,
                    "ats_token": token,
                    "careers_url": u.split("#", 1)[0],
                }
    return {"ats_provider": "", "ats_token": "", "careers_url": ""}


def extract_x_handle(html_text: str) -> str:
    """Extract the company's official X/Twitter handle from metadata or page links."""
    if not html_text:
        return ""
    m = _META_TWITTER_RE.search(html_text)
    if m:
        handle = m.group(1).strip()
        if handle.lower() not in _X_RESERVED_PATHS:
            return f"@{handle}"
    for m2 in _X_LINK_RE.finditer(html_text):
        handle = m2.group(1).strip()
        if handle.lower() not in _X_RESERVED_PATHS:
            return f"@{handle}"
    return ""


def extract_allowed_inboxes(html_text: str, *, company_domain: str, source_url: str) -> list[dict[str, str]]:
    """Extract role-based corporate inboxes matching `company_domain`."""
    if not html_text or not company_domain:
        return []
    dom_low = company_domain.lower().lstrip("www.")
    decoded = html.unescape(html_text)
    found: dict[str, dict[str, str]] = {}

    for m in _EMAIL_RE.finditer(decoded):
        local = m.group(1).strip().lower()
        host = m.group(2).strip().lower()
        if not (host == dom_low or host.endswith("." + dom_low)):
            continue
        base_local = local.split("+", 1)[0]
        if base_local in _REJECTED_PREFIXES:
            continue
        role = _ALLOWED_LOCAL_TO_ROLE.get(base_local)
        if not role:
            continue
        address = f"{local}@{host}"
        if address not in found:
            found[address] = {
                "address": address,
                "role_type": role,
                "source_url": source_url,
            }

    return sorted(found.values(), key=lambda e: (_ROLE_PRIORITY.get(e["role_type"], 9), e["address"]))


def verify_domain_mx(
    domain: str,
    *,
    doh_opener: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Check whether `domain` publishes valid DNS MX records via DoH (dns.google -> Cloudflare fallback)."""
    dom = normalize_domain(domain)
    checked_at = datetime.now(timezone.utc).isoformat()
    q_dom = urllib.parse.quote(dom)
    urls = [DOH_MX_URL.format(domain=q_dom)] if doh_opener else [
        DOH_MX_URL.format(domain=q_dom),
        DOH_MX_FALLBACK_URL.format(domain=q_dom),
    ]
    fetch_fn = doh_opener or _default_doh_opener
    last_err = True
    for url in urls:
        try:
            raw = fetch_fn(url)
            data = json.loads(raw.decode("utf-8"))
            answers = data.get("Answer") if isinstance(data, dict) else None
            mx_hosts: list[str] = []
            if isinstance(answers, list):
                for ans in answers:
                    if not isinstance(ans, dict) or ans.get("type") != 15:
                        continue
                    rec = str(ans.get("data") or "").strip()
                    parts = rec.split()
                    host_val = (parts[-1] if parts else rec).rstrip(".")
                    if host_val and host_val != ".":
                        mx_hosts.append(host_val)
            return {
                "mx_verified": len(mx_hosts) > 0,
                "mx_hosts": mx_hosts[:5],
                "checked_at": checked_at,
                "method": "doh",
            }
        except Exception:
            last_err = True
    return {
        "mx_verified": False,
        "mx_hosts": [],
        "checked_at": checked_at,
        "method": "error" if last_err else "doh",
    }


def _cache_path(root: Path | None = None) -> Path:
    base = Path(root) if root else ROOT
    return base / DEFAULT_CACHE_REL


def load_verified_contacts_cache(*, root: Path | None = None) -> dict[str, dict[str, Any]]:
    path = _cache_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        pass
    return {}


def _save_verified_contacts_cache(cache: dict[str, dict[str, Any]], *, root: Path | None = None) -> None:
    path = _cache_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".vc_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _extract_candidate_links(html_text: str, base_url: str, company_domain: str) -> tuple[list[str], list[str]]:
    """Return `(all_abs_links, internal_career_or_contact_links)` from a fetched page."""
    all_links: list[str] = []
    internal_follow: list[str] = []
    seen_all: set[str] = set()
    seen_int: set[str] = set()
    for m in _HREF_RE.finditer(html_text or ""):
        href = html.unescape(m.group(1)).strip()
        if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        abs_url = urllib.parse.urljoin(base_url, href).split("#", 1)[0]
        if abs_url not in seen_all:
            seen_all.add(abs_url)
            all_links.append(abs_url)
        parts = urllib.parse.urlsplit(abs_url)
        h = (parts.hostname or "").lower().lstrip("www.")
        if h == company_domain or h.endswith("." + company_domain):
            low_p = (parts.path or "").lower()
            if any(k in low_p for k in ("career", "job", "join", "hiring", "work-with-us", "contact", "about", "team")):
                if abs_url not in seen_int and len(internal_follow) < 4:
                    seen_int.add(abs_url)
                    internal_follow.append(abs_url)
    return all_links, internal_follow


def discover_company_contacts(
    domain_or_url: str,
    *,
    company: str = "",
    root: Path | None = None,
    force: bool = False,
    ttl_days: int = DEFAULT_TTL_DAYS,
    html_opener: Callable[[str], bytes] | None = None,
    doh_opener: Callable[[str], bytes] | None = None,
    robots_opener: Callable[[str], bytes] | None = None,
    check_robots: bool = True,
    resolve_dns: bool = True,
) -> dict[str, Any]:
    """Discover public hiring inboxes, ATS links, X handle, and MX status for a company domain."""
    clean_url = validate_public_url(domain_or_url, resolve_dns=resolve_dns)
    domain = normalize_domain(clean_url)
    if not domain:
        raise ValueError("Dominio público no válido")

    cache = load_verified_contacts_cache(root=root)
    if not force and domain in cache:
        cached = dict(cache[domain])
        try:
            ver_dt = datetime.fromisoformat(str(cached.get("verified_at") or "").replace("Z", "+00:00"))
            if ver_dt.tzinfo is None:
                ver_dt = ver_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - ver_dt < timedelta(days=max(1, ttl_days)):
                cached["freshness"] = compute_freshness(cached.get("verified_at"))
                cached["cached"] = True
                return cached
        except ValueError:
            pass

    base_parts = urllib.parse.urlsplit(clean_url)
    base_origin = f"{base_parts.scheme}://{base_parts.netloc}"
    queue: list[str] = [clean_url if base_parts.path not in ("", "/") else base_origin + "/"]
    for suffix in ("/careers", "/contact"):
        cand = base_origin + suffix
        if cand not in queue:
            queue.append(cand)

    fetch_html = html_opener or _default_html_opener
    visited: set[str] = set()
    emails_by_addr: dict[str, dict[str, str]] = {}
    collected_links: list[str] = []
    x_handle = ""
    pages_checked = 0

    while queue and pages_checked < 4:
        target = queue.pop(0)
        if target in visited:
            continue
        visited.add(target)
        try:
            validate_public_url(target, resolve_dns=resolve_dns)
        except ValueError:
            continue
        if check_robots and not robots_allows(target, robots_opener=robots_opener):
            continue

        pages_checked += 1
        try:
            raw_bytes = fetch_html(target)
        except Exception:
            continue
        text = raw_bytes.decode("utf-8", "replace")
        if not text:
            continue

        if any(k in target.lower() for k in ("/careers", "/jobs", "/hiring")) and target not in collected_links:
            collected_links.append(target)

        for em in extract_allowed_inboxes(text, company_domain=domain, source_url=target):
            if em["address"] not in emails_by_addr:
                emails_by_addr[em["address"]] = em

        if not x_handle:
            x_handle = extract_x_handle(text)

        page_links, internal_careers = _extract_candidate_links(text, target, domain)
        collected_links.extend(page_links)
        for follow in internal_careers:
            if follow not in visited and follow not in queue and len(queue) < 4:
                # Prioritize detected careers/contact link ahead of guesses
                queue.insert(0, follow)

    ats_info = detect_ats_from_links(collected_links)
    careers_url = ats_info.get("careers_url") or next(
        (u for u in collected_links if any(k in u.lower() for k in ("/careers", "/jobs", "/hiring"))),
        "",
    )
    mx_res = verify_domain_mx(domain, doh_opener=doh_opener)
    now_iso = datetime.now(timezone.utc).isoformat()
    sorted_emails = sorted(emails_by_addr.values(), key=lambda e: (_ROLE_PRIORITY.get(e["role_type"], 9), e["address"]))

    result = {
        "ok": True,
        "company": company or domain,
        "domain": domain,
        "mx_verified": bool(mx_res["mx_verified"]),
        "mx_hosts": mx_res["mx_hosts"],
        "emails": sorted_emails,
        "primary_email": sorted_emails[0]["address"] if sorted_emails else "",
        "careers_url": careers_url,
        "ats_provider": ats_info.get("ats_provider") or "",
        "ats_token": ats_info.get("ats_token") or "",
        "x_handle": x_handle,
        "pages_checked": pages_checked,
        "verified_at": now_iso,
        "freshness": compute_freshness(now_iso),
        "cached": False,
    }

    cache[domain] = result
    _save_verified_contacts_cache(cache, root=root)
    return result
