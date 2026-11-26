#!/usr/bin/env python3
"""Tests for tools/portal_sync.py and paginated / high-limit portal_fetch."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import portal_fetch as pf
import portal_sync as ps


class TestPortalFetchPaginationAndLimit(unittest.TestCase):
    def test_limit_zero_uses_portal_default_limit(self):
        portal = {
            "id": "demo",
            "type": "api",
            "url": "https://example.test/jobs",
            "default_limit": 40,
            "remote": "always",
            "fields": {"title": "title", "url": "url", "posted_date": "date"},
        }
        items = [
            {"title": f"Role {i}", "url": f"https://example.test/{i}", "date": f"2026-11-{(i % 28) + 1:02d}"}
            for i in range(50)
        ]
        offers = pf.fetch_portal(portal, limit=0, opener=lambda u: json.dumps(items).encode("utf-8"))
        self.assertEqual(len(offers), 40)

    def test_pagination_collects_multiple_pages(self):
        portal = {
            "id": "paged",
            "type": "api",
            "url": "https://example.test/jobs?page={page}",
            "list_key": "data",
            "default_limit": 100,
            "pagination": {"type": "page", "start": 1, "step": 1, "max_pages": 3},
            "remote": "always",
            "fields": {"title": "title", "url": "url", "location": "locs"},
        }
        pages = {
            "https://example.test/jobs?page=1": {"data": [{"id": "1", "title": "Eng 1", "url": "https://x/1", "locs": [{"name": "Madrid"}]}]},
            "https://example.test/jobs?page=2": {"data": [{"id": "2", "title": "Eng 2", "url": "https://x/2", "locs": [{"name": "Remote"}]}]},
            "https://example.test/jobs?page=3": {"data": []},
        }
        offers = pf.fetch_portal(portal, limit=0, opener=lambda u: json.dumps(pages[u]).encode("utf-8"))
        self.assertEqual(len(offers), 2)
        self.assertEqual(offers[0]["location"], "Madrid")


class TestPortalSyncEngine(unittest.TestCase):
    def test_sync_merges_and_deduplicates_preserving_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sj_path = root / "job_scraper" / "seen_jobs.json"
            sj_path.parent.mkdir(parents=True)
            sj_path.write_text(json.dumps({
                "seen": {
                    "acme_old": {
                        "title": "AI Engineer",
                        "company": "Acme",
                        "url": "https://acme.test/jobs/1",
                        "status": "applied",
                        "portal": "remoteok",
                        "first_seen": "2026-11-01",
                    }
                }
            }), encoding="utf-8")

            portals = [
                {
                    "id": "remoteok",
                    "type": "api",
                    "url": "https://example.test/remoteok",
                    "default_limit": 50,
                    "remote": "always",
                    "enabled": True,
                    "fields": {"title": "position", "company": "company", "url": "url", "skills": "tags"},
                }
            ]
            payload = json.dumps([
                {"position": "AI Engineer", "company": "Acme", "url": "https://acme.test/jobs/1", "tags": ["Python", "RAG"]},
                {"position": "Backend C++ Engineer", "company": "Beta", "url": "https://beta.test/jobs/2", "tags": ["C++"]},
            ]).encode("utf-8")

            res = ps.sync_all_portals(
                root=root,
                portals=portals,
                queries=["AI Engineer"],
                opener=lambda u: payload,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["new_added"], 1)
            self.assertEqual(res["updated_existing"], 1)
            self.assertEqual(res["total_seen"], 2)

            saved = json.loads(sj_path.read_text(encoding="utf-8"))["seen"]
            self.assertEqual(saved["acme_old"]["status"], "applied")
            self.assertEqual(saved["acme_old"]["skills"], ["Python", "RAG"])
            self.assertTrue(ps.read_sync_status(root).get("last_sync_at"))
            self.assertFalse(ps.is_sync_due(root))


if __name__ == "__main__":
    unittest.main()
