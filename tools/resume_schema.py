#!/usr/bin/env python3
"""Canonical structured resume schema (autojob-cv-v1) for AutoJob.

Single source of truth shared between the profile markdown files, the PDF
importer, the deterministic 27-check CV scorer, the keyword scanner, and the
Typst resume renderer. Stdlib only, UTF-8 safe.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent

SCHEMA_VERSION = "autojob-cv-v1"

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_PLACEHOLDER_TOKEN_RE = re.compile(
    r"\[(?:YOUR_[A-Z_]+|AUTHOR_LIST|AWARD(?:_NAME)?|NAME|TITLE|COMPANY|EMAIL|PHONE|YEAR|JOURNAL|DOI_LINK|EVENT|TRAIT_\d+|DESCRIPTION)\]"
)
_MONTH_MAP = {
    "jan": 1, "january": 1, "ene": 1, "enero": 1,
    "feb": 2, "february": 2, "febrero": 2,
    "mar": 3, "march": 3, "marzo": 3,
    "apr": 4, "april": 4, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "june": 6, "junio": 6,
    "jul": 7, "july": 7, "julio": 7,
    "aug": 8, "august": 8, "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "september": 9, "septiembre": 9, "setiembre": 9,
    "oct": 10, "october": 10, "octubre": 10,
    "nov": 11, "november": 11, "noviembre": 11,
    "dec": 12, "december": 12, "dic": 12, "diciembre": 12,
}


def master_resume_path(root: Path = ROOT) -> Path:
    """Return path to the canonical JSON master resume."""
    return Path(root) / "profile" / "master_resume.json"


def _clean_slug(text: str, fallback: str = "cv_master") -> str:
    ascii_ish = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return ascii_ish[:48] or fallback


def _strip_comments(md_text: str) -> str:
    return _HTML_COMMENT_RE.sub("", md_text or "")


def _split_sections(md_text: str) -> dict[str, str]:
    """Split markdown into heading -> body dict preserving clean headings."""
    cleaned = _strip_comments(md_text)
    sections: dict[str, str] = {}
    matches = list(re.finditer(r"^(#{1,4})\s+(.+?)\s*$", cleaned, re.MULTILINE))
    for i, m in enumerate(matches):
        heading = m.group(2).strip()
        level = len(m.group(1))
        start = m.end()
        end = len(cleaned)
        for j in range(i + 1, len(matches)):
            if len(matches[j].group(1)) <= level:
                end = matches[j].start()
                break
        sections[heading.lower()] = cleaned[start:end].strip("\n")
    return sections


def _parse_bold_kv(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (body or "").splitlines():
        m = re.match(r"^\s*[-*]\s*\*\*([^:*]+):\*\*\s*(.*)$", line)
        if m:
            key = m.group(1).strip().lower()
            val = m.group(2).strip()
            if val and not _PLACEHOLDER_TOKEN_RE.search(val):
                out[key] = val
    return out


def _parse_table_rows(body: str, skip_headers: tuple[str, ...]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in (body or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if cells[0].lower() in skip_headers:
            continue
        if any(_PLACEHOLDER_TOKEN_RE.search(c) for c in cells):
            continue
        rows.append(cells)
    return rows


def _parse_experience_block(exp_body: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not exp_body:
        return entries

    # Format A: ### Role - Company (Duration)
    sub_matches = list(re.finditer(r"^###\s+(.+?)\s*$", exp_body, re.MULTILINE))
    if sub_matches:
        for idx, m in enumerate(sub_matches):
            header = m.group(1).strip()
            start = m.end()
            end = sub_matches[idx + 1].start() if idx + 1 < len(sub_matches) else len(exp_body)
            block_lines = [ln.rstrip() for ln in exp_body[start:end].splitlines()]

            role, company, duration = header, "", ""
            dur_m = re.search(r"\(([^()]+)\)\s*$", header)
            if dur_m:
                duration = dur_m.group(1).strip()
                header_core = header[: dur_m.start()].strip()
            else:
                header_core = header

            if " - " in header_core:
                role, company = [p.strip() for p in header_core.split(" - ", 1)]
            elif " – " in header_core:
                role, company = [p.strip() for p in header_core.split(" – ", 1)]
            else:
                role = header_core

            location = ""
            bullets: list[str] = []
            for ln in block_lines:
                s = ln.strip()
                if not s:
                    continue
                if s.startswith("- ") or s.startswith("* "):
                    b = s[2:].strip()
                    if b and not _PLACEHOLDER_TOKEN_RE.search(b):
                        bullets.append(b)
                elif not location and not bullets:
                    location = s

            if _PLACEHOLDER_TOKEN_RE.search(role) or _PLACEHOLDER_TOKEN_RE.search(company):
                continue
            entries.append({
                "id": f"exp-{len(entries)}",
                "role": role,
                "company": company,
                "location": location,
                "duration": duration,
                "bullets": bullets,
                "enabled": True,
            })
        return entries

    # Format B: - **Role** (Duration) - **Company** + indented bullets
    current: dict[str, Any] | None = None
    for raw_ln in exp_body.splitlines():
        s = raw_ln.strip()
        if not s:
            continue
        m_role = re.match(
            r"^[-*]\s*\*\*(.+?)\*\*\s*\(([^)]+)\)\s*[-–]\s*\*\*(.+?)\*\*\s*$",
            s,
        )
        if m_role:
            if current is not None:
                entries.append(current)
            current = {
                "id": f"exp-{len(entries)}",
                "role": m_role.group(1).strip(),
                "company": m_role.group(3).strip(),
                "location": "",
                "duration": m_role.group(2).strip(),
                "bullets": [],
                "enabled": True,
            }
        elif current is not None and (raw_ln.startswith("  ") or raw_ln.startswith("\t")) and s.startswith(("- ", "* ")):
            b = s[2:].strip()
            if b and not _PLACEHOLDER_TOKEN_RE.search(b):
                current["bullets"].append(b)
    if current is not None:
        entries.append(current)
    return entries


def _split_project_bullets(desc: str) -> list[str]:
    text = (desc or "").strip()
    if not text:
        return []
    # Split only on sentence boundaries followed by uppercase, keeping decimals/.NET/llama.cpp intact
    raw_parts = re.split(r"(?<=[a-z0-9\)%])\.\s+(?=[A-ZÁÉÍÓÚÑ])", text)
    # Merge short introductory sentences (<6 words) into the following bullet so we don't emit stub bullets
    merged: list[str] = []
    carry = ""
    for part in raw_parts:
        clean = part.strip()
        if not clean:
            continue
        if carry:
            clean = f"{carry}: {clean[0].lower() + clean[1:]}" if len(clean) > 1 and not clean[:2].isupper() else f"{carry}: {clean}"
            carry = ""
        if len(clean.split()) <= 6:
            carry = clean.rstrip(".")
            continue
        merged.append(clean)
    if carry:
        if merged:
            merged[-1] = f"{merged[-1].rstrip('.')}. {carry}"
        else:
            merged.append(carry)
    return [p if p.endswith((".", "!", "?")) else p + "." for p in merged]


def _split_top_level_items(raw_items: str) -> list[str]:
    """Split comma/semicolon-separated skill lists without breaking inside parentheses."""
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in raw_items or "":
        if ch in "([":
            depth += 1
        elif ch in ")]" and depth > 0:
            depth -= 1
        if ch in ",;" and depth == 0:
            tok = "".join(buf).strip()
            if tok:
                items.append(tok)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_projects_block(proj_body: str) -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    if not proj_body:
        return projects

    for line in proj_body.splitlines():
        s = line.strip()
        if not s.startswith(("- ", "* ")):
            continue
        if _PLACEHOLDER_TOKEN_RE.search(s):
            continue
        m = re.match(r"^[-*]\s*\*\*([^*]+?)\*\*\s*:\s*(.+)$", s)
        if m:
            raw_title = m.group(1).strip()
            desc = m.group(2).strip()
            name = raw_title
            tech = ""
            tm = re.match(r"^(.+?)\s*\(([^()]+)\)\s*$", raw_title)
            if tm:
                name = tm.group(1).strip()
                tech = tm.group(2).strip()
            projects.append({
                "id": f"proj-{len(projects)}",
                "name": name,
                "organization": "Independent Project",
                "tech": tech,
                "duration": "",
                "bullets": _split_project_bullets(desc),
                "enabled": True,
            })
        else:
            # Handle bullets without ": " separator
            plain = s[2:].strip()
            if plain:
                projects.append({
                    "id": f"proj-{len(projects)}",
                    "name": plain[:48],
                    "organization": "Independent Project",
                    "tech": "",
                    "duration": "",
                    "bullets": [plain if plain.endswith(".") else plain + "."],
                    "enabled": True,
                })
    return projects


def _estimate_experience_years(experience: list[dict[str, Any]]) -> float:
    now_year = datetime.date.today().year
    now_month = datetime.date.today().month
    total_months = 0
    for exp in experience:
        dur = (exp.get("duration") or "").strip()
        if not dur:
            continue
        years = [int(y) for y in re.findall(r"(?:19|20)\d{2}", dur)]
        low = dur.lower()
        is_present = any(tok in low for tok in ("present", "actualidad", "current", "hoy", "now"))
        if not years:
            continue
        start_year = years[0]
        end_year = now_year if is_present else (years[-1] if len(years) > 1 else years[0])
        tokens = re.findall(r"[a-záéíóúñ]+", low)
        start_month = next((_MONTH_MAP[t] for t in tokens if t in _MONTH_MAP), 1)
        if is_present:
            end_month = now_month
        else:
            found_months = [_MONTH_MAP[t] for t in tokens if t in _MONTH_MAP]
            end_month = found_months[-1] if len(found_months) >= 2 else 12
        months = max(1, (end_year - start_year) * 12 + (end_month - start_month))
        total_months += months
    return round(total_months / 12.0, 2)


def _infer_language(md_text: str) -> str:
    low = (md_text or "").lower()
    es_hits = sum(1 for tok in ("españa", "ingeniero", "experiencia", "actualidad", "desarrollo", "nativo", "idioma") if tok in low)
    en_hits = sum(1 for tok in ("engineer", "experience", "present", "developed", "software", "bachelor") if tok in low)
    return "es" if es_hits >= en_hits else "en"


def _synthesize_summary(
    *,
    language: str,
    status: str,
    headline: str,
    experience: list[dict[str, Any]],
    skills: list[dict[str, Any]],
    projects: list[dict[str, Any]],
    years_exp: float,
) -> str:
    primary_items: list[str] = []
    for sk in skills:
        for item in sk.get("items") or []:
            if item not in primary_items:
                primary_items.append(item)
            if len(primary_items) >= 6:
                break
        if len(primary_items) >= 6:
            break

    top_role = experience[0] if experience else {}
    role_title = (top_role.get("role") or headline or "").strip()
    company = (top_role.get("company") or "").strip()
    proj_names = [p.get("name") for p in projects[:2] if p.get("name")]

    parts: list[str] = []
    if language == "es":
        if role_title and company:
            yrs_str = f"con {int(round(years_exp))}+ años de experiencia" if years_exp >= 2 else "con experiencia práctica"
            parts.append(f"{role_title} en {company} {yrs_str} en desarrollo de software crítico y sistemas de ingeniería.")
        elif headline:
            parts.append(f"{headline} enfocado en arquitectura robusta e ingeniería de software.")
        if primary_items:
            parts.append(f"Dominio técnico en {', '.join(primary_items[:6])}.")
        if proj_names:
            parts.append(f"Autor de proyectos de IA local y herramientas técnicas como {' y '.join(proj_names)}.")
        elif status and not _PLACEHOLDER_TOKEN_RE.search(status):
            parts.append(f"{status}.")
    else:
        if role_title and company:
            yrs_str = f"with {int(round(years_exp))}+ years of experience" if years_exp >= 2 else "with hands-on experience"
            parts.append(f"{role_title} at {company} {yrs_str} building reliable production software.")
        elif headline:
            parts.append(f"{headline} focused on reliable software architecture and engineering.")
        if primary_items:
            parts.append(f"Core technical stack spans {', '.join(primary_items[:6])}.")
        if proj_names:
            parts.append(f"Creator of applied AI and engineering systems including {' and '.join(proj_names)}.")
    return " ".join(p.strip() for p in parts if p.strip())


def from_candidate_profile_md(
    md_text: str,
    name_slug: str = "cv_master",
    claude_md_text: str = "",
) -> dict[str, Any]:
    """Deterministically build a canonical resume dict from 01-candidate-profile.md."""
    sections = _split_sections(md_text)
    claude_sections = _split_sections(claude_md_text) if claude_md_text else {}

    identity = _parse_bold_kv(sections.get("identity", ""))
    claude_identity = _parse_bold_kv(claude_sections.get("identity", ""))
    for k, v in claude_identity.items():
        identity.setdefault(k, v)

    name = identity.get("name", "")
    location = identity.get("location", "")
    location = re.sub(r"\s*\([^)]*\)\s*$", "", location).strip()
    contact = {
        "name": name,
        "email": identity.get("email", ""),
        "phone": identity.get("phone", ""),
        "location": location,
        "linkedin": identity.get("linkedin", ""),
        "github": identity.get("github", ""),
    }

    # Education: table in skill profile or bullet fallback in CLAUDE.md
    education: list[dict[str, Any]] = []
    edu_rows = _parse_table_rows(sections.get("education", ""), ("degree", "titulo", "título", "qualification"))
    for row in edu_rows:
        education.append({
            "id": f"edu-{len(education)}",
            "qualification": row[0],
            "duration": row[1] if len(row) > 1 else "",
            "institution": row[2] if len(row) > 2 else "",
            "location": "",
            "topics": row[3] if len(row) > 3 else "",
            "enabled": True,
        })
    if not education and sections.get("education"):
        for ln in sections["education"].splitlines():
            m = re.match(r"^\s*[-*]\s*\*\*(.+?)\*\*\s*\(([^)]+)\)\s*[-–]\s*(.+)$", ln)
            if m and not _PLACEHOLDER_TOKEN_RE.search(ln):
                education.append({
                    "id": f"edu-{len(education)}",
                    "qualification": m.group(1).strip(),
                    "duration": m.group(2).strip(),
                    "institution": m.group(3).strip(),
                    "location": "",
                    "topics": "",
                    "enabled": True,
                })

    # Experience
    exp_body = sections.get("professional experience") or claude_sections.get("professional experience", "")
    experience = _parse_experience_block(exp_body)

    # Independent Projects
    proj_body = sections.get("independent projects") or sections.get("projects") or claude_sections.get("independent projects", "")
    projects = _parse_projects_block(proj_body)

    # Skills
    skills: list[dict[str, Any]] = []
    sk_body = sections.get("technical skills") or sections.get("skills") or claude_sections.get("technical skills", "")
    for line in (sk_body or "").splitlines():
        s = line.strip()
        if not s.startswith(("- ", "* ")) or _PLACEHOLDER_TOKEN_RE.search(s):
            continue
        m = re.match(r"^[-*]\s*\*\*([^:*]+):\*\*\s*(.+)$", s)
        if m:
            cat = m.group(1).strip()
            raw_items = m.group(2).strip()
            items = _split_top_level_items(raw_items)
        else:
            cat = "Core"
            items = _split_top_level_items(s[2:])
        if items:
            skills.append({
                "id": f"sk-{len(skills)}",
                "category": cat,
                "items": items,
                "enabled": True,
            })

    # Languages
    languages: list[dict[str, Any]] = []
    lang_rows = _parse_table_rows(
        sections.get("languages") or claude_sections.get("languages", ""),
        ("language", "idioma"),
    )
    for row in lang_rows:
        languages.append({
            "id": f"lang-{len(languages)}",
            "language": row[0],
            "level": row[1] if len(row) > 1 else "",
            "notes": row[2] if len(row) > 2 else "",
            "enabled": True,
        })

    # Certifications
    certifications: list[dict[str, Any]] = []
    cert_body = sections.get("certifications") or claude_sections.get("certifications", "")
    for line in (cert_body or "").splitlines():
        s = line.strip()
        if s.startswith(("- ", "* ")) and not _PLACEHOLDER_TOKEN_RE.search(s):
            clean = re.sub(r"\*\*", "", s[2:]).strip()
            if clean:
                certifications.append({
                    "id": f"cert-{len(certifications)}",
                    "name": clean,
                    "enabled": True,
                })

    years_exp = _estimate_experience_years(experience)
    if not experience:
        seniority = "junior"
    elif years_exp >= 6.0:
        seniority = "senior"
    elif years_exp >= 2.0:
        seniority = "mid"
    else:
        seniority = "junior"

    lang_code = _infer_language(md_text)
    cv_lang_decl = identity.get("cv language", "").lower()
    if "english" in cv_lang_decl or "inglés" in cv_lang_decl:
        lang_code = "en"
    elif "español" in cv_lang_decl or "spanish" in cv_lang_decl:
        lang_code = "es"

    explicit_summary = (
        sections.get("summary")
        or sections.get("profile")
        or sections.get("profile statement")
        or sections.get("resumen")
        or ""
    ).strip()
    if explicit_summary and not _PLACEHOLDER_TOKEN_RE.search(explicit_summary):
        summary = " ".join(ln.strip() for ln in explicit_summary.splitlines() if ln.strip())
    else:
        summary = _synthesize_summary(
            language=lang_code,
            status=identity.get("status", ""),
            headline=identity.get("linkedin headline", "").strip('" '),
            experience=experience,
            skills=skills,
            projects=projects,
            years_exp=years_exp,
        )

    slug = name_slug
    if slug == "cv_master" and name:
        slug = "cv_" + _clean_slug(name)

    return {
        "schema_version": SCHEMA_VERSION,
        "name_slug": slug,
        "seniority_level": seniority,
        "language": lang_code,
        "contact": contact,
        "summary": summary,
        "skills": skills,
        "experience": experience,
        "projects": projects,
        "education": education,
        "languages": languages,
        "certifications": certifications,
        "has_photo": False,
        "target_keywords": [],
    }


def merge_parsed_pdf_into_resume(
    base_resume: dict[str, Any],
    parsed_profile: dict[str, Any],
    raw_pdf_text: str = "",
) -> dict[str, Any]:
    """Merge verified parsed PDF contact/skills/languages into an existing canonical resume."""
    res = json.loads(json.dumps(base_resume or {}))
    contact = dict(res.get("contact") or {})
    for field in ("name", "email", "phone", "location", "linkedin", "github"):
        val = (parsed_profile.get(field) or "").strip()
        if val:
            contact[field] = val
    res["contact"] = contact

    if contact.get("name") and (not res.get("name_slug") or res.get("name_slug") == "cv_master"):
        res["name_slug"] = "cv_" + _clean_slug(contact["name"])

    parsed_langs = parsed_profile.get("languages") or []
    if isinstance(parsed_langs, list) and parsed_langs:
        existing_langs = {str(l.get("language", "")).strip().lower(): l for l in (res.get("languages") or []) if isinstance(l, dict)}
        merged_langs = list(res.get("languages") or [])
        for entry in parsed_langs:
            if not isinstance(entry, dict):
                continue
            lang = (entry.get("language") or entry.get("lang") or "").strip()
            lvl = (entry.get("level") or "").strip()
            if not lang:
                continue
            if lang.lower() in existing_langs:
                if lvl:
                    existing_langs[lang.lower()]["level"] = lvl
            else:
                merged_langs.append({
                    "id": f"lang-{len(merged_langs)}",
                    "language": lang,
                    "level": lvl,
                    "notes": (entry.get("notes") or "").strip(),
                    "enabled": True,
                })
        res["languages"] = merged_langs

    parsed_sk = parsed_profile.get("skills") or {}
    if isinstance(parsed_sk, dict) and any((parsed_sk.get(k) or "").strip() for k in ("primary", "secondary", "domain", "software")):
        cat_labels = {
            "primary": "Primary",
            "secondary": "Secondary",
            "domain": "Domain",
            "software": "Software",
        }
        cur_skills = {str(s.get("category", "")).strip().lower(): s for s in (res.get("skills") or []) if isinstance(s, dict)}
        out_skills = list(res.get("skills") or [])
        for key, label in cat_labels.items():
            raw_val = (parsed_sk.get(key) or "").strip()
            if not raw_val:
                continue
            new_items = [it.strip() for it in re.split(r"[,;]+", raw_val) if it.strip()]
            if not new_items:
                continue
            if label.lower() in cur_skills:
                existing_items = cur_skills[label.lower()].setdefault("items", [])
                seen_low = {str(x).lower() for x in existing_items}
                for it in new_items:
                    if it.lower() not in seen_low:
                        existing_items.append(it)
                        seen_low.add(it.lower())
            else:
                out_skills.append({
                    "id": f"sk-{len(out_skills)}",
                    "category": label,
                    "items": new_items,
                    "enabled": True,
                })
        res["skills"] = out_skills

    res.setdefault("schema_version", SCHEMA_VERSION)
    res.setdefault("has_photo", False)
    res.setdefault("target_keywords", [])
    return res


def save_master_resume(resume: dict[str, Any], root: Path = ROOT) -> Path:
    """Validate minimal canonical keys and atomically save UTF-8 JSON."""
    if not isinstance(resume, dict):
        raise ValueError("resume must be a JSON object")
    clean = dict(resume)
    clean.setdefault("schema_version", SCHEMA_VERSION)
    clean.setdefault("seniority_level", "mid")
    clean.setdefault("language", "es")
    clean.setdefault("contact", {})
    clean.setdefault("summary", "")
    for list_key in ("skills", "experience", "projects", "education", "languages", "certifications", "target_keywords", "stories"):
        if not isinstance(clean.get(list_key), list):
            clean[list_key] = []
    clean["has_photo"] = bool(clean.get("has_photo", False))

    dest = master_resume_path(root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".master_resume.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(clean, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return dest


def previous_master_resume_path(root: Path = ROOT) -> Path:
    """Path to the single-step undo snapshot of `master_resume.json`."""
    return Path(root) / "profile" / ".master_resume.prev.json"


def snapshot_master_resume(root: Path = ROOT) -> Path | None:
    """Atomically snapshot current `master_resume.json` before mutating edits (freehire undo pattern)."""
    current = load_or_build_master_resume(root, persist=False)
    if not isinstance(current, dict):
        return None
    snap_path = previous_master_resume_path(root)
    snap_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(snap_path.parent), prefix=".master_resume_prev.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(current, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, snap_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return snap_path


def restore_previous_master_resume(root: Path = ROOT) -> dict[str, Any] | None:
    """Restore previous snapshot of `master_resume.json` if one exists."""
    snap_path = previous_master_resume_path(root)
    if not snap_path.is_file():
        return None
    try:
        prev = json.loads(snap_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(prev, dict):
        return None
    save_master_resume(prev, root=root)
    return prev


def add_or_update_stories(stories: list[dict[str, Any]], root: Path = ROOT) -> list[dict[str, Any]]:
    """Save candidate-verified achievement stories (role-radar + freehire experience bank)."""
    clean_stories: list[dict[str, Any]] = []
    for idx, raw in enumerate(stories or []):
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()[:120]
        challenge = str(raw.get("challenge") or "").strip()[:350]
        action = str(raw.get("action") or "").strip()[:400]
        metric = str(raw.get("metric") or "").strip()[:180]
        if not (title or challenge or action or metric):
            continue
        skills = [str(s).strip() for s in (raw.get("skills") or []) if str(s).strip()][:10]
        clean_stories.append({
            "id": str(raw.get("id") or f"story-{idx + 1}").strip()[:40],
            "title": title or f"Logro #{idx + 1}",
            "challenge": challenge,
            "action": action,
            "metric": metric,
            "skills": skills,
            "source": "user",
        })
        if len(clean_stories) >= 5:
            break

    snapshot_master_resume(root)
    master = load_or_build_master_resume(root, persist=False)
    master["stories"] = clean_stories
    save_master_resume(master, root=root)
    return clean_stories


def collect_verified_evidence_text(resume: dict[str, Any]) -> str:
    """Return plain concatenation of verified facts & user stories for audit guards."""
    parts = [render_ats_plaintext(resume)]
    for st in resume.get("stories") or []:
        if isinstance(st, dict):
            parts.extend([
                str(st.get("title") or ""),
                str(st.get("challenge") or ""),
                str(st.get("action") or ""),
                str(st.get("metric") or ""),
                " ".join(str(x) for x in (st.get("skills") or [])),
            ])
    return "\n".join(p for p in parts if p)


def load_or_build_master_resume(root: Path = ROOT, persist: bool = False) -> dict[str, Any]:
    """Load `profile/master_resume.json` or build it deterministically from profile markdown."""
    dest = master_resume_path(root)
    if dest.is_file():
        try:
            data = json.loads(dest.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema_version"):
                return data
        except (OSError, ValueError):
            pass

    skill_md = Path(root) / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
    claude_md = Path(root) / "CLAUDE.md"
    md_text = skill_md.read_text(encoding="utf-8") if skill_md.is_file() else ""
    claude_text = claude_md.read_text(encoding="utf-8") if claude_md.is_file() else ""
    built = from_candidate_profile_md(md_text, claude_md_text=claude_text)
    if persist and (built.get("contact", {}).get("name") or built.get("experience")):
        save_master_resume(built, root=root)
    return built


def render_ats_plaintext(resume: dict[str, Any]) -> str:
    """Render enabled entries of a canonical resume in single-column ATS reading order."""
    if not isinstance(resume, dict):
        return ""
    lang = (resume.get("language") or "es").lower()
    is_es = lang.startswith("es")
    lines: list[str] = []

    contact = resume.get("contact") or {}
    if contact.get("name"):
        lines.append(str(contact["name"]).strip())
    contact_parts = [
        str(contact.get(k) or "").strip()
        for k in ("location", "phone", "email", "linkedin", "github")
        if str(contact.get(k) or "").strip()
    ]
    if contact_parts:
        lines.append(" | ".join(contact_parts))

    summary = (resume.get("summary") or "").strip()
    if summary:
        lines.append("")
        lines.append("Perfil Profesional" if is_es else "Professional Summary")
        lines.append(summary)

    active_skills = [s for s in (resume.get("skills") or []) if isinstance(s, dict) and s.get("enabled", True)]
    if active_skills:
        lines.append("")
        lines.append("Competencias Técnicas" if is_es else "Technical Skills")
        for s in active_skills:
            items = [str(it).strip() for it in (s.get("items") or []) if str(it).strip()]
            if not items:
                continue
            cat = str(s.get("category") or "").strip()
            prefix = f"{cat}: " if cat else ""
            lines.append(f"- {prefix}{', '.join(items)}")

    active_exp = [e for e in (resume.get("experience") or []) if isinstance(e, dict) and e.get("enabled", True)]
    if active_exp:
        lines.append("")
        lines.append("Experiencia Profesional" if is_es else "Professional Experience")
        for exp in active_exp:
            header_parts = [str(exp.get("role") or "").strip(), str(exp.get("company") or "").strip()]
            header = " - ".join(p for p in header_parts if p)
            meta = " | ".join(p for p in (str(exp.get("duration") or "").strip(), str(exp.get("location") or "").strip()) if p)
            if header:
                lines.append(f"{header}" + (f" ({meta})" if meta else ""))
            for b in exp.get("bullets") or []:
                b_str = str(b).strip()
                if b_str:
                    lines.append(f"- {b_str}")

    active_proj = [p for p in (resume.get("projects") or []) if isinstance(p, dict) and p.get("enabled", True)]
    if active_proj:
        lines.append("")
        lines.append("Proyectos Técnicos" if is_es else "Projects")
        for proj in active_proj:
            title = str(proj.get("name") or "").strip()
            tech = str(proj.get("tech") or "").strip()
            org = str(proj.get("organization") or "").strip()
            head = title
            if tech:
                head += f" ({tech})"
            if org and org.lower() not in head.lower():
                head += f" - {org}"
            if head:
                lines.append(head)
            for b in proj.get("bullets") or []:
                b_str = str(b).strip()
                if b_str:
                    lines.append(f"- {b_str}")

    active_edu = [e for e in (resume.get("education") or []) if isinstance(e, dict) and e.get("enabled", True)]
    if active_edu:
        lines.append("")
        lines.append("Educación" if is_es else "Education")
        for edu in active_edu:
            head = " - ".join(
                p for p in (
                    str(edu.get("qualification") or "").strip(),
                    str(edu.get("institution") or "").strip(),
                    str(edu.get("duration") or "").strip(),
                )
                if p
            )
            if head:
                lines.append(head)
            if edu.get("topics"):
                lines.append(str(edu["topics"]).strip())

    active_langs = [l for l in (resume.get("languages") or []) if isinstance(l, dict) and l.get("enabled", True)]
    if active_langs:
        lines.append("")
        lines.append("Idiomas" if is_es else "Languages")
        lang_strs = []
        for l in active_langs:
            name = str(l.get("language") or "").strip()
            lvl = str(l.get("level") or "").strip()
            if name:
                lang_strs.append(f"{name} ({lvl})" if lvl else name)
        if lang_strs:
            lines.append(", ".join(lang_strs))

    return "\n".join(lines).strip()


if __name__ == "__main__":
    data = load_or_build_master_resume(ROOT, persist=False)
    print(json.dumps(data, indent=2, ensure_ascii=False))
