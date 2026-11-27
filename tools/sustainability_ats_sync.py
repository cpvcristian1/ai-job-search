#!/usr/bin/env python3
"""Import ClimateTech / sustainability direct ATS boards into ats_portals.json.

Reads direct Greenhouse / Lever / Ashby / Workable / Recruitee / Personio /
Teamtailor / SmartRecruiters career links from `pogopaule/awesome-sustainability-jobs`
(`src/data.yaml`) without adding dependencies (regex/line YAML extraction).
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_YAML_URL = "https://raw.githubusercontent.com/pogopaule/awesome-sustainability-jobs/main/src/data.yaml"
DEFAULT_NOTE = "ClimateTech / Sustainability (awesome-sustainability-jobs)"

_ATS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("greenhouse", re.compile(r"https?://(?:boards(?:-api)?|job-boards)\.greenhouse\.io/([A-Za-z0-9_.-]+)", re.I)),
    ("lever", re.compile(r"https?://jobs\.lever\.co/([A-Za-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("workable", re.compile(r"https?://apply\.workable\.com/([A-Za-z0-9_.-]+)", re.I)),
    ("recruitee", re.compile(r"https?://([A-Za-z0-9_.-]+)\.recruitee\.com", re.I)),
    ("personio", re.compile(r"https?://([A-Za-z0-9_.-]+)\.jobs\.personio\.(?:de|com)", re.I)),
    ("teamtailor", re.compile(r"https?://([A-Za-z0-9_.-]+)\.teamtailor\.com", re.I)),
    ("smartrecruiters", re.compile(r"https?://careers\.smartrecruiters\.com/([A-Za-z0-9_.-]+)", re.I)),
)


def _detect_provider_token(url: str) -> tuple[str, str] | None:
    u = str(url or "").strip()
    if not u:
        return None
    for provider, pat in _ATS_PATTERNS:
        m = pat.search(u)
        if m:
            tok = m.group(1).strip().rstrip("/")
            if tok and tok.lower() not in ("www", "jobs", "apply", "careers"):
                return provider, tok
    return None


def extract_ats_boards_from_yaml(yaml_text: str) -> list[dict[str, str]]:
    """Extract unique `{company, token, provider, note}` entries from data.yaml text."""
    boards: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    cur_company = ""

    for raw_line in str(yaml_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m_name = re.match(r"^(?:-\s*)?(?:name|company):\s*['\"]?([^'\"\r\n]+)['\"]?", line, re.I)
        if m_name:
            cur_company = m_name.group(1).strip()
            continue
        m_url = re.search(r"https?://[^\s'\"<>)\]]+", line)
        if not m_url:
            continue
        detected = _detect_provider_token(m_url.group(0))
        if not detected:
            continue
        provider, token = detected
        k = (provider, token.lower())
        if k in seen_keys:
            continue
        seen_keys.add(k)
        comp = cur_company or token.replace("-", " ").title()
        boards.append({
            "company": comp,
            "token": token,
            "provider": provider,
            "note": DEFAULT_NOTE,
        })
    return boards


def merge_into_ats_portals(new_boards: list[dict[str, str]], ats_portals_path: Path | str) -> dict[str, Any]:
    """Merge extracted boards into `ats_portals.json`, deduplicating by (provider, token.lower())."""
    path = Path(ats_portals_path)
    doc: dict[str, Any] = {"version": 1, "note": "", "boards": []}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                doc = loaded
        except (OSError, ValueError):
            pass
    existing = doc.get("boards") if isinstance(doc.get("boards"), list) else []
    known = {
        (str(b.get("provider") or "").lower(), str(b.get("token") or "").lower())
        for b in existing
        if isinstance(b, dict)
    }
    added = []
    for b in new_boards or []:
        prov = str(b.get("provider") or "").lower()
        tok = str(b.get("token") or "").lower()
        if not prov or not tok or (prov, tok) in known:
            continue
        known.add((prov, tok))
        existing.append(b)
        added.append(b)
    doc["boards"] = existing
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "added": len(added), "total_boards": len(existing), "added_boards": added}


def sync_from_remote(yaml_url: str = DEFAULT_YAML_URL, ats_portals_path: Path | None = None, opener: Any = None) -> dict[str, Any]:
    req = urllib.request.Request(yaml_url, headers={"User-Agent": "AutoJob-ClimateSync/1.0"})
    if opener is not None:
        raw = opener(req)
    else:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
    text = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    extracted = extract_ats_boards_from_yaml(text)
    target = ats_portals_path or (ROOT / "ats_portals.json")
    merged = merge_into_ats_portals(extracted, target)
    merged["extracted"] = len(extracted)
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync ClimateTech ATS boards into ats_portals.json")
    parser.add_argument("--apply", action="store_true", help="Fetch awesome-sustainability-jobs data.yaml and update ats_portals.json")
    parser.add_argument("--config", default=str(ROOT / "ats_portals.json"), help="Target ats_portals.json path")
    args = parser.parse_args(argv)
    if args.apply:
        res = sync_from_remote(ats_portals_path=Path(args.config))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
