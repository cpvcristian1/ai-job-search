#!/usr/bin/env python3
"""Unit & API tests for Phase 3 (4 Typst ATS templates, Studio endpoints, compilation & metadata)."""

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))
sys.path.insert(0, str(REPO / "tools"))

import cv_tailor  # noqa: E402
import resume_schema  # noqa: E402
import server  # noqa: E402


class TestTypstTemplatesAndStudioApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_catalog_has_four_ats_safe_templates(self):
        tmpls = cv_tailor.list_templates()
        ids = [t["id"] for t in tmpls]
        self.assertEqual(ids, ["modern", "standard", "compact_jake", "harvard"])
        for t in tmpls:
            self.assertGreaterEqual(t["font_pt"], 8.5)
            self.assertLessEqual(t["font_pt"], 11.0)
            self.assertTrue((REPO / "cv" / "templates" / f"{t['id']}.typ").is_file())

    def test_render_typst_respects_template_section_ordering_and_toggles(self):
        resume = resume_schema.load_or_build_master_resume(REPO, persist=False)
        harvard_typ = cv_tailor.render_typst_from_resume(resume, template_id="harvard", root=REPO)
        modern_typ = cv_tailor.render_typst_from_resume(resume, template_id="modern", root=REPO)

        # Harvard places Education before Professional Experience
        self.assertLess(
            harvard_typ.index('#section("Educación")'),
            harvard_typ.index('#section("Experiencia Profesional")'),
        )
        # Modern places Professional Experience before Education
        self.assertLess(
            modern_typ.index('#section("Experiencia Profesional")'),
            modern_typ.index('#section("Educación")'),
        )

        # Toggling off all projects removes the Projects section
        toggled = json.loads(json.dumps(resume))
        for p in toggled.get("projects") or []:
            p["enabled"] = False
        no_proj_typ = cv_tailor.render_typst_from_resume(toggled, template_id="compact_jake", root=REPO)
        self.assertNotIn('#section("Proyectos Técnicos")', no_proj_typ)

    def test_compile_all_four_templates_with_typst_if_available(self):
        if not shutil.which("typst"):
            self.skipTest("typst binary not installed")
        resume = resume_schema.load_or_build_master_resume(REPO, persist=False)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for tid in ("modern", "standard", "compact_jake", "harvard"):
                res = cv_tailor.compile_and_verify_resume(
                    resume,
                    template_id=tid,
                    output_slug="unit_test",
                    root=root,
                )
                self.assertTrue(res["compiled"], f"{tid} failed: {res['compile_note']}")
                self.assertIsNotNone(res["pdf_risks"])
                self.assertFalse(res["pdf_risks"]["is_image_pdf"])
                self.assertEqual(res["pdf_risks"]["non_ascii_dates"], [])
                self.assertTrue(res["pdf_risks"]["has_autojob_metadata"])
                self.assertEqual(res["score_report"]["counts"]["total"], 27)

    def test_studio_http_endpoints(self):
        # 1. GET /api/cv/templates
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/cv/templates", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(len(data["templates"]), 4)

        # 2. POST /api/cv/refine-bullet (diagnose_only)
        req_diag = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/cv/refine-bullet",
            data=json.dumps({"bullet": "Optimizó inferencia STT en 75% con C++.", "diagnose_only": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_diag, timeout=5) as r:
            d_out = json.loads(r.read().decode("utf-8"))
            self.assertTrue(d_out["ok"])
            self.assertEqual(d_out["diagnosis"]["score"], 100)

        # 3. POST /api/cv/skill-explore
        req_sk = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/cv/skill-explore",
            data=json.dumps({"role_title": "Embedded Software Engineer"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_sk, timeout=5) as r:
            sk_out = json.loads(r.read().decode("utf-8"))
            self.assertTrue(sk_out["ok"])
            self.assertEqual(sk_out["role_family"], "embedded")


if __name__ == "__main__":
    unittest.main()
