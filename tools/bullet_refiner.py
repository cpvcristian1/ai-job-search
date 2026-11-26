#!/usr/bin/env python3
"""Micro-Editor for Resume Bullets & Role Skill Explorer (100% Local AI + 0-token Diagnostics).

Inspired by Rezi's `bullet-generator.ZBK3QYEW.js` and `AI Bullet Point Editor`,
adapted to 100% local execution (Python stdlib diagnostics + local Ollama /
llama.cpp via `llm_gateway.py` with zero invented metrics).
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
    import cv_scorer
    import keyword_scanner
    import llm_gateway as lg
    import resume_schema
except ImportError:  # pragma: no cover
    from tools import cv_scorer, keyword_scanner, llm_gateway as lg, resume_schema

ROLE_SKILL_TAXONOMY: dict[str, list[str]] = {
    "ai_engineer": [
        "Python", "C++", "LLMs", "RAG", "PyTorch", "llama.cpp", "vLLM",
        "Embeddings", "Vector DB", "Quantization", "FastAPI", "Docker",
        "Evals", "On-Device AI", "AI Agents", "MCP",
    ],
    "backend": [
        "Python", "Go", "C#", ".NET", "Java", "FastAPI", "Spring Boot",
        "PostgreSQL", "Redis", "Docker", "Kubernetes", "REST", "gRPC",
        "Microservices", "CI/CD", "TDD / Unit Testing",
    ],
    "frontend": [
        "TypeScript", "JavaScript", "React", "Next.js", "Vue", "Angular",
        "WebSockets", "Playwright", "REST", "GraphQL", "CI/CD", "Git",
    ],
    "data": [
        "Python", "SQL", "Spark", "Airflow", "dbt", "Snowflake", "Kafka",
        "Pandas", "PostgreSQL", "BigQuery", "Databricks", "Docker",
    ],
    "devops": [
        "Docker", "Kubernetes", "Terraform", "AWS", "GCP", "Azure",
        "Linux", "CI/CD", "Prometheus", "Grafana", "OpenTelemetry", "Python", "Bash",
    ],
    "embedded": [
        "C", "C++", "Embedded Systems", "Real-Time", "STM32", "RTOS",
        "SPI/I2C/UART", "Linux", "MATLAB", "FFmpeg", "IBM DOORS", "V-Model", "ASTERIX",
    ],
    "manager": [
        "System Design", "Scrum / Agile", "CI/CD", "TDD / Unit Testing",
        "Microservices", "AWS", "Python", "Git",
    ],
    "generic": [
        "Python", "SQL", "Git", "Docker", "REST", "Linux", "CI/CD",
        "TDD / Unit Testing", "Scrum / Agile", "System Design",
    ],
}

_STRONG_VERB_REPLACEMENTS_ES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*ayud[eé](?:\s+a|\s+en)?\s+", re.IGNORECASE), "Impulsó "),
    (re.compile(r"^\s*particip[eé]\s+en\s+", re.IGNORECASE), "Desarrolló "),
    (re.compile(r"^\s*(?:encargad[oa]|responsable)\s+de\s+", re.IGNORECASE), "Lideró "),
    (re.compile(r"^\s*trabaj[eé]\s+(?:en|con)\s+", re.IGNORECASE), "Implementó "),
    (re.compile(r"^\s*colabor[eé]\s+(?:en|con)\s+", re.IGNORECASE), "Coordinó "),
    (re.compile(r"^\s*apoy[eé]\s+(?:en|a)\s+", re.IGNORECASE), "Optimizó "),
    (re.compile(r"^\s*realic[eé]\s+tareas\s+de\s+", re.IGNORECASE), "Ejecutó "),
]

_STRONG_VERB_REPLACEMENTS_EN: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*helped(?:\s+with|\s+to)?\s+", re.IGNORECASE), "Engineered "),
    (re.compile(r"^\s*worked\s+(?:on|with)\s+", re.IGNORECASE), "Developed "),
    (re.compile(r"^\s*responsible\s+for\s+", re.IGNORECASE), "Led "),
    (re.compile(r"^\s*assisted(?:\s+with|\s+in)?\s+", re.IGNORECASE), "Implemented "),
    (re.compile(r"^\s*participated\s+in\s+", re.IGNORECASE), "Delivered "),
    (re.compile(r"^\s*(?:tasked\s+with|duties\s+included)\s+", re.IGNORECASE), "Executed "),
    (re.compile(r"^\s*used\s+", re.IGNORECASE), "Applied "),
]


def classify_role_family(role_title: str) -> str:
    low = (role_title or "").lower()
    if any(k in low for k in ("ai", "ml", "machine learning", "llm", "nlp", "deep learning", "inteligencia artificial")):
        return "ai_engineer"
    if any(k in low for k in ("embedded", "embebido", "firmware", "rtos", "stm32", "radar", "hardware")):
        return "embedded"
    if any(k in low for k in ("data", "analytics", "bi", "etl", "datos")):
        return "data"
    if any(k in low for k in ("devops", "sre", "platform", "cloud", "infra", "kubernetes")):
        return "devops"
    if any(k in low for k in ("frontend", "front-end", "react", "angular", "vue", "ui")):
        return "frontend"
    if any(k in low for k in ("manager", "director", "head", "lead", "vp", "cto")):
        return "manager"
    if any(k in low for k in ("backend", "back-end", "software", "developer", "engineer", "ingeniero", "desarrollador", "fullstack", "full-stack")):
        return "backend"
    return "generic"


def diagnose_bullet(bullet: str, language: str = "es") -> dict[str, Any]:
    """Run instant 0-token quality diagnostics on a single resume bullet."""
    text = (bullet or "").strip().lstrip("-•* ").strip()
    is_es = (language or "es").lower().startswith("es")
    words = [w for w in text.split() if w]
    word_count = len(words)

    first_alpha = next((ch for ch in text if ch.isalpha()), None)
    starts_upper = bool(text) and (first_alpha is None or first_alpha.isupper())
    ends_punct = cv_scorer._ends_with_punctuation(text)
    has_metric = cv_scorer._has_quantified_metric(text)

    weak_m = cv_scorer._WEAK_VERB_RE.search(text)
    pron_m = cv_scorer._PRONOUN_RE.search(text)
    buzz_m = cv_scorer._BUZZWORD_RE.search(text)
    pass_m = cv_scorer._PASSIVE_RE.search(text)
    fill_m = cv_scorer._FILLER_RE.search(text)

    score = 100
    issues: list[str] = []

    if not text:
        return {
            "bullet": "",
            "word_count": 0,
            "has_metric": False,
            "starts_upper": False,
            "ends_punct": False,
            "weak_verb": None,
            "pronoun": None,
            "buzzword": None,
            "passive_voice": None,
            "filler_word": None,
            "score": 0,
            "status": "fail",
            "issues": ["Bullet vacío" if is_es else "Empty bullet"],
        }

    if not has_metric:
        score -= 25
        issues.append("Sin métrica/cifra (%, ms, volumen, N)" if is_es else "Missing metric/number")
    if word_count <= 5:
        score -= 25
        issues.append(f"Demasiado corto ({word_count} palabras ≤ 5)" if is_es else f"Too short ({word_count} words)")
    elif word_count > 35:
        score -= 10
        issues.append(f"Largo ({word_count} palabras > 35)" if is_es else f"Long ({word_count} words)")
    if not starts_upper:
        score -= 15
        issues.append("Debe empezar en mayúscula" if is_es else "Must start with uppercase")
    if not ends_punct:
        score -= 15
        issues.append("Falta punto final '.'" if is_es else "Missing end period '.'")
    if weak_m:
        score -= 20
        issues.append(f"Verbo débil: «{weak_m.group(0).strip()}»" if is_es else f"Weak verb: '{weak_m.group(0).strip()}'")
    if pron_m:
        score -= 15
        issues.append(f"Pronombre personal: «{pron_m.group(0)}»" if is_es else f"Personal pronoun: '{pron_m.group(0)}'")
    if buzz_m:
        score -= 15
        issues.append(f"Cliché/buzzword: «{buzz_m.group(0)}»" if is_es else f"Buzzword: '{buzz_m.group(0)}'")
    if pass_m:
        score -= 12
        issues.append(f"Voz pasiva: «{pass_m.group(0)}»" if is_es else f"Passive voice: '{pass_m.group(0)}'")
    if fill_m:
        score -= 10
        issues.append(f"Palabra de relleno: «{fill_m.group(0)}»" if is_es else f"Filler word: '{fill_m.group(0)}'")

    score = max(0, min(100, score))
    status = "pass" if score >= 88 else ("warning" if score >= 65 else "fail")

    return {
        "bullet": text,
        "word_count": word_count,
        "has_metric": has_metric,
        "starts_upper": starts_upper,
        "ends_punct": ends_punct,
        "weak_verb": weak_m.group(0).strip() if weak_m else None,
        "pronoun": pron_m.group(0) if pron_m else None,
        "buzzword": buzz_m.group(0) if buzz_m else None,
        "passive_voice": pass_m.group(0) if pass_m else None,
        "filler_word": fill_m.group(0) if fill_m else None,
        "score": score,
        "status": status,
        "issues": issues,
    }


def explore_role_skills(role_title: str, root: Path = ROOT) -> dict[str, Any]:
    """Recommend relevant skills for `role_title` comparing taxonomy + live offers vs candidate CV."""
    family = classify_role_family(role_title)
    base_suggestions = list(ROLE_SKILL_TAXONOMY.get(family, ROLE_SKILL_TAXONOMY["generic"]))

    # Mine live offers in seen_jobs.json matching the role query
    live_counts: dict[str, int] = {}
    role_words = [w for w in (role_title or "").lower().split() if len(w) >= 2]
    for cand_rel in (
        Path(root) / ".claude" / "skills" / "job-scraper" / "job_scraper" / "seen_jobs.json",
        Path(root) / "job_scraper" / "seen_jobs.json",
    ):
        if cand_rel.is_file():
            try:
                data = json.loads(cand_rel.read_text(encoding="utf-8"))
                seen = data.get("seen", {}) if isinstance(data, dict) else {}
                for entry in seen.values():
                    if not isinstance(entry, dict):
                        continue
                    t_low = str(entry.get("title") or "").lower()
                    if role_words and not any(w in t_low for w in role_words):
                        continue
                    for sk in entry.get("skills") or []:
                        canon = keyword_scanner.canonicalize_skill(str(sk))
                        if canon and len(canon) <= 32 and len(canon.split()) <= 3:
                            live_counts[canon] = live_counts.get(canon, 0) + 1
                break
            except Exception:
                pass

    from_live = [k for k, _ in sorted(live_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12]]
    combined_pool: list[str] = []
    for sk in base_suggestions + from_live:
        if sk not in combined_pool:
            combined_pool.append(sk)

    master = resume_schema.load_or_build_master_resume(root, persist=False)
    ats_text = resume_schema.render_ats_plaintext(master)
    taxonomy_hits = keyword_scanner._get_resume_taxonomy_hits(ats_text)

    present_in_cv: list[str] = []
    recommended_to_add: list[str] = []
    for sk in combined_pool:
        if keyword_scanner._resume_has_keyword(ats_text, sk, taxonomy_hits):
            present_in_cv.append(sk)
        else:
            recommended_to_add.append(sk)

    return {
        "ok": True,
        "role_title": role_title,
        "role_family": family,
        "present_in_cv": present_in_cv,
        "recommended_to_add": recommended_to_add[:14],
        "from_live_offers": from_live[:10],
    }


def _clean_bullet_deterministically(
    bullet: str,
    *,
    language: str = "es",
    target_keywords: list[str] | None = None,
    extra_context: str = "",
) -> dict[str, str]:
    """Rule-based zero-token fallback bullet improver when local LLM is offline."""
    is_es = (language or "es").lower().startswith("es")
    base = (bullet or "").strip().lstrip("-•* ").strip()
    if not base:
        base = "Desarrolló módulos críticos de software" if is_es else "Engineered core software modules"

    # Strip first-person pronouns at start
    base = re.sub(r"^\s*(?:yo|i|we|nosotros)\s+", "", base, flags=re.IGNORECASE)

    # Replace weak openings with strong action verbs
    repls = _STRONG_VERB_REPLACEMENTS_ES if is_es else _STRONG_VERB_REPLACEMENTS_EN
    for pat, rep in repls:
        if pat.search(base):
            base = pat.sub(rep, base, count=1)
            break

    # Remove common filler words
    base = cv_scorer._FILLER_RE.sub("", base)
    base = re.sub(r"\s{2,}", " ", base).strip(" ,;.")

    if base and base[0].islower():
        base = base[0].upper() + base[1:]

    has_metric = cv_scorer._has_quantified_metric(base) or cv_scorer._has_quantified_metric(extra_context)
    extra_clean = extra_context.strip().rstrip(".") if extra_context else ""

    # Variant 1: Impact-focused (never invent numbers — use explicit [X%] placeholder if absent)
    if has_metric:
        v_impact = f"{base} ({extra_clean})." if extra_clean and extra_clean.lower() not in base.lower() else f"{base}."
    else:
        suffix = (
            f" {extra_clean}, mejorando el rendimiento en [X%]"
            if extra_clean
            else ", reduciendo tiempos de ejecución en [X%] y elevando la fiabilidad operativa"
        ) if is_es else (
            f" ({extra_clean}), improving throughput by [X%]"
            if extra_clean
            else ", reducing latency by [X%] across production workloads"
        )
        v_impact = f"{base}{suffix}."

    # Variant 2: Concise (high density for 1-page compact_jake template)
    words = base.split()
    short_core = " ".join(words[:20]).rstrip(" ,;:")
    if not cv_scorer._has_quantified_metric(short_core):
        short_core += " ([X%] impacto)." if is_es else " ([X%] impact)."
    else:
        short_core += "."
    v_concise = short_core

    # Variant 3: Keyword-aligned
    kws = [str(k).strip() for k in (target_keywords or []) if str(k).strip() and str(k).lower() not in base.lower()][:2]
    if kws:
        kw_join = " y ".join(kws) if is_es else " and ".join(kws)
        v_keywords = (
            f"{base} integrando {kw_join}" + (". " if has_metric else " con mejora medible de [X%].")
            if is_es
            else f"{base} leveraging {kw_join}" + ("." if has_metric else " achieving [X%] improvement.")
        ).strip()
    else:
        v_keywords = v_impact

    return {
        "impact": v_impact,
        "concise": v_concise,
        "keywords": v_keywords,
    }


def _extract_json_variants(raw: str) -> dict[str, str] | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    out: dict[str, str] = {}
    for key in ("impact", "concise", "keywords"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            clean = val.strip().lstrip("-•* ").strip()
            if not clean.endswith((".", "!", "?")):
                clean += "."
            out[key] = clean
    return out if len(out) == 3 else None


def refine_bullet_local(
    bullet: str,
    *,
    role: str = "",
    company: str = "",
    language: str = "es",
    target_keywords: list[str] | None = None,
    extra_context: str = "",
    gateway: lg.LLMGateway | None = None,
) -> dict[str, Any]:
    """Diagnose a resume bullet and generate 3 improved variants using local AI (with 0-token fallback)."""
    before = diagnose_bullet(bullet, language=language)
    is_es = (language or "es").lower().startswith("es")
    lang_label = "Spanish (Español)" if is_es else "English"
    kws = [str(k).strip() for k in (target_keywords or []) if str(k).strip()][:5]

    fallback_map = _clean_bullet_deterministically(
        bullet,
        language=language,
        target_keywords=kws,
        extra_context=extra_context,
    )

    gw = gateway or lg.LLMGateway()
    from_ai = False
    variants_map = fallback_map

    sys_prompt = (
        f"You are an expert technical resume editor writing in {lang_label}. "
        "Rewrite the candidate's bullet point into 3 high-impact variants following Rezi ATS rules: "
        "Start with a strong action verb (capitalize first letter, end with a period '.'), "
        "NEVER use personal pronouns (I/me/my/yo/mi), weak verbs, passive voice, or buzzwords. "
        "CRITICAL RULE: NEVER invent metrics or numbers not present in the original bullet or verified context. "
        "If no real number is provided, insert the literal placeholder '[X%]' or '[N]' where the metric belongs. "
        'Return ONLY valid JSON: {"impact": str, "concise": str, "keywords": str}.'
    )
    user_prompt = (
        f"Role: {role or 'Software / AI Engineer'}\n"
        f"Company: {company or 'Tech Company'}\n"
        f"Original bullet: {before['bullet']}\n"
        f"Issues detected: {', '.join(before['issues']) or 'Polish for stronger impact'}\n"
        f"Target keywords to weave naturally if applicable: {', '.join(kws) or 'none'}\n"
        f"Verified extra context from candidate: {extra_context or 'none'}\n\n"
        "Return the JSON object with keys impact, concise, keywords now."
    )

    try:
        raw = gw.generate(user_prompt, system_prompt=sys_prompt, tier=2, format_json=True)
        parsed = _extract_json_variants(raw)
        if parsed:
            variants_map = parsed
            from_ai = True
    except Exception:
        variants_map = fallback_map
        from_ai = False

    labels = (
        {
            "impact": "Orientado a Impacto y Métrica",
            "concise": "Conciso / Alta Densidad (1 pág)",
            "keywords": "Optimizado con Keywords ATS",
        }
        if is_es
        else {
            "impact": "Impact & Metric Focused",
            "concise": "Concise / High-Density (1-Page)",
            "keywords": "ATS Keyword Aligned",
        }
    )

    suggestions = []
    for key in ("impact", "concise", "keywords"):
        txt = variants_map[key]
        diag = diagnose_bullet(txt, language=language)
        suggestions.append({
            "variant": key,
            "label": labels[key],
            "text": txt,
            "diagnosis": diag,
        })

    return {
        "ok": True,
        "from_ai": from_ai,
        "original": before,
        "suggestions": suggestions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob Local Bullet Refiner & Skill Explorer")
    parser.add_argument("--bullet", default="", help="Bullet point to diagnose or refine")
    parser.add_argument("--diagnose-only", action="store_true", help="Only run 0-token diagnostic")
    parser.add_argument("--explore-role", default="", help="Explore recommended skills for a role title")
    parser.add_argument("--role", default="", help="Role context for bullet refinement")
    parser.add_argument("--company", default="", help="Company context")
    parser.add_argument("--lang", default="es", help="Language (es or en)")
    parser.add_argument("--keywords", default="", help="Comma-separated target keywords")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args(argv)

    if args.explore_role:
        res = explore_role_skills(args.explore_role, root=ROOT)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.diagnose_only:
        res = diagnose_bullet(args.bullet, language=args.lang)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    kws = [s.strip() for s in args.keywords.split(",") if s.strip()] if args.keywords else None
    res = refine_bullet_local(
        args.bullet,
        role=args.role,
        company=args.company,
        language=args.lang,
        target_keywords=kws,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
