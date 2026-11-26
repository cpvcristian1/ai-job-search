#!/usr/bin/env python3
"""Unit tests for tools/resume_schema.py (canonical autojob-cv-v1 schema)."""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import resume_schema as rs  # noqa: E402

SAMPLE_PROFILE_MD = """---
framework_version: 1.1.1
---

# Candidate Profile

## Identity

- **Name:** Ana López García
- **Location:** Vigo, España
- **Phone:** +34 600112233
- **Email:** ana.lopez@example.com
- **LinkedIn:** https://linkedin.com/in/ana-lopez
- **GitHub:** https://github.com/analopez
- **Status:** Abierta a oportunidades AI Engineer

### Languages

| Language | Level | Notes |
|----------|-------|-------|
| Inglés | C1 | CAE |
| Español | Nativo | |

## Education

| Degree | Period | Institution | Key Topics |
|--------|--------|-------------|------------|
| Grado en Ingeniería Informática | 2018-2022 | Universidade de Vigo | IA, Sistemas Distribuidos |

## Professional Experience

### AI Software Engineer - Acme Labs (Junio 2022 - Actualidad)
Madrid
- Diseñó pipeline RAG en Python reduciendo latencia P95 en 42% (120k consultas/día).
- Desplegó inferencia local con llama.cpp y cuantización INT4 ahorrando 60% de VRAM.
- Automatizó evaluación continua con 85 tests de regresión en Pytest y CI/CD.

## Independent Projects

- **VOXLOCAL (C++ / On-Device AI)**: Motor de voz local. Reducción de latencia en 55% con KV Cache y threading C++.

## Technical Skills

- **Primary:** Python, C++, SQL
- **Domain:** Defensa aérea (ASTERIX, ciclo en V), AI Engineering

## Publications
1. [AUTHOR_LIST] ([YEAR]). [TITLE]. [JOURNAL]. [DOI_LINK]
"""


class TestResumeSchema(unittest.TestCase):
    def test_parses_sections_and_parenthetical_skills(self):
        res = rs.from_candidate_profile_md(SAMPLE_PROFILE_MD)
        self.assertEqual(res["schema_version"], rs.SCHEMA_VERSION)
        self.assertEqual(res["contact"]["name"], "Ana López García")
        self.assertEqual(res["contact"]["email"], "ana.lopez@example.com")
        self.assertEqual(res["language"], "es")
        self.assertIn(res["seniority_level"], ("mid", "senior"))
        self.assertEqual(len(res["experience"]), 1)
        self.assertEqual(res["experience"][0]["company"], "Acme Labs")
        self.assertEqual(len(res["experience"][0]["bullets"]), 3)
        self.assertEqual(len(res["projects"]), 1)
        self.assertEqual(res["projects"][0]["organization"], "Independent Project")
        # Short intro "Motor de voz local." merged into full bullet so no stub bullet is produced
        self.assertTrue(all(len(b.split()) > 5 for b in res["projects"][0]["bullets"]))

        domain_skills = next(s["items"] for s in res["skills"] if s["category"] == "Domain")
        self.assertIn("Defensa aérea (ASTERIX, ciclo en V)", domain_skills)
        self.assertIn("AI Engineering", domain_skills)

    def test_save_load_and_toggle_rendering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = rs.from_candidate_profile_md(SAMPLE_PROFILE_MD)
            rs.save_master_resume(res, root=root)
            loaded = rs.load_or_build_master_resume(root=root)
            self.assertEqual(loaded["contact"]["name"], "Ana López García")

            # Disable project toggle -> omitted from Projects section in ATS plaintext
            loaded["projects"][0]["enabled"] = False
            ats = rs.render_ats_plaintext(loaded)
            self.assertIn("Acme Labs", ats)
            self.assertNotIn("Proyectos Técnicos", ats)
            self.assertNotIn("KV Cache", ats)

    def test_merge_parsed_pdf_preserves_experience(self):
        base = rs.from_candidate_profile_md(SAMPLE_PROFILE_MD)
        merged = rs.merge_parsed_pdf_into_resume(
            base,
            {
                "phone": "+34 699887766",
                "skills": {"primary": "Python, Go", "software": "Docker, Kubernetes"},
                "languages": [{"lang": "Francés", "level": "B1"}],
            },
        )
        self.assertEqual(merged["contact"]["phone"], "+34 699887766")
        self.assertEqual(len(merged["experience"]), 1)
        prim = next(s["items"] for s in merged["skills"] if s["category"] == "Primary")
        self.assertIn("Go", prim)
        self.assertIn("Francés", [l["language"] for l in merged["languages"]])

    def test_loads_real_workspace_profile_cleanly(self):
        skill_file = REPO / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
        if not skill_file.is_file():
            self.skipTest("No workspace profile")
        res = rs.load_or_build_master_resume(REPO, persist=False)
        self.assertEqual(res["schema_version"], rs.SCHEMA_VERSION)
        self.assertGreaterEqual(len(res["experience"]), 1)


if __name__ == "__main__":
    unittest.main()
