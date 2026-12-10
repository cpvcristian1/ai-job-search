#!/usr/bin/env python3
"""100% Local Spontaneous Outreach Composer, RFC-5322 .eml Exporter & Campaign Manager.

Clean-room counterpart to Jobzen Candiboost's composer, sample queue, and
campaign analytics (`CSXDcYqw.js`, `D9UnqWRs.js`, `FcivSJfp.js`), built strictly
with human-in-the-loop safety:
  - Never sends emails autonomously (generates editable drafts, mailto links,
    and RFC-5322 UTF-8 `.eml` files with `X-Unsent: 1`).
  - Substitutes template `{{variables}}` from `profile/master_resume.json` +
    verified `spain_salaries_cache.json` / `company_intel` facts only.
  - Persists campaigns atomically under `documents/applications/campaigns/<slug>.json`.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.parse
from datetime import date, datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import llm_gateway as lg
    import resume_schema
    import spain_salary_sync as sss
    import spontaneous_engine as se
except ImportError:  # pragma: no cover
    from tools import llm_gateway as lg, resume_schema, spain_salary_sync as sss, spontaneous_engine as se

AVAILABLE_VARIABLES: tuple[str, ...] = (
    "{{company_name}}",
    "{{job_title}}",
    "{{city}}",
    "{{sector}}",
    "{{top_skill}}",
    "{{project_highlight}}",
    "{{company_hook}}",
    "{{signature}}",
)

VALID_ITEM_STATUSES: tuple[str, ...] = (
    "draft",
    "ready",
    "sent_manual",
    "replied",
    "interview",
    "excluded",
    "cancelled",
)

DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    "es": {
        "subject": "Candidatura espontánea · {{job_title}} — {{top_skill}} | {{company_name}}",
        "body": (
            "Hola equipo de {{company_name}},\n\n"
            "{{company_hook}}\n\n"
            "Os escribo de forma proactiva por si estáis valorando incorporar un perfil de {{job_title}} "
            "en {{city}}. Cuento con experiencia práctica en {{top_skill}}, y recientemente desarrollé "
            "{{project_highlight}}.\n\n"
            "Si encaja con vuestras prioridades actuales en {{sector}}, estaré encantado de compartir mi CV "
            "o mantener una breve charla técnica de 15 minutos.\n\n"
            "Un saludo,\n"
            "{{signature}}"
        ),
    },
    "en": {
        "subject": "Proactive Application · {{job_title}} — {{top_skill}} | {{company_name}}",
        "body": (
            "Hi {{company_name}} team,\n\n"
            "{{company_hook}}\n\n"
            "I am reaching out proactively regarding potential {{job_title}} opportunities in {{city}}. "
            "My background focuses on {{top_skill}}, including building {{project_highlight}}.\n\n"
            "If this aligns with your roadmap in {{sector}}, I would love to send over my resume or have "
            "a brief 15-minute intro call.\n\n"
            "Best regards,\n"
            "{{signature}}"
        ),
    },
}


def slugify_campaign(role_title: str, city: str = "") -> str:
    """Return filesystem-safe `[a-z0-9_-]` campaign slug."""
    raw = f"{role_title or 'outreach'}_{city or 'spain'}".strip("_")
    decomposed = unicodedata.normalize("NFKD", raw)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    base = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")[:48] or "campaign"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{base}_{stamp}"


def _campaigns_dir(root: Path | None = None) -> Path:
    base = Path(root) if root else ROOT
    return base / "documents" / "applications" / "campaigns"


def _campaign_file(slug: str, root: Path | None = None) -> Path:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", str(slug or ""))
    if not clean or clean != str(slug or ""):
        raise ValueError(f"Slug de campaña inválido: {slug!r}")
    return _campaigns_dir(root) / f"{clean}.json"


def _resume_context_vars(resume: dict[str, Any]) -> dict[str, str]:
    header = resume.get("contact") if isinstance(resume.get("contact"), dict) and resume.get("contact") else (
        resume.get("header") if isinstance(resume.get("header"), dict) else {}
    )
    name = str(header.get("name") or "Candidato").strip()
    links = []
    for k in ("email", "linkedin", "github"):
        val = str(header.get(k) or "").strip()
        if val:
            links.append(val)
    signature = name + ("\n" + " · ".join(links) if links else "")

    skills_flat: list[str] = []
    for grp in resume.get("skills") or []:
        if isinstance(grp, dict) and grp.get("enabled", True):
            skills_flat.extend(str(x).strip() for x in (grp.get("items") or []) if str(x).strip())
    top_skill = ", ".join(skills_flat[:4]) or "Python, C++, IA Local"

    projs = [p for p in (resume.get("projects") or []) if isinstance(p, dict) and p.get("enabled", True)]
    exps = [e for e in (resume.get("experience") or []) if isinstance(e, dict) and e.get("enabled", True)]
    if projs:
        p0 = projs[0]
        pname = str(p0.get("name") or "").strip()
        ptech = str(p0.get("tech") or "").strip()
        first_b = str((p0.get("bullets") or [""])[0]).strip().rstrip(".")
        proj_hl = f"{pname} ({ptech})" if pname and ptech else (pname or first_b or "soluciones técnicas en producción")
    elif exps:
        e0 = exps[0]
        proj_hl = f"{e0.get('role', 'Software Engineering')} en {e0.get('company', 'entornos críticos')}"
    else:
        proj_hl = "sistemas de software en producción"

    return {
        "top_skill": top_skill,
        "project_highlight": proj_hl,
        "signature": signature,
        "sender_name": name,
        "sender_email": str(header.get("email") or "").strip(),
    }


def _default_company_hook(company_obj: dict[str, Any], language: str = "es") -> str:
    is_es = (language or "es").lower().startswith("es")
    comp = str(company_obj.get("name") or "").strip()
    about = str(company_obj.get("about_es") or "").strip() if is_es else str(company_obj.get("about_en") or company_obj.get("about_es") or "").strip()
    sector = str(company_obj.get("sector") or "tecnología").strip()
    if about:
        first_sent = re.split(r"(?<=[.!?])\s+", about)[0].strip().rstrip(".")
        if len(first_sent) > 160:
            first_sent = first_sent[:157].rstrip() + "..."
        return (
            f"Sigo de cerca vuestro trabajo en {comp} ({first_sent})."
            if is_es
            else f"I have been following your work at {comp} ({first_sent})."
        )
    return (
        f"Sigo con mucho interés el posicionamiento de {comp} dentro del sector {sector}."
        if is_es
        else f"I have been closely following {comp}'s work across the {sector} space."
    )


def render_outreach_sample(
    company_obj: dict[str, Any],
    *,
    role_title: str,
    subject_tpl: str | None = None,
    body_tpl: str | None = None,
    resume: dict[str, Any] | None = None,
    language: str = "es",
    use_ai: bool = False,
    gateway: lg.LLMGateway | None = None,
    to_email: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Render one personalized company outreach draft using verified facts (no auto-send)."""
    base_root = Path(root) if root else ROOT
    master = resume if isinstance(resume, dict) else resume_schema.load_or_build_master_resume(base_root, persist=False)
    res_vars = _resume_context_vars(master)
    lang = "en" if (language or "es").lower().startswith("en") else "es"
    defaults = DEFAULT_TEMPLATES[lang]

    comp_name = str(company_obj.get("name") or "Empresa").strip()
    cities = company_obj.get("cities") or []
    city_str = str(cities[0]).strip() if cities else ("España / Remoto" if lang == "es" else "Spain / Remote")
    sector_str = str(company_obj.get("sector") or "Tecnología").strip()

    hook = _default_company_hook(company_obj, language=lang)
    from_ai = False
    if use_ai:
        gw = gateway or lg.LLMGateway()
        if lg.gateway_is_alive(gw):
            about_ctx = str(company_obj.get("about_es") or company_obj.get("about_en") or sector_str)[:350]
            prompt = (
                f"Write a crisp 1-sentence opening line ({'Spanish' if lang == 'es' else 'English'}) explaining "
                f"why a {role_title} candidate wants to connect with {comp_name}.\n"
                f"Verified company info: {about_ctx}\n"
                f"Verified candidate stack: {res_vars['top_skill']}\n"
                "Rules: Use ONLY verified facts above. Do NOT invent revenue, numbers, or fake awards. Output 1 plain sentence."
            )
            try:
                ans = gw.generate(prompt, system_prompt="Single natural sentence only.", tier=2).strip().strip('"')
                if 20 <= len(ans) <= 260 and comp_name.lower() in ans.lower():
                    hook = ans
                    from_ai = True
            except Exception:
                pass

    subst = {
        "{{company_name}}": comp_name,
        "{{job_title}}": (role_title or "Software Engineer").strip(),
        "{{city}}": city_str,
        "{{sector}}": sector_str,
        "{{top_skill}}": res_vars["top_skill"],
        "{{project_highlight}}": res_vars["project_highlight"],
        "{{company_hook}}": hook,
        "{{signature}}": res_vars["signature"],
    }

    subj = str(subject_tpl or defaults["subject"])
    body = str(body_tpl or defaults["body"])
    for token, val in subst.items():
        subj = subj.replace(token, val)
        body = body.replace(token, val)

    to_addr = str(to_email if to_email is not None else (company_obj.get("to_email") or "")).strip()
    mailto_url = (
        f"mailto:{urllib.parse.quote(to_addr, safe='@.+_-')}?subject=" + urllib.parse.quote(subj)
        + "&body=" + urllib.parse.quote(body)
    )

    return {
        "company_id": company_obj.get("id") or sss.normalize_company_name(comp_name),
        "company": comp_name,
        "city": city_str,
        "sector": sector_str,
        "web": company_obj.get("web") or "",
        "linkedin": company_obj.get("linkedin") or "",
        "to_email": to_addr,
        "subject": subj.strip(),
        "body": body.strip(),
        "company_hook": hook,
        "mailto_url": mailto_url,
        "from_ai": from_ai,
    }


def build_eml_bytes(
    subject: str,
    body: str,
    *,
    to_email: str = "",
    sender_name: str = "",
    sender_email: str = "",
) -> bytes:
    """Serialize an outreach draft as an RFC-5322 UTF-8 `.eml` draft (`X-Unsent: 1`)."""
    msg = EmailMessage()
    msg["Subject"] = str(subject or "Candidatura espontánea").strip()
    if sender_email and sender_name:
        msg["From"] = f"{sender_name} <{sender_email}>"
    elif sender_email:
        msg["From"] = sender_email
    if to_email:
        msg["To"] = to_email
    msg["X-Unsent"] = "1"
    msg["X-AutoJob-Human-Review"] = "required"
    msg.set_content(str(body or ""), subtype="plain", charset="utf-8")
    return msg.as_bytes()


def compute_campaign_stats(campaign: dict[str, Any]) -> dict[str, Any]:
    """Compute progress, completion bar metrics, and engagement breakdown."""
    items = campaign.get("items") if isinstance(campaign.get("items"), list) else []
    counts: dict[str, int] = {st: 0 for st in VALID_ITEM_STATUSES}
    for it in items:
        if not isinstance(it, dict):
            continue
        st = str(it.get("status") or "draft")
        counts[st] = counts.get(st, 0) + 1

    active_total = len([it for it in items if isinstance(it, dict) and it.get("status") not in ("excluded", "cancelled")])
    actioned = counts["sent_manual"] + counts["replied"] + counts["interview"]
    reply_total = counts["replied"] + counts["interview"]
    completion_pct = round(100.0 * actioned / active_total, 1) if active_total > 0 else 0.0
    reply_rate_pct = round(100.0 * reply_total / actioned, 1) if actioned > 0 else 0.0

    return {
        "total_items": len(items),
        "active_total": active_total,
        "actioned_count": actioned,
        "reply_count": reply_total,
        "completion_pct": completion_pct,
        "reply_rate_pct": reply_rate_pct,
        "by_status": counts,
    }


def save_campaign(campaign: dict[str, Any], *, root: Path | None = None) -> Path:
    """Atomically write campaign state to `documents/applications/campaigns/<slug>.json`."""
    slug = str(campaign.get("slug") or "").strip()
    path = _campaign_file(slug, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(campaign)
    payload["slug"] = path.stem
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    if "created_at" not in payload:
        payload["created_at"] = payload["updated_at"]
    payload["stats"] = compute_campaign_stats(payload)

    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".camp_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


def load_campaign(slug: str, *, root: Path | None = None) -> dict[str, Any] | None:
    try:
        path = _campaign_file(slug, root=root)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data["stats"] = compute_campaign_stats(data)
            return data
    except (OSError, ValueError):
        pass
    return None


def list_campaigns(*, root: Path | None = None) -> list[dict[str, Any]]:
    cdir = _campaigns_dir(root)
    if not cdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for fp in cdir.glob("*.json"):
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        out.append({
            "slug": data.get("slug") or fp.stem,
            "role_title": data.get("role_title") or "",
            "city": data.get("city") or "Toda España",
            "radius_km": data.get("radius_km"),
            "language": data.get("language") or "es",
            "updated_at": data.get("updated_at") or "",
            "stats": compute_campaign_stats(data),
        })
    out.sort(key=lambda c: c.get("updated_at") or "", reverse=True)
    return out


def create_campaign(
    *,
    role_title: str,
    city: str = "",
    radius_km: float = 50.0,
    language: str = "es",
    sectors_excluded: list[str] | None = None,
    manual_excluded: list[str] | None = None,
    manual_included: list[str] | None = None,
    subject_tpl: str | None = None,
    body_tpl: str | None = None,
    sample_limit: int = 8,
    use_ai: bool = False,
    slug: str | None = None,
    root: Path | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run targeting + 4-layer exclusions and initialize a campaign with ready-to-review drafts."""
    base_root = Path(root) if root else ROOT
    lang = "en" if (language or "es").lower().startswith("en") else "es"
    subj = str(subject_tpl or DEFAULT_TEMPLATES[lang]["subject"])
    body = str(body_tpl or DEFAULT_TEMPLATES[lang]["body"])

    targeting = se.target_companies(
        city=city,
        radius_km=radius_km,
        role_title=role_title,
        sectors_excluded=sectors_excluded,
        manual_excluded=manual_excluded,
        manual_included=manual_included,
        language=lang,
        root=base_root,
        data=data,
    )
    master = resume_schema.load_or_build_master_resume(base_root, persist=False)

    cap = max(1, min(30, int(sample_limit or 8)))
    items: list[dict[str, Any]] = []
    for idx, comp in enumerate(targeting.get("companies") or []):
        if idx < cap:
            sample = render_outreach_sample(
                comp,
                role_title=role_title,
                subject_tpl=subj,
                body_tpl=body,
                resume=master,
                language=lang,
                use_ai=use_ai,
                root=base_root,
            )
            status = "ready"
            draft_subj = sample["subject"]
            draft_body = sample["body"]
            mailto_url = sample["mailto_url"]
        else:
            status = "draft"
            draft_subj = ""
            draft_body = ""
            mailto_url = ""
        items.append({
            "company_id": comp["id"],
            "company": comp["name"],
            "cities": comp["cities"],
            "distance_km": comp["distance_km"],
            "sector": comp["sector"],
            "size": comp.get("size") or "",
            "web": comp.get("web") or "",
            "linkedin": comp.get("linkedin") or "",
            "salary": comp.get("salary"),
            "status": status,
            "subject": draft_subj,
            "body": draft_body,
            "mailto_url": mailto_url,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    camp_slug = str(slug or slugify_campaign(role_title, city)).strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    campaign_data = {
        "slug": camp_slug,
        "role_title": role_title,
        "city": targeting["query"]["city"],
        "radius_km": targeting["query"]["radius_km"],
        "language": lang,
        "aliases": targeting.get("aliases") or [],
        "sectors_excluded": list(sectors_excluded or []),
        "manual_excluded": list(manual_excluded or []),
        "manual_included": list(manual_included or []),
        "subject_tpl": subj,
        "body_tpl": body,
        "market_highlights": targeting.get("market_highlights") or {},
        "exclusions_summary": targeting.get("exclusions_summary") or {},
        "sector_breakdown": targeting.get("sector_breakdown") or [],
        "excluded_companies": (targeting.get("excluded_companies") or [])[:60],
        "items": items,
        "activity_log": [
            {
                "at": now_iso,
                "event": "campaign_created",
                "detail": f"Campaña creada: {len(items)} empresas elegibles ({min(len(items), cap)} borradores generados)",
            }
        ],
    }
    save_campaign(campaign_data, root=base_root)
    return load_campaign(camp_slug, root=base_root) or campaign_data


def _append_tracker_manual_outreach(company: str, role: str, url: str, root: Path) -> None:
    """Optionally log a manually sent spontaneous application into `job_search_tracker.csv`."""
    tracker_path = root / "job_search_tracker.csv"
    headers = ["date", "company", "role", "url", "portal", "status", "fit_rating", "notes"]
    existing: list[dict[str, Any]] = []
    if tracker_path.is_file():
        try:
            with open(tracker_path, encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                if reader.fieldnames:
                    headers = list(reader.fieldnames)
                existing = list(reader)
        except OSError:
            return
    norm_target = sss.normalize_company_name(company)
    for row in existing:
        if sss.normalize_company_name(row.get("company") or "") == norm_target and str(row.get("role") or "").lower() == role.lower():
            return  # already tracked

    new_row = {h: "" for h in headers}
    new_row.update({
        k: v
        for k, v in {
            "date": date.today().isoformat(),
            "company": company,
            "role": role,
            "url": url,
            "portal": "spontaneous-outreach",
            "status": "applied",
            "fit_rating": "high",
            "notes": "Candidatura espontánea revisada y enviada manualmente",
        }.items()
        if k in headers
    })
    existing.append(new_row)
    fd, tmp = tempfile.mkstemp(dir=str(root), prefix=".trk_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=headers)
            w.writeheader()
            w.writerows(existing)
        os.replace(tmp, str(tracker_path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def update_campaign_item_status(
    slug: str,
    *,
    company_id: str,
    status: str,
    subject: str | None = None,
    body: str | None = None,
    sync_tracker: bool = True,
    root: Path | None = None,
) -> dict[str, Any]:
    """Update status and/or edited draft copy for one company in a campaign."""
    if status not in VALID_ITEM_STATUSES:
        raise ValueError(f"Estado no válido: {status!r}")
    base_root = Path(root) if root else ROOT
    camp = load_campaign(slug, root=base_root)
    if not camp:
        raise FileNotFoundError(f"Campaña no encontrada: {slug}")

    cid_norm = sss.normalize_company_name(company_id) or str(company_id).strip().lower()
    target_item = None
    for it in camp.get("items") or []:
        if not isinstance(it, dict):
            continue
        if it.get("company_id") == company_id or sss.normalize_company_name(it.get("company") or "") == cid_norm:
            target_item = it
            break

    if target_item is None:
        raise KeyError(f"Empresa no encontrada en la campaña: {company_id}")

    now_iso = datetime.now(timezone.utc).isoformat()
    prev_status = target_item.get("status")
    target_item["status"] = status
    target_item["updated_at"] = now_iso
    if subject is not None:
        target_item["subject"] = subject.strip()
    if body is not None:
        target_item["body"] = body.strip()
    if target_item.get("subject") or target_item.get("body"):
        to_addr = str(target_item.get("to_email") or "").strip()
        target_item["mailto_url"] = (
            f"mailto:{urllib.parse.quote(to_addr, safe='@.+_-')}?subject=" + urllib.parse.quote(target_item.get("subject") or "")
            + "&body=" + urllib.parse.quote(target_item.get("body") or "")
        )

    # Render draft on the fly if transitioning to ready without copy yet
    if status == "ready" and not target_item.get("body"):
        sample = render_outreach_sample(
            {
                "id": target_item.get("company_id"),
                "name": target_item.get("company"),
                "cities": target_item.get("cities") or [],
                "sector": target_item.get("sector") or "",
            },
            role_title=camp.get("role_title") or "AI Engineer",
            subject_tpl=camp.get("subject_tpl"),
            body_tpl=camp.get("body_tpl"),
            language=camp.get("language") or "es",
            root=base_root,
        )
        target_item["subject"] = sample["subject"]
        target_item["body"] = sample["body"]
        target_item["mailto_url"] = sample["mailto_url"]

    log = list(camp.get("activity_log") or [])
    log.insert(0, {
        "at": now_iso,
        "event": "status_changed",
        "company": target_item.get("company"),
        "detail": f"{target_item.get('company')}: {prev_status} → {status}",
    })
    camp["activity_log"] = log[:100]

    if status == "sent_manual" and sync_tracker:
        _append_tracker_manual_outreach(
            str(target_item.get("company") or ""),
            str(camp.get("role_title") or "Spontaneous Application"),
            str(target_item.get("web") or target_item.get("linkedin") or ""),
            base_root,
        )

    save_campaign(camp, root=base_root)
    return load_campaign(slug, root=base_root) or camp


def refresh_campaign_samples(
    slug: str,
    *,
    subject_tpl: str,
    body_tpl: str,
    company_id: str | None = None,
    use_ai: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Re-render drafts for all non-sent items (or a single company_id) after editing template."""
    base_root = Path(root) if root else ROOT
    camp = load_campaign(slug, root=base_root)
    if not camp:
        raise FileNotFoundError(f"Campaña no encontrada: {slug}")
    master = resume_schema.load_or_build_master_resume(base_root, persist=False)

    camp["subject_tpl"] = str(subject_tpl or camp.get("subject_tpl") or "")
    camp["body_tpl"] = str(body_tpl or camp.get("body_tpl") or "")
    lang = camp.get("language") or "es"
    rendered_count = 0

    for it in camp.get("items") or []:
        if not isinstance(it, dict):
            continue
        if company_id and it.get("company_id") != company_id:
            continue
        if it.get("status") in ("sent_manual", "replied", "interview", "excluded", "cancelled"):
            continue
        if it.get("status") == "ready" or company_id:
            sample = render_outreach_sample(
                {
                    "id": it.get("company_id"),
                    "name": it.get("company"),
                    "cities": it.get("cities") or [],
                    "sector": it.get("sector") or "",
                },
                role_title=camp.get("role_title") or "AI Engineer",
                subject_tpl=camp["subject_tpl"],
                body_tpl=camp["body_tpl"],
                resume=master,
                language=lang,
                use_ai=use_ai,
                root=base_root,
            )
            it["subject"] = sample["subject"]
            it["body"] = sample["body"]
            it["mailto_url"] = sample["mailto_url"]
            it["status"] = "ready"
            it["updated_at"] = datetime.now(timezone.utc).isoformat()
            rendered_count += 1

    log = list(camp.get("activity_log") or [])
    log.insert(0, {
        "at": datetime.now(timezone.utc).isoformat(),
        "event": "samples_refreshed",
        "detail": f"Actualizados {rendered_count} borrador(es) de plantilla",
    })
    camp["activity_log"] = log[:100]
    save_campaign(camp, root=base_root)
    return load_campaign(slug, root=base_root) or camp


def update_campaign_exclusions(
    slug: str,
    *,
    sectors_excluded: list[str] | None = None,
    manual_excluded: list[str] | None = None,
    manual_included: list[str] | None = None,
    root: Path | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Recompute campaign target list under updated exclusions while keeping sent statuses."""
    base_root = Path(root) if root else ROOT
    camp = load_campaign(slug, root=base_root)
    if not camp:
        raise FileNotFoundError(f"Campaña no encontrada: {slug}")

    prev_by_id = {
        str(it.get("company_id") or ""): it
        for it in (camp.get("items") or [])
        if isinstance(it, dict) and it.get("company_id")
    }

    new_secs = list(sectors_excluded) if sectors_excluded is not None else list(camp.get("sectors_excluded") or [])
    new_man_ex = list(manual_excluded) if manual_excluded is not None else list(camp.get("manual_excluded") or [])
    new_man_in = list(manual_included) if manual_included is not None else list(camp.get("manual_included") or [])

    rebuilt = create_campaign(
        role_title=str(camp.get("role_title") or "AI Engineer"),
        city="" if camp.get("city") == "Toda España" else str(camp.get("city") or ""),
        radius_km=float(camp.get("radius_km") or 0),
        language=str(camp.get("language") or "es"),
        sectors_excluded=new_secs,
        manual_excluded=new_man_ex,
        manual_included=new_man_in,
        subject_tpl=camp.get("subject_tpl"),
        body_tpl=camp.get("body_tpl"),
        sample_limit=5,
        use_ai=False,
        slug=slug,
        root=base_root,
        data=data,
    )
    # Restore any previously edited drafts or sent/replied statuses
    for it in rebuilt.get("items") or []:
        cid = str(it.get("company_id") or "")
        old = prev_by_id.get(cid)
        if old and old.get("status") in ("sent_manual", "replied", "interview", "ready"):
            it["status"] = old["status"]
            if old.get("body"):
                it["subject"] = old.get("subject") or ""
                it["body"] = old["body"]
                it["mailto_url"] = old.get("mailto_url") or ""

    rebuilt["activity_log"] = [{
        "at": datetime.now(timezone.utc).isoformat(),
        "event": "exclusions_updated",
        "detail": f"Filtros actualizados: {len(rebuilt.get('items') or [])} empresas elegibles",
    }] + (camp.get("activity_log") or [])[:80]
    save_campaign(rebuilt, root=base_root)
    return load_campaign(slug, root=base_root) or rebuilt


def build_proof_of_work_pitch(
    offer: dict[str, Any],
    *,
    resume: dict[str, Any] | None = None,
    language: str = "es",
    tone: str = "professional",
    use_ai: bool = False,
    gateway: lg.LLMGateway | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Generate a direct 1-paragraph 'Proof of Work' pitch (ever-co/jobs + go-job tones).

    Uses candidate's verified `stories` or top project/experience without inventing metrics.
    """
    base_root = Path(root) if root else ROOT
    master = resume if isinstance(resume, dict) else resume_schema.load_or_build_master_resume(base_root, persist=False)
    is_es = (language or "es").lower().startswith("es")
    tone_norm = (tone or "professional").strip().lower()
    if tone_norm not in ("professional", "friendly", "concise"):
        tone_norm = "professional"

    company = str((offer or {}).get("company") or "vuestro equipo").strip()
    role = str((offer or {}).get("title") or "este puesto").strip()
    skills = [str(s).strip() for s in ((offer or {}).get("matched_skills") or (offer or {}).get("skills") or []) if str(s).strip()][:3]

    stories = [s for s in (master.get("stories") or []) if isinstance(s, dict) and (s.get("action") or s.get("title"))]
    source_kind = "project"
    fact_summary = ""
    if stories:
        source_kind = "story"
        st = stories[0]
        fact_summary = " ".join(
            p for p in (
                str(st.get("title") or "").strip(),
                str(st.get("challenge") or "").strip(),
                str(st.get("action") or "").strip(),
                str(st.get("metric") or "").strip(),
            ) if p
        )
    else:
        rv = _resume_context_vars(master)
        fact_summary = rv["project_highlight"]

    stack_txt = ", ".join(skills) if skills else (_resume_context_vars(master)["top_skill"])
    if is_es:
        if tone_norm == "concise":
            pitch = (
                f"{company} — {role}: lo último que llevé a producción fue {fact_summary} ({stack_txt}). "
                f"Directo al grano: si encaja con lo que buscáis ahora mismo, podemos verlo en 15 min."
            )
        elif tone_norm == "friendly":
            pitch = (
                f"Hola equipo de {company}, me encantaría aportar en {role}. Hace poco construí {fact_summary} "
                f"con {stack_txt} y disfruto mucho resolviendo retos prácticos en equipo. Si buscáis a alguien "
                f"cercano y resolutivo desde el primer día, charlamos cuando queráis."
            )
        else:
            pitch = (
                f"Hola equipo de {company}, me postulo a {role}. Lo último relevante que entregué fue {fact_summary}, "
                f"trabajando con {stack_txt}. Prefiero ir directo a lo práctico: si necesitáis alguien que construya, "
                f"valide en producción y resuelva bloqueos técnicos reales desde la primera semana, encantado de comentarlo."
            )
    else:
        if tone_norm == "concise":
            pitch = (
                f"{company} — {role}: recently shipped {fact_summary} ({stack_txt}). "
                f"Happy to connect for 15 minutes if this aligns with your current priorities."
            )
        elif tone_norm == "friendly":
            pitch = (
                f"Hi {company} team! Really excited about {role}. I recently shipped {fact_summary} using {stack_txt} "
                f"and love collaborating closely on practical production problems. Would be great to chat!"
            )
        else:
            pitch = (
                f"Hi {company} team, applying for {role}. The latest concrete system I shipped is {fact_summary} "
                f"using {stack_txt}. Skipping formalities: if you want an engineer who ships cleanly, debugs production "
                f"issues fast, and drives measurable results from week one, I'd love to talk."
            )

    from_ai = False
    if use_ai:
        gw = gateway or lg.LLMGateway()
        if lg.gateway_is_alive(gw):
            prompt = (
                f"Write a crisp 1-paragraph Proof-of-Work note (tone={tone_norm}, {'Spanish' if is_es else 'English'}) "
                f"to apply for {role} at {company}.\n"
                f"Verified work to highlight: {fact_summary}\n"
                f"Relevant stack: {stack_txt}\n"
                "Rules: Zero generic cover-letter filler. Use ONLY the verified facts above; never invent numbers."
            )
            try:
                import pii_sanitizer
                safe_prompt = pii_sanitizer.sanitize_text_for_cloud(prompt)
            except Exception:
                safe_prompt = prompt
            try:
                ans = gw.generate(safe_prompt, system_prompt="Write one crisp human paragraph only.", tier=2).strip()
                if 40 <= len(ans) <= 750:
                    pitch = ans
                    from_ai = True
            except Exception:
                pass

    return {
        "ok": True,
        "pitch": pitch,
        "tone": tone_norm,
        "source": source_kind,
        "from_ai": from_ai,
    }


def _csv_safe_cell(val: Any) -> str:
    """Neutralize spreadsheet formula-injection characters before CSV serialization."""
    s = str(val if val is not None else "")
    stripped = s.lstrip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def export_campaign_csv(campaign: dict[str, Any]) -> str:
    """Serialize campaign outreach items as UTF-8 BOM CSV with formula-injection guard."""
    import io
    buf = io.StringIO()
    buf.write("\ufeff")
    cols = [
        "company",
        "domain",
        "batch",
        "sector",
        "to_email",
        "contact_role",
        "mx_verified",
        "source_url",
        "careers_url",
        "x_handle",
        "status",
        "subject",
        "updated_at",
    ]
    writer = csv.writer(buf)
    writer.writerow(cols)
    for it in (campaign or {}).get("items") or []:
        if not isinstance(it, dict):
            continue
        row = [
            it.get("company") or "",
            it.get("domain") or "",
            it.get("batch") or "",
            it.get("sector") or "",
            it.get("to_email") or "",
            it.get("contact_role") or "",
            "yes" if it.get("mx_verified") else "no",
            it.get("contact_source_url") or "",
            it.get("careers_url") or "",
            it.get("x_handle") or "",
            it.get("status") or "draft",
            it.get("subject") or "",
            it.get("updated_at") or "",
        ]
        writer.writerow([_csv_safe_cell(v) for v in row])
    return buf.getvalue()


def add_company_to_campaign(
    company_payload: dict[str, Any],
    *,
    slug: str = "yc_outreach",
    role_title: str = "Software / AI Engineer",
    language: str = "es",
    use_ai: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Add or update a single verified company inside a persistent outreach CRM campaign."""
    base_root = Path(root) if root else ROOT
    clean_slug = re.sub(r"[^a-zA-Z0-9_-]", "", str(slug or "yc_outreach")) or "yc_outreach"
    camp = load_campaign(clean_slug, root=base_root)
    lang = "en" if (language or "es").lower().startswith("en") else "es"
    defaults = DEFAULT_TEMPLATES[lang]
    now_iso = datetime.now(timezone.utc).isoformat()

    if not camp:
        camp = {
            "slug": clean_slug,
            "role_title": role_title,
            "city": str(company_payload.get("city") or "Remoto / Global"),
            "radius_km": None,
            "language": lang,
            "aliases": [],
            "sectors_excluded": [],
            "manual_excluded": [],
            "manual_included": [],
            "subject_tpl": defaults["subject"],
            "body_tpl": defaults["body"],
            "items": [],
            "activity_log": [
                {"at": now_iso, "event": "campaign_created", "detail": "Tablero CRM de startups y outreach iniciado"}
            ],
        }

    comp_name = str(company_payload.get("company") or company_payload.get("name") or "").strip()
    if not comp_name:
        raise ValueError("company es obligatorio")
    cid = str(company_payload.get("company_id") or company_payload.get("id") or sss.normalize_company_name(comp_name)).strip()
    to_email = str(company_payload.get("to_email") or "").strip()
    city_val = str(company_payload.get("city") or company_payload.get("all_locations") or "Remoto").strip()
    sector_val = str(company_payload.get("sector") or company_payload.get("industry") or "Tech").strip()
    about_val = str(company_payload.get("about_es") or company_payload.get("one_liner") or "").strip()

    master = resume_schema.load_or_build_master_resume(base_root, persist=False)
    sample = render_outreach_sample(
        {
            "id": cid,
            "name": comp_name,
            "cities": [city_val] if city_val else [],
            "sector": sector_val,
            "about_es": about_val,
            "about_en": about_val,
            "web": company_payload.get("web") or company_payload.get("website") or "",
            "to_email": to_email,
        },
        role_title=str(camp.get("role_title") or role_title),
        subject_tpl=camp.get("subject_tpl"),
        body_tpl=camp.get("body_tpl"),
        resume=master,
        language=str(camp.get("language") or lang),
        use_ai=use_ai,
        to_email=to_email,
        root=base_root,
    )

    entry = {
        "company_id": cid,
        "company": comp_name,
        "domain": str(company_payload.get("domain") or "").strip(),
        "batch": str(company_payload.get("batch") or "").strip(),
        "cities": [city_val] if city_val else [],
        "distance_km": None,
        "sector": sector_val,
        "web": str(company_payload.get("web") or company_payload.get("website") or "").strip(),
        "linkedin": str(company_payload.get("linkedin") or "").strip(),
        "to_email": to_email,
        "contact_role": str(company_payload.get("contact_role") or "").strip(),
        "contact_source_url": str(company_payload.get("contact_source_url") or company_payload.get("source_url") or "").strip(),
        "mx_verified": bool(company_payload.get("mx_verified", False)),
        "careers_url": str(company_payload.get("careers_url") or "").strip(),
        "x_handle": str(company_payload.get("x_handle") or "").strip(),
        "status": "ready",
        "subject": sample["subject"],
        "body": sample["body"],
        "mailto_url": sample["mailto_url"],
        "updated_at": now_iso,
    }

    items = list(camp.get("items") or [])
    idx = next((i for i, it in enumerate(items) if isinstance(it, dict) and it.get("company_id") == cid), None)
    if idx is not None:
        if items[idx].get("status") in ("sent_manual", "replied", "interview"):
            entry["status"] = items[idx]["status"]
        items[idx] = entry
    else:
        items.insert(0, entry)
    camp["items"] = items

    log = list(camp.get("activity_log") or [])
    log.insert(0, {"at": now_iso, "event": "company_added", "company": comp_name, "detail": f"Añadida al CRM: {comp_name}"})
    camp["activity_log"] = log[:100]

    save_campaign(camp, root=base_root)
    return load_campaign(clean_slug, root=base_root) or camp


def build_followup_sequence(
    offer: dict[str, Any],
    *,
    recipient_name: str = "",
    to_email: str = "",
    language: str = "es",
    root: Path | None = None,
) -> dict[str, Any]:
    """Generate 3 short human-in-the-loop follow-up drafts (+3d, +5d, +7d)."""
    base_root = Path(root) if root else ROOT
    master = resume_schema.load_or_build_master_resume(base_root, persist=False)
    rv = _resume_context_vars(master)
    company = str((offer or {}).get("company") or "vuestro equipo").strip()
    role = str((offer or {}).get("title") or "este puesto").strip()
    is_es = not (language or "es").lower().startswith("en")
    salute = f"Hola {recipient_name.strip()}," if recipient_name.strip() else (f"Hi {recipient_name.strip()}," if not is_es else "Hola,")
    if not recipient_name.strip() and is_es:
        salute = f"Hola equipo de {company},"

    to_addr = str(to_email or "").strip()
    if is_es:
        subj = f"Re: {role} en {company}"
        steps = [
            {
                "day_offset": 3,
                "label": "Día +3 · Aporte de valor",
                "body": f"{salute}\n\nRetomo brevemente mi mensaje sobre {role}. En mi último proyecto ({rv['project_highlight']}) trabajé justo con {rv['top_skill']}.\n\nSi os sirve, puedo compartir un caso concreto en 10 minutos.\n\nUn saludo,\n{rv['sender_name']}",
            },
            {
                "day_offset": 5,
                "label": "Día +5 · Pregunta directa",
                "body": f"{salute}\n\n¿Sigue abierto el proceso de {role} en {company} o hay otra persona en el equipo con quien deba hablar?\n\nGracias,\n{rv['sender_name']}",
            },
            {
                "day_offset": 7,
                "label": "Día +7 · Cierre elegante",
                "body": f"{salute}\n\nNo os robo más tiempo esta semana. Si más adelante necesitáis reforzar {role} con perfil de {rv['top_skill']}, encantado de retomarlo.\n\nUn saludo,\n{rv['sender_name']}",
            },
        ]
    else:
        subj = f"Re: {role} at {company}"
        steps = [
            {
                "day_offset": 3,
                "label": "Day +3 · Proof of work",
                "body": f"{salute}\n\nQuick follow-up on {role}. In {rv['project_highlight']} I worked directly with {rv['top_skill']}.\n\nHappy to share a brief walkthrough if useful.\n\nBest,\n{rv['sender_name']}",
            },
            {
                "day_offset": 5,
                "label": "Day +5 · Direct check",
                "body": f"{salute}\n\nIs {role} at {company} still open, or is there someone else on the team I should reach out to?\n\nThanks,\n{rv['sender_name']}",
            },
            {
                "day_offset": 7,
                "label": "Day +7 · Polite close",
                "body": f"{salute}\n\nI won't crowd your inbox further. If {role} priorities reopen later, I'd be glad to reconnect.\n\nBest,\n{rv['sender_name']}",
            },
        ]

    for st in steps:
        st["subject"] = subj
        st["mailto_url"] = (
            f"mailto:{urllib.parse.quote(to_addr, safe='@.+_-')}?subject="
            + urllib.parse.quote(subj)
            + "&body="
            + urllib.parse.quote(st["body"])
        )
    return {"ok": True, "company": company, "role": role, "to_email": to_addr, "followups": steps}


def build_freelance_proposal(
    offer: dict[str, Any],
    *,
    language: str = "es",
    root: Path | None = None,
) -> dict[str, Any]:
    """Generate a concise 1-tap freelance/Upwork-style bid tailored to client scope & budget."""
    base_root = Path(root) if root else ROOT
    master = resume_schema.load_or_build_master_resume(base_root, persist=False)
    rv = _resume_context_vars(master)
    title = str((offer or {}).get("title") or "este proyecto").strip()
    skills = [str(s).strip() for s in ((offer or {}).get("skills") or []) if str(s).strip()]
    top_sk = ", ".join(skills[:3]) if skills else rv["top_skill"]
    budget = (offer or {}).get("budget") or {}
    b_str = ""
    if isinstance(budget, dict) and (budget.get("min") or budget.get("max")):
        cur = str(budget.get("currency") or "USD").upper()
        b_min = budget.get("min") or budget.get("max")
        b_max = budget.get("max") or budget.get("min")
        unit = "/h" if budget.get("type") == "hourly" else ""
        b_str = f"{b_min}-{b_max} {cur}{unit}"
    is_es = not (language or "es").lower().startswith("en")
    if is_es:
        proposal = (
            f"Hola,\n\n"
            f"He revisado el alcance de \"{title}\" y encaja directo con mi experiencia en {top_sk}.\n\n"
            f"En un proyecto reciente ({rv['project_highlight']}) resolví un reto similar con foco en entrega rápida y código mantenible.\n\n"
            f"Propuesta inicial: primer hito funcional en 48-72h"
            + (f" dentro de vuestro rango ({b_str})" if b_str else "")
            + ".\n¿Hacemos una llamada breve de 15 min hoy para alinear requisitos y arrancar?\n\n"
            f"Un saludo,\n{rv['sender_name']}"
        )
    else:
        proposal = (
            f"Hi,\n\n"
            f"I read your brief for \"{title}\" and have direct production experience with {top_sk}.\n\n"
            f"Most recently in {rv['project_highlight']}, I delivered a similar scope with fast iteration and clean handoff.\n\n"
            f"Plan: working first milestone in 48-72h"
            + (f" within your {b_str} budget" if b_str else "")
            + ".\nOpen to a quick 15-min call today to align on specs and kick off?\n\n"
            f"Best,\n{rv['sender_name']}"
        )
    return {
        "ok": True,
        "title": title,
        "skills_used": skills[:4],
        "budget_label": b_str,
        "proposal": proposal,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob Spontaneous Outreach Draft Preview.")
    parser.add_argument("--company", default="Cabify", help="Company name")
    parser.add_argument("--role", default="AI Engineer", help="Target role")
    parser.add_argument("--language", default="es", help="es or en")
    args = parser.parse_args(argv)
    res = render_outreach_sample(
        {"name": args.company, "cities": ["Madrid"], "sector": "Movilidad"},
        role_title=args.role,
        language=args.language,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
