#!/usr/bin/env python3
"""Hiring-Manager & Decision-Maker Discovery for AutoJob (stdlib only).

Inspired by `theantijobboard.com`'s `(company, team)` decision-maker hierarchy,
built cleanly without LinkedIn scraping:
  1. Classifies a job offer into its functional team (`ai_ml`, `data`,
     `devops_infra`, `embedded_hw`, `frontend`, `backend`, `product`, etc.).
  2. Resolves target decision-maker titles (preferring Founders/CTO in startups
     < 30 people, and team Hiring Managers + Technical Recruiters otherwise).
  3. Extracts any named contacts / LinkedIn slugs / @handles already present
     in the offer text itself, plus public JSON-LD `Person` / team pages
     (`/team`, `/about`, `/leadership`) under SSRF + `robots.txt` guards.
  4. Builds 1-click LinkedIn People & Google X-Ray search URLs and caches
     results per `(company_norm, team)` for 14 days.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import contact_verifier
    import spain_salary_sync as sss
    import yc_directory_sync as yds
except ImportError:  # pragma: no cover
    from tools import contact_verifier, spain_salary_sync as sss, yc_directory_sync as yds

DEFAULT_CACHE_REL = Path("job_scraper") / "decision_makers_cache.json"
DEFAULT_TTL_DAYS = 14

_TEAM_RULES: tuple[tuple[str, tuple[str, ...], list[str]], ...] = (
    ("ai_ml", ("ai ", " ai", "machine learning", "ml ", "llm", "genai", "deep learning", "nlp", "computer vision", "inteligencia artificial"),
     ["Head of AI", "ML Engineering Manager", "VP of AI", "CTO", "Technical Recruiter"]),
    ("data", ("data engineer", "data scientist", "analytics", "bi ", "big data", "datos"),
     ["Head of Data", "Data Engineering Manager", "VP of Data", "Technical Recruiter"]),
    ("devops_infra", ("devops", "sre", "platform", "infrastructure", "kubernetes", "cloud", "site reliability", "secops"),
     ["Head of Infrastructure", "VP of Engineering", "Platform Engineering Manager", "Technical Recruiter"]),
    ("embedded_hw", ("embedded", "embebido", "firmware", "rtos", "stm32", "fpga", "hardware", "robotics", "avionics"),
     ["Head of Firmware", "Embedded Systems Manager", "VP of Engineering", "CTO"]),
    ("frontend", ("frontend", "front-end", "react", "vue", "angular", "typescript", "ui engineer", "mobile", "android", "ios", "flutter"),
     ["Frontend Engineering Manager", "Head of Engineering", "VP of Engineering", "Technical Recruiter"]),
    ("backend", ("backend", "back-end", "python", "golang", "rust", "java", "c#", ".net", "distributed systems", "api"),
     ["Backend Engineering Manager", "Head of Engineering", "VP of Engineering", "Technical Recruiter"]),
    ("product", ("product manager", "product owner", "pm ", "head of product"),
     ["VP of Product", "Head of Product", "CPO", "Talent Partner"]),
    ("design", ("designer", "ux", "ui/ux", "product design", "figma"),
     ["Head of Design", "VP of Design", "Design Lead", "Talent Partner"]),
    ("sales", ("sales", "account executive", "sdr", "bdr", "revenue", "growth"),
     ["VP of Sales", "Head of Growth", "CRO", "Talent Partner"]),
    ("marketing", ("marketing", "seo", "content", "brand", "demand gen"),
     ["Head of Marketing", "CMO", "VP of Marketing", "Talent Partner"]),
    ("ops", ("operations", "people", "hr", "recruiter", "talent", "finance", "legal"),
     ["Head of People", "COO", "VP of Operations", "CEO"]),
)

_DEFAULT_TEAM = ("engineering", ["Engineering Manager", "Head of Engineering", "VP of Engineering", "CTO", "Technical Recruiter"])

_AGGREGATOR_OR_BOARD_HOSTS = {
    "linkedin.com", "indeed.com", "infojobs.net", "remoteok.com", "remotive.com",
    "arbeitnow.com", "himalayas.app", "jobicy.com", "workingnomads.com", "landing.jobs",
    "getonbrd.com", "weworkremotely.com", "news.ycombinator.com", "github.com",
    "t.me", "boards.greenhouse.io", "job-boards.greenhouse.io", "jobs.lever.co",
    "jobs.ashbyhq.com", "apply.workable.com", "jobs.smartrecruiters.com",
    "freehire.me", "nodesk.co", "aidevboard.com", "welcometothejungle.com", "boe.es",
}

_LINKEDIN_IN_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/([A-Za-z0-9_-]{3,80})", re.IGNORECASE)
_AT_HANDLE_RE = re.compile(r"(?<![A-Za-z0-9._%+-])@([A-Za-z0-9_]{2,30})\b")
_DIRECT_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{2,120}\.[A-Za-z]{2,12})\b")
_GENERIC_INBOX_PREFIXES = ("noreply", "no-reply", "donotreply", "support", "info", "sales", "hello", "privacy", "legal", "security", "press")
_EQUITY_RE = re.compile(r"\b(equity|stock\s+options|esop|rsu|%\s*equity|\d+(?:\.\d+)?%\s*[-–]\s*\d+(?:\.\d+)?%)\b", re.IGNORECASE)
_REPORTING_NAME_RE = re.compile(
    r"(?i:reportar[aá]s\s+a|reporting\s+to|hiring\s+manager|contactar\s+con|reach\s+out\s+to|write\s+to)"
    r"\s*[:\-]?\s*([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,2})"
)
_JSONLD_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.IGNORECASE | re.DOTALL)
_WAAS_DATA_PAGE_RE = re.compile(r'data-page=["\']([^"\']+)["\']', re.IGNORECASE)
_WAAS_FOUNDER_ANCHOR_RE = re.compile(
    r'href=["\'](https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_-]{3,80}/?)["\']',
    re.IGNORECASE,
)


def classify_offer_team(offer: dict[str, Any]) -> tuple[str, list[str]]:
    """Map an offer's title/skills into a functional team and ordered decision-maker titles."""
    title = str((offer or {}).get("title") or "").lower()
    skills = " ".join(str(s).lower() for s in ((offer or {}).get("skills") or []))
    blob = f" {title} {skills} "
    for team_id, keywords, titles in _TEAM_RULES:
        if any(k in blob for k in keywords):
            return team_id, list(titles)
    return _DEFAULT_TEAM[0], list(_DEFAULT_TEAM[1])


def infer_target_decision_maker(offer: dict[str, Any], *, team_size: int | None = None) -> dict[str, Any]:
    """Resolve team and decision-maker title hierarchy (Founders first for <30-person startups)."""
    team_id, titles = classify_offer_team(offer)
    ordered = list(titles)
    if team_size is not None and 0 < int(team_size) < 30:
        founder_first = ["Founder / Co-Founder", "CTO", "CEO"]
        ordered = founder_first + [t for t in ordered if t not in founder_first]
    return {
        "team": team_id,
        "team_size": team_size,
        "is_small_startup": bool(team_size is not None and 0 < int(team_size) < 30),
        "target_titles": ordered[:5],
    }


def extract_direct_emails_from_offer(offer: dict[str, Any]) -> list[str]:
    """Extract direct non-generic contact emails from structured fields or offer text (e.g. HN comments)."""
    out: list[str] = []
    seen: set[str] = set()
    for raw_em in ((offer or {}).get("direct_emails") or []):
        em = str(raw_em or "").strip().lower()
        if "@" in em and em not in seen and not em.split("@", 1)[0].startswith(_GENERIC_INBOX_PREFIXES):
            seen.add(em)
            out.append(em)
    text = " ".join([
        str((offer or {}).get("description") or ""),
        str((offer or {}).get("snippet") or ""),
    ])
    for m in _DIRECT_EMAIL_RE.finditer(text):
        em = m.group(1).strip().lower()
        local = em.split("@", 1)[0]
        if em not in seen and not local.startswith(_GENERIC_INBOX_PREFIXES):
            seen.add(em)
            out.append(em)
    return out[:4]


def extract_named_contacts_from_offer(offer: dict[str, Any]) -> list[dict[str, str]]:
    """Extract LinkedIn `/in/` profiles, direct emails, HN author hints, or named managers in the offer."""
    text = " ".join([
        str((offer or {}).get("title") or ""),
        str((offer or {}).get("description") or ""),
        str((offer or {}).get("snippet") or ""),
        str((offer or {}).get("url") or ""),
    ])
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    hn_author = str((offer or {}).get("hn_author") or "").strip()
    role_hint = str((offer or {}).get("author_role_hint") or "").strip()
    direct_emails = extract_direct_emails_from_offer(offer)
    if direct_emails:
        for em in direct_emails[:2]:
            local = em.split("@", 1)[0]
            name_guess = " ".join(p.capitalize() for p in re.split(r"[._-]+", local) if p and not p.isdigit())[:40]
            if em not in seen:
                seen.add(em)
                found.append({
                    "name": name_guess or em,
                    "role": role_hint or ("Contacto directo HN" if hn_author else "Email directo en oferta"),
                    "email": em,
                    "linkedin_url": "",
                    "source": "hn_whoishiring" if hn_author else "offer_text",
                })
    elif hn_author and role_hint:
        seen.add(hn_author.lower())
        found.append({
            "name": f"@{hn_author} (HN)",
            "role": role_hint,
            "linkedin_url": "",
            "source": "hn_whoishiring",
        })

    for m in _LINKEDIN_IN_RE.finditer(text):
        slug = m.group(1).strip("/")
        url = f"https://www.linkedin.com/in/{slug}"
        if url.lower() not in seen:
            seen.add(url.lower())
            name_guess = " ".join(p.capitalize() for p in re.split(r"[-_]+", slug) if p and not p.isdigit())[:40]
            found.append({"name": name_guess or slug, "role": "Enlace en la oferta", "linkedin_url": url, "source": "offer_text"})

    for m in _REPORTING_NAME_RE.finditer(text):
        nm = m.group(1).strip()
        if nm.lower() not in seen:
            seen.add(nm.lower())
            found.append({"name": nm, "role": "Responsable citado", "linkedin_url": "", "source": "offer_text"})

    for m in _AT_HANDLE_RE.finditer(text):
        h = "@" + m.group(1).strip()
        if h.lower() not in seen and h.lower() not in ("@here", "@everyone", "@channel"):
            seen.add(h.lower())
            found.append({"name": h, "role": "Handle citado", "x_handle": h, "source": "offer_text"})

    return found[:6]


def _extract_jsonld_people(html_text: str, target_titles: list[str]) -> list[dict[str, str]]:
    """Extract `@type: Person` entries from JSON-LD script tags matching team/leadership roles."""
    people: list[dict[str, str]] = []
    seen: set[str] = set()
    want_words = {
        w.lower()
        for t in target_titles
        for w in re.split(r"[\s/]+", t)
        if len(w) >= 3 and w.lower() not in ("of", "and", "the")
    } | {"founder", "co-founder", "cto", "ceo", "head", "manager", "director", "vp", "recruiter", "talent"}

    def _walk(obj: Any) -> None:
        if isinstance(obj, list):
            for x in obj:
                _walk(x)
            return
        if not isinstance(obj, dict):
            return
        t_val = str(obj.get("@type") or "").lower()
        if t_val == "person":
            name = str(obj.get("name") or "").strip()
            role = str(obj.get("jobTitle") or obj.get("roleName") or "").strip()
            if name and len(name.split()) >= 2 and name.lower() not in seen:
                role_low = role.lower()
                if not role or any(w in role_low for w in want_words):
                    seen.add(name.lower())
                    people.append({"name": name, "role": role or "Equipo", "source": "company_jsonld"})
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _walk(v)

    for m in _JSONLD_RE.finditer(html_text or ""):
        raw = html.unescape(m.group(1)).strip()
        if not raw:
            continue
        try:
            _walk(json.loads(raw))
        except Exception:
            continue
    return people[:6]


def discover_team_people_public(
    domain_or_url: str,
    target_titles: list[str],
    *,
    html_opener: Callable[[str], bytes] | None = None,
    robots_opener: Callable[[str], bytes] | None = None,
    resolve_dns: bool = True,
) -> list[dict[str, str]]:
    """Inspect up to 3 public team/about pages (`robots.txt` + SSRF-guarded) for JSON-LD leadership."""
    try:
        clean = contact_verifier.validate_public_url(domain_or_url, resolve_dns=resolve_dns)
        dom = contact_verifier.normalize_domain(clean)
    except ValueError:
        return []
    if not dom:
        return []

    fetch_fn = html_opener or contact_verifier._default_html_opener
    origin = f"https://{dom}"
    out: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for suffix in ("/team", "/about", "/leadership"):
        target = origin + suffix
        if not contact_verifier.robots_allows(target, robots_opener=robots_opener):
            continue
        try:
            raw = fetch_fn(target)
        except Exception:
            continue
        text = raw.decode("utf-8", "replace")
        for p in _extract_jsonld_people(text, target_titles):
            k = p["name"].lower()
            if k not in seen_names:
                seen_names.add(k)
                p["source_url"] = target
                out.append(p)
        if len(out) >= 5:
            break
    return out


def _parse_waas_founders_html(html_text: str) -> list[dict[str, str]]:
    """Extract founder names, roles, and LinkedIn URLs from public workatastartup.com/companies/<slug> HTML."""
    founders: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(name: str, role: str = "Founder", linkedin_url: str = "") -> None:
        nm = " ".join(str(name or "").split()).strip()
        if not nm or len(nm) < 2 or nm.lower() in seen:
            return
        seen.add(nm.lower())
        founders.append({
            "name": nm[:60],
            "role": (" ".join(str(role or "").split()).strip() or "Founder")[:60],
            "linkedin_url": str(linkedin_url or "").strip(),
            "source": "yc_waas",
        })

    # 1. Structured JSON embedded in data-page="..." (Inertia/React props on WaaS)
    for m in _WAAS_DATA_PAGE_RE.finditer(html_text or ""):
        raw = html.unescape(m.group(1)).strip()
        if not raw or "founder" not in raw.lower():
            continue
        try:
            doc = json.loads(raw)
        except ValueError:
            continue
        stack = [doc]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                f_list = cur.get("founders")
                if isinstance(f_list, list):
                    for item in f_list:
                        if isinstance(item, dict):
                            nm = item.get("full_name") or item.get("name") or ""
                            role = item.get("title") or item.get("role") or "Founder"
                            li = item.get("linkedin_url") or item.get("linkedin") or ""
                            _add(str(nm), str(role), str(li))
                for v in cur.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(cur, list):
                for x in cur:
                    if isinstance(x, (dict, list)):
                        stack.append(x)

    # 2. Fallback: LinkedIn /in/ links inside the "founders" section of the public HTML
    if not founders and html_text:
        low = html_text.lower()
        idx = low.find("the founders")
        chunk = html_text[idx:idx + 12000] if idx != -1 else html_text[:20000]
        for m in _WAAS_FOUNDER_ANCHOR_RE.finditer(chunk):
            li = m.group(1).rstrip("/")
            slug = li.rsplit("/", 1)[-1]
            name_guess = " ".join(p.capitalize() for p in re.split(r"[-_]+", slug) if p and not p.isdigit())[:40]
            _add(name_guess or slug, "Founder (YC)", li)

    return founders[:5]


def discover_waas_founders(
    yc_slug: str,
    *,
    html_opener: Callable[[str], bytes] | None = None,
    robots_opener: Callable[[str], bytes] | None = None,
    resolve_dns: bool = True,
) -> list[dict[str, str]]:
    """Fetch public `workatastartup.com/companies/<slug>` (SSRF + robots.txt guarded) to extract YC founders."""
    slug = re.sub(r"[^a-z0-9_-]+", "", str(yc_slug or "").strip().lower())
    if not slug:
        return []
    target = f"https://www.workatastartup.com/companies/{slug}"
    try:
        clean = contact_verifier.validate_public_url(target, resolve_dns=resolve_dns)
    except ValueError:
        return []
    if not contact_verifier.robots_allows(clean, robots_opener=robots_opener):
        return []
    fetch_fn = html_opener or contact_verifier._default_html_opener
    try:
        raw = fetch_fn(clean)
    except Exception:
        return []
    return _parse_waas_founders_html(raw.decode("utf-8", "replace"))


def build_xray_search_links(company: str, target_titles: list[str], *, yc_slug: str = "") -> dict[str, str]:
    """Build 1-click LinkedIn People, Google X-Ray, X/Twitter, Wellfound, and YC WaaS links."""
    comp = (company or "").strip()
    top_roles = [t for t in (target_titles or [])[:3] if t]
    roles_or = " OR ".join(f'"{t}"' for t in top_roles) if top_roles else '"Engineering Manager"'
    li_keywords = urllib.parse.quote_plus(f"{comp} {top_roles[0] if top_roles else 'Engineering Manager'}".strip())
    xray_q = urllib.parse.quote_plus(f'site:linkedin.com/in "{comp}" ({roles_or})')
    x_q = urllib.parse.quote_plus(f'"{comp}" (hiring OR team) ({top_roles[0] if top_roles else "engineer"})')
    wf_slug = re.sub(r"[^a-z0-9]+", "-", comp.lower()).strip("-")
    links = {
        "linkedin_people": f"https://www.linkedin.com/search/results/people/?keywords={li_keywords}",
        "google_xray": f"https://www.google.com/search?q={xray_q}",
        "x_search": f"https://x.com/search?q={x_q}&f=live",
    }
    if wf_slug:
        links["wellfound_company"] = f"https://wellfound.com/company/{wf_slug}"
    if yc_slug:
        links["waas_company"] = f"https://www.workatastartup.com/companies/{urllib.parse.quote(yc_slug)}"
    return links


def compute_hiring_velocity(company: str, catalog: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Compute local Wellfound-style hiring velocity signals for `company` from indexed offers."""
    norm = sss.normalize_company_name(company or "")
    if not norm or not catalog:
        return {"open_roles_count": 0, "new_roles_14d": 0, "actively_hiring": False}
    cutoff = datetime.now(timezone.utc) - timedelta(days=14)
    open_count = 0
    recent_count = 0
    for row in catalog:
        if not isinstance(row, dict):
            continue
        if sss.normalize_company_name(str(row.get("company") or "")) != norm:
            continue
        open_count += 1
        d_raw = str(row.get("discovered_at") or row.get("posted_date") or "").strip()
        if d_raw:
            try:
                dt = datetime.fromisoformat(d_raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    recent_count += 1
            except ValueError:
                pass
    return {
        "open_roles_count": open_count,
        "new_roles_14d": recent_count,
        "actively_hiring": recent_count >= 2 or open_count >= 3,
    }


def _resolve_company_meta(offer: dict[str, Any], root: Path) -> tuple[str, int | None, str]:
    company = str((offer or {}).get("company") or "").strip()
    url_raw = str((offer or {}).get("url") or "").strip()
    domain = ""
    if url_raw:
        d = yds.extract_domain(url_raw)
        if d and d not in _AGGREGATOR_OR_BOARD_HOSTS and not any(d.endswith("." + h) for h in _AGGREGATOR_OR_BOARD_HOSTS):
            domain = d

    team_size: int | None = None
    yc_slug = str((offer or {}).get("yc_slug") or "").strip()
    norm_co = sss.normalize_company_name(company) if company else ""
    if norm_co:
        yc = yds.load_yc_companies(root=root, auto_sync=False)
        for c in yc.get("companies") or []:
            if sss.normalize_company_name(str(c.get("name") or "")) == norm_co:
                if not domain and c.get("domain"):
                    domain = str(c["domain"]).lower()
                if not yc_slug and c.get("slug"):
                    yc_slug = str(c["slug"]).strip()
                if c.get("team_size"):
                    try:
                        team_size = int(c["team_size"])
                    except (TypeError, ValueError):
                        pass
                break
        if not domain or team_size is None:
            spain = sss.load_spain_data(cache_path=root / "job_scraper" / "spain_salaries_cache.json")
            for c in (spain or {}).get("companies") or []:
                if sss.normalize_company_name(str(c.get("name") or "")) == norm_co:
                    if not domain and c.get("web"):
                        domain = yds.extract_domain(str(c["web"]))
                    if team_size is None and isinstance(c.get("employees"), int):
                        team_size = c["employees"]
                    break
    return domain, team_size, yc_slug


def _resolve_company_domain_and_size(offer: dict[str, Any], root: Path) -> tuple[str, int | None]:
    domain, team_size, _ = _resolve_company_meta(offer, root)
    return domain, team_size


def _cache_path(root: Path | None = None) -> Path:
    return (Path(root) if root else ROOT) / DEFAULT_CACHE_REL


def _load_cache(root: Path | None = None) -> dict[str, dict[str, Any]]:
    p = _cache_path(root)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        pass
    return {}


def _save_cache(cache: dict[str, dict[str, Any]], root: Path | None = None) -> None:
    p = _cache_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".dm_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(p))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def resolve_decision_maker(
    offer: dict[str, Any],
    *,
    root: Path | None = None,
    force: bool = False,
    ttl_days: int = DEFAULT_TTL_DAYS,
    check_public_pages: bool = True,
    html_opener: Callable[[str], bytes] | None = None,
    doh_opener: Callable[[str], bytes] | None = None,
    robots_opener: Callable[[str], bytes] | None = None,
    resolve_dns: bool = True,
    catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve who is likely behind `offer`, caching by `(company_norm, team)`."""
    base_root = Path(root) if root else ROOT
    company = str((offer or {}).get("company") or "").strip()
    comp_norm = sss.normalize_company_name(company) or re.sub(r"[^a-z0-9]+", "", company.lower()) or "unknown"

    domain_hint = str((offer or {}).get("domain") or "").strip().lower()
    domain, team_size, yc_slug = _resolve_company_meta(offer, base_root)
    if domain_hint:
        domain = domain_hint

    hier = infer_target_decision_maker(offer, team_size=team_size)
    cache_key = f"{comp_norm}::{hier['team']}"
    cache = _load_cache(base_root)

    offer_direct_emails = extract_direct_emails_from_offer(offer)
    apply_instruction = str((offer or {}).get("apply_instruction") or "").strip()
    desc_blob = f"{(offer or {}).get('title') or ''} {(offer or {}).get('description') or ''}"
    equity_mentioned = bool((offer or {}).get("equity_mentioned")) or bool(_EQUITY_RE.search(desc_blob))
    remote_scope = str((offer or {}).get("remote_scope") or "").strip()
    velocity = compute_hiring_velocity(company, catalog) if catalog else None

    if not force and cache_key in cache:
        cached = dict(cache[cache_key])
        try:
            dt = datetime.fromisoformat(str(cached.get("resolved_at") or "").replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - dt < timedelta(days=max(1, ttl_days)):
                cached["cached"] = True
                if offer_direct_emails:
                    merged_em = list(dict.fromkeys(offer_direct_emails + list(cached.get("direct_emails") or [])))
                    cached["direct_emails"] = merged_em[:4]
                if apply_instruction and not cached.get("apply_instruction"):
                    cached["apply_instruction"] = apply_instruction
                if equity_mentioned:
                    cached["equity_mentioned"] = True
                if remote_scope:
                    cached["remote_scope"] = remote_scope
                if velocity is not None:
                    cached["hiring_velocity"] = velocity
                return cached
        except ValueError:
            pass

    extracted_offer = extract_named_contacts_from_offer(offer)
    waas_founders: list[dict[str, str]] = []
    public_people: list[dict[str, str]] = []
    mx_verified = False
    public_inboxes: list[dict[str, str]] = []

    if yc_slug and check_public_pages:
        waas_founders = discover_waas_founders(
            yc_slug,
            html_opener=html_opener,
            robots_opener=robots_opener,
            resolve_dns=resolve_dns,
        )

    if domain:
        vc_cache = contact_verifier.load_verified_contacts_cache(root=base_root)
        vc_entry = vc_cache.get(domain)
        if vc_entry:
            mx_verified = bool(vc_entry.get("mx_verified"))
            public_inboxes = list(vc_entry.get("emails") or [])
        elif doh_opener is not None or resolve_dns:
            mx_res = contact_verifier.verify_domain_mx(domain, doh_opener=doh_opener)
            mx_verified = bool(mx_res.get("mx_verified"))

        if check_public_pages:
            public_people = discover_team_people_public(
                f"https://{domain}",
                hier["target_titles"],
                html_opener=html_opener,
                robots_opener=robots_opener,
                resolve_dns=resolve_dns,
            )

    all_people: list[dict[str, str]] = []
    seen_p: set[str] = set()
    for group in (extracted_offer, waas_founders, public_people):
        for p in group:
            k = str(p.get("name") or "").strip().lower()
            if k and k not in seen_p:
                seen_p.add(k)
                all_people.append(p)

    waas_url = f"https://www.workatastartup.com/companies/{yc_slug}" if yc_slug else ""
    result = {
        "ok": True,
        "company": company,
        "company_norm": comp_norm,
        "domain": domain,
        "yc_slug": yc_slug,
        "waas_url": waas_url,
        "team": hier["team"],
        "team_size": team_size,
        "is_small_startup": hier["is_small_startup"],
        "target_titles": hier["target_titles"],
        "direct_emails": offer_direct_emails,
        "apply_instruction": apply_instruction,
        "equity_mentioned": equity_mentioned,
        "remote_scope": remote_scope,
        "extracted_people": all_people[:6],
        "xray_links": build_xray_search_links(company, hier["target_titles"], yc_slug=yc_slug),
        "mx_verified": mx_verified,
        "public_inboxes": public_inboxes[:3],
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "cached": False,
    }
    if velocity is not None:
        result["hiring_velocity"] = velocity
    cache[cache_key] = result
    _save_cache(cache, base_root)
    return result
