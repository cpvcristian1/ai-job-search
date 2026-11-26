#!/usr/bin/env python3
"""Pure-Python LinkedIn job link extractor and parser (zero external dependencies).

Accepts raw shared text from LinkedIn mobile/web apps, extracts and validates
the LinkedIn job ID, fetches the public guest job-posting endpoint, and returns
normalized posting metadata for CV tailoring.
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
from typing import Any, Callable

DETAIL_URL = "https://www.linkedin.com/jobs-guest/api/jobPosting"
CANONICAL_URL = "https://www.linkedin.com/jobs/view"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
)

_LINKEDIN_HOST_RE = re.compile(r"(^|\.)linkedin\.com$", re.IGNORECASE)
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_URN_RE = re.compile(r"urn:li:jobPosting:(\d{6,})")
_PATH_ID_RE = re.compile(r"/jobs/view/(?:[^/]*-)?(\d{6,})/?$")
_SLUG_ID_RE = re.compile(r"^[a-z0-9-]*-(\d{6,})$", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


class LinkedInIntakeError(ValueError):
    """Raised when a shared input is not a valid LinkedIn job or cannot be fetched."""


def extract_linkedin_job_id(raw_input: str) -> str | None:
    """Extract a LinkedIn numeric job ID from shared text, URL, URN, or slug.

    Rejects look-alike domains (e.g. linkedin.com.evil.io) and userinfo tricks.
    """
    text = (raw_input or "").strip()
    if not text:
        return None

    urn = _URN_RE.search(text)
    if urn:
        return urn.group(1)

    if re.fullmatch(r"\d{6,}", text):
        return text

    # Check URLs embedded in shared text (e.g. from LinkedIn mobile Share Sheet)
    for match in _URL_IN_TEXT_RE.finditer(text):
        candidate = match.group(0).rstrip(".,);!?")
        job_id = _id_from_url(candidate)
        if job_id:
            return job_id

    # Direct URL without scheme (e.g. www.linkedin.com/jobs/view/1234567)
    if " " not in text and ("/" in text or "." in text):
        job_id = _id_from_url(text if "://" in text else f"https://{text}")
        if job_id:
            return job_id

    slug = _SLUG_ID_RE.match(text)
    if slug:
        return slug.group(1)

    return None


def _id_from_url(url_str: str) -> str | None:
    try:
        parsed = urllib.parse.urlparse(url_str)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.username or parsed.password:
        return None
    host = (parsed.hostname or "").lower()
    if not _LINKEDIN_HOST_RE.search(host):
        return None
    m = _PATH_ID_RE.search(parsed.path)
    if m:
        return m.group(1)
    # Also support ?currentJobId=1234567890 on /jobs/search/ or /jobs/collections/
    qs = urllib.parse.parse_qs(parsed.query)
    for key in ("currentJobId", "jobId"):
        vals = qs.get(key) or []
        if vals and re.fullmatch(r"\d{6,}", vals[0]):
            return vals[0]
    return None


def _strip_html(fragment: str) -> str:
    if not fragment:
        return ""
    text = re.sub(r"<(br|p|li|div|h[1-6])[^>]*>", "\n", fragment, flags=re.IGNORECASE)
    text = _TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_first(pattern: str, text: str) -> str:
    m = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    return _strip_html(m.group(1)) if m else ""


def parse_job_html(html_text: str, job_id: str) -> dict[str, Any]:
    """Parse LinkedIn guest jobPosting HTML into a normalized dict."""
    title = _extract_first(r'<h2[^>]*class="[^"]*top-card-layout__title[^"]*"[^>]*>(.*?)</h2>', html_text)
    if not title:
        title = _extract_first(r"<h1[^>]*>(.*?)</h1>", html_text)

    company = _extract_first(r'<a[^>]*class="[^"]*topcard__org-name-link[^"]*"[^>]*>(.*?)</a>', html_text)
    if not company:
        company = _extract_first(r'<span[^>]*class="[^"]*topcard__flavor[^"]*"[^>]*>(.*?)</span>', html_text)

    location = _extract_first(
        r'<span[^>]*class="[^"]*topcard__flavor--bullet[^"]*"[^>]*>(.*?)</span>',
        html_text,
    )

    desc_raw = _extract_first(
        r'<div[^>]*class="[^"]*show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>',
        html_text,
    )
    if not desc_raw:
        desc_raw = _extract_first(r'<div[^>]*class="[^"]*description__text[^"]*"[^>]*>(.*?)</div>', html_text)

    lower = html_text.lower()
    closed_markers = (
        "no longer accepting applications",
        "ya no se aceptan solicitudes",
        "this job is no longer available",
        "closed-job",
    )
    is_active = not any(marker in lower for marker in closed_markers)

    return {
        "id": job_id,
        "url": f"{CANONICAL_URL}/{job_id}",
        "title": title,
        "company": company,
        "location": location,
        "description": desc_raw,
        "isActive": is_active,
        "source": "linkedin",
    }


def _default_opener(url: str, timeout: float = 15.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_linkedin_job(
    raw_input: str,
    opener: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Extract job ID from shared text/URL and fetch normalized LinkedIn posting."""
    job_id = extract_linkedin_job_id(raw_input)
    if not job_id:
        raise LinkedInIntakeError("No se encontró un enlace o ID válido de oferta de LinkedIn.")

    fetch_fn = opener or _default_opener
    try:
        html_text = fetch_fn(f"{DETAIL_URL}/{job_id}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise LinkedInIntakeError(f"Oferta de LinkedIn no encontrada (HTTP 404): {job_id}") from exc
        raise LinkedInIntakeError(f"Error al consultar LinkedIn (HTTP {exc.code})") from exc
    except Exception as exc:
        raise LinkedInIntakeError(f"No se pudo conectar con LinkedIn: {exc}") from exc

    if not html_text or not html_text.strip():
        raise LinkedInIntakeError("LinkedIn devolvió una respuesta vacía.")

    job = parse_job_html(html_text, job_id)
    if not job["title"] and not job["description"]:
        raise LinkedInIntakeError("No se pudo extraer el contenido de la oferta de LinkedIn.")
    return job


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch and normalize a shared LinkedIn job link.")
    parser.add_argument("input", help="LinkedIn URL, shared text, URN, or numeric job ID")
    args = parser.parse_args(argv)
    try:
        job = fetch_linkedin_job(args.input)
        print(json.dumps(job, ensure_ascii=False, indent=2))
        return 0
    except LinkedInIntakeError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
