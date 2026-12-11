#!/usr/bin/env python3
"""Stage web assets for the AutoJob mobile app (Capacitor bundle).

Copies only client-side web assets (index.html, mobile-config.js, assets)
into `mobile/www`. Never copies server code, credentials, or personal job data.
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOBILE_DIR = ROOT / "mobile"
WWW_DIR = MOBILE_DIR / "www"
DASHBOARD_DIR = ROOT / ".opencode" / "dashboard"


def bundle_mobile():
    print(f"Staging mobile assets to {WWW_DIR}...")
    if WWW_DIR.exists():
        shutil.rmtree(WWW_DIR)
    WWW_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Copy web dashboard interface & modular Easont / Journey / Map assets
    for fname in (
        "index.html",
        "classic.html",
        "mobile-config.js",
        "journey-machine.js",
        "easont-icons.js",
        "leaflet-map.js",
        "slides-app.js",
        "tokens-easont.css",
    ):
        src_file = DASHBOARD_DIR / fname
        if src_file.is_file():
            shutil.copy2(src_file, WWW_DIR / fname)

    vendor_src = DASHBOARD_DIR / "vendor"
    if vendor_src.is_dir():
        shutil.copytree(vendor_src, WWW_DIR / "vendor", ignore=shutil.ignore_patterns("*.map", ".DS_Store"))

    # 1b. Inject remote/static catalog bridge for offline/cloud fallback when no local PC server is configured
    bridge_src = MOBILE_DIR / "demo-bridge.js"
    if bridge_src.is_file():
        shutil.copy2(bridge_src, WWW_DIR / "demo-bridge.js")
        index_html = WWW_DIR / "index.html"
        if index_html.is_file():
            html = index_html.read_text(encoding="utf-8")
            if "demo-bridge.js" not in html:
                html = html.replace(
                    '<script src="mobile-config.js"></script>',
                    '<script src="demo-bridge.js"></script>\n  <script src="mobile-config.js"></script>',
                )
                index_html.write_text(html, encoding="utf-8")

    # 2. Copy mascot / branding assets and compact offline KBs (System Design)
    assets_src = ROOT / "assets"
    if assets_src.exists():
        assets_dst = WWW_DIR / "assets"
        shutil.copytree(assets_src, assets_dst, ignore=shutil.ignore_patterns("*.tmp", ".DS_Store"))

    for kb_name in ("system-design-kb.json", "leetcode-company-kb.json"):
        kb_src = ROOT / "data" / kb_name
        if kb_src.is_file():
            data_dst = WWW_DIR / "data"
            data_dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(kb_src, data_dst / kb_name)

    # 3. Security sanity check: forbidden files must NEVER be in mobile/www
    forbidden = ["server.py", "job_search_tracker.csv", ".env", "seen_jobs.json", "settings.json"]
    for root, _, files in os.walk(WWW_DIR):
        for f in files:
            if f in forbidden or f.endswith(".py"):
                raise RuntimeError(f"Security error: forbidden file staged in mobile bundle: {f}")

    print("Mobile bundle staged successfully in mobile/www.")


if __name__ == "__main__":
    bundle_mobile()
