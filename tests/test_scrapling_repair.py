"""Tests for tools/scrapling_repair.py - portal health check repair tool.

Scrapling diagnoses and attempts repair of degraded/broken portal parsers
by running sentinel probes and checking for common degradation patterns.
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from scrapling_repair import (
    load_portal_config,
    probe_portal,
    check_degraded,
    check_broken,
    main,
)

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "scrapling_repair.py"


class ScrappingImport(unittest.TestCase):
    """Verify the module imports and runs without errors."""

    def test_module_imports(self):
        """scrapling_repair can be imported."""
        import scrapling_repair  # noqa: F811  # deliberate: test import
        self.assertTrue(True)


class ScrappingMain(unittest.TestCase):
    """Test the main entry point."""

    def test_no_args_exits(self):
        """main() with no args prints usage and exits 1."""
        result = subprocess.run(
            [sys.executable, str(TOOL)],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Usage", result.stdout)

    def test_portal_name_required(self):
        """main() requires a portal name argument."""
        result = subprocess.run(
            [sys.executable, str(TOOL), "make-believe-portal"],
            capture_output=True, text=True,
        )
        # Should not crash; exit 0 means healthy or diagnosed
        self.assertIn(result.returncode, (0, 1))


class ScrappingProbe(unittest.TestCase):
    """Test the portal probing functionality."""

    def test_load_portal_config_requires_name(self):
        """load_portal_config fails without a portal name."""
        with self.assertRaises(TypeError):
            load_portal_config()

    def test_probe_portal_returns_results_or_error(self):
        """probe_portal returns (results, error) tuple."""
        results, error = probe_portal("nonexistent", {})
        self.assertIsInstance(results, list)
        self.assertIsInstance(error, str | None)


class ScrappingDiagnosis(unittest.TestCase):
    """Test diagnosis functions."""

    def test_load_portal_config_new_path(self):
        """check_degraded returns (True, 'no results') for empty list."""
        is_deg, reason = check_degraded([], "test-portal")
        self.assertTrue(is_deg)
        self.assertEqual(reason, "no results")

    def test_check_degraded_with_healthy_results(self):
        """check_degraded returns (False, 'healthy') for good results."""
        results = [{"title": "Software Engineer", "company": "Acme Corp", "url": "https://example.com"}]
        is_deg, reason = check_degraded(results, "test-portal")
        self.assertFalse(is_deg)
        self.assertEqual(reason, "healthy")

    def test_check_degraded_with_null_company(self):
        """check_degraded detects null company as degraded."""
        results = [{"title": "Software Engineer", "company": None, "url": "https://example.com"}]
        is_deg, reason = check_degraded(results, "test-portal")
        self.assertTrue(is_deg)

    def test_check_degraded_with_empty_title(self):
        """check_degraded detects empty title as degraded."""
        results = [{"title": "", "company": "Acme Corp", "url": "https://example.com"}]
        is_deg, reason = check_degraded(results, "test-portal")
        self.assertTrue(is_deg)

    def test_check_degraded_with_html_entities(self):
        """check_degraded detects HTML entities in titles as degraded."""
        results = [{"title": "Software & Engineer", "company": "Acme Corp", "url": "https://example.com"}]
        is_deg, reason = check_degraded(results, "test-portal")
        self.assertTrue(is_deg)

    def test_check_degraded_with_bad_url(self):
        """check_degraded detects missing URL as degraded."""
        results = [{"title": "Software Engineer", "company": "Acme Corp", "url": ""}]
        is_deg, reason = check_degraded(results, "test-portal")
        self.assertTrue(is_deg)

    def test_check_broken_with_no_results(self):
        """check_broken returns True for zero results."""
        is_brok, reason = check_broken([], "test-portal")
        self.assertTrue(is_brok)

    def test_check_broken_with_results(self):
        """check_broken returns False when results exist."""
        results = [{"title": "Software Engineer", "company": "Acme Corp", "url": "https://example.com"}]
        is_brok, reason = check_broken(results, "test-portal")
        self.assertFalse(is_brok)


class ScrappingIntegration(unittest.TestCase):
    """Integration tests with real(istic) portal configs."""

    def test_load_real_skill_md(self):
        """Load SKILL.md from an existing portal if it exists."""
        # Find any portal under .agents/skills (canonical location per AGENTS.md)
        skills_dir = REPO / ".agents" / "skills"
        if skills_dir.is_dir():
            for entry in skills_dir.iterdir():
                if entry.name.endswith("-search") and entry.is_dir():
                    skill_md = entry / "SKILL.md"
                    if skill_md.is_file():
                        with open(skill_md, encoding="utf-8") as f:
                            content = f.read()
                        self.assertTrue(len(content) > 0)
                        break

    def test_detects_degraded_patterns(self):
        """Diagnose a portal with known degradation patterns."""
        results = [
            {"title": "Developer & Engineer", "company": None, "url": "not-a-url"},
            {"title": "", "company": "Acme", "url": "https://example.com"},
        ]
        is_deg, reason = check_degraded(results, "test")
        self.assertTrue(is_deg)
        self.assertIn("degraded", reason.lower())