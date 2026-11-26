#!/usr/bin/env python3
"""Lightweight stdlib PII sanitizer for outbound cloud LLM prompts.

Inspired by `job_finder`'s sanitizer (implemented without heavy spaCy models):
redacts personal contact identifiers (emails, phones, street lines) before any
prompt leaves the local machine, while Typst keeps rendering the real local CV.
"""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?)?\d{3}[\s.\-]?\d{2,4}[\s.\-]?\d{2,4}"
)
_ADDRESS_LINE_RE = re.compile(
    r"(?im)^(?:[-*\s]*(?:\*\*?)?(?:address|dirección|domicilio|street|calle|avda\.?|avenida)(?:\*\*?)?\s*:\s*).*$"
)
_URL_PHONE_FALSE_POS_RE = re.compile(r"\b(?:19|20)\d{2}\s*[-/–]\s*(?:19|20)\d{2}\b")


def sanitize_text_for_cloud(text: str) -> str:
    """Redact personal email, phone, and address strings from outbound prompts."""
    if not text:
        return ""
    cleaned = _EMAIL_RE.sub("[EMAIL_REDACTED]", str(text))
    cleaned = _ADDRESS_LINE_RE.sub("[ADDRESS_REDACTED]", cleaned)

    def _replace_phone(match: re.Match[str]) -> str:
        raw = match.group(0).strip()
        if _URL_PHONE_FALSE_POS_RE.search(raw):
            return raw
        digits = re.sub(r"\D", "", raw)
        # Only redact realistic phone numbers (>= 9 digits) so dates/versions/metrics stay intact
        if len(digits) < 9 or len(digits) > 15:
            return raw
        return "[PHONE_REDACTED]"

    return _PHONE_RE.sub(_replace_phone, cleaned)
