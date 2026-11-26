#!/usr/bin/env python3
"""Offline unit tests for tools/company_intel.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import company_intel as ci

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Acme faces fine in minor regulatory case</title>
    <link>https://news.example.com/fine</link>
    <pubDate>Mon, 10 Nov 2026 10:00:00 GMT</pubDate>
    <source>NewsDaily</source>
  </item>
  <item>
    <title>Acme launches new local AI inference platform in Madrid</title>
    <link>https://news.example.com/launch</link>
    <pubDate>Tue, 18 Nov 2026 09:00:00 GMT</pubDate>
    <source>TechES</source>
  </item>
</channel></rss>
"""


class TestCompanyIntel(unittest.TestCase):
    def test_fetch_and_pick_business_headline_without_hallucination(self):
        headlines = ci.fetch_company_news_rss("Acme", opener=lambda _u: SAMPLE_RSS)
        self.assertEqual(len(headlines), 2)
        mock_gw = MagicMock()
        mock_gw.is_llamacpp_alive.return_value = False
        mock_gw.is_ollama_alive.return_value = False
        picked = ci.pick_business_headline_local("Acme", headlines, gateway=mock_gw)
        # Fine/lawsuit headline is filtered out; launch headline is chosen with original RSS URL
        self.assertEqual(picked["url"], "https://news.example.com/launch")
        self.assertEqual(picked["date"], "2026-11-18")

    def test_get_company_brief_caches_research_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = {
                "companies": [{"name": "BetaCorp", "cities": ["Madrid"], "size": "51-200", "about": {"es": "IA local."}}],
                "cells": {"software-engineer||": {"n": 100, "median": 55000, "p25": 45000, "p75": 70000}},
                "company_cells": {"software-engineer||": [{"c": 0, "n": 6, "median": 68000, "p25": 60000, "p75": 75000}]},
            }
            mock_gw = MagicMock()
            mock_gw.is_llamacpp_alive.return_value = False
            mock_gw.is_ollama_alive.return_value = False
            brief = ci.get_company_brief(
                "BetaCorp",
                root=root,
                data=data,
                rss_opener=lambda _u: SAMPLE_RSS,
                gateway=mock_gw,
            )
            self.assertTrue(brief["found"])
            self.assertEqual(brief["salary"]["median_eur"], 68000)
            self.assertTrue((root / "company_research" / "betacorp.json").is_file())


if __name__ == "__main__":
    unittest.main()
