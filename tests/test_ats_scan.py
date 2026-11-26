#!/usr/bin/env python3
"""Tests for tools/ats_scan.py.

No network. fetch_json is replaced with a stub that returns a recorded
Greenhouse payload, so the parsing, the schema and the failure handling are all
covered against the real response shape.

The schema contract is the point: /rank and the dashboard consume this output
unchanged, so a field rename here is a silent break there.

verify_url is checked against a fake playwright.sync_api injected into
sys.modules, so the network-failure and programming-error paths are covered
without a browser and still without the network.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import ats_scan as ats


GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 8851677002,
            "title": "Ad Sales Lead, Programmatic",
            "absolute_url": "https://careers.example.com/jobs/8851677002?gh_jid=8851677002",
            "location": {"name": "New York, NY"},
            "updated_at": "2026-09-28T09:09:53-04:00",
            "first_published": "2026-09-28T09:09:53-04:00",
            "requisition_id": "R-01232",
            "company_name": "Duolingo",
            "content": "<p>html</p>",
        },
        {
            "id": 1,
            "title": "   ",
            "absolute_url": "https://careers.example.com/jobs/1",
            "location": {"name": "Remote"},
            "updated_at": "2026-01-02T03:04:05-05:00",
        },
        {
            "id": 2,
            "title": "Backend Engineer",
            "absolute_url": "https://careers.example.com/jobs/2",
            "location": {},
            "updated_at": "2026-02-03T04:05:06-06:00",
        },
        "not-a-job",
    ]
}


ASHBY_PAYLOAD = {
    "company": "Linear",
    "boardUrl": "https://jobs.ashbyhq.com/linear",
    "jobPostings": "not-used",
    "jobs": [
        {
            "id": "a1",
            "title": "Engineer",
            "jobUrl": "https://jobs.ashbyhq.com/linear/a1",
            "location": "Remote",
            "isRemote": True,
            "publishedAt": "2026-03-04T05:06:07.000Z",
            "isListed": True,
        },
        {
            "id": "a2",
            "title": "Designer",
            "jobUrl": "https://jobs.ashbyhq.com/linear/a2",
            "location": "Berlin",
            "isRemote": False,
            "publishedAt": "2026-02-01T00:00:00.000Z",
        },
        {
            "id": "a3",
            "title": "Hidden",
            "jobUrl": "https://jobs.ashbyhq.com/linear/a3",
            "location": "Nowhere",
            "isListed": False,
        },
        "not-a-job",
    ],
}


LEVER_PAYLOAD = [
    {
        "id": "l1",
        "text": "Support Engineer",
        "hostedUrl": "https://jobs.lever.co/leverdemo/l1",
        "createdAt": 1700000000000,
        "workplaceType": "remote",
        "categories": {"location": "San Francisco, CA", "team": "Support"},
    },
    {
        "id": "l2",
        "text": "Office Manager",
        "hostedUrl": "https://jobs.lever.co/leverdemo/l2",
        "createdAt": "not-a-number",
        "workplaceType": "office",
        "categories": {"location": "New York"},
    },
    "not-a-job",
]


class TestConfig(unittest.TestCase):
    def _write(self, data):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(data, f)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_loads_boards(self):
        path = self._write({"boards": [{"company": "Acme", "token": "abc123"}]})
        boards = ats.load_config(path)
        self.assertEqual(boards, [{"company": "Acme", "token": "abc123", "note": ""}])

    def test_loads_boards_preserves_provider(self):
        path = self._write({"boards": [{"company": "OpenAI", "token": "openai", "provider": "Ashby"}]})
        boards = ats.load_config(path)
        self.assertEqual(boards, [{"company": "OpenAI", "token": "openai", "note": "", "provider": "ashby"}])

    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit):
            ats.load_config("no/such/config.json")

    def test_bad_json_exits(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        f.write("{nope")
        f.close()
        self.addCleanup(os.unlink, f.name)
        with self.assertRaises(SystemExit):
            ats.load_config(f.name)

    def test_empty_boards_list_exits(self):
        with self.assertRaises(SystemExit):
            ats.load_config(self._write({"boards": []}))

    def test_board_without_token_is_skipped(self):
        path = self._write({"boards": [{"company": "Acme"}, {"company": "B", "token": "t"}]})
        boards = ats.load_config(path)
        self.assertEqual(len(boards), 1)

    def test_non_dict_entries_skipped(self):
        path = self._write({"boards": ["nope", {"company": "B", "token": "t"}]})
        self.assertEqual(len(ats.load_config(path)), 1)


class TestGreenhouseParse(unittest.TestCase):
    def setUp(self):
        self.board = {"company": "Acme", "token": "abc123", "note": "test board"}
        # The stub has to be installed per-test, not per-call: scan_greenhouse
        # calls fetch_json itself, so a caller-side stub cannot intercept it.
        # Without this the tests below would talk to the live Greenhouse board
        # API (token "abc123" answers 404), which is both slow and a network
        # dependency the docstring above rules out.
        self.addCleanup(setattr, ats, "fetch_json", ats.fetch_json)
        ats.fetch_json = lambda url, timeout=30: (GREENHOUSE_PAYLOAD, None)

    def test_parses_real_shape(self):
        jobs, error = ats.scan_greenhouse(self.board)
        self.assertIsNone(error)
        self.assertEqual(len(jobs), 2)

    def test_schema_matches_portal_clis(self):
        # title, company, url, date, location - the contract /rank depends on.
        jobs, _ = ats.scan_greenhouse(self.board)
        for job in jobs:
            self.assertEqual(set(job) >= {"title", "company", "url", "date", "location"}, True)

    def test_blank_titles_dropped(self):
        jobs, _ = ats.scan_greenhouse(self.board)
        self.assertNotIn("   ", [j["title"] for j in jobs])

    def test_non_dict_jobs_dropped(self):
        jobs, _ = ats.scan_greenhouse(self.board)
        self.assertEqual(len(jobs), 2)

    def test_date_prefers_first_published(self):
        jobs, _ = ats.scan_greenhouse(self.board)
        self.assertEqual(jobs[0]["date"], "2026-09-28")

    def test_date_falls_back_to_updated_at(self):
        jobs, _ = ats.scan_greenhouse(self.board)
        self.assertEqual(jobs[1]["date"], "2026-02-03")

    def test_missing_date_is_none_not_guessed(self):
        payload = {"jobs": [{"title": "X", "absolute_url": "u"}]}
        original = ats.fetch_json
        ats.fetch_json = lambda url, timeout=30: (payload, None)
        try:
            jobs, _ = ats.scan_greenhouse(self.board)
        finally:
            ats.fetch_json = original
        self.assertIsNone(jobs[0]["date"])

    def test_empty_location_is_none(self):
        jobs, _ = ats.scan_greenhouse(self.board)
        self.assertIsNone(jobs[1]["location"])

    def test_404_is_a_config_error(self):
        original = ats.fetch_json
        ats.fetch_json = lambda url, timeout=30: (None, "HTTP 404")
        try:
            jobs, error = ats.scan_greenhouse(self.board)
        finally:
            ats.fetch_json = original
        self.assertEqual(jobs, [])
        self.assertIn("token", error)

    def test_other_http_errors_pass_through(self):
        original = ats.fetch_json
        ats.fetch_json = lambda url, timeout=30: (None, "HTTP 500")
        try:
            _, error = ats.scan_greenhouse(self.board)
        finally:
            ats.fetch_json = original
        self.assertEqual(error, "HTTP 500")

    def test_unexpected_shape_is_an_error(self):
        original = ats.fetch_json
        ats.fetch_json = lambda url, timeout=30: ({"nope": 1}, None)
        try:
            _, error = ats.scan_greenhouse(self.board)
        finally:
            ats.fetch_json = original
        self.assertEqual(error, "unexpected response shape")


class TestScanAll(unittest.TestCase):
    def test_one_dead_board_does_not_stop_the_others(self):
        boards = [{"company": "Good", "token": "g"}, {"company": "Bad", "token": "b"}]
        calls = []

        def fake(board):
            calls.append(board["company"])
            if board["company"] == "Bad":
                return [], "HTTP 404 - board token 'b' is wrong or the board is private"
            return [{"title": "T", "company": "Good", "url": "u", "date": None,
                     "location": None, "source": "greenhouse",
                     "requisition_id": None, "note": ""}], None

        original = ats.scan_board
        ats.scan_board = fake
        try:
            jobs, failures = ats.scan_all(boards, delay=0)
        finally:
            ats.scan_board = original
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual([c for c in calls], ["Good", "Bad"])

    def test_company_filter(self):
        boards = [{"company": "Acme", "token": "a"}, {"company": "Globex", "token": "g"}]
        seen = []

        def fake(board):
            seen.append(board["company"])
            return [], None

        original = ats.scan_board
        ats.scan_board = fake
        try:
            ats.scan_all(boards, company_filter="acme", delay=0)
        finally:
            ats.scan_board = original
        self.assertEqual(seen, ["Acme"])

    def test_limit_caps_total(self):
        boards = [{"company": "A", "token": "a"}, {"company": "B", "token": "b"}]

        def fake(board):
            return [{"title": "T", "company": board["company"], "url": "u",
                     "date": None, "location": None, "source": "greenhouse",
                     "requisition_id": None, "note": ""}], None

        original = ats.scan_board
        ats.scan_board = fake
        try:
            jobs, _ = ats.scan_all(boards, limit=1, delay=0)
        finally:
            ats.scan_board = original
        self.assertEqual(len(jobs), 1)

    def test_unknown_provider_is_a_failure_not_a_crash(self):
        jobs, failures = ats.scan_all([{"company": "X", "token": "t", "provider": "unknown_ats"}], delay=0)
        self.assertEqual(jobs, [])
        self.assertIn("unknown provider", failures[0]["error"])

    def test_unknown_provider_error_lists_implemented_providers(self):
        _, failures = ats.scan_all([{"company": "X", "token": "t", "provider": "unknown_ats"}], delay=0)
        self.assertIn("greenhouse", failures[0]["error"])
        self.assertIn("ashby", failures[0]["error"])
        self.assertIn("lever", failures[0]["error"])

    def test_scan_board_dispatches_by_provider(self):
        # PROVIDERS holds direct function references, so patch the dict.
        calls = []

        def fake(provider):
            def fn(board):
                calls.append(provider)
                return [], None
            return fn

        with mock.patch.dict(ats.PROVIDERS, {"ashby": fake("ashby"), "lever": fake("lever")}):
            ats.scan_board({"company": "X", "token": "t", "provider": "ashby"})
            ats.scan_board({"company": "X", "token": "t", "provider": "lever"})
        self.assertEqual(calls, ["ashby", "lever"])


class TestAshbyParse(unittest.TestCase):
    def setUp(self):
        self.board = {"company": "Linear", "token": "linear", "note": "ashby demo"}
        self.addCleanup(setattr, ats, "fetch_json", ats.fetch_json)
        ats.fetch_json = lambda url, timeout=30: (ASHBY_PAYLOAD, None)

    def test_normalizes_two_listings(self):
        jobs, error = ats.scan_ashby(self.board)
        self.assertIsNone(error)
        self.assertEqual([j["title"] for j in jobs], ["Engineer", "Designer"])

    def test_unlisted_jobs_are_dropped(self):
        jobs, _ = ats.scan_ashby(self.board)
        self.assertNotIn("Hidden", [j["title"] for j in jobs])

    def test_remote_marked_in_location(self):
        jobs, _ = ats.scan_ashby(self.board)
        self.assertEqual(jobs[0]["location"], "Remote")
        self.assertEqual(jobs[1]["location"], "Berlin")

    def test_remote_suffix_not_duplicated(self):
        self.assertEqual(ats._remote_suffix("Remote - US", True), "Remote - US")
        self.assertEqual(ats._remote_suffix("Remote", True), "Remote")

    def test_published_at_parsed(self):
        jobs, _ = ats.scan_ashby(self.board)
        self.assertEqual(jobs[0]["date"], "2026-03-04")

    def test_schema_matches_portal_clis(self):
        jobs, _ = ats.scan_ashby(self.board)
        for job in jobs:
            self.assertEqual(set(job), {"title", "company", "url", "date", "location",
                                        "source", "requisition_id", "note"})
            self.assertEqual(job["source"], "ashby")
            self.assertEqual(job["company"], "Linear")

    def test_404_is_a_config_error(self):
        ats.fetch_json = lambda url, timeout=30: (None, "HTTP 404")
        jobs, error = ats.scan_ashby(self.board)
        self.assertEqual(jobs, [])
        self.assertIn("token", error)

    def test_unexpected_shape_is_an_error(self):
        ats.fetch_json = lambda url, timeout=30: ({"nope": 1}, None)
        _, error = ats.scan_ashby(self.board)
        self.assertEqual(error, "unexpected response shape")


class TestLeverParse(unittest.TestCase):
    def setUp(self):
        self.board = {"company": "Lever Demo", "token": "leverdemo", "note": "lever demo"}
        self.addCleanup(setattr, ats, "fetch_json", ats.fetch_json)
        ats.fetch_json = lambda url, timeout=30: (LEVER_PAYLOAD, None)

    def test_epoch_milliseconds_become_dates(self):
        # 1700000000000 ms = 1700000000 s = 2023-11-14 UTC.
        jobs, error = ats.scan_lever(self.board)
        self.assertIsNone(error)
        self.assertEqual(jobs[0]["date"], "2023-11-14")

    def test_remote_marked_in_location(self):
        jobs, _ = ats.scan_lever(self.board)
        self.assertEqual(jobs[0]["location"], "San Francisco, CA (remote)")
        self.assertEqual(jobs[1]["location"], "New York")

    def test_non_dict_jobs_dropped_and_bad_date_is_none(self):
        jobs, _ = ats.scan_lever(self.board)
        self.assertEqual(len(jobs), 2)
        self.assertIsNone(jobs[1]["date"])

    def test_schema_matches_portal_clis(self):
        jobs, _ = ats.scan_lever(self.board)
        for job in jobs:
            self.assertEqual(set(job), {"title", "company", "url", "date", "location",
                                        "source", "requisition_id", "note"})
            self.assertEqual(job["source"], "lever")
            self.assertEqual(job["company"], "Lever Demo")

    def test_404_is_a_config_error(self):
        ats.fetch_json = lambda url, timeout=30: (None, "HTTP 404")
        jobs, error = ats.scan_lever(self.board)
        self.assertEqual(jobs, [])
        self.assertIn("token", error)

    def test_root_must_be_an_array(self):
        ats.fetch_json = lambda url, timeout=30: ({"postings": []}, None)
        _, error = ats.scan_lever(self.board)
        self.assertEqual(error, "unexpected response shape")


class TestWriteJobs(unittest.TestCase):
    def test_writes_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.json")
            ats.write_jobs([{"title": "T"}], path)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"jobs": [{"title": "T"}]})

    def test_no_temp_file_left_behind(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.json")
            ats.write_jobs([], path)
            self.assertEqual(os.listdir(tmp), ["out.json"])


class TestReport(unittest.TestCase):
    def test_names_failures(self):
        text = ats.format_report([], [{"company": "Bad", "error": "HTTP 404"}],
                                  [{"company": "Bad", "token": "b"}])
        self.assertIn("Boards that failed", text)
        self.assertIn("Bad", text)

    def test_lists_postings(self):
        jobs = [{"company": "Acme", "title": "Data Analyst", "date": "2026-01-01"}]
        text = ats.format_report(jobs, [], [{"company": "Acme", "token": "a"}])
        self.assertIn("1 open posting", text)
        self.assertIn("Data Analyst", text)

    def test_no_date_shown_as_no_date(self):
        jobs = [{"company": "Acme", "title": "T", "date": None}]
        self.assertIn("no date", ats.format_report(jobs, [], [{"company": "A", "token": "t"}]))


class FakePlaywrightError(Exception):
    """Stand-in for playwright.sync_api.Error (its base network/timeout error)."""


class FakePage:
    def __init__(self, status=200, body="", goto_error=None, text_error=None):
        self.status = status
        self._body = body
        self._goto_error = goto_error
        self._text_error = text_error

    def goto(self, url, timeout=0):
        if self._goto_error is not None:
            raise self._goto_error

    def inner_text(self, selector):
        if self._text_error is not None:
            raise self._text_error
        return self._body


class FakeContext:
    def __init__(self, page):
        self._page = page

    def new_page(self):
        return self._page


class FakeBrowser:
    def __init__(self, page):
        self._page = page
        self.closed = False

    def new_context(self):
        return FakeContext(self._page)

    def close(self):
        self.closed = True


@contextlib.contextmanager
def fake_playwright(page):
    """Serve a fake playwright.sync_api to verify_url's inside-the-function import.

    Yields the fake browser so a test can assert it was closed.
    """
    browser = FakeBrowser(page)
    sync = types.ModuleType("playwright.sync_api")
    sync.connect = lambda: browser
    sync.Error = FakePlaywrightError
    pw = types.ModuleType("playwright")
    pw.sync_api = sync
    with mock.patch.dict(sys.modules, {"playwright": pw, "playwright.sync_api": sync}):
        yield browser


class TestVerify(unittest.TestCase):
    """verify_url is tri-state: True alive, False dead, None could-not-check."""

    def test_degrades_silently_when_playwright_missing(self):
        with mock.patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
            self.assertIs(ats.verify_url("https://example.com"), True)

    def test_200_and_no_markers_returns_true(self):
        with fake_playwright(FakePage(status=200, body="Apply for this role")):
            self.assertIs(ats.verify_url("https://example.com"), True)

    def test_non_200_returns_false(self):
        with fake_playwright(FakePage(status=500, body="server error")):
            self.assertIs(ats.verify_url("https://example.com"), False)

    def test_closed_marker_returns_false(self):
        with fake_playwright(FakePage(body="This position is closed")):
            self.assertIs(ats.verify_url("https://example.com"), False)

    def test_filled_marker_returns_false(self):
        with fake_playwright(FakePage(body="Role filled")):
            self.assertIs(ats.verify_url("https://example.com"), False)

    def test_network_failure_returns_uncheckable(self):
        page = FakePage(goto_error=FakePlaywrightError("net::ERR_CONNECTION_REFUSED at https://x"))
        with fake_playwright(page):
            self.assertIsNone(ats.verify_url("https://x"))

    def test_ssl_or_transport_failure_returns_uncheckable(self):
        page = FakePage(goto_error=OSError("[SSL: UNEXPECTED_EOF_WHILE_READING]"))
        with fake_playwright(page):
            self.assertIsNone(ats.verify_url("https://x"))

    def test_browser_closed_even_when_check_fails(self):
        page = FakePage(goto_error=FakePlaywrightError("net::ERR_NAME_NOT_RESOLVED"))
        with fake_playwright(page) as browser:
            ats.verify_url("https://x")
        self.assertTrue(browser.closed)

    def test_logs_the_failure_once_to_stderr(self):
        page = FakePage(goto_error=FakePlaywrightError("net::ERR_CONNECTION_REFUSED"))
        err = io.StringIO()
        with fake_playwright(page):
            with contextlib.redirect_stderr(err):
                result = ats.verify_url("https://careers.example.com/jobs/1")
        self.assertIsNone(result)
        lines = err.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("cannot check https://careers.example.com/jobs/1", lines[0])

    def test_programming_error_propagates(self):
        page = FakePage(text_error=TypeError("unsupported operand type(s)"))
        with fake_playwright(page):
            with self.assertRaises(TypeError):
                ats.verify_url("https://x")

    def test_attribute_error_propagates(self):
        page = FakePage(text_error=AttributeError("'NoneType' object has no attribute 'lower'"))
        with fake_playwright(page):
            with self.assertRaises(AttributeError):
                ats.verify_url("https://x")

    def test_key_error_propagates(self):
        page = FakePage(goto_error=KeyError("url"))
        with fake_playwright(page):
            with self.assertRaises(KeyError):
                ats.verify_url("https://x")

    def test_parse_error_propagates(self):
        page = FakePage(goto_error=ValueError("bad payload"))
        with fake_playwright(page):
            with self.assertRaises(ValueError):
                ats.verify_url("https://x")


class TestVerifyIntegration(unittest.TestCase):
    """main()'s reading of the tri-state is the contract of this fix."""

    def _run_main_with_verify_result(self, verify_result):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "cfg.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"boards": [{"company": "Acme", "token": "abc123"}]}, f)
            out = os.path.join(tmp, "out.json")
            self.addCleanup(setattr, ats, "fetch_json", ats.fetch_json)
            ats.fetch_json = lambda url, timeout=30: (GREENHOUSE_PAYLOAD, None)
            self.addCleanup(setattr, ats, "verify_url", ats.verify_url)
            ats.verify_url = lambda url: verify_result
            code = ats.main(["--config", cfg, "--out", out, "--verify", "--delay", "0"])
            with open(out, encoding="utf-8") as f:
                return code, json.load(f)["jobs"]

    def test_dead_posting_is_dropped(self):
        code, jobs = self._run_main_with_verify_result(False)
        self.assertEqual(code, 0)
        self.assertEqual(jobs, [])

    def test_live_posting_is_kept(self):
        code, jobs = self._run_main_with_verify_result(True)
        self.assertEqual(code, 0)
        self.assertEqual(len(jobs), 2)

    def test_unverifiable_posting_is_kept_not_dropped(self):
        # None must not be read as "dead": an unreachable host is not an
        # expired posting, and silently dropping it would lose the offer.
        code, jobs = self._run_main_with_verify_result(None)
        self.assertEqual(code, 0)
        self.assertEqual(len(jobs), 2)


class TestValidateGreenhouseToken(unittest.TestCase):
    def test_rejects_token_with_slash(self):
        with self.assertRaises(ValueError):
            ats._validate_greenhouse_token("abc/123")

    def test_rejects_token_with_space(self):
        with self.assertRaises(ValueError):
            ats._validate_greenhouse_token("abc 123")

    def test_rejects_token_with_url_chars(self):
        with self.assertRaises(ValueError):
            ats._validate_greenhouse_token("abc?x=1")

    def test_accepts_valid_token(self):
        ats._validate_greenhouse_token("abc123_-XYZ")


class TestExtendedAtsProviders(unittest.TestCase):
    def test_smartrecruiters_parse(self):
        payload = {
            "content": [{
                "id": "sr1",
                "name": "AI Engineer",
                "releasedDate": "2026-11-01T10:00:00Z",
                "location": {"city": "Madrid", "country": "es", "remote": True},
            }]
        }
        with mock.patch.object(ats, "fetch_json", return_value=(payload, None)):
            jobs, err = ats.scan_smartrecruiters({"company": "Acme", "token": "acme"})
        self.assertIsNone(err)
        self.assertEqual(jobs[0]["source"], "smartrecruiters")
        self.assertIn("(remote)", jobs[0]["location"])

    def test_workable_parse(self):
        payload = {
            "results": [{
                "shortcode": "ABC123",
                "title": "Python Dev",
                "published": "2026-11-02T00:00:00Z",
                "remote": True,
                "location": {"city": "Vigo", "country": "Spain"},
            }]
        }
        with mock.patch.object(ats, "post_json", return_value=(payload, None)):
            jobs, err = ats.scan_workable({"company": "Acme", "token": "acme"})
        self.assertIsNone(err)
        self.assertEqual(jobs[0]["source"], "workable")
        self.assertIn("/j/ABC123/", jobs[0]["url"])

    def test_teamtailor_rss_parse(self):
        rss = """<?xml version="1.0"?><rss><channel><item>
            <title>Backend Engineer</title>
            <link>https://acme.teamtailor.com/jobs/1</link>
            <pubDate>Tue, 10 Nov 2026 09:00:00 GMT</pubDate>
            <location>Barcelona</location>
            <remoteStatus>fully</remoteStatus>
        </item></channel></rss>"""
        with mock.patch.object(ats, "fetch_text", return_value=(rss, None)):
            jobs, err = ats.scan_teamtailor({"company": "Acme", "token": "acme"})
        self.assertIsNone(err)
        self.assertEqual(jobs[0]["source"], "teamtailor")
        self.assertEqual(jobs[0]["date"], "2026-11-10")

    def test_recruitee_parse(self):
        payload = {
            "offers": [{
                "id": 99,
                "title": "Data Engineer",
                "careers_url": "https://acme.recruitee.com/o/data-engineer",
                "created_at": "2026-11-05 12:00:00 UTC",
                "location": "Valencia",
                "remote": False,
            }]
        }
        with mock.patch.object(ats, "fetch_json", return_value=(payload, None)):
            jobs, err = ats.scan_recruitee({"company": "Acme", "token": "acme"})
        self.assertIsNone(err)
        self.assertEqual(jobs[0]["source"], "recruitee")
        self.assertEqual(jobs[0]["date"], "2026-11-05")


if __name__ == "__main__":
    unittest.main()
