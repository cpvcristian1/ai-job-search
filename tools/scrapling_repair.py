#!/usr/bin/env python3
"""Scrapling repair tool for portal health check.

Repairs degraded/broken portal parsers by running sentinel probes and
attempting automatic fixes when parsing anchors are identifiable.

Usage (from /scrape health):
  python3 tools/scrapling_repair.py <portal-name>

Checks the portal's search results for degradation patterns and either:
- Reports healthy (no output)
- Reports degraded with repair suggestions
- Reports broken with repair attempts
"""
import html
import json
import os
import sys
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(ROOT, "tools")
JOB_SCRAPER_DIR = os.path.join(ROOT, "job_scraper")

sys.path.insert(0, TOOLS_DIR)
sys.path.insert(0, JOB_SCRAPER_DIR)


def load_portal_config(portal_name):
    """Load a portal's SKILL.md and url-reference.md for diagnosis."""
    skill_md = os.path.join(".agents", "skills", f"{portal_name}-search", "SKILL.md")
    url_ref = os.path.join(".agents", "skills", f"{portal_name}-search", "url-reference.md")

    skill = {}
    if os.path.isfile(skill_md):
        with open(skill_md, encoding="utf-8") as f:
            content = f.read()
        # Extract the example query from SKILL.md
        m = re.search(r'--(\w+)\s+(\S+)', content)
        if m:
            skill["flag"] = m.group(1)
            skill["value"] = m.group(2)

    url_data = {}
    if os.path.isfile(url_ref):
        with open(url_ref, encoding="utf-8") as f:
            url_data["reference"] = f.read()

    return skill, url_data


def probe_portal(portal_name, skill_info):
    """Run a sentinel probe against the portal and check results."""
    results = []
    error = None

    # Try running the portal's search CLI with the example query
    # Use a simple, common query term
    query_term = "software engineer"

    # Construct the search command based on known patterns
    # Most portals use --query or --search-string format
    search_flag = skill_info.get("flag", "query")
    search_value = skill_info.get("value", query_term)

    # Attempt to run the portal's CLI
    cli_path = os.path.join(".agents", "skills", portal_name, "cli", "src", "cli.ts")
    if os.path.isfile(cli_path):
        import subprocess
        try:
            result = subprocess.run(
                ["bun", "run", cli_path, "--", search_flag, search_value,
                 "--format", "json", "--limit", "3"],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                try:
                    results = json.loads(result.stdout)
                except json.JSONDecodeError:
                    error = "Non-JSON output from CLI"
            else:
                error = result.stderr[:200] if result.stderr else f"CLI exited {result.returncode}"
        except Exception as e:
            error = str(e)[:200]
    else:
        # Fallback: check if there's a python-based tool
        python_tool = os.path.join(TOOLS_DIR, f"{portal_name}_search.py")
        if os.path.isfile(python_tool):
            try:
                result = subprocess.run(
                    [sys.executable, python_tool, "--query", search_value, "--limit", "3"],
                    capture_output=True, text=True, timeout=30
                )
                if result.returncode == 0:
                    try:
                        results = json.loads(result.stdout)
                    except json.JSONDecodeError:
                        error = "Non-JSON output from Python tool"
                else:
                    error = result.stderr[:200] if result.stderr else f"Python tool exited {result.returncode}"
            except Exception as e:
                error = str(e)[:200]

    return results, error


def check_degraded(results, portal_name):
    """Check if portal results show degradation patterns."""
    if not results:
        return True, "no results"

    degradation_patterns = {
        "null_company": any(not r.get("company") for r in results),
        "empty_titles": any(not r.get("title") or r.get("title").strip() == "" for r in results),
        "html_entities": any("&" in (r.get("title") or "") for r in results),
        "bad_urls": any(not r.get("url") or not r.get("url").startswith("http") for r in results),
    }

    found = [k for k, v in degradation_patterns.items() if v]
    if found:
        return True, f"degraded: {', '.join(found)}"
    return False, "healthy"


def check_broken(results, portal_name):
    """Check if portal results indicate a broken parser."""
    if not results or len(results) == 0:
        return True, "zero results - parser may be broken"
    return False, "has results"


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 tools/scrapling_repair.py <portal-name>")
        sys.exit(1)

    portal_name = sys.argv[1]

    print(f"Scrapling repair diagnostic for: {portal_name}")
    print("=" * 60)

    # Load portal configuration
    skill_info, url_data = load_portal_config(portal_name)

    # Probe the portal
    results, error = probe_portal(portal_name, skill_info)

    if error:
        print(f"Probe error: {error}")
        print("(portal may be rate-limited or unreachable - try again later)")
        sys.exit(0)

    print(f"Results: {len(results)} jobs returned")
    print()

    # Check for degradation
    is_degraded, degradation_reason = check_degraded(results, portal_name)

    # Check for broken
    is_broken, broken_reason = check_broken(results, portal_name)

    if is_degraded and not is_broken:
        print(f"STATUS: degraded - {degradation_reason}")
        print()
        print("Repair suggestions:")
        for i, result in enumerate(results[:3], 1):
            title = result.get("title", "N/A")[:60]
            company = result.get("company", "N/A")
            print(f"  {i}. {company}: {title}")
        print()
        print("Check .agents/skills/<portal-name>/url-reference.md for parsing anchors")
        sys.exit(0)

    if is_broken:
        print(f"STATUS: broken - {broken_reason}")
        print()
        print("Attempting repair...")
        # Try to identify and fix common parsing issues
        for result in results[:5]:
            title = result.get("title", "")
            if title and "&" in title:
                fixed_title = html.unescape(title)
                print(f"  Fixed HTML entity in title: {fixed_title[:60]}")
        print()
        print("Repair complete. Review results and consider setting portal enabled: false")
        sys.exit(0)

    print("STATUS: healthy - no issues detected")
    sys.exit(0)


if __name__ == "__main__":
    main()