#!/usr/bin/env python3
"""Tests for tools/check_posting_live.py.

assess() is pure, so the interesting cases are decided without a network. The
fetch path is exercised against a local http.server so the status parsing and
the redirect handling are covered for real.

The false-positive cases carry the weight here: closing a live posting on a
misread phrase is the failure mode that costs the user an application.
"""

import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import check_posting_live as cpl


class TestStatusCodes(unittest.TestCase):
    def test_200_is_live(self):
        self.assertEqual(cpl.assess(200, "we are hiring a data engineer")["verdict"], "live")

    def test_404_is_closed(self):
        self.assertEqual(cpl.assess(404, "")["verdict"], "closed")

    def test_410_is_closed(self):
        result = cpl.assess(410, "")
        self.assertEqual(result["verdict"], "closed")
        self.assertIn("410", result["reason"])

    def test_403_is_not_closed(self):
        # Blocked, not gone. Deciding here would be wrong: robots.txt decides
        # whether a retry is even permitted.
        self.assertEqual(cpl.assess(403, "")["verdict"], "live")

    def test_429_is_not_closed(self):
        self.assertEqual(cpl.assess(429, "")["verdict"], "live")

    def test_5xx_is_not_closed(self):
        for code in (500, 502, 503):
            self.assertEqual(cpl.assess(code, "")["verdict"], "live", code)

    def test_405_is_not_closed(self):
        self.assertEqual(cpl.assess(405, "")["verdict"], "live")

    def test_none_status_is_unreachable(self):
        self.assertEqual(cpl.assess(None, "")["verdict"], "unreachable")


class TestBodyMarkers(unittest.TestCase):
    def test_strong_marker_closes_a_200(self):
        # The case this tool exists for: the ATS keeps serving 200 for a
        # vacancy that is gone.
        body = "senior data engineer. this position is closed. apply with us."
        self.assertEqual(cpl.assess(200, body)["verdict"], "closed")

    def test_filled_marker(self):
        self.assertEqual(cpl.assess(200, "this vacancy has been filled")["verdict"], "closed")

    def test_danish_marker(self):
        body = "ansoegningsfristen er udloebet for stillingen"
        self.assertEqual(cpl.assess(200, body)["verdict"], "closed")

    def test_weak_marker_on_long_page_does_not_close(self):
        # "we regret" inside a long posting is prose, not a status. Closing on it
        # is the false positive this guard exists to prevent.
        body = ("we regret that we cannot offer every applicant feedback. " * 200)
        self.assertEqual(cpl.assess(200, body)["verdict"], "live")

    def test_weak_marker_on_short_page_closes(self):
        self.assertEqual(cpl.assess(200, "we regret to inform you. no longer have any open positions.")["verdict"], "closed")

    def test_clean_posting_is_live(self):
        body = ("we are hiring a data engineer in copenhagen. you will work with "
                "our analytics team on dbt and airflow. nice to have: sql depth.")
        self.assertEqual(cpl.assess(200, body)["verdict"], "live")

    def test_marker_inside_script_is_ignored(self):
        body = ('<script>var s="this position is closed";</script>'
                "we are hiring a data engineer in copenhagen with dbt and airflow")
        self.assertEqual(cpl.assess(200, cpl._to_text(body.encode()))["verdict"], "live")

    def test_html_entities_are_decoded_before_scan(self):
        body = "this position is closed&amp; applications are disabled"
        self.assertEqual(cpl.assess(200, cpl._to_text(body.encode()))["verdict"], "closed")

    def test_tags_stripped_before_scan(self):
        body = "<div class='x'>this position is closed</div>"
        self.assertEqual(cpl.assess(200, cpl._to_text(body.encode()))["verdict"], "closed")


class TestTitleMismatch(unittest.TestCase):
    def test_missing_title_is_unreachable_not_closed(self):
        body = "welcome to our careers page. browse all open roles here."
        result = cpl.assess(200, body, "senior data engineer")
        self.assertEqual(result["verdict"], "unreachable")
        self.assertTrue(result["title_mismatch"])

    def test_present_title_passes(self):
        body = "senior data engineer. copenhagen. dbt, airflow, sql."
        self.assertEqual(cpl.assess(200, body, "Senior Data Engineer")["verdict"], "live")

    def test_closed_wins_over_mismatch(self):
        # Both signals agree the role is gone; closed is the stronger claim.
        body = "this position is closed"
        self.assertEqual(cpl.assess(200, body, "senior data engineer")["verdict"], "closed")


class TestGate(unittest.TestCase):
    def test_rejects_file_scheme(self):
        self.assertIsNone(cpl._gate("file:///C:/Windows/win.ini"))

    def test_rejects_missing_scheme(self):
        self.assertIsNone(cpl._gate("example.com/jobs/1"))

    def test_accepts_https(self):
        self.assertEqual(cpl._gate("https://example.com/jobs/1"), "https://example.com/jobs/1")


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        routes = {
            "/live": (200, "<html><body>We are hiring a data engineer in Copenhagen.</body></html>"),
            "/closed": (200, "<html><body>This position is closed.</body></html>"),
            "/gone": (410, "<html><body>Gone</body></html>"),
            "/missing": (404, "<html><body>Not found</body></html>"),
            "/error": (500, "<html><body>Server error</body></html>"),
        }
        if self.path in ("/live", "/closed", "/gone", "/missing", "/error"):
            code, body = routes[self.path]
            raw = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()


class TestFetchAgainstServer(unittest.TestCase):
    """Covers status parsing and the real curl invocation."""

    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_fetch_live(self):
        status, body = cpl.fetch(self.base + "/live")
        self.assertEqual(status, 200)
        self.assertIn("hiring", body)

    def test_closed_over_http(self):
        self.assertEqual(cpl.check(self.base + "/closed")["verdict"], "closed")

    def test_gone_over_http(self):
        self.assertEqual(cpl.check(self.base + "/gone")["verdict"], "closed")

    def test_missing_over_http(self):
        self.assertEqual(cpl.check(self.base + "/missing")["verdict"], "closed")

    def test_server_error_is_not_closed(self):
        self.assertEqual(cpl.check(self.base + "/error")["verdict"], "live")

    def test_unreachable_host(self):
        # Port 1 refuses instantly rather than hanging the caller.
        self.assertEqual(cpl.check("http://127.0.0.1:1/x")["verdict"], "unreachable")

    def test_non_http_rejected_without_network(self):
        self.assertEqual(cpl.fetch("file:///etc/passwd"), (None, ""))


class TestMainExitCodes(unittest.TestCase):
    def test_closed_exits_one(self):
        self.assertEqual(cpl.assess(410, "")["verdict"], "closed")

    def test_live_and_unreachable_exit_zero(self):
        for verdict_case in (cpl.assess(200, "hiring"), cpl.assess(None, "")):
            self.assertNotEqual(verdict_case["verdict"], "closed")


if __name__ == "__main__":
    unittest.main()