#!/usr/bin/env python3
"""Tests for Phase 7: tools/spontaneous_engine.py."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import spontaneous_engine as se

SAMPLE_DATA = {
    "companies": [
        {
            "name": "Indra Sistemas",
            "cities": ["Madrid", "Vigo"],
            "size": "5001+",
            "employees": 12000,
            "n": 30,
            "web": "https://indracompany.com",
            "linkedin": "https://linkedin.com/company/indra",
            "about": {"es": "Empresa española de tecnología en defensa, vigilancia aérea y sistemas críticos.", "en": "Defense and aerospace systems."},
        },
        {
            "name": "Cabify",
            "cities": ["Madrid"],
            "size": "501-1000",
            "employees": 800,
            "n": 45,
            "web": "https://cabify.com",
            "about": {"es": "Plataforma de movilidad y reparto urbano con logística en tiempo real.", "en": "Urban mobility marketplace."},
        },
        {
            "name": "Factorial HR",
            "cities": ["Barcelona"],
            "size": "501-1000",
            "employees": 900,
            "n": 25,
            "web": "https://factorialhr.com",
            "about": {"es": "Plataforma SaaS cloud de recursos humanos B2B.", "en": "B2B HR SaaS platform."},
        },
        {
            "name": "Marine Instruments",
            "cities": ["Nigrán", "Vigo"],
            "size": "51-200",
            "employees": 140,
            "n": 3,
            "web": "https://marineinstruments.es",
            "about": {"es": "Desarrollo de hardware embebido, drones y sistemas IoT marinos.", "en": "Embedded hardware and drones."},
        },
    ],
    "company_cells": {
        "software-engineer||": [
            {"c": 1, "median": 55000, "p25": 45000, "p75": 68000, "n": 20},
        ]
    },
}


class TestSpontaneousEngine(unittest.TestCase):
    def test_haversine_and_city_coords(self):
        mad = se.resolve_city_coords("Madrid")
        bcn = se.resolve_city_coords("Barcelona")
        self.assertIsNotNone(mad)
        self.assertIsNotNone(bcn)
        dist = se.haversine_km(mad["lat"], mad["lon"], bcn["lat"], bcn["lon"])
        self.assertGreater(dist, 480.0)
        self.assertLess(dist, 540.0)

    def test_aliases_and_sector_classification(self):
        aliases = se.expand_job_title_aliases("AI Engineer", language="es", use_ai=False)
        self.assertGreaterEqual(len(aliases), 5)
        self.assertIn("AI Engineer", aliases)

        self.assertEqual(se.classify_company_sector(SAMPLE_DATA["companies"][0]), "Defensa & Aeroespacial")
        self.assertEqual(se.classify_company_sector(SAMPLE_DATA["companies"][2]), "SaaS & Cloud")
        self.assertEqual(se.classify_company_sector(SAMPLE_DATA["companies"][3]), "Industria & IoT")

    def test_four_layer_exclusions_and_radius_filtering(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Put "Indra" in master_resume.json experience (Layer 1: cv_employer)
            prof_dir = root / "profile"
            prof_dir.mkdir(parents=True)
            (prof_dir / "master_resume.json").write_text(json.dumps({
                "schema_version": "autojob-cv-v1",
                "experience": [{"role": "Software Engineer", "company": "Indra Sistemas", "bullets": []}]
            }), encoding="utf-8")
            # 2. Put "Cabify" in job_search_tracker.csv as applied (Layer 2: already_contacted)
            (root / "job_search_tracker.csv").write_text(
                "date,company,role,status\n2026-11-01,Cabify,Backend Engineer,applied\n",
                encoding="utf-8",
            )

            # Search 50 km around Madrid: Indra & Cabify excluded automatically -> 0 eligible, 2 excluded
            mad_res = se.target_companies(
                city="Madrid",
                radius_km=50,
                role_title="AI Engineer",
                root=root,
                data=SAMPLE_DATA,
            )
            self.assertTrue(mad_res["ok"])
            self.assertEqual(mad_res["market_highlights"]["eligible_count"], 0)
            self.assertEqual(mad_res["exclusions_summary"]["counts"]["cv_employer"], 1)
            self.assertEqual(mad_res["exclusions_summary"]["counts"]["already_contacted"], 1)

            # Reintegrate Cabify explicitly and check whole Spain (radius=0)
            all_es = se.target_companies(
                city="",
                radius_km=0,
                role_title="AI Engineer",
                sectors_excluded=["Industria & IoT"],
                manual_included=["Cabify"],
                root=root,
                data=SAMPLE_DATA,
            )
            names = [c["name"] for c in all_es["companies"]]
            self.assertEqual(names, ["Cabify", "Factorial HR"])
            self.assertEqual(all_es["exclusions_summary"]["counts"]["sector"], 1)

            # Check manual exclusion
            man_res = se.target_companies(
                city="",
                radius_km=0,
                manual_excluded=["Factorial HR"],
                manual_included=["Cabify"],
                root=root,
                data=SAMPLE_DATA,
            )
            self.assertIn("Marine Instruments", [c["name"] for c in man_res["companies"]])
            self.assertNotIn("Factorial HR", [c["name"] for c in man_res["companies"]])


if __name__ == "__main__":
    unittest.main()
