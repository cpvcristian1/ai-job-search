#!/usr/bin/env python3
"""Unit tests for tools/cv_scorer.py (27-check AutoJob CV Score engine)."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import cv_scorer as cs  # noqa: E402
import resume_schema as rs  # noqa: E402


def _build_strong_en_resume() -> dict:
    return {
        "schema_version": "autojob-cv-v1",
        "name_slug": "cv_jane_doe_ai_engineer",
        "seniority_level": "mid",
        "language": "en",
        "contact": {
            "name": "Jane Doe",
            "email": "jane.doe@example.com",
            "phone": "+34 600112233",
            "location": "Madrid, Spain",
            "linkedin": "https://linkedin.com/in/janedoe",
            "github": "https://github.com/janedoe",
        },
        "summary": (
            "Senior AI Engineer specializing in local LLM inference, RAG architectures, "
            "and high-throughput Python/C++ services with 5 years delivering low-latency production software."
        ),
        "skills": [
            {"id": "sk-0", "category": "Primary", "items": ["Python", "C++", "FastAPI", "Docker", "PyTorch", "SQL"], "enabled": True},
        ],
        "experience": [
            {
                "id": "exp-0",
                "role": "AI Engineer",
                "company": "Vertex Labs",
                "location": "Madrid",
                "duration": "January 2023 - Present",
                "bullets": [
                    "Engineered quantized llama.cpp inference server reducing P95 latency by 48% across 90k daily queries.",
                    "Architected FastAPI microservice and PostgreSQL vector store cutting AWS compute spend by 32%.",
                    "Automated 210 integration tests in Pytest eliminating production regressions across 14 weekly releases.",
                    "Built streaming Docker deployment pipeline decreasing rollout duration from 25 minutes to 4 minutes.",
                ],
                "enabled": True,
            },
            {
                "id": "exp-1",
                "role": "Software Engineer",
                "company": "Nordic Systems",
                "location": "Vigo",
                "duration": "July 2020 - December 2022",
                "bullets": [
                    "Developed C++ telemetry decoders processing 50k packets per second under strict real-time SLAs.",
                    "Refactored legacy SQL indexing reducing batch query runtime from 18 minutes to 2.5 minutes.",
                    "Mentored 3 junior developers in TDD workflows achieving 91% statement coverage.",
                ],
                "enabled": True,
            },
        ],
        "projects": [
            {
                "id": "proj-0",
                "name": "LocalRAG",
                "organization": "Open Source",
                "tech": "Python / Docker",
                "duration": "2024 - 2025",
                "bullets": [
                    "Released offline document indexer indexing 10k PDF pages in 42 seconds on consumer hardware.",
                ],
                "enabled": True,
            }
        ],
        "education": [
            {
                "id": "edu-0",
                "qualification": "BSc Computer Science",
                "institution": "Polytechnic University",
                "duration": "2016 - 2020",
                "topics": "Distributed Systems, Machine Learning, Compilers",
                "enabled": True,
            }
        ],
        "languages": [
            {"id": "lang-0", "language": "English", "level": "C1", "enabled": True},
            {"id": "lang-1", "language": "Spanish", "level": "Native", "enabled": True},
        ],
        "has_photo": False,
        "target_keywords": ["Python", "C++", "FastAPI", "Docker", "PyTorch", "AI Engineer"],
    }


class TestCVScorer(unittest.TestCase):
    def test_strong_resume_hits_excellent_score_and_27_checks(self):
        rep = cs.score_resume(
            _build_strong_en_resume(),
            job_title="AI Engineer",
            job_description="Looking for an AI Engineer with Python, C++, FastAPI, Docker, PyTorch, SQL.",
        )
        self.assertEqual(rep["counts"]["total"], 27)
        self.assertEqual(
            {k: len(v["checks"]) for k, v in rep["categories"].items()},
            {"content": 9, "format": 5, "optimization": 2, "best_practices": 11},
        )
        self.assertGreaterEqual(rep["total_score"], 89, rep["top_issues"])
        self.assertEqual(rep["grade"], "Excelente")
        self.assertTrue(rep["application_ready"])

    def test_detects_bilingual_wording_defects_and_en_dash_dates(self):
        r = _build_strong_en_resume()
        r["name_slug"] = "cv"
        r["has_photo"] = True
        r["experience"][0]["duration"] = "Mar 2023 \u2013 Present"
        r["experience"][0]["bullets"] = [
            "Ayudé con tareas del equipo",  # weak verb + <=5 words + no punctuation + no metric
            "yo fui responsable de algo muy básico y proactivo",  # lowercase + pronoun + weak + filler + buzzword + no punct
            "System was deployed by team basically with no metric.",  # passive + filler
            "Designed API",  # <=5 words + no metric
            "Built tests",  # <=5 words
            "Shipped UI",
            "Handled tickets",
        ]
        rep = cs.score_resume(r)
        by_id = {c["id"]: c for c in rep["checks"]}
        self.assertNotEqual(by_id["weak_action_verbs"]["status"], "pass")
        self.assertNotEqual(by_id["no_personal_pronouns"]["status"], "pass")
        self.assertNotEqual(by_id["no_buzzwords"]["status"], "pass")
        self.assertNotEqual(by_id["no_passive_voice"]["status"], "pass")
        self.assertNotEqual(by_id["no_filler_words"]["status"], "pass")
        self.assertNotEqual(by_id["bullet_min_length"]["status"], "pass")
        self.assertNotEqual(by_id["quantified_impact_ratio"]["status"], "pass")
        self.assertNotEqual(by_id["role_max_bullets"]["status"], "pass")
        self.assertNotEqual(by_id["bullets_per_role_ideal"]["status"], "pass")
        self.assertNotEqual(by_id["experience_dates_present"]["status"], "pass")
        self.assertNotEqual(by_id["dates_full_months"]["status"], "pass")
        self.assertEqual(by_id["no_photo"]["status"], "fail") if by_id["no_photo"]["severity"] == "critical" else self.assertEqual(by_id["no_photo"]["status"], "warning")
        self.assertEqual(by_id["clean_filename"]["status"], "warning")

    def test_seniority_dynamic_limits(self):
        r = _build_strong_en_resume()
        r["experience"][0]["bullets"] = [f"Delivered optimization #{i + 1} improving throughput by {i + 5}% across services." for i in range(8)]
        r["seniority_level"] = "mid"
        rep_mid = cs.score_resume(r)
        r["seniority_level"] = "senior"
        rep_sen = cs.score_resume(r)
        mid_max = next(c for c in rep_mid["checks"] if c["id"] == "role_max_bullets")
        sen_max = next(c for c in rep_sen["checks"] if c["id"] == "role_max_bullets")
        self.assertNotEqual(mid_max["status"], "pass")
        self.assertEqual(sen_max["status"], "pass")

    def test_pdf_ats_risk_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "cv_jane_doe.pdf"
            pdf.touch()
            fake_risks = {
                "pages": 3,
                "char_count": 40,
                "chars_per_page": 13.3,
                "extractor": "pypdf",
                "is_image_pdf": True,
                "has_complex_layout": True,
                "garbled_tokens": 2,
                "non_ascii_dates": [{"line": "2020\u20132024", "dash": "\u2013", "codepoint": "U+2013"}],
                "has_autojob_metadata": False,
                "extracted_text": "",
            }
            with patch("cv_scorer.verify_pdf.detect_pdf_ats_risks", return_value=fake_risks):
                rep = cs.score_resume(_build_strong_en_resume(), pdf_path=pdf)
        by_id = {c["id"]: c for c in rep["checks"]}
        self.assertEqual(by_id["page_length"]["status"], "fail")
        self.assertEqual(by_id["ats_single_column_clean"]["status"], "fail")
        self.assertNotEqual(by_id["experience_dates_present"]["status"], "pass")

    def test_technical_dinamico_and_runtime_budget(self):
        res = rs.load_or_build_master_resume(REPO, persist=False)
        t0 = time.perf_counter()
        rep = cs.score_resume(res)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(elapsed_ms, 150.0)
        buzz = next(c for c in rep["checks"] if c["id"] == "no_buzzwords")
        # Technical "audio_ctx dinámico" must not be misclassified as a buzzword cliché
        self.assertEqual(buzz["status"], "pass")


if __name__ == "__main__":
    unittest.main()
