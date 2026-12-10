#!/usr/bin/env python3
"""Dream-company and high-match webhook notifications for AutoJob (stdlib only)."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_LEGAL_SUFFIXES = (
    " technologies",
    " technology",
    " corporation",
    " limited",
    " s.l.u.",
    " s.l.",
    " s.a.u.",
    " s.a.",
    " gmbh",
    " corp.",
    " corp",
    " inc.",
    " inc",
    " llc",
    " ltd.",
    " ltd",
    " co.",
    " slu",
    " sau",
    " sl",
    " sa",
)


def normalize_company(name: str | None) -> str:
    """Lowercase, strip punctuation, and remove common corporate suffixes."""
    s = re.sub(r"[,]+", " ", str(name or "").lower()).strip()
    s = re.sub(r"\s+", " ", s)
    changed = True
    while changed and s:
        changed = False
        for suf in _LEGAL_SUFFIXES:
            if s.endswith(suf):
                s = s[: -len(suf)].strip(" .,-")
                changed = True
                break
    return s


def is_dream_company(company: str | None, dream_companies: list[str] | tuple[str, ...] | None) -> bool:
    """Return True if `company` matches any entry in `dream_companies` after suffix normalization."""
    if not company or not dream_companies:
        return False
    norm_target = normalize_company(company)
    if not norm_target:
        return False
    for d in dream_companies:
        nd = normalize_company(d)
        if not nd:
            continue
        if nd == norm_target or (len(nd) >= 4 and (nd in norm_target or norm_target in nd)):
            return True
    return False


def select_alert_offers(
    offers: list[dict[str, Any]],
    dream_companies: list[str] | None = None,
    min_match_pct: float = 85.0,
) -> list[dict[str, Any]]:
    """Filter newly discovered offers worth alerting immediately."""
    selected: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for off in offers or []:
        if not isinstance(off, dict):
            continue
        comp = str(off.get("company") or "").strip()
        dream = is_dream_company(comp, dream_companies)
        raw_score = off.get("unified_match_pct") if off.get("unified_match_pct") is not None else off.get("rank_score")
        try:
            score_val = float(raw_score) if raw_score is not None else 0.0
        except (TypeError, ValueError):
            score_val = 0.0
        if not dream and score_val < float(min_match_pct):
            continue
        u = str(off.get("url") or "").strip()
        if u and u in seen_urls:
            continue
        if u:
            seen_urls.add(u)
        item = dict(off)
        item["_alert_reason"] = "dream_company" if dream else "high_match"
        selected.append(item)
    return selected


def send_discord_webhook(
    webhook_url: str,
    offers: list[dict[str, Any]],
    title: str = "Nuevas ofertas destacadas en AutoJob",
    opener: Any = None,
) -> dict[str, Any]:
    """Post a formatted alert summary to a Discord webhook URL."""
    url = str(webhook_url or "").strip()
    if not url or not url.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/", "https://")):
        return {"ok": False, "error": "URL de webhook Discord no válida", "sent": 0}
    if not offers:
        return {"ok": True, "sent": 0, "skipped": "no_offers"}

    lines: list[str] = []
    for off in offers[:10]:
        role = str(off.get("title") or "Oferta").strip()
        comp = str(off.get("company") or "Empresa").strip()
        loc = str(off.get("hiring_jurisdiction") or off.get("location") or ("Remoto" if off.get("remote") else "")).strip()
        link = str(off.get("url") or "").strip()
        tag = "[Dream] " if off.get("_alert_reason") == "dream_company" else ""
        pct = off.get("unified_match_pct") or off.get("rank_score")
        pct_txt = f" ({round(float(pct))}%)" if isinstance(pct, (int, float)) else ""
        line = f"• **{tag}{comp}** — {role}{pct_txt}"
        if loc:
            line += f" · _{loc}_"
        if link:
            line += f"\n  {link}"
        lines.append(line)

    extra = len(offers) - min(10, len(offers))
    if extra > 0:
        lines.append(f"...y **{extra}** ofertas más en AutoJob.")

    payload = {
        "username": "AutoJob Alertas",
        "embeds": [
            {
                "title": str(title)[:240],
                "description": "\n".join(lines)[:3900],
                "color": 0x10B981,
            }
        ],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "AutoJob/1.0"},
        method="POST",
    )
    try:
        if opener is not None:
            opener(req)
        else:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
        return {"ok": True, "sent": min(10, len(offers))}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "error": str(exc), "sent": 0}


def parse_dream_companies(raw: Any) -> list[str]:
    """Normalize dream_companies from string or list into clean company names."""
    if isinstance(raw, str):
        parts = re.split(r"[\n,;]+", raw)
    elif isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        cleaned = str(p).strip()
        low = cleaned.lower()
        if cleaned and low not in seen:
            seen.add(low)
            out.append(cleaned)
    return out


def select_first5_fast_alerts(
    offers: list[dict[str, Any]],
    *,
    limit: int = 5,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """Select top fresh (<24h) direct roles & freelance gigs with pre-built 1-tap drafts."""
    try:
        import outreach_composer
    except ImportError:  # pragma: no cover
        from tools import outreach_composer

    candidates: list[dict[str, Any]] = []
    for o in offers or []:
        if not isinstance(o, dict):
            continue
        is_fresh = bool(o.get("is_new_24h")) or (o.get("age_days") is not None and int(o.get("age_days")) <= 1)
        if not is_fresh:
            continue
        opp_type = str(o.get("opportunity_type") or "direct_role")
        is_direct = bool(o.get("is_direct_ats")) or opp_type == "freelance_gig"
        if not is_direct and str(o.get("triage_bucket") or "") != "match":
            continue
        candidates.append(o)

    candidates.sort(
        key=lambda x: (
            1 if x.get("opportunity_type") == "freelance_gig" or x.get("is_direct_ats") else 0,
            float(x.get("unified_match_pct") or 0.0),
        ),
        reverse=True,
    )
    out: list[dict[str, Any]] = []
    for o in candidates[:max(1, int(limit or 5))]:
        opp_type = str(o.get("opportunity_type") or "direct_role")
        if opp_type == "freelance_gig":
            draft = outreach_composer.build_freelance_proposal(o, root=root).get("proposal", "")
        else:
            draft = outreach_composer.build_proof_of_work_pitch(o, root=root).get("pitch", "")
        out.append({
            "key": o.get("key"),
            "title": o.get("title"),
            "company": o.get("company"),
            "url": o.get("url"),
            "portal": o.get("portal"),
            "opportunity_type": opp_type,
            "budget": o.get("budget"),
            "unified_match_pct": o.get("unified_match_pct"),
            "draft": draft,
        })
    return out


def notify_sync_highlights(
    root: Path | str,
    new_offers: list[dict[str, Any]],
    settings: dict[str, Any] | None = None,
    opener: Any = None,
) -> dict[str, Any]:
    """Send Discord highlights if a webhook URL is configured in env or settings.json."""
    cfg = dict(settings or {})
    if not cfg:
        st_path = Path(root) / ".opencode" / "dashboard" / "settings.json"
        if st_path.is_file():
            try:
                loaded = json.loads(st_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cfg = loaded
            except (OSError, ValueError):
                pass
    webhook = str(cfg.get("discord_webhook_url") or os.environ.get("DISCORD_WEBHOOK_URL") or "").strip()
    if not webhook:
        return {"ok": True, "sent": 0, "skipped": "no_webhook"}
    dreams = parse_dream_companies(cfg.get("dream_companies"))
    min_pct = float(cfg.get("alert_min_match_pct") or 85.0)
    picked = select_alert_offers(new_offers, dream_companies=dreams, min_match_pct=min_pct)
    if not picked:
        return {"ok": True, "sent": 0, "skipped": "no_matching_offers"}
    return send_discord_webhook(
        webhook,
        picked,
        title=f"AutoJob: {len(picked)} nueva(s) oferta(s) prioritaria(s)",
        opener=opener,
    )
