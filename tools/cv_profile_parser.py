#!/usr/bin/env python3
"""100% Local CV PDF text extractor and profile parser for AutoJob.

Reads an uploaded CV PDF using `pypdf` (already in requirements.txt), extracts
verified contact/profile fields deterministically, and optionally enriches
skills/summary using local AI (llama.cpp or Ollama via LLMGateway) when active.
Never calls cloud APIs and never invents data absent from the PDF.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import llm_gateway as lg

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s\-]?)?(?:\(?\d{2,4}\)?[\s\-]?)?\d{3}[\s\-]?\d{3}[\s\-]?\d{3,4}")
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_.\-]+", re.IGNORECASE)
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_.\-%]+", re.IGNORECASE)


def extract_pdf_text(pdf_path: Path) -> str:
    """Extract plain text from all pages of a PDF file using pypdf."""
    try:
        import pypdf
    except ImportError as exc:
        raise ValueError("pypdf es necesario para leer PDFs: pip install -r requirements.txt") from exc

    try:
        reader = pypdf.PdfReader(str(pdf_path))
        chunks = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise ValueError(f"No se pudo leer el PDF '{pdf_path.name}': {exc}") from exc

    text = "\n".join(c for c in chunks if c).strip()
    if not text:
        raise ValueError("El PDF no contiene texto extraíble (puede ser una imagen escaneada).")
    return text


def _normalize_url(match_text: str) -> str:
    url = match_text.strip().rstrip(".,;|)")
    if url and not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    return url


def _guess_name(lines: list[str], email: str) -> str:
    """Heuristically locate the candidate's full name near contact lines or top lines."""
    email_idx = next((i for i, ln in enumerate(lines) if email and email in ln), -1)
    search_indices = []
    if email_idx > 0:
        search_indices.extend(range(max(0, email_idx - 3), email_idx))
    search_indices.extend(range(0, min(12, len(lines))))

    seen = set()
    for idx in search_indices:
        if idx in seen:
            continue
        seen.add(idx)
        cand = lines[idx].strip()
        if not cand or len(cand) > 60:
            continue
        if any(tok in cand.lower() for tok in ("@", "http", "github", "linkedin", "curriculum", "resume", "cv", "•", "|")):
            continue
        if any(ch.isdigit() for ch in cand):
            continue
        words = [w for w in re.split(r"\s+", cand) if w]
        if 2 <= len(words) <= 5 and all(len(w) >= 2 for w in words):
            # Convert ALL CAPS headers cleanly to Title Case
            return cand.title() if cand.isupper() else cand
    return ""


def _guess_location_from_lines(lines: list[str]) -> tuple[str, str]:
    """Extract City, Country if present on a contact line with separators."""
    for ln in lines[:20]:
        if "|" in ln and ("@" in ln or "linkedin.com" in ln.lower() or "github.com" in ln.lower()):
            parts = [p.strip() for p in ln.split("|") if p.strip()]
            for part in reversed(parts):
                if "@" in part or "http" in part.lower() or "github" in part.lower() or "linkedin" in part.lower():
                    continue
                if re.fullmatch(r"[\d\s+\-()]+", part):
                    continue
                if "," in part:
                    city, country = [x.strip() for x in part.split(",", 1)]
                    return city, country
                return part, ""
    return "", ""


def _extract_skills_from_text(text: str) -> dict[str, str]:
    """Extract skill categories from bullet/labeled skill lines if present in CV text."""
    primary, secondary, domain, software = [], [], [], []
    for raw_ln in text.splitlines():
        ln = raw_ln.strip().lstrip("•-* ").strip()
        low = ln.lower()
        if any(k in low for k in ("lenguajes", "languages", "core:", "programming")):
            if ":" in ln:
                primary.append(ln.split(":", 1)[1].strip())
        elif any(k in low for k in ("inteligencia artificial", "artificial intelligence", "ml:", "ai:")):
            if ":" in ln:
                secondary.append(ln.split(":", 1)[1].strip())
        elif any(k in low for k in ("calidad", "protocolos", "tools", "herramientas", "software")):
            if ":" in ln:
                software.append(ln.split(":", 1)[1].strip())
        elif any(k in low for k in ("dominio", "domain")):
            if ":" in ln:
                domain.append(ln.split(":", 1)[1].strip())

    return {
        "primary": "; ".join(primary),
        "secondary": "; ".join(secondary),
        "domain": "; ".join(domain),
        "software": "; ".join(software),
    }


def parse_cv_deterministic(
    text: str,
    languages: list[dict[str, Any]] | None = None,
    work_mode: str = "",
    location: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Deterministically parse candidate facts from CV plain text."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    email_m = _EMAIL_RE.search(text)
    email = email_m.group(0) if email_m else ""

    phone = ""
    for pm in _PHONE_RE.finditer(text):
        cand = pm.group(0).strip()
        digits = re.sub(r"\D", "", cand)
        if 8 <= len(digits) <= 15:
            phone = cand
            break

    gh_m = _GITHUB_RE.search(text)
    github = _normalize_url(gh_m.group(0)) if gh_m else ""

    li_m = _LINKEDIN_RE.search(text)
    linkedin = _normalize_url(li_m.group(0)) if li_m else ""

    name = _guess_name(lines, email)
    city, country = _guess_location_from_lines(lines)
    if location and not city:
        if "," in location:
            city, country = [x.strip() for x in location.split(",", 1)]
        else:
            city = location.strip()

    constraints_parts = []
    if work_mode and work_mode.lower() != "cualquiera":
        constraints_parts.append(work_mode.capitalize())
    if location and location.strip() and location.strip().lower() not in (city.lower(), f"{city}, {country}".lower()):
        constraints_parts.append(location.strip())
    constraints = ", ".join(constraints_parts)

    norm_langs = []
    for item in languages or []:
        if not isinstance(item, dict):
            continue
        lang = (item.get("language") or item.get("lang") or "").strip()
        lvl = (item.get("level") or "").strip()
        if lang:
            norm_langs.append({"language": lang, "level": lvl, "notes": (item.get("notes") or "").strip()})

    skills = _extract_skills_from_text(text)
    excites = [notes.strip()] if notes and notes.strip() else []

    return {
        "name": name,
        "city": city,
        "country": country,
        "location": f"{city}, {country}".strip(", "),
        "constraints": constraints,
        "phone": phone,
        "email": email,
        "linkedin": linkedin,
        "github": github,
        "status": "Activo / Abierto a oportunidades",
        "cv_language": "Español" if "español" in text.lower() or "experiencia" in text.lower() else "English",
        "linkedin_headline": notes.strip() if notes and notes.strip() else "",
        "languages": norm_langs,
        "skills": skills,
        "excites": excites,
        "sectors": [],
        "deal_breakers": [],
    }


def _enrich_with_local_ai(
    text: str, baseline: dict[str, Any], gateway: lg.LLMGateway
) -> tuple[dict[str, Any], bool]:
    """Use local LLMGateway (llama.cpp / Ollama) to refine skills & headline if reachable."""
    prompt = (
        "Extract ONLY factual fields present in this CV text as JSON with keys: "
        '"name", "city", "country", "linkedin_headline", '
        '"skills": {"primary": str, "secondary": str, "domain": str, "software": str}, '
        '"sectors": [str]. Never invent facts.\n\n'
        f"CV TEXT:\n{text[:5000]}"
    )
    try:
        raw = gateway.generate(prompt, tier=2, format_json=True)
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            return baseline, False
        ai_data = json.loads(raw[start : end + 1])
        if not isinstance(ai_data, dict):
            return baseline, False
    except Exception:
        return baseline, False

    merged = dict(baseline)
    for k in ("name", "city", "country", "linkedin_headline"):
        if not merged.get(k) and isinstance(ai_data.get(k), str) and ai_data[k].strip():
            merged[k] = ai_data[k].strip()
    if isinstance(ai_data.get("skills"), dict):
        cur_sk = dict(merged.get("skills") or {})
        for sk_key in ("primary", "secondary", "domain", "software"):
            val = ai_data["skills"].get(sk_key)
            if isinstance(val, str) and val.strip() and not cur_sk.get(sk_key):
                cur_sk[sk_key] = val.strip()
        merged["skills"] = cur_sk
    if isinstance(ai_data.get("sectors"), list) and not merged.get("sectors"):
        merged["sectors"] = [str(s).strip() for s in ai_data["sectors"] if str(s).strip()]
    return merged, True


def extract_profile_from_pdf(
    pdf_path: Path,
    gateway: lg.LLMGateway | None = None,
    languages: list[dict[str, Any]] | None = None,
    work_mode: str = "",
    location: str = "",
    notes: str = "",
) -> dict[str, Any]:
    """Extract candidate profile from PDF locally, returning install guide if AI is offline."""
    text = extract_pdf_text(pdf_path)
    profile = parse_cv_deterministic(
        text, languages=languages, work_mode=work_mode, location=location, notes=notes
    )
    gw = gateway or lg.LLMGateway()
    status = gw.get_status()
    ai_used = False
    if status.get("tier2_local_slm", {}).get("reachable"):
        profile, ai_used = _enrich_with_local_ai(text, profile, gw)

    return {
        "profile": profile,
        "ai_used": ai_used,
        "setup_required": bool(status.get("setup_required", True)),
        "install_guide": status.get("install_guide", {}),
    }
