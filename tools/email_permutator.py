#!/usr/bin/env python3
"""Nominal Corporate Email Permutator & Optional Verifier for AutoJob (stdlib only).

Generates ranked corporate email candidates from `(first_name, last_name, domain)`
using empirical startup format weights (matching `theantijobboard.com` / Hunter
startup benchmarks), normalizes Spanish accents/compound surnames, promotes any
confirmed domain pattern, and verifies DNS MX (+ optional Hunter Email Verifier
when `HUNTER_API_KEY` is configured).
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import contact_verifier
except ImportError:  # pragma: no cover
    from tools import contact_verifier

# Empirical startup email format distribution
PATTERN_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("first.last", 45),
    ("first", 36),
    ("flast", 14),
    ("f.last", 2),
    ("firstlast", 1),
    ("firstl", 1),
)


def normalize_person_part(raw: str) -> list[str]:
    """Normalize a name/surname into ASCII lowercase tokens (stripping accents & `ñ->n`)."""
    txt = unicodedata.normalize("NFKD", str(raw or "").strip())
    ascii_txt = "".join(ch for ch in txt if not unicodedata.combining(ch)).lower()
    parts = [re.sub(r"[^a-z]", "", tok) for tok in re.split(r"[\s_-]+", ascii_txt)]
    return [p for p in parts if p]


def detect_domain_pattern(known_emails: list[str], first_name: str = "", last_name: str = "") -> str:
    """Infer corporate format if any verified personal email on the domain is known."""
    f_toks = normalize_person_part(first_name)
    l_toks = normalize_person_part(last_name)
    f = f_toks[0] if f_toks else ""
    l = l_toks[0] if l_toks else ""
    if not (f and l):
        return ""
    for addr in known_emails or []:
        local = str(addr or "").split("@", 1)[0].lower()
        if local == f"{f}.{l}":
            return "first.last"
        if local == f:
            return "first"
        if local == f"{f[0]}{l}":
            return "flast"
        if local == f"{f[0]}.{l}":
            return "f.last"
        if local == f"{f}{l}":
            return "firstlast"
        if local == f"{f}{l[0]}":
            return "firstl"
    return ""


def generate_email_permutations(
    first_name: str,
    last_name: str,
    domain: str,
    *,
    detected_pattern: str = "",
) -> list[dict[str, Any]]:
    """Generate ranked corporate email candidates for `(first_name, last_name, domain)`."""
    dom = contact_verifier.normalize_domain(domain)
    f_toks = normalize_person_part(first_name)
    l_toks = normalize_person_part(last_name)
    if not dom or not f_toks:
        return []

    first = f_toks[0]
    surnames = [l_toks[0]] if l_toks else []
    if len(l_toks) > 1:
        surnames.append("".join(l_toks))

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    det = str(detected_pattern or "").strip().lower()

    def _build_local(pat: str, sur: str) -> str:
        if pat == "first.last":
            return f"{first}.{sur}" if sur else ""
        if pat == "first":
            return first
        if pat == "flast":
            return f"{first[0]}{sur}" if sur else ""
        if pat == "f.last":
            return f"{first[0]}.{sur}" if sur else ""
        if pat == "firstlast":
            return f"{first}{sur}" if sur else ""
        if pat == "firstl":
            return f"{first}{sur[0]}" if sur else ""
        return ""

    for pat, weight in PATTERN_WEIGHTS:
        if pat == "first":
            addr = f"{first}@{dom}"
            if addr not in seen:
                seen.add(addr)
                candidates.append({
                    "email": addr,
                    "pattern": pat,
                    "weight_pct": weight,
                    "pattern_confirmed": det == pat,
                })
            continue
        for idx, sur in enumerate(surnames):
            local = _build_local(pat, sur)
            if not local:
                continue
            addr = f"{local}@{dom}"
            if addr not in seen:
                seen.add(addr)
                candidates.append({
                    "email": addr,
                    "pattern": pat,
                    "weight_pct": weight if idx == 0 else max(1, weight // 2),
                    "pattern_confirmed": det == pat and idx == 0,
                })

    candidates.sort(key=lambda c: (0 if c["pattern_confirmed"] else 1, -c["weight_pct"], c["email"]))
    return candidates


def _resolve_hunter_key(explicit_key: str | None = None, root: Path | None = None) -> str:
    if explicit_key:
        return explicit_key.strip()
    env_val = (os.environ.get("HUNTER_API_KEY") or "").strip()
    if env_val:
        return env_val
    env_file = (Path(root) if root else ROOT) / ".env"
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip().startswith("HUNTER_API_KEY="):
                    return line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            pass
    return ""


def verify_email_candidate(
    email: str,
    domain: str = "",
    *,
    hunter_api_key: str | None = None,
    doh_opener: Callable[[str], bytes] | None = None,
    hunter_opener: Callable[[str], bytes] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Verify DNS MX for `email`'s domain and optionally check mailbox via Hunter if key is set."""
    addr = str(email or "").strip().lower()
    if "@" not in addr:
        raise ValueError("Email no válido")
    dom = contact_verifier.normalize_domain(domain or addr.split("@", 1)[1])
    mx = contact_verifier.verify_domain_mx(dom, doh_opener=doh_opener)
    status = "mx_only" if mx.get("mx_verified") else "no_mx"
    source = "dns_mx"

    hkey = _resolve_hunter_key(hunter_api_key, root=root)
    if hkey and mx.get("mx_verified"):
        h_url = (
            "https://api.hunter.io/v2/email-verifier?email="
            + urllib.parse.quote(addr)
            + "&api_key="
            + urllib.parse.quote(hkey)
        )
        try:
            if hunter_opener is not None:
                raw = hunter_opener(h_url)
            else:
                req = urllib.request.Request(h_url, headers={"Accept": "application/json", "User-Agent": "AutoJob/1.0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    raw = resp.read(65536)
            payload = json.loads(raw.decode("utf-8"))
            st = str(((payload.get("data") or {}).get("status")) or "").strip().lower()
            if st in ("valid", "accept_all", "invalid", "webmail", "disposable", "unknown"):
                status = st
                source = "hunter"
        except Exception:
            pass

    return {
        "ok": True,
        "email": addr,
        "domain": dom,
        "mx_verified": bool(mx.get("mx_verified")),
        "mx_hosts": mx.get("mx_hosts") or [],
        "mailbox_status": status,
        "verification_source": source,
    }
