#!/usr/bin/env python3
"""100% Local STAR Interview Coach & Speech Analytics for AutoJob (stdlib only).

Implements Rezi-inspired Interview Practice purely on-device:
  1. Role-tailored question generation anchored to `profile/master_resume.json`
     + target offer (local Ollama / llama.cpp via `LLMGateway`, with a rich
     deterministic 0-token fallback when offline).
  2. Deterministic 0-token answer analytics:
     - STAR structure detector (Situation, Task, Action, Result)
     - Question target-keyword coverage (via `keyword_scanner.py`)
     - Bilingual ES/EN spoken filler-word counter
     - Word count & WPM pace classification (when stopwatch duration provided)
     - Quantified metric presence check (`cv_scorer._has_quantified_metric`)
  3. Atomic per-application session persistence under
     `documents/applications/<slug>/interview_practice.json` (gitignored).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import cv_scorer
    import keyword_scanner
    import llm_gateway as lg
    import resume_schema
except ImportError:  # pragma: no cover
    from tools import cv_scorer, keyword_scanner, llm_gateway as lg, resume_schema


_SITUATION_RE = re.compile(
    r"\b(?:cuando|mientras|durante|contexto|escenario|incidente|problema|situaci[oó]n|"
    r"en\s+(?:ese|el)\s+proyecto|en\s+mi\s+(?:anterior|pasad[oa]|rol)|"
    r"when|while|during|context|scenario|incident|issue|problem|situation|at\s+my\s+previous|in\s+that\s+project)\b",
    re.IGNORECASE,
)
_TASK_RE = re.compile(
    r"\b(?:objetivo|meta|reto|desaf[ií]o|responsabilidad|alcance|requisito|necesidad|"
    r"(?:deb[ií]a|ten[ií]a|tuve)\s+que|mi\s+(?:funci[oó]n|labor|papel|tarea)\s+era|"
    r"goal|objective|challenge|responsibility|scope|requirement|needed\s+to|had\s+to|my\s+task|my\s+role\s+was)\b",
    re.IGNORECASE,
)
_ACTION_RE = re.compile(
    r"\b(?:diseñ[eé]|implement[eé]|constru[ií]|desarroll[eé]|program[eé]|optimic[eé]|"
    r"refactoric[eé]|med[ií]|desplegu[eé]|migr[eé]|depur[eé]|configur[eé]|decid[ií]|"
    r"cre[eé]|automat[eé]|integr[eé]|analic[eé]|evalu[eé]|lider[eé]|"
    r"designed|implemented|built|developed|engineered|optimized|refactored|measured|"
    r"deployed|migrated|debugged|configured|decided|created|automated|integrated|analyzed|evaluated|led)\b",
    re.IGNORECASE,
)
_RESULT_RE = re.compile(
    r"\b(?:resultado|logr[eé]|consegu[ií]|reduj[eo]|aument[oó]|mejor[oó]|ahorr[oó]|evit[oó]|"
    r"finalmente|impacto|como\s+consecuencia|gracias\s+a\s+esto|pasamos\s+de|"
    r"result|achieved|reduced|increased|improved|saved|prevented|outcome|impact|as\s+a\s+result|ultimately|cut\s+down)\b",
    re.IGNORECASE,
)

# Deliberately unambiguous ES/EN spoken filler words/phrases to avoid false positives on valid prose
_FILLER_RE = re.compile(
    r"\b(?:"
    r"um+|uh+|erm+|eh+|mmm+|emm+|you\s+know|sort\s+of|kind\s+of|basically|actually|literally|"
    r"o\s+sea|en\s+plan|digamos|b[aá]sicamente|literalmente|pues\s+nada|bueno\s+pues|a\s+ver"
    r")\b",
    re.IGNORECASE,
)

CATEGORY_LABELS_ES = {
    "technical_core": "Núcleo Técnico",
    "architecture_system": "Diseño y Arquitectura",
    "project_deep_dive": "Proyecto Real del CV",
    "behavioral_star": "Comportamiento (STAR)",
    "gap_mitigation": "Cobertura / Gap Técnico",
    "role_motivation": "Empresa y Rol",
}

CATEGORY_LABELS_EN = {
    "technical_core": "Technical Core",
    "architecture_system": "System & Architecture",
    "project_deep_dive": "CV Project Deep-Dive",
    "behavioral_star": "Behavioral (STAR)",
    "gap_mitigation": "Gap & Growth",
    "role_motivation": "Company & Role Fit",
}


def slugify_session(company: str, role: str) -> str:
    """Create a filesystem-safe `[a-z0-9_-]` slug for persistence."""
    raw = f"{company or ''}_{role or ''}".strip("_")
    decomposed = unicodedata.normalize("NFKD", raw)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    return slug[:64] or "general_practice"


def _session_file(slug: str, root: Path | None = None) -> Path:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", str(slug or ""))
    if not clean or clean != str(slug or ""):
        raise ValueError(f"Slug de sesión inválido: {slug!r}")
    base = Path(root) if root else ROOT
    return base / "documents" / "applications" / clean / "interview_practice.json"


def _deterministic_client_discovery_questions(
    *,
    role: str,
    matched_skills: list[str],
    project_name: str,
    language: str = "es",
) -> list[dict[str, Any]]:
    """Generate freelance client-discovery questions (scope, rate, timeline, scope creep, handoff)."""
    is_es = (language or "es").lower().startswith("es")
    tech = ", ".join(matched_skills[:3] or ["Python", "FastAPI", "React"])
    proj = project_name or ("tu proyecto principal" if is_es else "your flagship project")
    role_disp = role or ("este proyecto" if is_es else "this project")
    if is_es:
        return [
            {
                "id": "q1",
                "category": "client_scope",
                "category_label": "Alcance MVP",
                "question": f"El cliente pide «{role_disp}» con un presupuesto ajustado. ¿Qué preguntas clave le harías en los primeros 5 minutos para definir un MVP entregable en 1 semana?",
                "target_keywords": matched_skills[:2] or ["MVP", "Requisitos"],
                "star_hint": "Pregunta por el dolor principal, usuarios reales, criterios de aceptación y qué puede quedar para fase 2.",
                "suggested_project": proj,
            },
            {
                "id": "q2",
                "category": "client_rate",
                "category_label": "Defensa de tarifa",
                "question": f"El cliente dice: 'Otros freelancers me lo hacen por la mitad usando {tech}'. ¿Cómo defiendes tu tarifa sin sonar defensivo?",
                "target_keywords": ["ROI", "Riesgo", "Calidad"],
                "star_hint": "Reencuadra coste vs riesgo de retrabajo, muestra un caso previo y ofrece ajustar alcance en vez de bajar precio.",
                "suggested_project": proj,
            },
            {
                "id": "q3",
                "category": "client_timeline",
                "category_label": "Plazos e hitos",
                "question": f"¿Cómo dividirías «{role_disp}» en hitos pagables cada 48-72h para dar confianza al cliente desde el día 1?",
                "target_keywords": ["Hitos", "Demo", "Entrega"],
                "star_hint": "Define hito 1 (prototipo desplegado), hito 2 (integración core) e hito 3 (tests + documentación).",
                "suggested_project": proj,
            },
            {
                "id": "q4",
                "category": "client_creep",
                "category_label": "Cambios de alcance",
                "question": "A mitad del proyecto el cliente pide añadir dos integraciones extra 'rápidas' dentro del mismo precio cerrado. ¿Qué respondes exactamente?",
                "target_keywords": ["Alcance", "Presupuesto", "Prioridad"],
                "star_hint": "Valida la idea, explica el impacto en fecha/horas y propón incluirlo como hito adicional o intercambio de prioridad.",
                "suggested_project": proj,
            },
            {
                "id": "q5",
                "category": "client_close",
                "category_label": "Cierre de llamada",
                "question": "Quedan 2 minutos de llamada de discovery y el cliente dice 'Lo pienso y te aviso'. ¿Cómo cierras con un siguiente paso concreto?",
                "target_keywords": ["Propuesta", "Fecha", "Siguiente paso"],
                "star_hint": "Resume el problema en 1 frase, fija fecha exacta para enviar propuesta cerrada y acuerda día de seguimiento.",
                "suggested_project": proj,
            },
        ]
    return [
        {
            "id": "q1",
            "category": "client_scope",
            "category_label": "MVP Scope",
            "question": f"The client wants \"{role_disp}\" on a tight budget. What 3 questions do you ask in the first 5 minutes to scope a 1-week MVP?",
            "target_keywords": matched_skills[:2] or ["MVP", "Scope"],
            "star_hint": "Ask about core business bottleneck, acceptance criteria, and what moves to phase 2.",
            "suggested_project": proj,
        },
        {
            "id": "q2",
            "category": "client_rate",
            "category_label": "Rate Defense",
            "question": f"The client says: 'Other freelancers bid half your rate for {tech}'. How do you justify your pricing?",
            "target_keywords": ["ROI", "Risk", "Delivery"],
            "star_hint": "Anchor on business outcome and rework risk; offer scope reduction instead of discounting.",
            "suggested_project": proj,
        },
        {
            "id": "q3",
            "category": "client_creep",
            "category_label": "Scope Creep",
            "question": "Mid-project, the client asks for two extra 'quick' features inside the fixed bid. How do you respond?",
            "target_keywords": ["Milestone", "Trade-off"],
            "star_hint": "Acknowledge value, state timeline impact, and offer a paid add-on milestone or priority swap.",
            "suggested_project": proj,
        },
    ]


def _deterministic_questions(
    *,
    company: str,
    role: str,
    matched_skills: list[str],
    gap_skills: list[str],
    project_name: str,
    project_tech: str,
    exp_role: str,
    exp_company: str,
    language: str = "es",
) -> list[dict[str, Any]]:
    is_es = (language or "es").lower().startswith("es")
    labels = CATEGORY_LABELS_ES if is_es else CATEGORY_LABELS_EN

    top_match = matched_skills[:3] or ["Python", "C++", "Git"]
    top_gap = gap_skills[:2] or matched_skills[3:5] or ["Observability", "Testing"]
    comp_disp = company or ("esta empresa" if is_es else "this company")
    role_disp = role or ("el puesto" if is_es else "this role")
    proj_disp = project_name or (f"tu etapa en {exp_company}" if is_es and exp_company else "tu proyecto técnico principal")
    tech_str = ", ".join(top_match)
    gap_str = ", ".join(top_gap)

    if is_es:
        return [
            {
                "id": "q1",
                "category": "technical_core",
                "category_label": labels["technical_core"],
                "question": f"Para el puesto de {role_disp} en {comp_disp}, describe un problema técnico complejo que hayas resuelto usando {tech_str}. ¿Qué decisiones de ingeniería tomaste y cómo mediste la mejora?",
                "target_keywords": top_match,
                "star_hint": "Situación técnica inicial -> Restricciones -> Trade-offs elegidos -> Métrica concreta (latencia, memoria, fiabilidad).",
                "suggested_project": exp_role or proj_disp,
            },
            {
                "id": "q2",
                "category": "architecture_system",
                "category_label": labels["architecture_system"],
                "question": f"Si tuvieras que diseñar desde cero un componente crítico para {role_disp} asegurando baja latencia, mantenibilidad y observabilidad con {top_match[0]}, ¿cómo estructurarías la arquitectura?",
                "target_keywords": [top_match[0], "Architecture", "Latency", "Testing"][:3],
                "star_hint": "Define requisitos no funcionales, cuellos de botella, contrato de interfaces y estrategia de validación/pruebas.",
                "suggested_project": proj_disp,
            },
            {
                "id": "q3",
                "category": "project_deep_dive",
                "category_label": labels["project_deep_dive"],
                "question": f"En tu CV destacas «{proj_disp}»{f' ({project_tech})' if project_tech else ''}. Cuéntame el mayor reto técnico durante su desarrollo, qué alternativas descartaste y cuál fue el impacto final.",
                "target_keywords": ([s.strip() for s in project_tech.split(",") if s.strip()][:3] or top_match[:2]),
                "star_hint": "Explica por qué la solución ingenua fallaba, qué implementaste exactamente tú y qué métricas validaron el resultado.",
                "suggested_project": proj_disp,
            },
            {
                "id": "q4",
                "category": "behavioral_star",
                "category_label": labels["behavioral_star"],
                "question": "Cuéntame una ocasión en la que hubo desacuerdo técnico en el equipo o apareció un fallo urgente cerca de una entrega. ¿Cómo actuaste y qué cambió después?",
                "target_keywords": ["Ownership", "Debugging", "Communication"],
                "star_hint": "Enfócate en tu acción personal (datos objetivos frente a opiniones) y en el proceso/métrica que quedó mejorado.",
                "suggested_project": f"{exp_role} @ {exp_company}".strip(" @") or proj_disp,
            },
            {
                "id": "q5",
                "category": "gap_mitigation",
                "category_label": labels["gap_mitigation"],
                "question": f"La vacante menciona competencias como {gap_str}. Desde tu experiencia con {tech_str}, ¿cómo abordarías rápidamente su adopción sin comprometer la calidad en producción?",
                "target_keywords": list(dict.fromkeys(top_gap + top_match[:1])),
                "star_hint": "Sé honesto sobre tu punto de partida, conecta fundamentos transferibles y describe un ejemplo pasado de rampa rápida.",
                "suggested_project": proj_disp,
            },
            {
                "id": "q6",
                "category": "role_motivation",
                "category_label": labels["role_motivation"],
                "question": f"¿Por qué te interesa dar el paso hacia {role_disp} en {comp_disp} ahora y qué valor diferencial aportarías en tus primeros 90 días?",
                "target_keywords": list(dict.fromkeys([comp_disp] + top_match[:2])),
                "star_hint": "Conecta tu trayectoria real (IA local / sistemas / tiempo real) con los retos del producto de la empresa y un plan concreto a 30-60-90 días.",
                "suggested_project": proj_disp,
            },
        ]

    return [
        {
            "id": "q1",
            "category": "technical_core",
            "category_label": labels["technical_core"],
            "question": f"For {role_disp} at {comp_disp}, walk me through a difficult engineering challenge you solved using {tech_str}. What trade-offs did you make and how did you measure the result?",
            "target_keywords": top_match,
            "star_hint": "Context -> Constraints -> Concrete implementation choices -> Measurable outcome (latency, throughput, reliability).",
            "suggested_project": exp_role or proj_disp,
        },
        {
            "id": "q2",
            "category": "architecture_system",
            "category_label": labels["architecture_system"],
            "question": f"How would you design a production-grade core module for {role_disp} using {top_match[0]}, balancing latency, testability, and failure recovery?",
            "target_keywords": [top_match[0], "Architecture", "Testing"],
            "star_hint": "Clarify bottlenecks, interface contracts, failure modes, and automated verification strategy.",
            "suggested_project": proj_disp,
        },
        {
            "id": "q3",
            "category": "project_deep_dive",
            "category_label": labels["project_deep_dive"],
            "question": f"Your resume highlights '{proj_disp}'{f' ({project_tech})' if project_tech else ''}. What was the hardest bottleneck you hit, what alternatives did you reject, and what was the outcome?",
            "target_keywords": ([s.strip() for s in project_tech.split(",") if s.strip()][:3] or top_match[:2]),
            "star_hint": "Highlight your own hands-on implementation, why naive designs failed, and measurable metrics.",
            "suggested_project": proj_disp,
        },
        {
            "id": "q4",
            "category": "behavioral_star",
            "category_label": labels["behavioral_star"],
            "question": "Tell me about a time you faced a tight deadline or technical disagreement with teammates. How did you align everyone and what did the team learn?",
            "target_keywords": ["Ownership", "Debugging", "Communication"],
            "star_hint": "Describe the specific action YOU took with objective evidence, and the permanent improvement achieved.",
            "suggested_project": f"{exp_role} @ {exp_company}".strip(" @") or proj_disp,
        },
        {
            "id": "q5",
            "category": "gap_mitigation",
            "category_label": labels["gap_mitigation"],
            "question": f"This role calls for {gap_str}. Drawing from your background in {tech_str}, how would you ramp up cleanly without slowing down delivery?",
            "target_keywords": list(dict.fromkeys(top_gap + top_match[:1])),
            "star_hint": "Be transparent, map transferable fundamentals, and cite a prior rapid ramp-up example.",
            "suggested_project": proj_disp,
        },
        {
            "id": "q6",
            "category": "role_motivation",
            "category_label": labels["role_motivation"],
            "question": f"Why {role_disp} at {comp_disp} right now, and what concrete value would you expect to ship in your first 90 days?",
            "target_keywords": list(dict.fromkeys([comp_disp] + top_match[:2])),
            "star_hint": "Connect your verified strengths to the company's product mission with a 30-60-90 day perspective.",
            "suggested_project": proj_disp,
        },
    ]


def _extract_json_payload(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def generate_interview_questions(
    job: dict[str, Any],
    resume: dict[str, Any] | None = None,
    *,
    count: int = 6,
    language: str = "es",
    mode: str = "technical",
    root: Path | None = None,
    gateway: lg.LLMGateway | None = None,
    use_ai: bool = True,
) -> dict[str, Any]:
    """Generate role-specific interview questions grounded in candidate CV and job offer."""
    base_root = Path(root) if root else ROOT
    master = resume if isinstance(resume, dict) else resume_schema.load_or_build_master_resume(base_root, persist=False)
    ats_text = resume_schema.render_ats_plaintext(master)

    company = str(job.get("company") or "").strip()
    role = str(job.get("title") or job.get("role") or "").strip()
    desc = str(job.get("description") or "").strip()
    explicit_skills = [str(s).strip() for s in (job.get("skills") or []) if str(s).strip()] or None

    scan = keyword_scanner.scan_resume_against_job(
        ats_text,
        job_title=role,
        job_description=desc or (", ".join(explicit_skills) if explicit_skills else role),
        explicit_skills=explicit_skills,
    )
    matched = scan.get("matched_skills") or []
    gaps = (scan.get("missing_high") or []) + (scan.get("missing_secondary") or [])

    active_projs = [p for p in (master.get("projects") or []) if isinstance(p, dict) and p.get("enabled", True)]
    active_exp = [e for e in (master.get("experience") or []) if isinstance(e, dict) and e.get("enabled", True)]
    proj_name = str(active_projs[0].get("name") or "") if active_projs else ""
    proj_tech = str(active_projs[0].get("tech") or "") if active_projs else ""
    exp_role = str(active_exp[0].get("role") or "") if active_exp else ""
    exp_company = str(active_exp[0].get("company") or "") if active_exp else ""

    clean_mode = "client_discovery" if str(mode or "").strip().lower() in ("client_discovery", "discovery", "freelance") else "technical"
    if clean_mode == "client_discovery":
        base_qs = _deterministic_client_discovery_questions(
            role=role,
            matched_skills=matched,
            project_name=proj_name,
            language=language,
        )
    else:
        base_qs = _deterministic_questions(
            company=company,
            role=role,
            matched_skills=matched,
            gap_skills=gaps,
            project_name=proj_name,
            project_tech=proj_tech,
            exp_role=exp_role,
            exp_company=exp_company,
            language=language,
        )[: max(1, min(10, int(count or 6)))]

    from_ai = False
    if use_ai:
        gw = gateway or lg.LLMGateway()
        if lg.gateway_is_alive(gw):
            lang_name = "Spanish (Español)" if (language or "es").lower().startswith("es") else "English"
            proj_lines = "; ".join(f"{p.get('name', '')} ({p.get('tech', '')})" for p in active_projs[:3])
            exp_lines = "; ".join(f"{e.get('role', '')} @ {e.get('company', '')}" for e in active_exp[:2])
            prompt = (
                f"Generate {len(base_qs)} realistic technical & behavioral interview questions in {lang_name} "
                f"for candidate applying to '{role or 'Software Engineer'}' at '{company or 'Tech Company'}'.\n"
                f"Verified candidate projects: {proj_lines or 'N/A'}\n"
                f"Verified experience: {exp_lines or 'N/A'}\n"
                f"Matched skills: {', '.join(matched[:6])}\n"
                f"Key job gaps to probe gently: {', '.join(gaps[:4])}\n"
                f"Categories in order: {[q['category'] for q in base_qs]}\n"
                "Rules: NEVER invent companies or projects the candidate didn't list. Reply ONLY with JSON:\n"
                '{"questions": [{"id": "q1", "question": "...", "star_hint": "...", "target_keywords": ["kw1", "kw2"]}]}'
            )
            try:
                raw = gw.generate(
                    prompt,
                    system_prompt="You are a senior technical interviewer. Output valid JSON only.",
                    tier=2,
                )
                parsed = _extract_json_payload(raw)
                ai_list = parsed.get("questions") if isinstance(parsed, dict) else None
                if isinstance(ai_list, list) and len(ai_list) >= len(base_qs):
                    merged = []
                    for idx, fallback_q in enumerate(base_qs):
                        cand = ai_list[idx] if isinstance(ai_list[idx], dict) else {}
                        q_txt = str(cand.get("question") or "").strip()
                        if len(q_txt) >= 18:
                            kws = [str(k).strip() for k in (cand.get("target_keywords") or []) if str(k).strip()][:5]
                            merged.append({
                                **fallback_q,
                                "question": q_txt,
                                "star_hint": str(cand.get("star_hint") or fallback_q["star_hint"]).strip(),
                                "target_keywords": kws or fallback_q["target_keywords"],
                            })
                        else:
                            merged.append(fallback_q)
                    base_qs = merged
                    from_ai = True
            except Exception:
                pass

    return {
        "ok": True,
        "company": company,
        "role": role,
        "language": language,
        "from_ai": from_ai,
        "matched_skills": matched[:8],
        "gap_skills": gaps[:6],
        "questions": base_qs,
    }


def evaluate_answer(
    question_obj: dict[str, Any] | str,
    answer_text: str,
    *,
    duration_seconds: float | None = None,
    previous_score: float | None = None,
    language: str = "es",
    gateway: lg.LLMGateway | None = None,
    use_ai: bool = False,
) -> dict[str, Any]:
    """Deterministically analyze an interview answer (STAR, keywords, fillers, WPM, metrics)
    and optionally enrich with local Ollama qualitative coaching."""
    q_dict = question_obj if isinstance(question_obj, dict) else {"id": "q1", "question": str(question_obj or ""), "target_keywords": []}
    text = str(answer_text or "").strip()
    is_es = (language or "es").lower().startswith("es")

    words = [w for w in re.split(r"\s+", text) if w]
    word_count = len(words)

    # 1. STAR detection (Situation, Task, Action, Result)
    has_sit = bool(_SITUATION_RE.search(text))
    has_task = bool(_TASK_RE.search(text))
    has_act = bool(_ACTION_RE.search(text))
    has_metric = cv_scorer._has_quantified_metric(text)
    has_res = bool(_RESULT_RE.search(text)) or (has_act and has_metric)

    star_flags = {
        "situation": has_sit,
        "task": has_task,
        "action": has_act,
        "result": has_res,
    }
    missing_parts = [k.capitalize() for k, present in star_flags.items() if not present]
    star_score = int(round(25 * sum(1 for v in star_flags.values() if v)))

    # 2. Target keyword coverage
    target_kws = [str(k).strip() for k in (q_dict.get("target_keywords") or []) if str(k).strip()]
    if target_kws:
        tax_hits = keyword_scanner._get_resume_taxonomy_hits(text)
        covered = [k for k in target_kws if keyword_scanner._resume_has_keyword(text, k, tax_hits)]
        missed = [k for k in target_kws if k not in covered]
        kw_cov_pct = round(100.0 * len(covered) / len(target_kws), 1)
    else:
        covered, missed, kw_cov_pct = [], [], 100.0

    # 3. Filler words counter
    filler_matches = [m.group(0).strip().lower() for m in _FILLER_RE.finditer(text)]
    filler_counts = dict(Counter(filler_matches))
    total_fillers = len(filler_matches)

    # 4. Length & WPM pace analysis
    dur = float(duration_seconds) if duration_seconds is not None and duration_seconds > 1.0 else None
    wpm = round(word_count / (dur / 60.0), 1) if dur and word_count > 0 else None
    if wpm is None:
        pace_verdict = "sin_tiempo" if is_es else "untimed"
    elif wpm < 110:
        pace_verdict = "lento" if is_es else "slow"
    elif wpm <= 165:
        pace_verdict = "ideal"
    else:
        pace_verdict = "rápido" if is_es else "fast"

    if word_count < 35:
        length_verdict = "corta" if is_es else "too_short"
        length_pts = max(0.0, (word_count / 35.0) * 100.0)
    elif word_count <= 260:
        length_verdict = "ideal"
        length_pts = 100.0
    else:
        length_verdict = "larga" if is_es else "too_long"
        length_pts = max(40.0, 100.0 - (word_count - 260) * 0.25)

    metric_pts = 100.0 if has_metric else 0.0
    filler_pts = max(0.0, 100.0 - total_fillers * 20.0)

    if word_count < 12:
        total_score = int(round(word_count * 2))
    else:
        total_score = int(round(
            0.40 * star_score
            + 0.25 * kw_cov_pct
            + 0.15 * metric_pts
            + 0.10 * length_pts
            + 0.10 * filler_pts
        ))
    total_score = max(0, min(100, total_score))

    if total_score >= 85:
        grade = "Excelente" if is_es else "Excellent"
    elif total_score >= 68:
        grade = "Bueno" if is_es else "Good"
    elif total_score >= 45:
        grade = "Mejorable" if is_es else "Needs Work"
    else:
        grade = "Inicial" if is_es else "Starter"

    tips: list[str] = []
    if word_count < 35:
        tips.append(
            f"Respuesta breve ({word_count} palabras): desarrolla entre 60 y 180 palabras con contexto y resultado."
            if is_es
            else f"Brief answer ({word_count} words): aim for 60-180 words with full STAR context."
        )
    if missing_parts:
        tips.append(
            f"Faltan bloques STAR explícitos: {', '.join(missing_parts)}."
            if is_es
            else f"Missing explicit STAR blocks: {', '.join(missing_parts)}."
        )
    if not has_metric:
        tips.append(
            "Añade una métrica verificable (p. ej. tiempo reducido en ms, % mejora, usuarios/peticiones)."
            if is_es
            else "Add a verifiable metric (e.g. latency ms reduction, % gain, request volume)."
        )
    if missed:
        tips.append(
            f"Intenta mencionar naturalmente: {', '.join(missed[:3])}."
            if is_es
            else f"Weave in target terms naturally: {', '.join(missed[:3])}."
        )
    if total_fillers > 2:
        tips.append(
            f"Reduce muletillas detectadas ({total_fillers}: {', '.join(list(filler_counts)[:3])})."
            if is_es
            else f"Trim filler words ({total_fillers}: {', '.join(list(filler_counts)[:3])})."
        )
    if wpm is not None and wpm > 165:
        tips.append(
            f"Ritmo alto ({wpm} WPM): haz pausas breves tras cada bloque STAR (ideal 115-160 WPM)."
            if is_es
            else f"Fast pace ({wpm} WPM): pause briefly after each STAR beat (ideal 115-160 WPM)."
        )

    ai_feedback: dict[str, Any] | None = None
    if use_ai and word_count >= 12:
        gw = gateway or lg.LLMGateway()
        if lg.gateway_is_alive(gw):
            lang_name = "Spanish (Español)" if is_es else "English"
            prompt = (
                f"Coach this interview answer in {lang_name}.\n"
                f"Question: {q_dict.get('question', '')}\n"
                f"Candidate Answer: {text[:1800]}\n"
                f"Detected gaps: missing STAR={missing_parts}, missed_keywords={missed}, has_metric={has_metric}.\n"
                "Rules: NEVER invent numbers/metrics (use [X%] placeholder if missing). Reply ONLY with JSON:\n"
                '{"strengths": ["..."], "improvements": ["..."], "star_outline": "S: ... T: ... A: ... R: ..."}'
            )
            try:
                raw = gw.generate(prompt, system_prompt="Concise technical interview coach. JSON only.", tier=2)
                parsed = _extract_json_payload(raw)
                if parsed and (parsed.get("strengths") or parsed.get("improvements")):
                    ai_feedback = {
                        "strengths": [str(x) for x in (parsed.get("strengths") or [])[:3]],
                        "improvements": [str(x) for x in (parsed.get("improvements") or [])[:3]],
                        "star_outline": str(parsed.get("star_outline") or ""),
                    }
            except Exception:
                pass

    redo_gain: dict[str, Any] | None = None
    if previous_score is not None:
        prev_int = int(round(float(previous_score)))
        delta = total_score - prev_int
        redo_gain = {
            "before": prev_int,
            "after": total_score,
            "delta": delta,
            "direction": "up" if delta > 0 else ("down" if delta < 0 else "flat"),
        }

    return {
        "ok": True,
        "question_id": q_dict.get("id") or "q1",
        "total_score": total_score,
        "grade": grade,
        "has_metric": has_metric,
        "redo_gain": redo_gain,
        "star": {
            **star_flags,
            "missing_parts": missing_parts,
            "score": star_score,
        },
        "keywords": {
            "covered": covered,
            "missed": missed,
            "coverage_pct": kw_cov_pct,
        },
        "fillers": {
            "count": total_fillers,
            "counts": filler_counts,
        },
        "pace": {
            "word_count": word_count,
            "duration_seconds": round(dur, 1) if dur is not None else None,
            "wpm": wpm,
            "pace_verdict": pace_verdict,
            "length_verdict": length_verdict,
        },
        "tips": tips,
        "ai_feedback": ai_feedback,
    }


def compute_session_summary(session_data: dict[str, Any]) -> dict[str, Any]:
    """Compute Jobzen-style Interlude trend & final CoachRecap hiring verdict."""
    qs = session_data.get("questions") if isinstance(session_data.get("questions"), list) else []
    attempts = session_data.get("attempts") if isinstance(session_data.get("attempts"), list) else []
    is_es = str(session_data.get("language") or "es").lower().startswith("es")
    q_index_map = {str(q.get("id") or ""): idx for idx, q in enumerate(qs) if isinstance(q, dict)}

    latest_by_q: dict[str, dict[str, Any]] = {}
    for att in attempts:
        if isinstance(att, dict) and att.get("question_id"):
            latest_by_q[str(att["question_id"])] = att

    answered = list(latest_by_q.values())
    avg_score = round(sum(float(a.get("total_score") or 0) for a in answered) / len(answered), 1) if answered else 0.0

    # Trend across attempts timeline
    scores_seq = [int(a.get("total_score") or 0) for a in attempts if isinstance(a, dict)]
    if len(scores_seq) >= 2:
        half = max(1, len(scores_seq) // 2)
        first_avg = sum(scores_seq[:half]) / half
        last_avg = sum(scores_seq[half:]) / max(1, len(scores_seq) - half)
        if last_avg - first_avg >= 5.0:
            trend = "improving"
        elif first_avg - last_avg >= 5.0:
            trend = "declining"
        else:
            trend = "stable"
    else:
        trend = "stable"

    best_att = max(answered, key=lambda a: float(a.get("total_score") or 0)) if answered else None
    worst_att = min(answered, key=lambda a: float(a.get("total_score") or 0)) if answered else None

    def _compact(att: dict[str, Any] | None) -> dict[str, Any] | None:
        if not att:
            return None
        qid = str(att.get("question_id") or "")
        return {
            "question_id": qid,
            "question_index": q_index_map.get(qid, 0),
            "question_number": q_index_map.get(qid, 0) + 1,
            "total_score": att.get("total_score"),
            "grade": att.get("grade"),
        }

    if not answered:
        hire_signal = "pending"
        hire_label = "Pendiente de practicar respuestas" if is_es else "Practice answers to unlock recap"
    elif avg_score >= 78.0:
        hire_signal = "yes"
        hire_label = "Sí · Listo para avanzar de ronda" if is_es else "Yes · Strong hire signal"
    elif avg_score >= 58.0:
        hire_signal = "maybe"
        hire_label = "Quizá · Repite la respuesta más débil con métricas" if is_es else "Maybe · Redo weakest answer with metrics"
    else:
        hire_signal = "no"
        hire_label = "No aún · Completa bloques S/T/A/R antes de la entrevista" if is_es else "Not yet · Complete S/T/A/R beats before interview"

    return {
        "answered_count": len(answered),
        "total_questions": len(qs),
        "attempts_total": len(attempts),
        "avg_score": avg_score,
        "trend": trend,
        "interlude_ready": len(answered) >= 2,
        "recap_ready": len(answered) >= max(2, min(len(qs), 3)),
        "best_attempt": _compact(best_att),
        "worst_attempt": _compact(worst_att),
        "hire_signal": hire_signal,
        "hire_label": hire_label,
    }


def save_interview_session(
    slug: str,
    session_data: dict[str, Any],
    *,
    root: Path | None = None,
) -> Path:
    """Persist interview practice session atomically under `documents/applications/<slug>/`."""
    path = _session_file(slug, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(session_data)
    payload["slug"] = path.parent.name
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    if "created_at" not in payload:
        payload["created_at"] = payload["updated_at"]

    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".iv_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


def load_interview_session(slug: str, root: Path | None = None) -> dict[str, Any] | None:
    """Load an existing interview practice session by slug, or None."""
    try:
        path = _session_file(slug, root=root)
    except ValueError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def list_interview_sessions(root: Path | None = None) -> list[dict[str, Any]]:
    """Return summary metadata of all saved interview practice sessions sorted newest first."""
    base = Path(root) if root else ROOT
    apps_dir = base / "documents" / "applications"
    if not apps_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for sub in apps_dir.iterdir():
        if not sub.is_dir():
            continue
        f = sub / "interview_practice.json"
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        attempts = data.get("attempts") if isinstance(data.get("attempts"), list) else []
        avg_score = round(sum(float(a.get("total_score") or 0) for a in attempts) / len(attempts), 1) if attempts else None
        out.append({
            "slug": data.get("slug") or sub.name,
            "company": data.get("company") or "",
            "role": data.get("role") or "",
            "language": data.get("language") or "es",
            "questions_count": len(data.get("questions") or []),
            "attempts_count": len(attempts),
            "avg_score": avg_score,
            "updated_at": data.get("updated_at") or "",
        })
    out.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob 100% Local STAR Interview Coach.")
    parser.add_argument("--company", default="", help="Target company")
    parser.add_argument("--role", default="AI Engineer", help="Target role title")
    parser.add_argument("--language", default="es", help="Language: es or en")
    parser.add_argument("--no-ai", action="store_true", help="Use 0-token deterministic questions only")
    args = parser.parse_args(argv)
    res = generate_interview_questions(
        {"company": args.company, "title": args.role},
        language=args.language,
        use_ai=not args.no_ai,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
