#!/usr/bin/env python3
"""Offline unit & HTTP tests for `tools/email_permutator.py` and `/api/contacts/permutate`."""
from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import email_permutator as ep


class TestEmailPermutator(unittest.TestCase):
    def test_spanish_accents_compound_surnames_and_confirmed_pattern_promotion(self):
        cands = ep.generate_email_permutations("Íñigo", "García López", "empresa.es")
        emails = [c["email"] for c in cands]
        self.assertEqual(emails[0], "inigo.garcia@empresa.es")
        self.assertIn("inigo.garcialopez@empresa.es", emails)
        self.assertIn("inigo@empresa.es", emails)
        self.assertIn("igarcia@empresa.es", emails)

        promoted = ep.generate_email_permutations(
            "Íñigo", "García", "empresa.es", detected_pattern="first"
        )
        self.assertEqual(promoted[0]["email"], "inigo@empresa.es")
        self.assertTrue(promoted[0]["pattern_confirmed"])

    def test_verify_email_candidate_mx_and_optional_hunter(self):
        res_mx = ep.verify_email_candidate(
            "ana@acme.es",
            doh_opener=lambda _u: json.dumps({"Status": 0, "Answer": [{"type": 15, "data": "10 mx.acme.es."}]}).encode("utf-8"),
        )
        self.assertTrue(res_mx["mx_verified"])
        self.assertEqual(res_mx["mailbox_status"], "mx_only")

        res_hunter = ep.verify_email_candidate(
            "ana@acme.es",
            hunter_api_key="test-key",
            doh_opener=lambda _u: json.dumps({"Status": 0, "Answer": [{"type": 15, "data": "10 mx.acme.es."}]}).encode("utf-8"),
            hunter_opener=lambda _u: json.dumps({"data": {"status": "valid"}}).encode("utf-8"),
        )
        self.assertEqual(res_hunter["mailbox_status"], "valid")
        self.assertEqual(res_hunter["verification_source"], "hunter")


class TestPermutatorHttpEndpoint(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.root_patch = mock.patch.object(server, "ROOT", str(self.tmp))
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_permutate_http_endpoint(self):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/contacts/permutate",
            data=json.dumps({
                "first_name": "María",
                "last_name": "Pérez",
                "domain": "startup.es",
                "verify_mailbox": False,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["candidates"][0]["email"], "maria.perez@startup.es")


if __name__ == "__main__":
    unittest.main()
