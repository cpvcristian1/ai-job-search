#!/usr/bin/env python3
"""Pre-inspect ATS job application forms without launching a browser (stdlib only).

Inspired by `job_questions` and `questionWho` in pugarte7/spanish-top-tech-companies:
  - Reads public form schemas from Greenhouse (?questions=true), Ashby, Lever,
    and Workable when the URL matches an official ATS host.
  - Classifies each question as `auto` (fillable from candidate profile/CV) vs
    `person` (consent/GDPR, work authorization, salary expectation, notice period,
    diversity/EEO, or open-ended opinion questions).
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import offer_classify as oc

USER_AGENT = "Mozilla/5.0 (compatible; ai-job-search/1.0; local use)"

_CONSENT_RE = re.compile(
    r"\b(?:gdpr|rgpd|privacy|privacidad|consent|consentimiento|terms|condiciones|"
    r"policy|politica|acknowledge|accept|agree|autorizo|acepto|datos personales|data processing)\b",
    re.IGNORECASE,
)
_WORK_AUTH_RE = re.compile(
    r"\b(?:visa|sponsorship|patrocinio|right to work|work authorization|authorized to work|"
    r"permiso de trabajo|ciudadania|citizenship|eligible to work|legalmente autorizado)\b",
    re.IGNORECASE,
)
_SALARY_RE = re.compile(
    r"\b(?:salary|salaries|salario|sueldo|compensation|remuneracion|pretensiones salariales|"
    r"expectativa salarial|desired pay|expected pay|rate|tarifa|banda salarial)\b",
    re.IGNORECASE,
)
_NOTICE_RE = re.compile(
    r"\b(?:notice period|start date|availability|disponibilidad|incorporacion|preaviso|when can you start)\b",
    re.IGNORECASE,
)
_DIVERSITY_RE = re.compile(
    r"\b(?:gender|genero|sexo|race|ethnicity|etnia|veteran|disability|discapacidad|"
    r"pronouns|pronombres|eeo|equal opportunity|diversity|diversidad|lgbt)\b",
    re.IGNORECASE,
)
_OPINION_RE = re.compile(
    r"\b(?:why do you want|why are you interested|por que quieres|por que te interesa|"
    r"tell us about|cuentanos|cover letter|carta de presentacion|motivation|motivacion|"
    r"what excites you|biggest achievement)\b",
    re.IGNORECASE,
)
_TICK_OPTION_RE = re.compile(r"^(?:yes|si|sí|agree|accept|acepto|confirm|confirmo|i agree|acknowledged)$", re.IGNORECASE)


def classify_question(label: str, options: list[str] | None = None) -> dict[str, str]:
    """Classify a form field into owner (`auto` | `person`) and category."""
    raw = str(label or "")
    # Strip parenthetical hints like "(e.g. GitHub)" before classifying
    cleaned = re.sub(r"\(\s*(?:e\.?g\.?|i\.?e\.?|such as|including|p\.?\s*ej\.?)[^)]*\)", " ", raw, flags=re.IGNORECASE)
    norm = oc.normalize_words(cleaned)

    if _CONSENT_RE.search(norm) or (
        options and all(_TICK_OPTION_RE.match(str(o).strip()) for o in options if str(o).strip()) and len(options) <= 2
    ):
        return {"owner": "person", "category": "consent"}
    if _DIVERSITY_RE.search(norm):
        return {"owner": "person", "category": "diversity_eeo"}
    if _WORK_AUTH_RE.search(norm):
        return {"owner": "person", "category": "work_auth"}
    if _SALARY_RE.search(norm):
        return {"owner": "person", "category": "salary_expectation"}
    if _NOTICE_RE.search(norm):
        return {"owner": "person", "category": "notice_period"}
    if _OPINION_RE.search(norm):
        return {"owner": "person", "category": "open_opinion"}
    return {"owner": "auto", "category": "profile"}


def _default_opener(url: str, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html, */*"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _mk_question(key: str, label: str, required: bool, qtype: str, options: list[str] | None = None, section: str = "application") -> dict[str, Any]:
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    clean_label = re.sub(r"\s+", " ", str(label or key)).strip()
    cls = classify_question(clean_label, opts)
    return {
        "key": key,
        "label": clean_label,
        "required": bool(required),
        "type": qtype or "text",
        "options": opts,
        "section": section,
        "owner": cls["owner"],
        "category": cls["category"],
    }


def _parse_greenhouse(data: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    questions: list[dict[str, Any]] = []
    for section, items in (
        ("application", data.get("questions") or []),
        ("compliance", data.get("compliance") or []),
        ("demographic", (data.get("demographic_questions") or {}).get("questions") or []),
    ):
        if not isinstance(items, list):
            continue
        for idx, q in enumerate(items):
            if not isinstance(q, dict):
                continue
            label = q.get("label") or f"question_{idx}"
            required = bool(q.get("required"))
            fields = q.get("fields") if isinstance(q.get("fields"), list) else []
            first = fields[0] if fields and isinstance(fields[0], dict) else {}
            qtype = first.get("type") or "text"
            vals = first.get("values") if isinstance(first.get("values"), list) else []
            opts = [v.get("label") or "" for v in vals if isinstance(v, dict)]
            key = first.get("name") or f"{section}_{idx}"
            questions.append(_mk_question(str(key), str(label), required, str(qtype), opts, section=section))
    desc = html_lib.unescape(re.sub(r"<[^>]+>", " ", str(data.get("content") or "")))
    return questions, desc


def _parse_ashby(data: dict[str, Any], job_id: str) -> tuple[list[dict[str, Any]], str]:
    postings = data.get("jobs") if isinstance(data, dict) else []
    target = next((j for j in (postings or []) if isinstance(j, dict) and str(j.get("id")) == job_id), None)
    if not target:
        return [], ""
    questions: list[dict[str, Any]] = []
    form_def = target.get("applicationForm") or {}
    for sec in form_def.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        for fe in sec.get("fieldEntries") or []:
            if not isinstance(fe, dict):
                continue
            fld = fe.get("field") or {}
            opts = [v.get("label") or "" for v in (fld.get("selectableValues") or []) if isinstance(v, dict)]
            questions.append(
                _mk_question(
                    str(fld.get("path") or fld.get("id") or "field"),
                    str(fld.get("title") or "Field"),
                    bool(fe.get("isRequired")),
                    str(fld.get("type") or "text").lower(),
                    opts,
                )
            )
    desc = str(target.get("descriptionPlain") or "")
    return questions, desc


def _parse_lever_html(html_text: str) -> tuple[list[dict[str, Any]], str]:
    questions: list[dict[str, Any]] = []
    for idx, m in enumerate(
        re.finditer(r'<li[^>]*class="[^"]*application-question[^"]*"[^>]*>(.*?)</li>', html_text, re.DOTALL | re.IGNORECASE)
    ):
        block = m.group(1)
        label_m = re.search(r'<div[^>]*class="[^"]*application-label[^"]*"[^>]*>(.*?)</div>', block, re.DOTALL | re.IGNORECASE)
        label = re.sub(r"<[^>]+>", " ", html_lib.unescape(label_m.group(1))) if label_m else f"question_{idx}"
        required = "required" in block.lower()
        opts = [
            re.sub(r"<[^>]+>", " ", html_lib.unescape(om.group(1))).strip()
            for om in re.finditer(r"<option[^>]*>(.*?)</option>", block, re.DOTALL | re.IGNORECASE)
        ]
        qtype = "textarea" if "<textarea" in block.lower() else ("select" if "<select" in block.lower() else "text")
        questions.append(_mk_question(f"lever_{idx}", label, required, qtype, opts))
    return questions, re.sub(r"<[^>]+>", " ", html_lib.unescape(html_text))


def _parse_workable(data: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    questions: list[dict[str, Any]] = []
    for idx, q in enumerate(data.get("questions") or []):
        if not isinstance(q, dict):
            continue
        opts = [c.get("body") or "" for c in (q.get("choices") or []) if isinstance(c, dict)]
        questions.append(
            _mk_question(
                str(q.get("id") or f"workable_{idx}"),
                str(q.get("body") or f"question_{idx}"),
                bool(q.get("required")),
                str(q.get("type") or "text"),
                opts,
            )
        )
    return questions, ""


def inspect_ats_form(url: str, opener: Callable[[str], bytes] | None = None) -> dict[str, Any]:
    """Fetch and classify application questions for supported ATS posting URLs."""
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
    except ValueError:
        return {"ok": False, "error": "URL inválida", "provider": "unknown", "questions": []}

    host = (parsed.hostname or "").lower()
    path_parts = [p for p in parsed.path.split("/") if p]
    fetch_fn = opener or _default_opener

    provider = "unknown"
    questions: list[dict[str, Any]] = []
    desc = ""

    try:
        if host.endswith("greenhouse.io") and "jobs" in path_parts:
            provider = "greenhouse"
            j_idx = path_parts.index("jobs")
            board = path_parts[j_idx - 1] if j_idx >= 1 else ""
            job_id = path_parts[j_idx + 1] if j_idx + 1 < len(path_parts) else ""
            if not board or not job_id:
                return {"ok": False, "error": "URL de Greenhouse incompleta", "provider": provider, "questions": []}
            api_host = "boards-api.eu.greenhouse.io" if host.endswith(".eu.greenhouse.io") else "boards-api.greenhouse.io"
            api_url = f"https://{api_host}/v1/boards/{urllib.parse.quote(board)}/jobs/{urllib.parse.quote(job_id)}?questions=true"
            data = json.loads(fetch_fn(api_url).decode("utf-8", "replace"))
            questions, desc = _parse_greenhouse(data)

        elif host == "jobs.ashbyhq.com" and len(path_parts) >= 2:
            provider = "ashby"
            org, job_id = path_parts[0], path_parts[1]
            api_url = f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(org)}?includeCompensation=true"
            data = json.loads(fetch_fn(api_url).decode("utf-8", "replace"))
            questions, desc = _parse_ashby(data, job_id)

        elif host == "jobs.lever.co" and len(path_parts) >= 2:
            provider = "lever"
            org, job_id = path_parts[0], path_parts[1]
            apply_url = f"https://jobs.lever.co/{urllib.parse.quote(org)}/{urllib.parse.quote(job_id)}/apply"
            html_text = fetch_fn(apply_url).decode("utf-8", "replace")
            questions, desc = _parse_lever_html(html_text)

        elif host == "apply.workable.com" and "j" in path_parts:
            provider = "workable"
            j_idx = path_parts.index("j")
            org = path_parts[j_idx - 1] if j_idx >= 1 else ""
            code = path_parts[j_idx + 1] if j_idx + 1 < len(path_parts) else ""
            if not org or not code:
                return {"ok": False, "error": "URL de Workable incompleta", "provider": provider, "questions": []}
            api_url = f"https://apply.workable.com/api/v1/accounts/{urllib.parse.quote(org)}/jobs/{urllib.parse.quote(code)}/form"
            data = json.loads(fetch_fn(api_url).decode("utf-8", "replace"))
            questions, desc = _parse_workable(data)

        else:
            return {
                "ok": False,
                "provider": "unsupported",
                "error": "Pre-inspección sin navegador disponible para Greenhouse, Ashby, Lever y Workable.",
                "questions": [],
                "human_required_count": 0,
                "auto_count": 0,
                "conditions": None,
            }
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "provider": provider, "error": f"No se pudo leer el formulario: {exc}", "questions": []}

    human_count = sum(1 for q in questions if q["owner"] == "person")
    auto_count = sum(1 for q in questions if q["owner"] == "auto")
    conditions = oc.extract_conditions(desc) if desc else None
    return {
        "ok": True,
        "provider": provider,
        "questions": questions,
        "human_required_count": human_count,
        "auto_count": auto_count,
        "conditions": conditions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-inspect ATS form questions (auto vs person).")
    parser.add_argument("url", help="ATS job posting URL")
    args = parser.parse_args(argv)
    print(json.dumps(inspect_ats_form(args.url), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
