#!/usr/bin/env python3
"""Unit tests for tools/bullet_refiner.py (Phase 3 Bullet Micro-Editor & Skill Explorer)."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import bullet_refiner as br  # noqa: E402


class TestBulletRefiner(unittest.TestCase):
    def test_diagnose_bullet_strong_vs_weak(self):
        good = br.diagnose_bullet(
            "Desarrolló servidor de inferencia C++ con llama.cpp reduciendo latencia P95 en 64% (120k req/día).",
            language="es",
        )
        self.assertEqual(good["score"], 100)
        self.assertEqual(good["status"], "pass")
        self.assertTrue(good["has_metric"])
        self.assertEqual(good["issues"], [])

        bad = br.diagnose_bullet(
            "yo ayudé con tareas básicamente proactivas",
            language="es",
        )
        self.assertLess(bad["score"], 50)
        self.assertEqual(bad["status"], "fail")
        self.assertFalse(bad["has_metric"])
        self.assertFalse(bad["starts_upper"])
        self.assertFalse(bad["ends_punct"])
        self.assertIsNotNone(bad["weak_verb"])
        self.assertIsNotNone(bad["pronoun"])
        self.assertIsNotNone(bad["filler_word"])

    def test_explore_role_skills_taxonomy_and_cv_diff(self):
        res = br.explore_role_skills("Senior AI Engineer", root=REPO)
        self.assertTrue(res["ok"])
        self.assertEqual(res["role_family"], "ai_engineer")
        self.assertIsInstance(res["present_in_cv"], list)
        self.assertIsInstance(res["recommended_to_add"], list)
        self.assertGreater(len(res["present_in_cv"]) + len(res["recommended_to_add"]), 5)

    def test_refine_bullet_with_mock_local_ai(self):
        mock_gw = MagicMock()
        mock_gw.generate.return_value = json.dumps({
            "impact": "Implementó pipeline de validación en Python reduciendo errores de integración en [X%].",
            "concise": "Automatizó validación Python en CI/CD reduciendo fallos en [X%].",
            "keywords": "Desplegó pipeline Python con Pytest y Docker reduciendo incidencias en [X%].",
        })
        res = br.refine_bullet_local(
            "ayudé a probar scripts en python",
            role="AI Engineer",
            company="Indra",
            language="es",
            target_keywords=["Pytest", "Docker"],
            gateway=mock_gw,
        )
        self.assertTrue(res["ok"])
        self.assertTrue(res["from_ai"])
        self.assertEqual(len(res["suggestions"]), 3)
        for sug in res["suggestions"]:
            self.assertGreater(sug["diagnosis"]["score"], res["original"]["score"])

    def test_refine_bullet_deterministic_fallback_never_invents_numbers(self):
        broken_gw = MagicMock()
        broken_gw.generate.side_effect = ConnectionError("Local AI offline")
        res = br.refine_bullet_local(
            "yo trabajé en módulos de radar en C",
            role="Ingeniero de Software Embebido",
            company="INDRA",
            language="es",
            target_keywords=["ASTERIX", "Tiempo Real"],
            gateway=broken_gw,
        )
        self.assertTrue(res["ok"])
        self.assertFalse(res["from_ai"])
        self.assertEqual(len(res["suggestions"]), 3)
        for sug in res["suggestions"]:
            self.assertIn("[X%]", sug["text"])
            self.assertIsNone(sug["diagnosis"]["weak_verb"])
            self.assertIsNone(sug["diagnosis"]["pronoun"])


if __name__ == "__main__":
    unittest.main()
