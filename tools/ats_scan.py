#!/usr/bin/env python3
"""Scan public ATS job boards (Greenhouse) for remote-international roles.

The Danish portal CLIs cover the local market. This covers the other half of
the user's target: companies that hire internationally and publish on an ATS
with a public feed.

**Greenhouse**, **Ashby** and **Lever** are implemented. All three have public
posting feeds that need no key:
  Greenhouse: `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`
  Ashby:      `https://api.ashbyhq.com/posting-api/job-board/{org}` (object
              with a `jobs` list; postings with `isListed: false` are skipped)
  Lever:      `https://api.lever.co/v0/postings/{token}?mode=json` (the root
              is an array; `createdAt` is epoch milliseconds)

**Workday is not implemented.** It needs a per-tenant site path and usually a
POST, and no company in the current config uses it. Add it when a real company
requires it.

Output schema matches the portal CLIs exactly (`title`, `company`, `url`,
`date`, `location`), so `/rank` and the dashboard consume it unchanged. The
`date` field is the posting's own publication date when the ATS provides one,
`null` when it does not - never inferred from a fetch timestamp.

Remote postings carry the signal inside `location` itself: the provider's
remote flag appends " (remote)" to the location string, so portal_fetch's
`location_contains` sees it and no output key is added.

Rate limiting is per host and polite: these are public APIs of third parties,
and a scanner that hammers them gets blocked for everyone.

Usage:
  python3 tools/ats_scan.py
  python3 tools/ats_scan.py --config ats_portals.json --out ats_jobs.json
  python3 tools/ats_scan.py --company "Acme" --limit 20

Exit 0 when every configured board was read, 1 on a usage error, 2 when a board
failed but others succeeded (partial results are still written).

Optional Playwright verification:
  --verify  verify each posting URL returns 200 and has no "closed"/"filled"
            markers.  If Playwright is not installed the flag is harmlessly
            ignored (degrades silently).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(ROOT, "ats_portals.json")

GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
ASHBY_API = "https://api.ashbyhq.com/posting-api/job-board/{token}"
LEVER_API = "https://api.lever.co/v0/postings/{token}?mode=json"

# One request per board per run is the whole design: a board returns every open
# posting in one call. The sleep exists so a config with many boards does not
# look like a burst to a host that has never seen this client.
POLITE_DELAY_SECONDS = 1.0

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36")


def load_config(path):
    """Read the board list. Returns a list of {company, token} dicts."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise SystemExit("cannot read %s: %s" % (path, exc))
    except ValueError as exc:
        raise SystemExit("%s is not valid JSON: %s" % (path, exc))
    boards = data.get("boards") if isinstance(data, dict) else None
    if not isinstance(boards, list) or not boards:
        raise SystemExit("%s has no \"boards\" list" % path)
    out = []
    for entry in boards:
        if not isinstance(entry, dict):
            continue
        company = (entry.get("company") or "").strip()
        token = (entry.get("token") or "").strip()
        if not company or not token:
            continue
        out.append({"company": company, "token": token,
                    "note": (entry.get("note") or "").strip()})
    if not out:
        raise SystemExit("%s has no board with both company and token" % path)
    return out


def fetch_json(url, timeout=30):
    """GET a URL and parse JSON. Returns (data, error)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace")), None
    except urllib.error.HTTPError as exc:
        return None, "HTTP %d" % exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, str(exc)


def _iso_date(value):
    """Parse an ISO timestamp to YYYY-MM-DD, or None. Never guesses."""
    if not value:
        return None
    text = str(value)[:10]
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return text
    except ValueError:
        return None


def _validate_greenhouse_token(token: str) -> None:
    """Ensure token contains only safe characters; abort before building URL."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise ValueError("Greenhouse token contains invalid characters: %r" % token)


def scan_greenhouse(board):
    """Fetch one Greenhouse board. Returns (jobs, error).

    A 404 means the token is wrong or the board is private - a configuration
    error, not a network one, and the message says so because the fix is
    different.
    """
    _validate_greenhouse_token(board["token"])
    url = GREENHOUSE_API.format(token=board["token"])
    data, error = fetch_json(url)
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        location = job.get("location") or {}
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("absolute_url") or "",
            "date": _iso_date(job.get("first_published")) or _iso_date(job.get("updated_at")),
            "location": (location.get("name") or "").strip() or None,
            "source": "greenhouse",
            "requisition_id": job.get("requisition_id"),
            "note": board.get("note") or "",
        })
    return out, None


def _location_text(value):
    """Normalize a location to text or None. Ashby sends a string, Lever nests
    it under `categories`, Greenhouse under `location.name`."""
    if isinstance(value, dict):
        value = value.get("name")
    return (str(value).strip() if value else "") or None


def _remote_suffix(location, is_remote):
    """Append " (remote)" so portal_fetch's location_contains picks it up
    without a new output key. Never duplicate it when location already says
    "Remote" (e.g. "Remote - US")."""
    if not is_remote:
        return location
    if location and "remote" not in str(location).lower():
        return "%s (remote)" % location
    if not location:
        return "(remote)"
    return location


def scan_ashby(board):
    """Fetch one Ashby board (public posting API, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(ASHBY_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        return [], "unexpected response shape"

    out = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if job.get("isListed") is False:
            continue
        title = (job.get("title") or "").strip()
        if not title:
            continue
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("jobUrl") or "",
            "date": _iso_date(job.get("publishedAt")),
            "location": _remote_suffix(_location_text(job.get("location")),
                                       job.get("isRemote") is True),
            "source": "ashby",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


def scan_lever(board):
    """Fetch one Lever board (public postings feed, no key)."""
    _validate_greenhouse_token(board["token"])
    data, error = fetch_json(LEVER_API.format(token=board["token"]))
    if error:
        if error == "HTTP 404":
            return [], "HTTP 404 - board token %r is wrong or the board is private" % board["token"]
        return [], error
    if not isinstance(data, list):
        return [], "unexpected response shape"

    out = []
    for job in data:
        if not isinstance(job, dict):
            continue
        title = (job.get("text") or "").strip()
        if not title:
            continue
        created = job.get("createdAt")
        date = None
        # createdAt is epoch MILLISECONDS: divide by 1000 or the date is wrong.
        if isinstance(created, (int, float)) and not isinstance(created, bool):
            try:
                date = datetime.fromtimestamp(created / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            except (OverflowError, OSError, ValueError):
                date = None
        categories = job.get("categories") if isinstance(job.get("categories"), dict) else {}
        out.append({
            "title": title,
            "company": board["company"],
            "url": job.get("hostedUrl") or "",
            "date": date,
            "location": _remote_suffix(_location_text(categories.get("location")),
                                       (job.get("workplaceType") or "").lower() == "remote"),
            "source": "lever",
            "requisition_id": job.get("id"),
            "note": board.get("note") or "",
        })
    return out, None


PROVIDERS = {
    "greenhouse": scan_greenhouse,
    "ashby": scan_ashby,
    "lever": scan_lever,
}


def scan_board(board):
    provider = (board.get("provider") or "greenhouse").lower()
    fn = PROVIDERS.get(provider)
    if fn is None:
        return [], "unknown provider %r (implemented: %s)" % (provider, ", ".join(PROVIDERS))
    return fn(board)


def scan_all(boards, company_filter=None, limit=None, delay=POLITE_DELAY_SECONDS):
    """Scan every board. Returns (jobs, failures).

    Failures are per-board and reported, never raised: one dead token must not
    stop the other boards from being read.
    """
    jobs, failures = [], []
    for index, board in enumerate(boards):
        if company_filter and company_filter.lower() not in board["company"].lower():
            continue
        found, error = scan_board(board)
        if error:
            failures.append({"company": board["company"], "error": error})
        else:
            jobs.extend(found)
        if index < len(boards) - 1 and delay:
            time.sleep(delay)
    if limit:
        jobs = jobs[:limit]
    return jobs, failures


def write_jobs(jobs, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"jobs": jobs}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def format_report(jobs, failures, boards):
    out = ["ATS scan: %d open posting(s) across %d board(s)" % (len(jobs), len(boards))]
    if failures:
        out.append("")
        out.append("Boards that failed:")
        for f in failures:
            out.append("  %-24s %s" % (f["company"], f["error"]))
    if jobs:
        out.append("")
        out.append("Postings:")
        for job in jobs[:50]:
            out.append("  %-28s %-34s %s" % (job["company"][:28], job["title"][:34],
                                             job["date"] or "no date"))
        if len(jobs) > 50:
            out.append("  ... and %d more" % (len(jobs) - 50))
    return "\n".join(out)


def verify_url(url):
    """Verify a posting URL with Playwright if available.

    Tri-state on purpose:
      True  - the URL answered 200 and has no "closed"/"filled" markers.
      False - the URL was checked and is dead/expired.
      None  - the URL could not be checked at all (transport/HTTP/SSL error),
              so nothing is known about the posting.

    If Playwright is not installed returns True (silent degradation).
    """
    # Try importing playwright; if not available, degrade silently.
    try:
        from playwright.sync_api import Error, connect
    except ImportError:
        return True

    browser = None
    try:
        browser = connect()
        context = browser.new_context()
        page = context.new_page()
        page.goto(url, timeout=15000)
        status = page.status
        body = page.inner_text("body") or ""
        # Look for common "closed/filled" markers.
        lowered = body.lower()
        if status != 200:
            return False
        if "closed" in lowered or "filled" in lowered:
            return False
        return True
    # Swallow only "could not check" errors: OSError covers the transport,
    # HTTP and SSL failures (URLError, ConnectionError, TimeoutError,
    # SSLError) and Playwright's Error covers its own connect/timeout failures.
    # A bug here (TypeError, AttributeError, KeyError, ...) is deliberately not
    # in the tuple, so it propagates instead of being reported as a live URL.
    except (OSError, Error) as exc:
        print("verify_url: cannot check %s: %s" % (url, exc), file=sys.stderr)
        # None, not False: False means "checked and dead" and the caller drops
        # the posting, while None means "never checked" and the caller keeps it.
        return None
    finally:
        if browser is not None:
            try:
                browser.close()
            except (OSError, Error):
                # Cleanup failure says nothing about the URL; ignore quietly.
                pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--out", help="write jobs to this JSON file")
    parser.add_argument("--company", help="only boards whose company contains this")
    parser.add_argument("--limit", type=int, help="cap total postings returned")
    parser.add_argument("--delay", type=float, default=POLITE_DELAY_SECONDS,
                        help="seconds to wait between boards (default %.1f)" % POLITE_DELAY_SECONDS)
    parser.add_argument("--verify", action="store_true",
                        help="verify each posting URL with Playwright (200, no closed/filled)")
    args = parser.parse_args(argv)
    # Usage errors return 1, not argparse's default 2: 2 is the partial-failure
    # code and a caller cannot tell them apart.
    if args.limit is not None and args.limit < 1:
        print("--limit must be >= 1", file=sys.stderr)
        return 1
    if args.delay < 0:
        print("--delay must be >= 0", file=sys.stderr)
        return 1

    boards = load_config(args.config)
    jobs, failures = scan_all(boards, args.company, args.limit, args.delay)

    if args.verify and jobs:
        verified = []
        for job in jobs:
            ok = verify_url(job["url"])
            if ok is False:
                # verified dead/expired - drop the posting
                continue
            # True: verified alive. None: could not check (network/SSL) - keep
            # it, because an unreachable host is not an expired posting.
            verified.append(job)
        jobs = verified

    if args.out:
        write_jobs(jobs, args.out)
    print(format_report(jobs, failures, boards))
    return 2 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
