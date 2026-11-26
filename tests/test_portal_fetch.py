"""Tests for the portal catalogue and the normaliser.

The fetcher is the one piece that talks to sources whose field names
differ, so the tests pin two things: that a portal's own field names are
mapped onto the shared offer shape, and that the two traps in the wild are
handled - a board that puts legal notices in front of its job array
(RemoteOK) and a board that publishes dates as Unix epochs (Arbeitnow).

No network: the fetcher takes an `opener`/`runner` so the whole path runs
on fixtures.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_workingnomads_root_array_and_offset_date(self):
        portal = {"id": "workingnomads", "type": "api", "url": "https://www.workingnomads.com/api/exposed_jobs/",
                  "remote": "always",
                  "fields": {"title": "title", "company": "company_name", "url": "url",
                             "location": "location", "posted_date": "pub_date", "skills": "tags"}}
        body = json.dumps([
            {"title": "Backend Engineer", "company_name": "Acme", "url": "https://wn/1",
             "location": "Remote", "pub_date": "2026-10-20T08:00:05-04:00", "tags": ["python", "go"]},
        ]).encode()
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0]["title"], "Backend Engineer")
        self.assertEqual(offers[0]["company"], "Acme")
        self.assertEqual(offers[0]["posted_date"], "2026-10-20")
        self.assertTrue(offers[0]["remote"])

    def test_landingjobs_remote_boolean_and_no_location(self):
        portal = {"id": "landingjobs", "type": "api", "url": "https://landing.jobs/api/v1/jobs?page=1",
                  "remote": "field", "remote_field": "remote",
                  "fields": {"title": "title", "url": "url", "posted_date": "published_at",
                             "skills": "tags"}}
        body = json.dumps([
            {"title": "Remote Engineer", "url": "https://lj/1", "remote": True,
             "published_at": "2026-10-20T08:00:05+00:00", "tags": ["python"],
             "locations": [{"city": "Lisbon", "country_code": "PT"}]},
            {"title": "Onsite Engineer", "url": "https://lj/2", "remote": False,
             "published_at": "2026-10-19T08:00:05+00:00", "tags": [],
             "locations": [{"city": "Berlin", "country_code": "DE"}]},
        ]).encode()
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(len(offers), 2)
        self.assertTrue(offers[0]["remote"])
        self.assertFalse(offers[1]["remote"])
        self.assertIsNone(offers[0]["location"])
        self.assertIsNone(offers[1]["location"])

    def test_hnrss_remote_in_title_and_date(self):
        portal = {"id": "hnrss", "type": "rss", "url": "https://hnrss.org/jobs",
                  "remote": "field", "remote_field": "title", "remote_value": "remote",
                  "fields": {"title": "title", "url": "link", "posted_date": "pubDate"}}
        body = b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Senior Go Engineer (Remote)</title>
        <link>https://example.com/job/1</link>
        <pubDate>Tue, 20 Oct 2026 08:00:00 +0000</pubDate></item>
        <item><title>Backend Engineer</title>
        <link>https://example.com/job/2</link>
        <pubDate>Mon, 19 Oct 2026 08:00:00 +0000</pubDate></item>
        </channel></rss>"""
        offers = pf.fetch_portal(portal, opener=lambda url: body)
        self.assertEqual(len(offers), 2)
        self.assertTrue(offers[0]["remote"])
        self.assertEqual(offers[0]["posted_date"], "2026-10-20")
        self.assertFalse(offers[1]["remote"])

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


class PortalFlagCase(unittest.TestCase):
    def test_portal_flag_passes_only_that_portal(self):
        target_id = "workingnomads"
        with patch("portal_fetch.fetch_all", return_value=([], [])) as mock_fetch:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = pf.main(["--portal", target_id])
        self.assertEqual(rc, 0)
        self.assertTrue(mock_fetch.called)
        kwargs = mock_fetch.call_args.kwargs
        portals = kwargs.get("portals")
        self.assertIsNotNone(portals)
        self.assertEqual([p.get("id") for p in portals], [target_id])
        # fetch_all must not receive the full catalogue.
        self.assertNotIn("remoteok", [p.get("id") for p in portals])

    def test_portal_flag_runs_real_fetch_all(self):
        portals = [
            {"id": "selected", "type": "api", "url": "https://selected",
             "remote": "always", "fields": {"title": "title", "url": "url"}},
            {"id": "other", "type": "api", "url": "https://other",
             "remote": "always", "fields": {"title": "title", "url": "url"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "portals.json"
            path.write_text(json.dumps({"portals": portals}), encoding="utf-8")
            selected = pf.get_portal("selected", path=path)

            called = []

            def opener(url):
                called.append(url)
                if "selected" in url:
                    return json.dumps([{"title": "SelectedOffer", "url": "u"}]).encode()
                if "other" in url:
                    return json.dumps([{"title": "OtherOffer", "url": "u2"}]).encode()
                raise OSError("unexpected url")

            offers, errors = pf.fetch_all(portals=[selected], opener=opener)

        self.assertEqual([o["title"] for o in offers], ["SelectedOffer"])
        self.assertNotIn("OtherOffer", [o["title"] for o in offers])
        self.assertTrue(called)
        self.assertTrue(all("selected" in u for u in called))
        self.assertFalse(any("other" in u for u in called))

    def test_unknown_portal_returns_one(self):
        with contextlib.redirect_stderr(io.StringIO()):
            rc = pf.main(["--portal", "no-such-portal"])
        self.assertEqual(rc, 1)

    def test_dotted_path_nested_fields(self):
        portal = {
            "id": "nested_api",
            "type": "api",
            "remote": "field",
            "remote_field": "attributes.remote",
            "fields": {
                "title": "attributes.title",
                "company": "attributes.company.name",
                "url": "links.public_url",
                "location": "attributes.country",
            }
        }
        raw_job = {
            "id": "123",
            "attributes": {
                "title": "Senior Python Engineer",
                "company": {"name": "Tech Corp"},
                "country": "Remote",
                "remote": True,
            },
            "links": {
                "public_url": "https://example.com/job/123"
            }
        }
        res = pf.normalize_job(raw_job, portal)
        self.assertIsNotNone(res)
        self.assertEqual(res["title"], "Senior Python Engineer")
        self.assertEqual(res["company"], "Tech Corp")
        self.assertEqual(res["url"], "https://example.com/job/123")
        self.assertEqual(res["location"], "Remote")
        self.assertTrue(res["remote"])

    def test_normalize_skills_strips_html_and_drops_prose(self):
        self.assertEqual(pf.normalize_skills("<p>Conocimientos de protocolos de comunicación en red</p>"), [])
        self.assertEqual(pf.normalize_skills("<ul><li>Python</li><li>Docker</li></ul>"), ["Python", "Docker"])
        self.assertEqual(pf.normalize_skills(["<p>Too long description paragraph from Get on Board feed</p>", "C++"]), ["C++"])


if __name__ == "__main__":
    unittest.main()
