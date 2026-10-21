"""Tests for the portal catalogue and the normaliser.

The fetcher is the one piece that talks to sources whose field names
differ, so the tests pin two things: that a portal's own field names are
mapped onto the shared offer shape, and that the two traps in the wild are
handled - a board that puts legal notices in front of its job array
(RemoteOK) and a board that publishes dates as Unix epochs (Arbeitnow).

No network: the fetcher takes an `opener`/`runner` so the whole path runs
on fixtures.
"""
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import portal_fetch as pf

CATALOGUE = REPO / "portals.json"


class RegistryCase(unittest.TestCase):
    def test_the_catalogue_loads(self):
        portals = pf.load_registry(CATALOGUE)
        self.assertTrue(portals, "the catalogue must not be empty")
        ids = [p["id"] for p in portals]
        self.assertEqual(len(ids), len(set(ids)), "portal ids must be unique")

    def test_every_portal_declares_what_the_fetcher_needs(self):
        for portal in pf.load_registry(CATALOGUE):
            with self.subTest(portal=portal.get("id")):
                self.assertIn(portal.get("type"), ("api", "rss", "cli", "ats"))
                self.assertIn(
                    portal.get("remote"), ("always", "never", "field", "location_contains")
                )
                if portal.get("type") == "api":
                    self.assertTrue(portal.get("url"), "an api portal needs a url")
                if portal.get("type") == "cli":
                    self.assertTrue(portal.get("command"), "a cli portal needs a command")
                if portal.get("remote") == "field":
                    self.assertTrue(
                        portal.get("remote_field"),
                        "a portal that reads a remote flag must name the field",
                    )
                for key in ("title", "url"):
                    self.assertIn(
                        key, portal.get("fields") or {},
                        f"{portal.get('id')}: the map must say where {key} comes from",
                    )

    def test_an_unknown_portal_is_an_error(self):
        with self.assertRaises(pf.PortalError):
            pf.get_portal("nope", CATALOGUE)


class NormaliseCase(unittest.TestCase):
    def test_dates_from_three_shapes(self):
        self.assertEqual(pf.normalize_date("2026-10-20T08:00:05+00:00"), "2026-10-20")
        self.assertEqual(pf.normalize_date("2026-10-17T16:04:29"), "2026-10-17")
        # 1792590326 is 2026-10-21T00:38:46Z - the shape Arbeitnow publishes.
        self.assertEqual(pf.normalize_date(1792590326), "2026-10-21")
        self.assertIsNone(pf.normalize_date(""))
        self.assertIsNone(pf.normalize_date(None))

    def test_skills_from_lists_strings_and_dicts(self):
        self.assertEqual(pf.normalize_skills(["Python", "Go"]), ["Python", "Go"])
        self.assertEqual(pf.normalize_skills("Python, Go"), ["Python", "Go"])
        self.assertEqual(pf.normalize_skills([{"name": "Python"}]), ["Python"])
        self.assertEqual(pf.normalize_skills(None), [])

    def test_a_field_map_translates_the_source_names(self):
        portal = {
            "id": "demo", "remote": "always",
            "fields": {"title": "position", "company": "company",
                       "url": "url", "location": "location",
                       "posted_date": "date", "skills": "tags"},
        }
        offer = pf.normalize_job(
            {"position": "AI Engineer", "company": "Acme", "url": "https://acme/1",
             "location": "Remote - Worldwide", "date": "2026-10-20T08:00:05+00:00",
             "tags": ["python", "go"]},
            portal,
        )
        self.assertEqual(offer["title"], "AI Engineer")
        self.assertEqual(offer["company"], "Acme")
        self.assertEqual(offer["location"], "Remote - Worldwide")
        self.assertEqual(offer["posted_date"], "2026-10-20")
        self.assertEqual(offer["skills"], ["python", "go"])
        self.assertTrue(offer["remote"])

    def test_a_geo_restriction_stays_in_the_location(self):
        portal = {"id": "demo", "remote": "always", "fields": {"title": "title", "url": "url"}}
        offer = pf.normalize_job(
            {"title": "Data Scientist", "url": "https://x/1", "location": "US only"},
            portal,
        )
        self.assertEqual(offer["location"], "US only")
        self.assertTrue(offer["remote"], "a restricted remote job is still remote")

    def test_the_remote_flag_is_read_from_the_named_field(self):
        portal = {"id": "demo", "remote": "field", "remote_field": "work_mode",
                  "remote_value": "remote",
                  "fields": {"title": "title", "url": "url"}}
        remote = pf.normalize_job({"title": "A", "url": "u", "work_mode": "remote"}, portal)
        onsite = pf.normalize_job({"title": "B", "url": "u", "work_mode": "onsite"}, portal)
        self.assertTrue(remote["remote"])
        self.assertFalse(onsite["remote"])

    def test_a_job_without_a_title_is_dropped(self):
        portal = {"id": "demo", "remote": "always", "fields": {"title": "title", "url": "url"}}
        self.assertIsNone(pf.normalize_job({"url": "u"}, portal))

    def test_double_encoded_text_is_repaired(self):
        portal = {"id": "demo", "remote": "always",
                  "fields": {"title": "title", "company": "company", "url": "url"}}
        offer = pf.normalize_job(
            {"title": "Engineer", "company": "Sothebyâ€™s", "url": "u"}, portal)
        self.assertEqual(offer["company"], "Sotheby’s")

    def test_correct_text_is_left_alone(self):
        self.assertEqual(pf.fix_mojibake("Sotheby’s"), "Sotheby’s")
        self.assertEqual(pf.fix_mojibake("Café"), "Café")

    def test_an_unknown_remote_flag_is_not_presencial(self):
        """A board that says nothing is unknown, not on-site."""
        portal = {"id": "demo", "remote": "field", "remote_field": "work_mode",
                  "fields": {"title": "title", "url": "url"}}
        silent = pf.normalize_job({"title": "A", "url": "u"}, portal)
        self.assertIsNone(silent["remote"])
        placed = pf.normalize_job({"title": "B", "url": "u", "location": "Berlin"}, portal)
        self.assertFalse(placed["remote"])


class FetchCase(unittest.TestCase):
    """The fetcher against fixtures, including the two real-world traps."""

    def test_remoteok_legal_notices_are_skipped(self):
        portal = {"id": "remoteok", "type": "api", "url": "https://remoteok.com/api",
                  "skip": 2, "remote": "always",
                  "fields": {"title": "position", "company": "company", "url": "url",
                             "location": "location", "posted_date": "date", "skills": "tags"}}
        body = json.dumps([
            {"legal": "API Terms of Service"},
            {"legal": "another notice"},
            {"position": "Rust Engineer", "company": "Acme", "url": "https://r/1",
             "location": "", "date": "2026-10-20T08:00:05+00:00", "tags": ["rust"]},
        ]).encode()
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["title"], "Rust Engineer")
        self.assertEqual(offers[0]["posted_date"], "2026-10-20")

    def test_a_top_level_object_with_a_list_key(self):
        portal = {"id": "remotive", "type": "api", "url": "https://remotive.com/api/remote-jobs",
                  "list_key": "jobs", "remote": "always",
                  "fields": {"title": "title", "company": "company_name", "url": "url",
                             "location": "candidate_required_location",
                             "posted_date": "publication_date", "skills": "tags"}}
        body = json.dumps({"jobs": [{
            "title": "Software Engineer", "company_name": "Askable",
            "url": "https://remotive.com/1", "candidate_required_location": "Worldwide",
            "publication_date": "2026-10-17T16:04:29", "tags": ["python"]}]}).encode()
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(offers[0]["location"], "Worldwide")
        self.assertEqual(offers[0]["skills"], ["python"])

    def test_an_rss_feed(self):
        portal = {"id": "wwr", "type": "rss", "url": "https://weworkremotely.com/remote-jobs.rss",
                  "remote": "always",
                  "fields": {"title": "title", "url": "link", "posted_date": "pubDate",
                             "location": "location"}}
        body = b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Senior Go Engineer</title>
        <link>https://weworkremotely.com/jobs/1</link>
        <pubDate>Tue, 20 Oct 2026 08:00:00 +0000</pubDate></item>
        </channel></rss>"""
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["title"], "Senior Go Engineer")
        self.assertEqual(offers[0]["posted_date"], "2026-10-20")

    def test_a_cli_portal_runs_its_command(self):
        portal = {"id": "demo", "type": "cli", "list_key": "results", "remote": "always",
                  "command": "fake-cli search -q {query} --limit {limit} --format json",
                  "fields": {"title": "title", "company": "company", "url": "url"}}
        seen = {}

        def runner(argv):
            seen["argv"] = argv
            return json.dumps({"results": [{"title": "AI Engineer", "company": "Acme",
                                             "url": "https://x/1"}]})

        offers = pf.fetch_portal(portal, query="radar", limit=7, runner=runner)
        self.assertIn("radar", seen["argv"])
        self.assertIn("7", seen["argv"])
        self.assertEqual(offers[0]["title"], "AI Engineer")

    def test_a_dead_portal_does_not_stop_the_others(self):
        portals = [
            {"id": "dead", "type": "api", "url": "https://dead", "remote": "always",
             "fields": {"title": "title", "url": "url"}},
            {"id": "alive", "type": "api", "url": "https://alive", "remote": "always",
             "fields": {"title": "title", "url": "url"}},
        ]
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "portals.json"
            path.write_text(json.dumps({"portals": portals}), encoding="utf-8")

            def opener(url):
                if "dead" in url:
                    raise OSError("connection refused")
                return json.dumps([{"title": "Survivor", "url": "u"}]).encode()

            offers, errors = pf.fetch_all(path=path, opener=opener)
        self.assertEqual([o["title"] for o in offers], ["Survivor"])
        self.assertEqual(len(errors), 1)
        self.assertIn("dead", errors[0])


if __name__ == "__main__":
    unittest.main()
