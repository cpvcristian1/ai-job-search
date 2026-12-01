#!/usr/bin/env python3
"""Offline unit tests for tools/cv_profile_parser.py."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import cv_profile_parser as cpp
import llm_gateway as lg

SAMPLE_CV_TEXT = """
CRISTIAN PEREIRA VAQUEIRO
cpvcristian@gmail.com | +34 626972021 | github.com/cpvcristian1
linkedin.com/in/cristian-pereira-vaqueiro | Vigo, España
Lenguajes y Core: C# / .NET, C, C++, Python
Inteligencia Artificial: LLMs/SLMs, llama.cpp, embeddings
Calidad y Herramientas: Git, Jira, Typst
"""


class TestCVProfileParser(unittest.TestCase):
    def test_parse_cv_deterministic_extracts_verified_fields(self):
        prof = cpp.parse_cv_deterministic(
            SAMPLE_CV_TEXT,
            languages=[{"lang": "Inglés", "level": "B2"}, {"lang": "Español", "level": "Nativo"}],
            work_mode="remoto",
            notes="AI Engineer",
        )
        self.assertEqual(prof["name"], "Cristian Pereira Vaqueiro")
        self.assertEqual(prof["email"], "cpvcristian@gmail.com")
        self.assertEqual(prof["phone"], "+34 626972021")
        self.assertEqual(prof["github"], "https://github.com/cpvcristian1")
        self.assertEqual(prof["linkedin"], "https://linkedin.com/in/cristian-pereira-vaqueiro")
        self.assertEqual(prof["city"], "Vigo")
        self.assertEqual(prof["country"], "España")
        self.assertEqual(prof["constraints"], "Remoto")
        self.assertEqual(len(prof["languages"]), 2)
        self.assertIn("Python", prof["skills"]["primary"])
        self.assertIn("llama.cpp", prof["skills"]["secondary"])
        self.assertIn("Typst", prof["skills"]["software"])

    def test_extract_profile_reports_install_guide_when_local_ai_missing(self):
        gw = lg.LLMGateway()
        with patch("cv_profile_parser.extract_pdf_text", return_value=SAMPLE_CV_TEXT), \
             patch.object(gw, "is_llamacpp_alive", return_value=False), \
             patch.object(gw, "is_ollama_alive", return_value=False), \
             patch.object(gw, "is_cloud_active", return_value=False), \
             patch("llm_gateway.find_llamacpp_binary", return_value=None), \
             patch("llm_gateway.find_ollama_binary", return_value=None):
            res = cpp.extract_profile_from_pdf(
                Path("dummy.pdf"),
                gateway=gw,
                languages=[{"lang": "Inglés", "level": "B2"}],
                work_mode="remoto",
            )
        self.assertFalse(res["ai_used"])
        self.assertTrue(res["setup_required"])
        self.assertEqual(res["install_guide"]["reason"], "not_installed")
        self.assertEqual(res["profile"]["email"], "cpvcristian@gmail.com")


if __name__ == "__main__":
    unittest.main()
