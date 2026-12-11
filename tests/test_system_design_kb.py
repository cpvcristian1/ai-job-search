#!/usr/bin/env python3
"""Offline tests for TIO-InterviewAssistant integration: System Design KB, Spanglish BM25, and LLM Circuit Breaker."""

from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
DASH_DIR = ROOT / ".opencode" / "dashboard"
for p in (TOOLS_DIR, DASH_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import llm_gateway as lg  # noqa: E402
import system_design_kb as sdkb  # noqa: E402


class TestSystemDesignKbAndBreaker(unittest.TestCase):
    def test_spanglish_bm25_and_company_boost(self):
        res = sdkb.search_kb("acortador enlaces", limit=3)
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["total_kb"], 700)
        self.assertIn("URL Shortening", res["cards"][0]["title"])

        res_co = sdkb.search_kb("", company="Rivian", limit=3)
        self.assertTrue(any("Rivian" in (c.get("companies") or []) for c in res_co["cards"]))

    def test_llm_gateway_circuit_breaker(self):
        gw = lg.LLMGateway(config={"ai_mode": "api_only", "cloud_provider": "nvidia_nim", "cloud_api_key": "test-key", "breaker_cooldown_sec": 60.0})
        self.assertFalse(gw.is_provider_open("nvidia_nim", now=100.0))
        gw.trip_provider("nvidia_nim", now=100.0)
        self.assertTrue(gw.is_provider_open("nvidia_nim", now=120.0))
        self.assertFalse(gw.is_provider_open("nvidia_nim", now=170.0))

        # When breaker is open in api_only mode, generate skips cloud call immediately
        with mock.patch.object(gw, "generate_cloud") as m_cloud:
            gw.trip_provider("nvidia_nim")
            with self.assertRaises(ConnectionError):
                gw.generate("Hola", format_json=False)
            m_cloud.assert_not_called()


class TestSystemDesignHttpEndpoint(unittest.TestCase):
    def setUp(self):
        import server
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def test_system_design_http_endpoint(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/interview/system-design?q=url+shortening&company=Postman&limit=2", timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
        self.assertTrue(d["ok"])
        self.assertEqual(d["count"], 2)
        self.assertIn("URL Shortening", d["cards"][0]["title"])


if __name__ == "__main__":
    unittest.main()
