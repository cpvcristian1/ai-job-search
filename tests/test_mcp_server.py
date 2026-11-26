#!/usr/bin/env python3
"""Tests for Phase 6: tools/mcp_server.py (JSON-RPC 2.0 protocol, all 7 tools, real stdio subprocess)."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import mcp_server as mcp


class TestMcpServerUnit(unittest.TestCase):
    def test_initialize_ping_and_tools_list(self):
        init_res = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        })
        self.assertEqual(init_res["id"], 1)
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "autojob-local")

        self.assertIsNone(mcp.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"], {})

        tools_res = mcp.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        names = [t["name"] for t in tools_res["result"]["tools"]]
        self.assertEqual(
            names,
            [
                "autojob_score_cv",
                "autojob_keyword_gap",
                "autojob_refine_bullet",
                "autojob_tailor_cv",
                "autojob_search_offers",
                "autojob_company_intel",
                "autojob_interview_prep",
                "autojob_spontaneous_campaign",
            ],
        )

    def test_score_gap_refine_and_interview_tools(self):
        score_resp = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "autojob_score_cv",
                "arguments": {"job_title": "AI Engineer", "job_description": "Python, C++, llama.cpp, Docker"},
            },
        }, root=REPO)
        self.assertFalse(score_resp["result"]["isError"])
        self.assertEqual(score_resp["result"]["structuredContent"]["counts"]["total"], 27)

        gap_resp = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "autojob_keyword_gap",
                "arguments": {
                    "job_title": "C++ Embedded Engineer",
                    "job_description": "Buscamos C++, Python, RTOS y Terraform",
                },
            },
        }, root=REPO)
        gap_data = gap_resp["result"]["structuredContent"]
        self.assertIn("C++", gap_data["matched_skills"])

        ref_resp = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "autojob_refine_bullet",
                "arguments": {"bullet": "Optimizó inferencia en 50% con C++.", "diagnose_only": True},
            },
        }, root=REPO)
        self.assertGreaterEqual(ref_resp["result"]["structuredContent"]["diagnosis"]["score"], 90)

        iv_resp = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {
                "name": "autojob_interview_prep",
                "arguments": {
                    "action": "evaluate",
                    "question": "Describe C++ latency tuning.",
                    "target_keywords": ["C++", "latency"],
                    "answer": "In that project I had to cut latency. I built a zero-copy pipeline in C++ and reduced latency by 45%.",
                    "language": "en",
                    "use_ai": False,
                },
            },
        }, root=REPO)
        ev = iv_resp["result"]["structuredContent"]
        self.assertTrue(ev["ok"])
        self.assertTrue(ev["has_metric"])

    def test_search_offers_and_company_intel_and_errors(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            js_dir = root / "job_scraper"
            js_dir.mkdir(parents=True)
            (js_dir / "seen_jobs.json").write_text(json.dumps({
                "seen": {
                    "m1": {
                        "title": "Senior AI Engineer",
                        "company": "Glovo",
                        "url": "https://jobs.greenhouse.io/glovo/jobs/1",
                        "location": "Madrid, Spain (Remote)",
                        "remote": True,
                        "skills": ["Python", "Docker"],
                        "portal": "spanish-top-tech",
                    }
                }
            }), encoding="utf-8")

            srch = mcp.call_tool("autojob_search_offers", {"only_direct_ats": True}, root=root)
            self.assertEqual(srch["total_matching"], 1)
            self.assertEqual(srch["offers"][0]["hiring_jurisdiction"], "Remoto · España (Madrid)")

        unk_resp = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "no_such_tool", "arguments": {}},
        }, root=REPO)
        self.assertEqual(unk_resp["error"]["code"], -32601)


class TestMcpServerStdioSubprocess(unittest.TestCase):
    def test_real_stdio_roundtrip(self):
        requests = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "autojob_score_cv", "arguments": {}}}),
        ]) + "\n"

        proc = subprocess.run(
            [sys.executable, str(REPO / "tools" / "mcp_server.py")],
            input=requests,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, f"stderr: {proc.stderr}")
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)
        r1, r2, r3 = [json.loads(l) for l in lines]
        self.assertEqual(r1["id"], 1)
        self.assertEqual(len(r2["result"]["tools"]), 8)
        self.assertFalse(r3["result"]["isError"])
        self.assertEqual(r3["result"]["structuredContent"]["counts"]["total"], 27)

        # Verify 8th tool autojob_spontaneous_campaign
        camp_res = mcp.handle_request({
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "autojob_spontaneous_campaign", "arguments": {"city": "Madrid", "radius_km": 50, "role_title": "AI Engineer"}},
        }, root=REPO)
        self.assertFalse(camp_res["result"]["isError"])
        self.assertTrue(camp_res["result"]["structuredContent"]["ok"])
        self.assertGreater(camp_res["result"]["structuredContent"]["market_highlights"]["eligible_count"], 50)


if __name__ == "__main__":
    unittest.main()
