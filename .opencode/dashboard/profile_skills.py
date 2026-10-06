#!/usr/bin/env python3
"""Profile-skills matcher for the dashboard Offers tab (stdlib only).

freehire-search returns structured `skills[]` per offer; these helpers
diff them against the candidate profile so the UI can show matched /
missing chips. LinkedIn offers carry no skills (no chips); an empty
profile (no /setup yet) yields [] so the UI shows a hint instead.
"""
import os
import re

_BULLET = re.compile(
    r"^\s*-\s*\*\*(Primary|Secondary|Domain|Software):\*\*\s*(.+)$",
    re.M | re.I)


def _split_skills(text):
    out = []
    for part in text.split(","):
        skill = part.strip()
        if skill and not (skill.startswith("[") and skill.endswith("]")):
            out.append(skill)
    return out


def load_profile_skills(base_dir):
    """Read Technical Skills bullets from the profile files. May be []."""
    found = []
    for rel in (os.path.join(".claude", "skills", "job-application-assistant",
                             "01-candidate-profile.md"), "CLAUDE.md"):
        path = os.path.join(base_dir, rel)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for match in _BULLET.finditer(f.read()):
                found.extend(_split_skills(match.group(2)))
    seen, out = set(), []
    for skill in found:
        key = skill.casefold()
        if key not in seen:
            seen.add(key)
            out.append(skill)
    return out


def match_offer_skills(offer_skills, profile_skills):
    """Split offer skills into matched/missing vs the profile (case-insens)."""
    have = {s.casefold() for s in profile_skills or []}
    matched = [s for s in (offer_skills or []) if s.casefold() in have]
    missing = [s for s in (offer_skills or []) if s.casefold() not in have]
    return {"matched": matched, "missing": missing}
