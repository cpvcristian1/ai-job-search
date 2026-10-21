#!/usr/bin/env python3
"""Read and write the candidate profile from the dashboard.

The framework keeps the candidate's data in two files that must agree:

- `CLAUDE.md` -> the "Candidate Profile" block (the gate the workflow reads
  before it evaluates anything).
- `.claude/skills/job-application-assistant/01-candidate-profile.md` -> the
  skill's own source of truth.

The dashboard edits them section by section: the form owns the blocks it
renders, and everything else in the file (the hand-written parts, the
comments, the rest of the guide) is left exactly as it was. A form that
rewrote the whole file would drop the parts a person wrote by hand.

Stdlib only, like the rest of the dashboard.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CLAUDE_MD = ROOT / "CLAUDE.md"
SKILL_PROFILE = (
    ROOT / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
)

# The blocks the form owns, in both files. A block runs from its heading to
# the next heading of the same or higher level.
FORM_BLOCKS = ("Identity", "Technical Skills", "What Excites You",
               "Target Sectors", "Deal-breakers")

# Placeholders the workflow's gate looks for. An Identity block that still
# holds one of them stops the whole workflow.
PLACEHOLDER = re.compile(r"\[YOUR_[A-Z_]+\]")


def section_body(text: str, heading: str) -> str:
    """Return the body of a markdown section, or "" when it is absent.

    A section runs from its heading to the next heading of the same or a
    higher level - a `###` block ends at the next `###`, not at the next
    `##`, or it would swallow every sibling block.
    """
    match = re.search(rf"^(#+)\s+{re.escape(heading)}\s*$", text, re.MULTILINE)
    if not match:
        return ""
    level = len(match.group(1))
    start = match.end()
    end = len(text)
    for candidate in re.finditer(r"^(#+)\s", text[start:], re.MULTILINE):
        if len(candidate.group(1)) <= level:
            end = start + candidate.start()
            break
    return text[start:end].strip("\n")


def replace_section(text: str, heading: str, body: str) -> str:
    """Replace a section's body, keeping the heading and everything after."""
    match = re.search(rf"^(#+)\s+{re.escape(heading)}\s*$", text, re.MULTILINE)
    if not match:
        raise KeyError(f"no existe la sección '{heading}'")
    level = len(match.group(1))
    start = match.end()
    end = len(text)
    for candidate in re.finditer(r"^(#+)\s", text[start:], re.MULTILINE):
        if len(candidate.group(1)) <= level:
            end = start + candidate.start()
            break
    head = text[:start]
    tail = text[end:]
    return f"{head}\n\n{body.strip()}\n\n{tail.lstrip()}"


def _field(body: str, label: str) -> str:
    """Read '- **Label:** value' out of a block body."""
    match = re.search(rf"^\s*[-*]\s*\*\*{re.escape(label)}:\*\*\s*(.*)$", body, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _lines(body: str, bullet: bool = True) -> list:
    out = []
    for line in body.splitlines():
        stripped = line.strip()
        if bullet:
            if stripped.startswith("- ") and not stripped.startswith("- **"):
                out.append(stripped[2:].strip())
        else:
            if stripped and not stripped.startswith(("#", "<!--", "|")):
                out.append(stripped)
    return out


def _table_rows(body: str) -> list:
    """Read the rows of a markdown table (skipping the header and separator)."""
    rows = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if cells[0].lower() in ("language", "degree", "project"):
            continue
        rows.append(cells)
    return rows


def read_profile(claude_path=None, skill_path=None) -> dict:
    """Return the form's fields, read from the files on disk."""
    claude_path = Path(claude_path) if claude_path else CLAUDE_MD
    skill_path = Path(skill_path) if skill_path else SKILL_PROFILE
    text = claude_path.read_text(encoding="utf-8") if claude_path.exists() else ""

    identity = section_body(text, "Identity")
    skills = section_body(text, "Technical Skills")
    languages = []
    lang_block = section_body(text, "Languages")
    if lang_block:
        languages = [
            {"language": row[0], "level": row[1] if len(row) > 1 else "",
             "notes": row[2] if len(row) > 2 else ""}
            for row in _table_rows(lang_block)
        ]
    else:
        # The skill file keeps the same table in its own format.
        skill_text = skill_path.read_text(encoding="utf-8") if skill_path.exists() else ""
        skill_langs = section_body(skill_text, "Languages")
        languages = [
            {"language": row[0], "level": row[1] if len(row) > 1 else "",
             "notes": row[2] if len(row) > 2 else ""}
            for row in _table_rows(skill_langs)
        ]

    location = _field(identity, "Location")
    city = location.split(",")[0].strip() if location else ""
    country = location.split(",")[1].strip() if "," in location else ""
    constraints = ""
    match = re.search(r"\((.*?)\)\s*$", location)
    if match:
        constraints = match.group(1).strip()
        location = location[: match.start()].strip()
        country = country.replace(f"({constraints})", "").strip()

    return {
        "name": _field(identity, "Name"),
        "location": location,
        "city": city,
        "country": country,
        "constraints": constraints,
        "phone": _field(identity, "Phone"),
        "email": _field(identity, "Email"),
        "linkedin": _field(identity, "LinkedIn"),
        "github": _field(identity, "GitHub"),
        "status": _field(identity, "Status"),
        "cv_language": _field(identity, "CV language"),
        "linkedin_headline": _field(identity, "LinkedIn headline").strip('"'),
        "languages": [lang for lang in languages if lang.get("language")],
        "skills": {
            "primary": _field(skills, "Primary"),
            "secondary": _field(skills, "Secondary"),
            "domain": _field(skills, "Domain"),
            "software": _field(skills, "Software"),
        },
        "education": "\n".join(_lines(section_body(text, "Education"), bullet=False)),
        "experience": "\n".join(_lines(section_body(text, "Professional Experience"), bullet=False)),
        "excites": _lines(section_body(text, "What Excites You")),
        "sectors": _lines(section_body(text, "Target Sectors")),
        "deal_breakers": _lines(section_body(text, "Deal-breakers")),
    }


def _languages_table(languages) -> str:
    rows = ["| Language | Level | Notes |", "|----------|-------|-------|"]
    for item in languages or []:
        if not item.get("language"):
            continue
        rows.append(
            f"| {item['language']} | {item.get('level', '')} | {item.get('notes', '')} |"
        )
    return "\n".join(rows)


COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _keep_comments(old_body: str) -> str:
    """The HTML comments a block carried, kept after the new content.

    Those comments are the framework's inline rules ("language requirements
    are handled separately from your Languages table"). A form that dropped
    them would quietly remove guidance the workflow relies on.
    """
    comments = [c.strip() for c in COMMENT.findall(old_body or "")]
    return ("\n\n" + "\n\n".join(comments)) if comments else ""


def _identity_block(data, old_body="") -> str:
    location = data.get("location", "")
    if data.get("city") and data.get("country") and not location:
        location = f"{data['city']}, {data['country']}"
    lines = [
        f"- **Name:** {data.get('name', '')}",
        f"- **Location:** {location}"
        + (f" ({data['constraints']})" if data.get("constraints") else ""),
        f"- **Phone:** {data.get('phone', '')}",
        f"- **Email:** {data.get('email', '')}",
        f"- **LinkedIn:** {data.get('linkedin', '')}",
        f"- **GitHub:** {data.get('github', '')}",
        f"- **Status:** {data.get('status', '')}",
        f"- **CV language:** {data.get('cv_language', '')}",
        f'- **LinkedIn headline:** "{data.get("linkedin_headline", "")}"',
        "",
        "**Languages:**",
        "",
        _languages_table(data.get("languages")),
    ]
    return "\n".join(lines) + _keep_comments(old_body)


def _skills_block(data) -> str:
    skills = data.get("skills") or {}
    return "\n".join(
        [
            f"- **Primary:** {skills.get('primary', '')}",
            f"- **Secondary:** {skills.get('secondary', '')}",
            f"- **Domain:** {skills.get('domain', '')}",
            f"- **Software:** {skills.get('software', '')}",
        ]
    )


def _bullets(values) -> str:
    out = []
    for value in values or []:
        for line in str(value).splitlines():
            line = line.strip()
            if line:
                out.append(f"- {line}")
    return "\n".join(out) if out else "- "


def _skill_identity_block(data, old_body="") -> str:
    """The Identity block of the skill's own profile file.

    In that file the Languages table is a `###` subsection *inside* the
    `## Identity` section, so it has to be written together with it -
    replacing the section alone would delete the table.
    """
    location = data.get("location", "")
    if data.get("city") and data.get("country") and not location:
        location = f"{data['city']}, {data['country']}"
    identity = "\n".join(
        [
            f"- **Name:** {data.get('name', '')}",
            f"- **Location:** {location}",
            f"- **Phone:** {data.get('phone', '')}",
            f"- **Email:** {data.get('email', '')}",
            f"- **LinkedIn:** {data.get('linkedin', '')}",
            f"- **GitHub:** {data.get('github', '')}",
            f"- **Status:** {data.get('status', '')}",
            f"- **Constraints:** {data.get('constraints', '')}",
        ]
    )
    return identity + "\n\n### Languages\n\n" + _languages_table(data.get("languages")) + _keep_comments(old_body)


def _skill_languages_block(data) -> str:
    return _languages_table(data.get("languages"))


def gate_status(profile) -> dict:
    """Is the workflow allowed to run? Which fields are still placeholders."""
    missing = []
    identity = _identity_block(profile)
    for placeholder in sorted(set(PLACEHOLDER.findall(identity))):
        missing.append(placeholder)
    if not profile.get("name") or profile.get("name", "").startswith("["):
        missing.append("[YOUR_NAME]")
    if not profile.get("email") or profile.get("email", "").startswith("["):
        missing.append("[YOUR_EMAIL]")
    if not profile.get("languages"):
        missing.append("Languages table")
    return {"ok": not missing, "missing": sorted(set(missing))}


def write_profile(data, claude_path=None, skill_path=None) -> dict:
    """Write the form's blocks into the two files. Returns what changed."""
    claude_path = Path(claude_path) if claude_path else CLAUDE_MD
    skill_path = Path(skill_path) if skill_path else SKILL_PROFILE

    if not claude_path.exists():
        raise FileNotFoundError(f"no existe {claude_path}")
    text = claude_path.read_text(encoding="utf-8")
    before = text

    text = replace_section(text, "Identity", _identity_block(data, section_body(text, "Identity")))
    text = replace_section(text, "Technical Skills", _skills_block(data))
    text = replace_section(text, "What Excites You",
                            _bullets(data.get("excites")) + _keep_comments(section_body(text, "What Excites You")))
    text = replace_section(text, "Target Sectors",
                            _bullets(data.get("sectors")) + _keep_comments(section_body(text, "Target Sectors")))
    text = replace_section(text, "Deal-breakers",
                            _bullets(data.get("deal_breakers")) + _keep_comments(section_body(text, "Deal-breakers")))
    claude_path.write_text(text, encoding="utf-8")

    written = ["CLAUDE.md"]
    if skill_path.exists():
        skill_text = skill_path.read_text(encoding="utf-8")
        skill_text = replace_section(
            skill_text, "Identity",
            _skill_identity_block(data, section_body(skill_text, "Identity")))
        skill_text = replace_section(skill_text, "Technical Skills", _skills_block(data))
        skill_path.write_text(skill_text, encoding="utf-8")
        written.append(str(skill_path.relative_to(ROOT)) if skill_path.is_relative_to(ROOT) else str(skill_path))

    profile = read_profile(claude_path, skill_path)
    return {
        "written": written,
        "changed": text != before,
        "gate": gate_status(profile),
        "profile": profile,
    }
