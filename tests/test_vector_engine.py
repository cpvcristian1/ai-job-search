#!/usr/bin/env python3
"""Unit tests for tools/vector_engine.py (Nivel 1 Local Vector Engine)."""

import json
import math
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "vector_engine.py"

sys.path.insert(0, str(REPO / "tools"))
import vector_engine as ve


class TestVectorMath(unittest.TestCase):
    def test_dense_cosine_similarity_identical(self):
        v1 = [1.0, 2.0, 3.0]
        v2 = [1.0, 2.0, 3.0]
        sim = ve.dense_cosine_similarity(v1, v2)
        self.assertAlmostEqual(sim, 1.0, places=5)

    def test_dense_cosine_similarity_orthogonal(self):
        v1 = [1.0, 0.0]
        v2 = [0.0, 1.0]
        sim = ve.dense_cosine_similarity(v1, v2)
        self.assertAlmostEqual(sim, 0.0, places=5)

    def test_dense_cosine_similarity_mismatched_length(self):
        v1 = [1.0, 2.0]
        v2 = [1.0, 2.0, 3.0]
        sim = ve.dense_cosine_similarity(v1, v2)
        self.assertEqual(sim, 0.0)

    def test_dense_cosine_similarity_zero_vector(self):
        v1 = [0.0, 0.0]
        v2 = [1.0, 1.0]
        sim = ve.dense_cosine_similarity(v1, v2)
        self.assertEqual(sim, 0.0)

    def test_tokenize_and_stopwords(self):
        text = "The Python engineer with Docker and Kubernetes experience!"
        tokens = ve.tokenize(text)
        self.assertIn("python", tokens)
        self.assertIn("engineer", tokens)
        self.assertIn("docker", tokens)
        self.assertIn("kubernetes", tokens)
        self.assertNotIn("the", tokens)
        self.assertNotIn("with", tokens)
        self.assertNotIn("and", tokens)

    def test_sparse_tf_vector_normalization(self):
        text = "python python docker fastapi"
        vec = ve.sparse_tf_vector(text)
        # Sum of squares of normalized values should be 1.0
        norm_sq = sum(val * val for val in vec.values())
        self.assertAlmostEqual(norm_sq, 1.0, places=4)
        # "python" appears twice, should have higher weight than "docker"
        self.assertGreater(vec["python"], vec["docker"])

    def test_sparse_cosine_similarity(self):
        v1 = ve.sparse_tf_vector("python backend api")
        v2 = ve.sparse_tf_vector("python backend microservices")
        v3 = ve.sparse_tf_vector("marketing graphic design sales")

        sim_related = ve.sparse_cosine_similarity(v1, v2)
        sim_unrelated = ve.sparse_cosine_similarity(v1, v3)

        self.assertGreater(sim_related, 0.3)
        self.assertEqual(sim_unrelated, 0.0)


class TestLocalVectorEngine(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        # Create mock profile structure
        claude_dir = self.tmp / ".claude" / "skills" / "job-application-assistant"
        claude_dir.mkdir(parents=True, exist_ok=True)
        (claude_dir / "01-candidate-profile.md").write_text(
            "# Candidate Profile\n"
            "## Technical Skills\n"
            "- Python, Rust, TypeScript, PostgreSQL, Docker\n"
            "## Professional Experience\n"
            "- Senior Backend Engineer building high-throughput APIs\n",
            encoding="utf-8",
        )

        self.engine = ve.LocalVectorEngine(root=self.tmp)

    def test_profile_representation_extraction(self):
        rep = self.engine.get_profile_representation()
        self.assertIn("digest", rep)
        self.assertIn("sparse_vector", rep)
        self.assertIn("python", rep["sparse_vector"])
        self.assertIn("rust", rep["sparse_vector"])
        self.assertIn("backend", rep["sparse_vector"])

    def test_calculate_similarity_and_ranking(self):
        jobs = [
            {"title": "Senior Python Backend", "company": "TechCorp", "description": "Building APIs with Python and Docker"},
            {"title": "Rust Systems Architect", "company": "RustSystems", "description": "High performance Rust services"},
            {"title": "Lead Pastry Chef", "company": "Bakery", "description": "Baking bread and cakes"},
        ]
        ranked = self.engine.rank_jobs(jobs)
        self.assertEqual(len(ranked), 3)
        # Top jobs must be TechCorp or RustSystems
        top_titles = [ranked[0]["title"], ranked[1]["title"]]
        self.assertIn("Senior Python Backend", top_titles)
        self.assertIn("Rust Systems Architect", top_titles)
        self.assertEqual(ranked[2]["title"], "Lead Pastry Chef")
        self.assertGreater(ranked[0]["vector_similarity"], ranked[2]["vector_similarity"])


class TestVectorEngineCLI(unittest.TestCase):
    def test_cli_profile_json(self):
        res = subprocess.run(
            [sys.executable, str(TOOL), "profile", "--json"],
            capture_output=True,
            text=True,
            cwd=str(REPO),
            check=True,
        )
        data = json.loads(res.stdout)
        self.assertIn("mode", data)
        self.assertIn("digest", data)
        self.assertIn("sparse_terms_count", data)

    def test_cli_score_json(self):
        res = subprocess.run(
            [sys.executable, str(TOOL), "score", "--title", "Backend Lead", "--desc", "Python and Docker", "--json"],
            capture_output=True,
            text=True,
            cwd=str(REPO),
            check=True,
        )
        data = json.loads(res.stdout)
        self.assertIn("similarity", data)
        self.assertIn("match_pct", data)


if __name__ == "__main__":
    unittest.main()
