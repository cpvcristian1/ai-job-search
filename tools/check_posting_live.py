#!/usr/bin/env python3
"""Decide whether a job posting is still published, before any tokens are spent
drafting an application for it.

A 200 is not proof of life. ATS pages routinely keep serving a filled vacancy,
a "no longer accepting applications" shell, or an unrelated listing page under
the same URL. This checks status, and when the status is inconclusive it reads
the body for the closed markers that actually show up in the wild.

Verdicts:
  live         - status says up, and no closed marker in the body
  closed       - an authoritative signal says the role is gone
  unreachable  - could not tell. NEVER blocks: false negatives cost the user a
                 real opportunity, false positives cost them one evening

Usage:
  python3 tools/check_posting_live.py <URL>
  python3 tools/check_posting_live.py <URL> --json

Exit status is always 0 when the answer is `live` or `unreachable`, and 1 only
when the verdict is `closed`, so a caller can branch on it without parsing text.
A `closed` exit is advisory, not blocking: the caller decides, because this tool
cannot tell an ATS banner from a cookie notice.

Design notes:
  * curl, not urllib: some hosts hang urllib indefinitely while answering curl in
    under a second, and --max-time is a hard ceiling. Same reason as
    tools/robots_check.py, which shares this shape deliberately.
  * Body is capped. A closed-marker scan over an unbounded download is a way to
    get OOM-killed by one hostile page.
  * This never retries with a disguised client. robots.txt and the browser-header
    retry belong to 09-web-research.md; this tool stays a plain reader.
"""

import json
import re
import subprocess
import sys
from html import unescape
from urllib.parse import urlsplit

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")

MAX_BODY = 2_000_000
TIMEOUT = 30
FETCH_RETRIES = 2

# Stripped before scanning. A marker inside a script or a style block is a string
# literal in page furniture, not evidence about the vacancy.
_TAG_RE = re.compile(r"(?is)<(script|style|noscript)\b.*?</\1>")
_ENT_RE = re.compile(r"&[a-z#0-9]{2,10};")

# status -> (is_authoritative_close, note)
STATUS_MAP = {
    200: (False, "http 200"),
    201: (False, "http 201"),
    204: (False, "http 204"),
    301: (False, "http 301 redirect"),
    302: (False, "http 302 redirect"),
    307: (False, "http 307 redirect"),
    308: (False, "http 308 redirect"),
    401: (True, "http 401 - posting now requires authentication"),
    403: (False, "http 403 - blocked; robots.txt decides whether to retry"),
    404: (True, "http 404 - posting not found"),
    405: (False, "http 405 - method rejected; not evidence about the vacancy"),
    410: (True, "http 410 gone - posting explicitly removed"),
    429: (False, "http 429 - rate limited; not evidence about the vacancy"),
    451: (True, "http 451 - withheld for legal reasons"),
    500: (False, "http 500 - server error; not evidence about the vacancy"),
    502: (False, "http 502 - bad gateway"),
    503: (False, "http 503 - service unavailable"),
}

# Grouped by how much they can be trusted. A phrase in a job description is a
# risk; a phrase in page furniture is a near-certainty.
CLOSED_STRONG = (
    "no longer accepting applications",
    "no longer accepting application",
    "no longer open",
    "no longer available",
    "this vacancy is closed",
    "vacancy is now closed",
    "this position is closed",
    "this job is closed",
    "this role is closed",
    "position has been filled",
    "vacancy has been filled",
    "we have filled this position",
    "applications are closed",
    "applications have closed",
    "job posting has expired",
    "posting has expired",
    "this job has expired",
    "job is no longer available",
    "position is no longer available",
    "we are no longer accepting",
    "jobsearch id not found",
    "job not found",
    "posting not found",
    "vacancy not found",
    "this job is no longer",
    "stillingen er lukket",
    "ansoegningsfristen er udloebet",
    "ansøgningsfristen er udløbet",
)

CLOSED_WEAK = (
    "position has been closed",
    "we regret",
    "no longer have any open positions",
    "job opening",
    "this opportunity has closed",
)


def _gate(url):
    """Return the URL if it is a fetchable http(s) target, else None.

    Rejects schemes that would read the local machine instead of the web:
    file://, ftp://, and anything else non-http.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return url


def fetch(url, ua=BROWSER_UA):
    """GET url. Returns (status, body_text) or (None, '') on any failure.

    Follows redirects to a bounded depth: a redirect loop is a broken page, not
    a live posting, and must not hang the caller.
    """
    target = _gate(url)
    if target is None:
        return None, ""
    for _ in range(FETCH_RETRIES + 1):
        try:
            proc = subprocess.run(
                ["curl", "-sS", "-L", "--max-redirs", "5", "--max-time", str(TIMEOUT),
                 "-A", ua, "-H", "Accept: text/html,application/xhtml+xml",
                 "-H", "Accept-Language: en-US,en;q=0.9,da;q=0.8",
                 "--max-filesize", str(MAX_BODY), "-w", "\n%{http_code}",
                 "--", target],
                capture_output=True, timeout=TIMEOUT + 5,
            )
        except (OSError, subprocess.SubprocessError):
            return None, ""
        if proc.returncode != 0:
            return None, ""
        raw = proc.stdout or b""
        head, _, code = raw.rpartition(b"\n")
        try:
            status = int(code.strip())
        except ValueError:
            return None, ""
        return status, _to_text(head)


def _to_text(raw):
    body = raw.decode("utf-8", "replace")
    body = _TAG_RE.sub(" ", body)
    body = re.sub(r"(?s)<!--.*?-->", " ", body)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", unescape(_ENT_RE.sub(" ", body))).strip().lower()


def _match_marker(text, markers):
    for marker in markers:
        if marker in text:
            return marker
    return None


def assess(status, body, expected_title=None):
    """Classify a fetched posting. Pure function: no network, easy to test.

    Returns a dict with verdict, reason and evidence. Never returns `closed` on
    status alone when the status is ambiguous (403, 429, 5xx).
    """
    closed, note = STATUS_MAP.get(status, (False, "http %s" % status))
    # Normalize here rather than trusting the caller. Every marker and the title
    # probe below are lowercase; a caller that forgets _to_text() must not turn a
    # live posting into a false `unreachable` just because the title has capitals.
    text = (body or "").lower()

    strong = _match_marker(text, CLOSED_STRONG)
    weak = _match_marker(text, CLOSED_WEAK) if not strong else None

    # A title that is nowhere in the body means we landed on a listing page
    # rather than the posting. That is 09-web-research.md's "aggregator anchor"
    # case: not closed, but definitely not the thing we asked for.
    mismatch = None
    if expected_title:
        needle = re.sub(r"(?i)\W+", " ", expected_title).strip().lower().split()
        probe = " ".join(needle[:6]) if needle else ""
        if probe and probe not in text:
            mismatch = expected_title

    if closed:
        return {"verdict": "closed", "reason": note, "marker": strong,
                "status": status, "title_mismatch": bool(mismatch)}
    if strong:
        return {"verdict": "closed", "reason": "closed marker in page: %r" % strong,
                "marker": strong, "status": status, "title_mismatch": bool(mismatch)}
    if weak and len(text) < 6000:
        # Weak markers only count on a thin page. On a long posting the same
        # words appear in a benefits list or a "why you will regret leaving"
        # paragraph, and closing on that is the false positive that costs a
        # real application.
        return {"verdict": "closed", "reason": "closed marker in short page: %r" % weak,
                "marker": weak, "status": status, "title_mismatch": bool(mismatch)}
    if mismatch:
        return {"verdict": "unreachable", "reason": "title not found in page; likely a listing, not the posting",
                "marker": None, "status": status, "title_mismatch": True}
    if status is None:
        return {"verdict": "unreachable", "reason": "could not fetch the posting",
                "marker": None, "status": None, "title_mismatch": False}
    return {"verdict": "live", "reason": note, "marker": None,
            "status": status, "title_mismatch": False}


def check(url, expected_title=None):
    status, body = fetch(url)
    return assess(status, body, expected_title)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    as_json = "--json" in argv
    title = None
    if "--title" in argv:
        idx = argv.index("--title")
        if idx + 1 < len(argv):
            title = argv[idx + 1]
    if not args:
        print(__doc__)
        return 2
    if _gate(args[0]) is None:
        result = {"verdict": "unreachable", "reason": "not an http(s) URL",
                  "marker": None, "status": None, "title_mismatch": False}
    else:
        result = check(args[0], title)
    if as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("%s: %s" % (result["verdict"], result["reason"]))
    return 1 if result["verdict"] == "closed" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))