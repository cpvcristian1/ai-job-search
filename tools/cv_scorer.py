#!/usr/bin/env python3
"""Deterministic 27-Check AutoJob CV Score Engine (0 LLM tokens, stdlib only).

Evaluates a canonical resume (`resume_schema`) against 27 ATS & content quality
checks grouped into 4 categories (Content 9, Format 5, Optimization 2,
Best Practices 11) with seniority-aware limits and bilingual (ES/EN) support.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import keyword_scanner
    import resume_schema
    import verify_pdf
except ImportError:  # pragma: no cover
    from tools import keyword_scanner, resume_schema, verify_pdf

SENIORITY_LIMITS: dict[str, dict[str, Any]] = {
    "junior": {
        "max_pages": 1,
        "ideal_min_bullets": 2,
        "ideal_max_bullets": 6,
        "min_bullets": 2,
        "max_bullets": 6,
        "word_min": 300,
        "word_max": 800,
        "summary_required": False,
    },
    "mid": {
        "max_pages": 2,
        "ideal_min_bullets": 3,
        "ideal_max_bullets": 6,
        "min_bullets": 2,
        "max_bullets": 6,
        "word_min": 350,
        "word_max": 1000,
        "summary_required": True,
    },
    "senior": {
        "max_pages": 2,
        "ideal_min_bullets": 3,
        "ideal_max_bullets": 10,
        "min_bullets": 2,
        "max_bullets": 10,
        "word_min": 400,
        "word_max": 1599,
        "summary_required": True,
    },
}

_WEAK_VERB_RE = re.compile(
    r"^\s*(?:(?:i|we|yo|nosotros|nosotras)\s+)?(?:"
    r"helped(?:\s+with|\s+to)?|worked\s+(?:on|with)|responsible\s+for|assisted(?:\s+with|\s+in)?|"
    r"participated\s+in|tasked\s+with|duties\s+included|handled|dealt\s+with|did|made|used|"
    r"(?:fui|era|estuve)\s+(?:encargad[oa]|responsable)\s+de|"
    r"ayud[eé](?:\s+a|\s+en)?|particip[eé]\s+en|encargad[oa]\s+de|responsable\s+de|"
    r"trabaj[eé]\s+(?:en|con)|colabor[eé]\s+(?:en|con)|apoy[eé]\s+(?:en|a)|realiz[aá]ba|"
    r"realic[eé]\s+tareas\s+de"
    r")\b",
    re.IGNORECASE,
)

_PRONOUN_RE = re.compile(
    r"(?:(?-i:\bI\b)|\b(?:me|my|myself|we|our|ours|yo|mi|mis|conmigo|nosotros|nosotras|nuestro|nuestra|nuestros|nuestras)\b)",
    re.IGNORECASE,
)

_BUZZWORD_RE = re.compile(
    r"\b(?:"
    r"hardworking|hard[- ]working|team\s+player|go[- ]getter|synergy|self[- ]starter|"
    r"passionate|rockstar|ninja|guru|thought\s+leader|results[- ]driven|detail[- ]oriented|"
    r"proactiv[oa]|trabaj[oa]\s+en\s+equipo|apasionad[oa]|"
    r"(?:perfil|profesional|persona|actitud)\s+(?:din[aá]mic[oa]|resolutiv[oa])|"
    r"orientad[oa]\s+a\s+resultados|don\s+de\s+gentes|multitarea"
    r")\b",
    re.IGNORECASE,
)

_PASSIVE_RE = re.compile(
    r"\b(?:"
    r"(?:was|were|been|being)\s+[a-z]+ed|"
    r"(?:fue|fueron|ha\s+sido|han\s+sido|siendo)\s+[a-záéíóúñ]+(?:ad[oa]s?|id[oa]s?|t[oa]s?|s[oa]s?|ch[oa]s?)"
    r")\b",
    re.IGNORECASE,
)

_FILLER_RE = re.compile(
    r"\b(?:"
    r"basically|actually|very|really|just|simply|various|several|"
    r"b[aá]sicamente|realmente|muy|simplemente|vari[oa]s|divers[oa]s|bastante"
    r")\b|\betc\.",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_NON_ASCII_DASH_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")
_ABBREV_MONTH_RE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Ene|Abr|Ago|Dic|Set)\.?(?=\s+(?:19|20)\d{2})",
    re.IGNORECASE,
)

# Tokens that contain digits but are tech/model names rather than impact metrics
_TECH_DIGIT_NOISE_RE = re.compile(
    r"\b(?:[23]D|STM32[A-Z0-9]*|ARMv?\d+|v\d+(?:\.\d+)*|V\d+|L\d+|ES6|UTF-?8|ISO\d+|C\+\+\d*|Python\s*3|GPT-?\d[\w.]*|Qwen[\d.]*)\b",
    re.IGNORECASE,
)
_METRIC_NUMBER_RE = re.compile(r"(?:[+\-~€$]|\b)\d+(?:[.,]\d+)?(?:\s*(?:%|k|M|B|x|ms|s|min|h|hrs))?", re.IGNORECASE)


def _has_quantified_metric(bullet: str) -> bool:
    stripped = _TECH_DIGIT_NOISE_RE.sub(" ", bullet or "")
    stripped = _YEAR_RE.sub(" ", stripped)
    return bool(_METRIC_NUMBER_RE.search(stripped))


def _starts_upper_and_ends_clean(bullet: str) -> bool:
    s = (bullet or "").strip()
    if not s:
        return False
    first_alpha = next((ch for ch in s if ch.isalpha()), None)
    if first_alpha is not None and not first_alpha.isupper():
        return False
    return s[-1] in (".", "!", "?") or s[-1].isalnum() or s[-1] in (")", "%", "+")


def _ends_with_punctuation(bullet: str) -> bool:
    s = (bullet or "").strip()
    return bool(s) and s[-1] in (".", "!", "?")


def _check_result(
    *,
    cid: str,
    category: str,
    name: str,
    max_points: float,
    earned_points: float,
    severity: str,
    detail: str,
    locations: list[dict[str, Any]] | None = None,
    warn_only: bool = False,
) -> dict[str, Any]:
    ratio = (earned_points / max_points) if max_points > 0 else 1.0
    if ratio >= 0.999:
        status = "pass"
    elif warn_only or ratio >= 0.5 or severity == "warning":
        status = "warning"
    else:
        status = "fail"
    return {
        "id": cid,
        "category": category,
        "name": name,
        "status": status,
        "severity": severity,
        "max_points": round(max_points, 2),
        "earned_points": round(max(0.0, min(max_points, earned_points)), 2),
        "penalty": round(max(0.0, max_points - earned_points), 2),
        "detail": detail,
        "locations": locations or [],
    }


def _collect_bullet_entries(resume: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    exp_entries = [
        e for e in (resume.get("experience") or [])
        if isinstance(e, dict) and e.get("enabled", True)
    ]
    proj_entries = [
        p for p in (resume.get("projects") or [])
        if isinstance(p, dict) and p.get("enabled", True)
    ]
    return exp_entries, proj_entries


def _parse_font_pt_from_typ(typ_path: Path | None) -> float | None:
    if not typ_path or not Path(typ_path).is_file():
        return None
    try:
        txt = Path(typ_path).read_text(encoding="utf-8", errors="replace")
        m = re.search(r"#set\s+text\([^)]*\bsize:\s*([\d.]+)pt", txt)
        if m:
            return float(m.group(1))
    except Exception:
        return None
    return None


def score_resume(
    resume: dict[str, Any],
    *,
    job_description: str = "",
    job_title: str = "",
    explicit_skills: list[str] | None = None,
    pdf_path: Path | None = None,
    typ_path: Path | None = None,
    font_size_pt: float | None = None,
) -> dict[str, Any]:
    """Run all 27 AutoJob CV checks and return a 0-100 report with actionable locations."""
    if not isinstance(resume, dict):
        raise ValueError("resume must be a dict")

    raw_seniority = str(resume.get("seniority_level") or "").strip().lower()
    seniority = raw_seniority if raw_seniority in SENIORITY_LIMITS else "mid"
    limits = SENIORITY_LIMITS[seniority]

    exp_entries, proj_entries = _collect_bullet_entries(resume)
    all_bullet_containers = [("experience", e) for e in exp_entries] + [("projects", p) for p in proj_entries]

    ats_preview_text = resume_schema.render_ats_plaintext(resume)
    word_count = len(re.findall(r"\S+", ats_preview_text))
    estimated_pages = max(1, (word_count + 549) // 550) if word_count else 1

    pdf_info: dict[str, Any] | None = None
    if pdf_path is not None and Path(pdf_path).is_file():
        pdf_info = verify_pdf.detect_pdf_ats_risks(Path(pdf_path))
        actual_pages = pdf_info.get("pages", estimated_pages)
    else:
        actual_pages = estimated_pages

    inferred_font_pt = font_size_pt if font_size_pt is not None else _parse_font_pt_from_typ(typ_path)
    if inferred_font_pt is None:
        inferred_font_pt = 10.0

    checks: list[dict[str, Any]] = []

    # ============================================================
    # 1. CONTENT (9 checks — 36 pts)
    # ============================================================
    flat_bullets: list[tuple[str, str, int, str]] = []
    for sec_name, container in all_bullet_containers:
        cid = str(container.get("id") or "")
        for b_idx, b in enumerate(container.get("bullets") or []):
            bs = str(b).strip()
            if bs:
                flat_bullets.append((sec_name, cid, b_idx, bs))

    # 1. bullet_capital_and_punctuation (5 pts, critical)
    if not flat_bullets:
        checks.append(_check_result(
            cid="bullet_capital_and_punctuation",
            category="content",
            name="Mayúscula inicial y punto final en bullets",
            max_points=5.0,
            earned_points=0.0,
            severity="critical",
            detail="No hay bullets activos para evaluar.",
        ))
    else:
        bad_locs = []
        for sec, eid, b_idx, bs in flat_bullets:
            first_alpha = next((ch for ch in bs if ch.isalpha()), None)
            upper_ok = first_alpha is None or first_alpha.isupper()
            punct_ok = _ends_with_punctuation(bs)
            if not (upper_ok and punct_ok):
                bad_locs.append({"section": sec, "entry_id": eid, "bullet_index": b_idx, "text": bs[:80]})
        pass_ratio = 1.0 - (len(bad_locs) / len(flat_bullets))
        checks.append(_check_result(
            cid="bullet_capital_and_punctuation",
            category="content",
            name="Mayúscula inicial y punto final en bullets",
            max_points=5.0,
            earned_points=5.0 * pass_ratio,
            severity="critical",
            detail="Todos los bullets comienzan en mayúscula y cierran con puntuación." if not bad_locs else f"{len(bad_locs)} bullet(s) sin mayúscula inicial o punto final.",
            locations=bad_locs[:10],
        ))

    # 2. bullet_min_length (4 pts, warning) — <= 5 words
    if not flat_bullets:
        checks.append(_check_result(
            cid="bullet_min_length",
            category="content",
            name="Longitud mínima de bullets (>5 palabras)",
            max_points=4.0,
            earned_points=0.0,
            severity="warning",
            detail="No hay bullets activos.",
        ))
    else:
        short_locs = [
            {"section": sec, "entry_id": eid, "bullet_index": b_idx, "text": bs[:80]}
            for sec, eid, b_idx, bs in flat_bullets
            if len(bs.split()) <= 5
        ]
        pass_ratio = 1.0 - (len(short_locs) / len(flat_bullets))
        checks.append(_check_result(
            cid="bullet_min_length",
            category="content",
            name="Longitud mínima de bullets (>5 palabras)",
            max_points=4.0,
            earned_points=4.0 * pass_ratio,
            severity="warning",
            detail="Todos los bullets desarrollan suficiente contexto (>5 palabras)." if not short_locs else f"{len(short_locs)} bullet(s) demasiado breves (≤5 palabras).",
            locations=short_locs[:10],
        ))

    # 3. quantified_impact_ratio (6 pts, critical) — >35% per experience role
    if not exp_entries:
        checks.append(_check_result(
            cid="quantified_impact_ratio",
            category="content",
            name="Impacto cuantificado (>35% bullets con métricas por puesto)",
            max_points=6.0,
            earned_points=0.0,
            severity="critical",
            detail="Añade al menos un puesto con logros cuantificables.",
        ))
    else:
        role_scores: list[float] = []
        weak_roles: list[dict[str, Any]] = []
        for exp in exp_entries:
            bullets = [str(b).strip() for b in (exp.get("bullets") or []) if str(b).strip()]
            if not bullets:
                role_scores.append(0.0)
                weak_roles.append({"section": "experience", "entry_id": exp.get("id", ""), "text": f"{exp.get('role', '')} ({exp.get('company', '')}): sin bullets"})
                continue
            metric_cnt = sum(1 for b in bullets if _has_quantified_metric(b))
            pct = metric_cnt / len(bullets)
            if pct > 0.35:
                role_scores.append(1.0)
            else:
                role_scores.append(pct / 0.36)
                weak_roles.append({
                    "section": "experience",
                    "entry_id": exp.get("id", ""),
                    "text": f"{exp.get('role', '')} en {exp.get('company', '')}: {metric_cnt}/{len(bullets)} ({int(pct*100)}% < 35%)",
                })
        avg_ratio = sum(role_scores) / len(role_scores)
        checks.append(_check_result(
            cid="quantified_impact_ratio",
            category="content",
            name="Impacto cuantificado (>35% bullets con métricas por puesto)",
            max_points=6.0,
            earned_points=6.0 * avg_ratio,
            severity="critical",
            detail="Cada puesto supera el 35% de bullets con cifras/métricas reales." if not weak_roles else f"{len(weak_roles)} puesto(s) por debajo del 35% de bullets cuantificados.",
            locations=weak_roles,
        ))

    # 4. bullets_per_role_ideal (4 pts, warning) — ideal 3..6 (3..10 senior)
    if not exp_entries:
        checks.append(_check_result(
            cid="bullets_per_role_ideal",
            category="content",
            name=f"Densidad óptima por puesto ({limits['ideal_min_bullets']}-{limits['ideal_max_bullets']} bullets)",
            max_points=4.0,
            earned_points=0.0,
            severity="warning",
            detail="No hay experiencia profesional activa.",
        ))
    else:
        bad_density = []
        for exp in exp_entries:
            cnt = len([b for b in (exp.get("bullets") or []) if str(b).strip()])
            if cnt < limits["ideal_min_bullets"] or cnt > limits["ideal_max_bullets"]:
                bad_density.append({
                    "section": "experience",
                    "entry_id": exp.get("id", ""),
                    "text": f"{exp.get('role', '')}: {cnt} bullet(s)",
                })
        ratio = 1.0 - (len(bad_density) / len(exp_entries))
        checks.append(_check_result(
            cid="bullets_per_role_ideal",
            category="content",
            name=f"Densidad óptima por puesto ({limits['ideal_min_bullets']}-{limits['ideal_max_bullets']} bullets)",
            max_points=4.0,
            earned_points=4.0 * ratio,
            severity="warning",
            detail="Todos los puestos están en el rango óptimo de bullets." if not bad_density else f"{len(bad_density)} puesto(s) fuera del rango ideal ({limits['ideal_min_bullets']}-{limits['ideal_max_bullets']}).",
            locations=bad_density,
        ))

    # 5-9. Linguistic wording checks
    def _scan_bullets_regex(pattern: re.Pattern[str], include_summary: bool = False) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        if include_summary and (resume.get("summary") or "").strip():
            m = pattern.search(str(resume["summary"]))
            if m:
                hits.append({"section": "summary", "entry_id": "summary", "bullet_index": 0, "match": m.group(0), "text": str(resume["summary"])[:80]})
        for sec, eid, b_idx, bs in flat_bullets:
            m = pattern.search(bs)
            if m:
                hits.append({"section": sec, "entry_id": eid, "bullet_index": b_idx, "match": m.group(0), "text": bs[:80]})
        return hits

    total_text_units = max(1, len(flat_bullets))

    weak_hits = _scan_bullets_regex(_WEAK_VERB_RE)
    checks.append(_check_result(
        cid="weak_action_verbs",
        category="content",
        name="Sin verbos débiles al inicio",
        max_points=4.0,
        earned_points=4.0 * max(0.0, 1.0 - len(weak_hits) / total_text_units),
        severity="warning",
        detail="Inicio directo con verbos de acción concretos." if not weak_hits else f"{len(weak_hits)} bullet(s) abren con verbos débiles ({', '.join(h['match'] for h in weak_hits[:3])}).",
        locations=weak_hits[:8],
    ))

    pron_hits = _scan_bullets_regex(_PRONOUN_RE, include_summary=True)
    checks.append(_check_result(
        cid="no_personal_pronouns",
        category="content",
        name="Sin pronombres personales (yo/mi/I/my)",
        max_points=3.0,
        earned_points=3.0 if not pron_hits else max(0.0, 3.0 * (1.0 - len(pron_hits) / (total_text_units + 1))),
        severity="warning",
        detail="Redacción impersonal profesional en todo el CV." if not pron_hits else f"{len(pron_hits)} aparición(es) de pronombres personales ({', '.join(h['match'] for h in pron_hits[:3])}).",
        locations=pron_hits[:8],
    ))

    buzz_hits = _scan_bullets_regex(_BUZZWORD_RE, include_summary=True)
    checks.append(_check_result(
        cid="no_buzzwords",
        category="content",
        name="Sin buzzwords ni clichés vacíos",
        max_points=4.0,
        earned_points=4.0 if not buzz_hits else max(0.0, 4.0 * (1.0 - len(buzz_hits) / (total_text_units + 1))),
        severity="warning",
        detail="Contenido factual libre de tópicos genéricos." if not buzz_hits else f"{len(buzz_hits)} cliché(s) detectado(s) ({', '.join(h['match'] for h in buzz_hits[:3])}).",
        locations=buzz_hits[:8],
    ))

    passive_hits = _scan_bullets_regex(_PASSIVE_RE, include_summary=True)
    checks.append(_check_result(
        cid="no_passive_voice",
        category="content",
        name="Voz activa (evitar voz pasiva)",
        max_points=3.0,
        earned_points=3.0 if not passive_hits else max(0.0, 3.0 * (1.0 - len(passive_hits) / (total_text_units + 1))),
        severity="warning",
        detail="Voz activa consistente en logros." if not passive_hits else f"{len(passive_hits)} construcción(es) en voz pasiva.",
        locations=passive_hits[:8],
    ))

    filler_hits = _scan_bullets_regex(_FILLER_RE, include_summary=True)
    checks.append(_check_result(
        cid="no_filler_words",
        category="content",
        name="Sin palabras de relleno",
        max_points=3.0,
        earned_points=3.0 if not filler_hits else max(0.0, 3.0 * (1.0 - len(filler_hits) / (total_text_units + 1))),
        severity="warning",
        detail="Redacción concisa sin relleno." if not filler_hits else f"{len(filler_hits)} palabra(s) de relleno detectada(s) ({', '.join(h['match'] for h in filler_hits[:3])}).",
        locations=filler_hits[:8],
    ))

    # ============================================================
    # 2. FORMAT (5 checks — 26 pts)
    # ============================================================
    # 10. page_length (10 pts, critical — heaviest check)
    max_p = limits["max_pages"]
    if actual_pages <= max_p:
        p_earned = 10.0
        p_detail = f"{actual_pages} página(s) (límite para nivel {seniority}: ≤{max_p})."
    elif actual_pages == max_p + 1:
        p_earned = 3.0
        p_detail = f"Excede el límite ({actual_pages} págs vs máximo {max_p} para {seniority})."
    else:
        p_earned = 0.0
        p_detail = f"Demasiado extenso ({actual_pages} págs vs máximo {max_p} para {seniority})."
    checks.append(_check_result(
        cid="page_length",
        category="format",
        name="Longitud de páginas adecuada al nivel",
        max_points=10.0,
        earned_points=p_earned,
        severity="critical",
        detail=p_detail,
    ))

    # 11. ats_single_column_clean (6 pts, critical)
    if pdf_info is not None:
        ats_issues = []
        if pdf_info.get("is_image_pdf"):
            ats_issues.append("PDF basado en imagen sin capa de texto legible")
        if pdf_info.get("has_complex_layout"):
            ats_issues.append("estructura compleja o multicolumna detectada")
        if pdf_info.get("garbled_tokens", 0) > 0:
            ats_issues.append(f"{pdf_info['garbled_tokens']} tokens corruptos (cid:/U+FFFD)")
        ats_ok = not ats_issues
        ats_detail = "PDF parseable en 1 columna sin problemas." if ats_ok else "; ".join(ats_issues)
        ats_earned = 6.0 if ats_ok else (2.0 if not pdf_info.get("is_image_pdf") else 0.0)
    else:
        ats_earned = 6.0 if ats_preview_text else 0.0
        ats_detail = "Formato canónico 1 columna sin tablas ni cajas de texto." if ats_preview_text else "CV vacío."
    checks.append(_check_result(
        cid="ats_single_column_clean",
        category="format",
        name="Formato ATS limpio (1 columna, sin tablas/imagen)",
        max_points=6.0,
        earned_points=ats_earned,
        severity="critical",
        detail=ats_detail,
    ))

    # 12. font_size_range (3 pts, warning) — 8.5..11.0 pt
    font_ok = 8.5 <= inferred_font_pt <= 11.0
    checks.append(_check_result(
        cid="font_size_range",
        category="format",
        name="Tamaño de fuente legible (8.5–11 pt)",
        max_points=3.0,
        earned_points=3.0 if font_ok else 0.0,
        severity="warning",
        detail=f"Fuente cuerpo: {inferred_font_pt:g} pt." + ("" if font_ok else " Ajustar entre 8.5pt y 11pt."),
    ))

    # 13. role_max_bullets (4 pts, critical)
    over_roles = [
        {"section": "experience", "entry_id": e.get("id", ""), "text": f"{e.get('role', '')}: {len([b for b in (e.get('bullets') or []) if str(b).strip()])} bullets"}
        for e in exp_entries
        if len([b for b in (e.get("bullets") or []) if str(b).strip()]) > limits["max_bullets"]
    ]
    checks.append(_check_result(
        cid="role_max_bullets",
        category="format",
        name=f"Máximo de bullets por puesto (≤{limits['max_bullets']})",
        max_points=4.0,
        earned_points=4.0 * (1.0 - len(over_roles) / max(1, len(exp_entries))) if exp_entries else 0.0,
        severity="critical",
        detail="Ningún puesto supera el máximo de bullets." if not over_roles else f"{len(over_roles)} puesto(s) con exceso de bullets (>{limits['max_bullets']}).",
        locations=over_roles,
    ))

    # 14. role_min_bullets (3 pts, warning)
    under_roles = [
        {"section": "experience", "entry_id": e.get("id", ""), "text": f"{e.get('role', '')}: {len([b for b in (e.get('bullets') or []) if str(b).strip()])} bullet(s)"}
        for e in exp_entries
        if len([b for b in (e.get("bullets") or []) if str(b).strip()]) < limits["min_bullets"]
    ]
    checks.append(_check_result(
        cid="role_min_bullets",
        category="format",
        name="Mínimo de bullets por puesto (≥2)",
        max_points=3.0,
        earned_points=3.0 * (1.0 - len(under_roles) / max(1, len(exp_entries))) if exp_entries else 0.0,
        severity="warning",
        detail="Todos los puestos tienen al menos 2 bullets." if not under_roles else f"{len(under_roles)} puesto(s) con menos de 2 bullets.",
        locations=under_roles,
    ))

    # ============================================================
    # 3. OPTIMIZATION (2 checks — 12 pts)
    # ============================================================
    target_kw_list = [str(k).strip() for k in (resume.get("target_keywords") or []) if str(k).strip()]
    has_jd_context = bool(job_description.strip() or job_title.strip() or explicit_skills or target_kw_list)
    keyword_summary: dict[str, Any] | None = None
    if has_jd_context:
        merged_explicit = list(explicit_skills or []) + [k for k in target_kw_list if k not in (explicit_skills or [])]
        keyword_summary = keyword_scanner.scan_resume_against_job(
            ats_preview_text,
            job_title=job_title,
            job_description=job_description,
            explicit_skills=merged_explicit or None,
        )
        cov = float(keyword_summary.get("coverage_pct") or 0.0)
        if cov >= 45.0:
            kw_earned = 8.0
            kw_detail = f"CV orientado a la vacante ({cov}% de cobertura en keywords objetivo)."
        elif cov > 0.0:
            kw_earned = 8.0 * (cov / 45.0)
            kw_detail = f"Cobertura parcial de keywords ({cov}% < 45% recomendado). Añade las keywords faltantes verificables."
        else:
            kw_earned = 2.0
            kw_detail = "Oferta vinculada pero sin coincidencia de keywords clave todavía."
    else:
        kw_earned = 0.0
        kw_detail = "Sin oferta objetivo vinculada: pega o selecciona una vacante para activar la optimización ATS."
    checks.append(_check_result(
        cid="target_keywords_linked",
        category="optimization",
        name="Keywords objetivo de vacante vinculadas",
        max_points=8.0,
        earned_points=kw_earned,
        severity="warning" if not has_jd_context else "critical",
        detail=kw_detail,
        warn_only=not has_jd_context,
    ))

    # 16. experience_level_set (4 pts, warning)
    level_explicit = raw_seniority in SENIORITY_LIMITS
    checks.append(_check_result(
        cid="experience_level_set",
        category="optimization",
        name="Nivel de seniority configurado",
        max_points=4.0,
        earned_points=4.0 if level_explicit else 0.0,
        severity="warning",
        detail=f"Nivel configurado: {seniority}." if level_explicit else "Define seniority_level (junior/mid/senior) para calibrar límites.",
    ))

    # ============================================================
    # 4. BEST PRACTICES (11 checks — 26 pts)
    # ============================================================
    contact = resume.get("contact") or {}

    # 17. valid_email (3 pts, critical)
    email = str(contact.get("email") or "").strip()
    email_ok = bool(_EMAIL_RE.match(email))
    checks.append(_check_result(
        cid="valid_email",
        category="best_practices",
        name="Email de contacto válido",
        max_points=3.0,
        earned_points=3.0 if email_ok else 0.0,
        severity="critical",
        detail="Email válido." if email_ok else "Falta un correo electrónico válido en el encabezado.",
    ))

    # 18. valid_phone (2 pts, warning)
    phone_digits = re.sub(r"\D", "", str(contact.get("phone") or ""))
    phone_ok = 8 <= len(phone_digits) <= 15
    checks.append(_check_result(
        cid="valid_phone",
        category="best_practices",
        name="Teléfono de contacto válido",
        max_points=2.0,
        earned_points=2.0 if phone_ok else 0.0,
        severity="warning",
        detail="Teléfono válido." if phone_ok else "Añade un teléfono con prefijo (8-15 dígitos).",
    ))

    # 19. project_or_activity_org (2 pts, warning)
    if not proj_entries:
        checks.append(_check_result(
            cid="project_or_activity_org",
            category="best_practices",
            name="Contexto/organización en proyectos",
            max_points=2.0,
            earned_points=2.0,
            severity="warning",
            detail="Sin proyectos adicionales activos (no aplica penalización).",
        ))
    else:
        missing_org = [
            {"section": "projects", "entry_id": p.get("id", ""), "text": str(p.get("name", ""))}
            for p in proj_entries
            if not (str(p.get("organization") or "").strip() or str(p.get("tech") or "").strip())
        ]
        checks.append(_check_result(
            cid="project_or_activity_org",
            category="best_practices",
            name="Contexto/organización en proyectos",
            max_points=2.0,
            earned_points=2.0 * (1.0 - len(missing_org) / len(proj_entries)),
            severity="warning",
            detail="Todos los proyectos especifican organización o stack." if not missing_org else f"{len(missing_org)} proyecto(s) sin organización o stack asociado.",
            locations=missing_org,
        ))

    # 20. skills_section_present (3 pts, critical)
    active_skills = [s for s in (resume.get("skills") or []) if isinstance(s, dict) and s.get("enabled", True)]
    total_skill_items = sum(len(s.get("items") or []) for s in active_skills)
    checks.append(_check_result(
        cid="skills_section_present",
        category="best_practices",
        name="Sección de competencias técnicas completa",
        max_points=3.0,
        earned_points=3.0 if total_skill_items >= 5 else (1.5 if total_skill_items >= 2 else 0.0),
        severity="critical",
        detail=f"{total_skill_items} competencias técnicas activas." if total_skill_items >= 5 else "Incluye al menos 5 competencias técnicas clave.",
    ))

    # 21. experience_dates_present (3 pts, critical) + ASCII dash guard
    date_problems = []
    if exp_entries:
        for e in exp_entries:
            dur = str(e.get("duration") or "").strip()
            has_year = bool(_YEAR_RE.search(dur))
            has_non_ascii_dash = bool(_NON_ASCII_DASH_RE.search(dur))
            if not dur or not has_year or has_non_ascii_dash:
                why = "guion Unicode no-ASCII en fecha" if has_non_ascii_dash else "falta rango de fechas con año"
                date_problems.append({"section": "experience", "entry_id": e.get("id", ""), "text": f"{e.get('role', '')}: {why} ({dur})"})
        if pdf_info and pdf_info.get("non_ascii_dates"):
            for nd in pdf_info["non_ascii_dates"]:
                date_problems.append({"section": "pdf", "entry_id": "dates", "text": f"{nd['codepoint']} en {nd['line'][:60]}"})
        ratio = max(0.0, 1.0 - len(date_problems) / len(exp_entries))
    else:
        ratio = 0.0
        date_problems.append({"section": "experience", "entry_id": "none", "text": "Sin experiencia con fechas"})
    checks.append(_check_result(
        cid="experience_dates_present",
        category="best_practices",
        name="Fechas completas con guion ASCII en cada puesto",
        max_points=3.0,
        earned_points=3.0 * ratio,
        severity="critical",
        detail="Todas las fechas usan años claros y guion ASCII ('-')." if not date_problems else f"{len(date_problems)} incidencia(s) de fechas.",
        locations=date_problems[:6],
    ))

    # 22. dates_full_months (2 pts, warning)
    abbrev_locs = []
    for e in exp_entries:
        dur = str(e.get("duration") or "")
        if _ABBREV_MONTH_RE.search(dur):
            abbrev_locs.append({"section": "experience", "entry_id": e.get("id", ""), "text": f"{e.get('role', '')}: {dur}"})
    checks.append(_check_result(
        cid="dates_full_months",
        category="best_practices",
        name="Meses completos o formato numérico consistente",
        max_points=2.0,
        earned_points=2.0 if not abbrev_locs else 0.0,
        severity="warning",
        detail="Formato de meses consistente sin abreviaturas ambiguas." if not abbrev_locs else f"{len(abbrev_locs)} fecha(s) con mes abreviado (usa mes completo o YYYY-MM).",
        locations=abbrev_locs,
    ))

    # 23 & 24. summary checks
    summary_text = str(resume.get("summary") or "").strip()
    summary_words = len(summary_text.split()) if summary_text else 0
    if summary_words == 0:
        sum_len_pts = 0.0 if limits["summary_required"] else 2.0
        sum_len_detail = "Sin resumen profesional."
    elif 25 <= summary_words <= 90:
        sum_len_pts = 2.0
        sum_len_detail = f"Resumen equilibrado ({summary_words} palabras)."
    else:
        sum_len_pts = 1.0
        sum_len_detail = f"Resumen de {summary_words} palabras (ideal: 25-90 palabras / 3-4 líneas)."
    checks.append(_check_result(
        cid="summary_length",
        category="best_practices",
        name="Longitud del perfil/resumen (25–90 palabras)",
        max_points=2.0,
        earned_points=sum_len_pts,
        severity="warning",
        detail=sum_len_detail,
    ))

    sum_req_ok = (not limits["summary_required"]) or summary_words > 0
    checks.append(_check_result(
        cid="summary_present_for_seniority",
        category="best_practices",
        name="Resumen profesional incluido",
        max_points=2.0,
        earned_points=2.0 if sum_req_ok else 0.0,
        severity="warning",
        detail="Resumen profesional presente." if sum_req_ok else f"Recomendado incluir resumen/elevator pitch para nivel {seniority}.",
    ))

    # 25. word_count_range (3 pts, warning)
    w_min, w_max = limits["word_min"], limits["word_max"]
    if w_min <= word_count <= w_max:
        w_pts = 3.0
        w_detail = f"{word_count} palabras totales (rango óptimo {w_min}-{w_max})."
    elif word_count < w_min:
        w_pts = round(3.0 * (word_count / max(1, w_min)), 2)
        w_detail = f"Contenido corto ({word_count} palabras; recomendado {w_min}-{w_max})."
    else:
        w_pts = 1.0
        w_detail = f"Demasiado texto ({word_count} palabras; máximo recomendado {w_max})."
    checks.append(_check_result(
        cid="word_count_range",
        category="best_practices",
        name=f"Volumen total de palabras ({w_min}–{w_max})",
        max_points=3.0,
        earned_points=w_pts,
        severity="warning",
        detail=w_detail,
    ))

    # 26. no_photo (2 pts, warning)
    no_photo_ok = not bool(resume.get("has_photo", False))
    checks.append(_check_result(
        cid="no_photo",
        category="best_practices",
        name="Sin fotografía incrustada (estándar ATS)",
        max_points=2.0,
        earned_points=2.0 if no_photo_ok else 0.0,
        severity="warning",
        detail="Sin imagen/foto que confunda al parser." if no_photo_ok else "Elimina la fotografía incrustada para máxima compatibilidad ATS internacional.",
    ))

    # 27. clean_filename (2 pts, warning)
    slug = str((pdf_path.stem if pdf_path else resume.get("name_slug")) or "").strip()
    bad_generic = slug.lower() in ("", "cv", "resume", "curriculum", "document", "untitled")
    clean_ascii = bool(slug) and bool(re.fullmatch(r"[A-Za-z0-9_\-]+", slug))
    fn_ok = clean_ascii and not bad_generic
    checks.append(_check_result(
        cid="clean_filename",
        category="best_practices",
        name="Nombre de archivo limpio y descriptivo",
        max_points=2.0,
        earned_points=2.0 if fn_ok else 0.0,
        severity="warning",
        detail=f"Identificador limpio: {slug}." if fn_ok else "Usa un nombre ASCII sin espacios (ej. cv_nombre_rol).",
    ))

    # Aggregate category subtotals and overall score
    categories: dict[str, dict[str, Any]] = {}
    for cat_key in ("content", "format", "optimization", "best_practices"):
        cat_checks = [c for c in checks if c["category"] == cat_key]
        cat_max = round(sum(c["max_points"] for c in cat_checks), 2)
        cat_earned = round(sum(c["earned_points"] for c in cat_checks), 2)
        cat_pct = round((cat_earned / cat_max) * 100.0, 1) if cat_max > 0 else 100.0
        categories[cat_key] = {
            "earned": cat_earned,
            "max": cat_max,
            "pct": cat_pct,
            "checks": cat_checks,
        }

    total_score = int(round(sum(c["earned_points"] for c in checks)))
    total_score = max(0, min(100, total_score))

    if total_score >= 89:
        grade = "Excelente"
    elif total_score >= 75:
        grade = "Bueno"
    elif total_score >= 60:
        grade = "Mejorable"
    else:
        grade = "Crítico"

    pass_cnt = sum(1 for c in checks if c["status"] == "pass")
    warn_cnt = sum(1 for c in checks if c["status"] == "warning")
    fail_cnt = sum(1 for c in checks if c["status"] == "fail")

    top_issues = sorted(
        (c for c in checks if c["status"] != "pass"),
        key=lambda c: (0 if c["severity"] == "critical" else 1, -c["penalty"]),
    )

    return {
        "total_score": total_score,
        "max_score": 100,
        "grade": grade,
        "application_ready": total_score >= 89 and fail_cnt == 0,
        "seniority_level": seniority,
        "word_count": word_count,
        "estimated_pages": actual_pages,
        "counts": {
            "pass": pass_cnt,
            "warning": warn_cnt,
            "fail": fail_cnt,
            "total": len(checks),
        },
        "top_issues": top_issues[:8],
        "categories": categories,
        "checks": checks,
        "ats_preview_text": ats_preview_text,
        "pdf_risks": pdf_info,
        "keyword_summary": keyword_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob 27-Check CV Scorer")
    parser.add_argument("--resume-json", type=Path, help="Canonical resume JSON file")
    parser.add_argument("--pdf", type=Path, help="Optional compiled PDF to inspect ATS layer")
    parser.add_argument("--typ", type=Path, help="Optional .typ source for font size check")
    parser.add_argument("--jd-file", type=Path, help="Optional target job description text file")
    parser.add_argument("--title", default="", help="Optional target job title")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    if args.resume_json and args.resume_json.is_file():
        resume = json.loads(args.resume_json.read_text(encoding="utf-8"))
    else:
        resume = resume_schema.load_or_build_master_resume(ROOT)

    jd_text = args.jd_file.read_text(encoding="utf-8") if (args.jd_file and args.jd_file.is_file()) else ""
    report = score_resume(
        resume,
        job_description=jd_text,
        job_title=args.title,
        pdf_path=args.pdf,
        typ_path=args.typ,
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"AutoJob CV Score: {report['total_score']}/100 ({report['grade']})")
        print(
            f"Checks: {report['counts']['pass']} OK, "
            f"{report['counts']['warning']} avisos, "
            f"{report['counts']['fail']} críticos / {report['counts']['total']}"
        )
        for iss in report["top_issues"]:
            print(f"  [{iss['status'].upper()} -{iss['penalty']}pts] {iss['name']}: {iss['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
