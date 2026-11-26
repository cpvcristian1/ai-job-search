#!/usr/bin/env python3
"""100% Local Company Intel & News Briefing for AutoJob (stdlib only).

Combines Spain salary benchmarks (`spain_salary_sync.py`) with Google News RSS
headlines filtered deterministically and optionally ranked by index via local
LLMGateway (llama.cpp / Ollama) so links and dates are never hallucinated.
Caches briefs under `company_research/<slug>.json` (gitignored).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import llm_gateway as lg
import spain_salary_sync as sss

USER_AGENT = "Mozilla/5.0 (compatible; ai-job-search/1.0; local use)"
GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=es&gl=ES&ceid=ES:es"

_NOISE_HEADLINE_RE = re.compile(
    r"\b(?:lawsuit|fined|fine|investigation|fraud|scandal|sued|arrest|layoff\s+rumor|"
    r"demanda|multa|investigacion|fraude|escandalo|stock\s+price|acciones\s+bolsa)\b",
    re.IGNORECASE,
)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", sss.normalize_company_name(name)).strip("_") or "company"


def _default_opener(url: str, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, */*"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_company_news_rss(
    company: str,
    limit: int = 10,
    opener: Callable[[str], bytes] | None = None,
) -> list[dict[str, Any]]:
    """Fetch recent Google News RSS items for `company`."""
    comp = (company or "").strip()
    if not comp:
        return []
    query = urllib.parse.quote_plus(f'"{comp}"')
    url = GOOGLE_NEWS_RSS.format(query=query)
    fetch_fn = opener or _default_opener
    try:
        raw = fetch_fn(url)
        root = ET.fromstring(raw)
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        outlet = (source_el.text or "").strip() if source_el is not None and source_el.text else ""
        if not title or not link:
            continue
        iso_date = None
        if pub:
            try:
                iso_date = parsedate_to_datetime(pub).strftime("%Y-%m-%d")
            except (TypeError, ValueError):
                iso_date = pub[:10]
        items.append({
            "index": len(items),
            "title": title,
            "url": link,
            "date": iso_date,
            "source": outlet,
        })
        if len(items) >= limit:
            break
    return items


def pick_business_headline_local(
    company: str,
    headlines: list[dict[str, Any]],
    gateway: lg.LLMGateway | None = None,
) -> dict[str, Any] | None:
    """Pick the best business-milestone headline by index (never inventing URLs/dates)."""
    clean = [h for h in headlines if not _NOISE_HEADLINE_RE.search(h.get("title", ""))]
    if not clean:
        return None

    gw = gateway or lg.LLMGateway()
    if len(clean) > 1 and lg.gateway_is_alive(gw):
        numbered = "\n".join(f"{i}: {h['title']} ({h.get('date') or ''})" for i, h in enumerate(clean))
        prompt = (
            f"Company: {company}\n"
            "Pick the SINGLE index (0..N-1) of the most relevant business milestone "
            "(product launch, funding, expansion, partnership, engineering milestone). "
            "Reply ONLY with the integer index.\n\n"
            f"{numbered}"
        )
        try:
            ans = gw.generate(prompt, tier=2).strip()
            m = re.search(r"\b(\d+)\b", ans)
            if m:
                idx = int(m.group(1))
                if 0 <= idx < len(clean):
                    chosen = dict(clean[idx])
                    chosen["picked_by"] = "local_ai"
                    return chosen
        except Exception:
            pass

    chosen = dict(clean[0])
    chosen["picked_by"] = "heuristic"
    return chosen


def get_company_brief(
    company: str,
    role: str = "software-engineer",
    region: str = "",
    root: Path | None = None,
    data: dict[str, Any] | None = None,
    data_opener: Callable[[str], bytes] | None = None,
    rss_opener: Callable[[str], bytes] | None = None,
    gateway: lg.LLMGateway | None = None,
) -> dict[str, Any]:
    """Assemble salary + company summary + verified latest headline and cache it."""
    comp = (company or "").strip()
    if not comp:
        return {"found": False, "company": "", "attribution": sss.ATTRIBUTION}

    base_root = Path(root) if root else ROOT
    intel = sss.lookup_company_intel(
        comp,
        role=role,
        region=region,
        data=data,
        cache_path=base_root / "job_scraper" / "spain_salaries_cache.json",
        opener=data_opener,
    )

    latest = intel.get("latest_news")
    if not latest:
        headlines = fetch_company_news_rss(comp, limit=8, opener=rss_opener)
        picked = pick_business_headline_local(comp, headlines, gateway=gateway)
        if picked:
            latest = {
                "es": picked["title"],
                "date": picked.get("date"),
                "source": picked.get("source"),
                "url": picked.get("url"),
                "picked_by": picked.get("picked_by"),
            }
            intel["latest_news"] = latest

    try:
        cache_dir = base_root / "company_research"
        cache_dir.mkdir(parents=True, exist_ok=True)
        out_path = cache_dir / f"{_slugify(comp)}.json"
        out_path.write_text(json.dumps(intel, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

    return intel


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch local company intelligence brief.")
    parser.add_argument("company", help="Company name")
    parser.add_argument("--role", default="software-engineer", help="Role slug")
    args = parser.parse_args(argv)
    print(json.dumps(get_company_brief(args.company, role=args.role), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
