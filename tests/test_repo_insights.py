#!/usr/bin/env python3
"""Tests for Phase 1–4 improvements inspired by the 7 inspected job-search repos."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
DASHBOARD_DIR = ROOT / ".opencode" / "dashboard"
for p in (str(ROOT), str(TOOLS_DIR), str(DASHBOARD_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import ats_scan
import cv_tailor
import detect_reposts
import lifecycle
import offer_classify
import outreach_composer
import portal_fetch
import portal_sync
import resume_schema
import spontaneous_engine


def test_portal_fetch_normalizes_freehire_and_aidevboard_fields():
    fh_portal = {
        "id": "freehire",
        "fields": {
            "title": "title",
            "company": "company",
            "url": "apply_url",
            "location": "location",
            "posted_date": "posted_at",
            "skills": "skills",
        },
        "remote": "field",
        "remote_field": "work_mode",
        "remote_value": "remote",
    }
    fh_job = {
        "public_slug": "python-ai-eng-1",
        "title": "Python AI Engineer",
        "company": "Acme Open",
        "apply_url": "https://freehire.me/api/v1/go/python-ai-eng-1",
        "location": "",
        "cities": ["Madrid"],
        "work_mode": "remote",
        "posted_at": "2026-11-20T10:00:00Z",
        "skills": ["Python", "FastAPI"],
        "salary_min": 55000,
        "salary_max": 70000,
        "salary_currency": "EUR",
    }
    norm = portal_fetch.normalize_job(fh_job, fh_portal)
    assert norm["location"] == "Madrid"
    assert norm["remote"] is True
    assert norm["salary"] == {"min": 55000, "max": 70000, "currency": "EUR", "period": "year"}
    assert "apply_url" not in norm and norm["url"].startswith("https://freehire.me/")


def test_ats_scan_breezy_pinpoint_factorial_and_circuit_breaker(monkeypatch):
    def fake_fetch_json(url, timeout=30):
        if "breezy.hr" in url:
            return [{"name": "Backend Go", "url": "https://x.breezy.hr/p/1", "location": {"city": "Madrid", "is_remote": True}}], None
        if "pinpointhq.com" in url:
            return {"data": [{"id": "p1", "title": "ML Eng", "url": "https://x.pinpointhq.com/postings/1", "workplace_type": "remote"}]}, None
        if "factorialhr.com" in url:
            return [{"id": 9, "title": "Product Eng", "city": "Barcelona", "workplace_type": "remote"}], None
        return None, "timed out"

    monkeypatch.setattr(ats_scan, "fetch_json", fake_fetch_json)
    b_jobs, b_err = ats_scan.scan_board({"company": "B1", "token": "demo", "provider": "breezy"})
    p_jobs, p_err = ats_scan.scan_board({"company": "P1", "token": "demo", "provider": "pinpoint"})
    f_jobs, f_err = ats_scan.scan_board({"company": "F1", "token": "demo", "provider": "factorial"})
    assert b_err is None and b_jobs[0]["source"] == "breezy" and "(remote)" in b_jobs[0]["location"]
    assert p_err is None and p_jobs[0]["source"] == "pinpoint"
    assert f_err is None and f_jobs[0]["source"] == "factorial"

    # Circuit breaker stops scanning remaining boards of a failing provider after threshold
    failing_boards = [{"company": f"FailCo{i}", "token": f"fail{i}", "provider": "greenhouse"} for i in range(10)]
    jobs, failures = ats_scan.scan_all(failing_boards, delay=0, circuit_breaker_threshold=3)
    assert jobs == []
    assert len(failures) == 4  # 3 failures + 1 circuit breaker open summary
    assert "circuit breaker open" in failures[-1]["error"]


def test_portal_sync_prunes_stale_and_logs_trends(tmp_path):
    seen_file = tmp_path / "job_scraper" / "seen_jobs.json"
    seen_file.parent.mkdir(parents=True, exist_ok=True)
    old_date = (date.today() - timedelta(days=45)).isoformat()
    recent_date = date.today().isoformat()
    seen_file.write_text(json.dumps({
        "seen": {
            "stale-new": {"title": "Old Role", "status": "new", "last_seen": old_date, "portal": "remoteok"},
            "stale-applied": {"title": "Applied Role", "status": "applied", "last_seen": old_date, "portal": "remoteok"},
            "fresh-new": {"title": "Fresh Role", "status": "new", "last_seen": recent_date, "portal": "remotive"},
        }
    }), encoding="utf-8")

    res = portal_sync.sync_all_portals(
        root=tmp_path,
        portals=[],
        prune_stale_days=30,
    )
    assert res["pruned_stale"] == 1
    saved = json.loads(seen_file.read_text(encoding="utf-8"))["seen"]
    assert "stale-new" not in saved
    assert "stale-applied" in saved
    assert "fresh-new" in saved
    trends = tmp_path / "job_scraper" / "trends_daily.jsonl"
    assert trends.is_file() and "pruned_stale" in trends.read_text(encoding="utf-8")


def test_ghost_signal_recruiter_and_dealbreakers():
    today = date(2026, 11, 26)
    g_high = detect_reposts.evaluate_ghost_signal(
        {"posted_date": "2026-10-01"},
        occurrences=3,
        today=today,
    )
    assert g_high["level"] == "high"
    assert "Republicada 3 veces" in g_high["evidence"]

    assert offer_classify.is_recruiter_company("Michael Page Spain") is True
    assert offer_classify.is_recruiter_company("Cabify") is False

    viols = offer_classify.evaluate_dealbreakers(
        {
            "company": "Michael Page",
            "workplace": "onsite",
            "remote": False,
            "salary": {"min": 35000, "max": 38000, "currency": "EUR"},
            "is_recruiter": True,
        },
        {
            "min_salary_eur": 45000,
            "no_onsite": True,
            "blocked_companies": ["Michael Page"],
            "hide_recruiters": True,
        },
    )
    assert len(viols) == 4


def test_experience_bank_stories_undo_mask_and_pitch(tmp_path):
    stories = [{
        "id": "story-1",
        "title": "Optimización caché de ofertas",
        "challenge": "Latencia alta en arranque",
        "action": "Implementé índice determinista SHA1",
        "metric": "De 14 s a 90 ms",
        "skills": ["Python"],
    }]
    saved = resume_schema.add_or_update_stories(stories, root=tmp_path)
    assert len(saved) == 1 and saved[0]["source"] == "user"

    # Mutate master resume and test 1-step undo
    master = resume_schema.load_or_build_master_resume(tmp_path, persist=False)
    master["contact"] = {"name": "Ana Demo", "email": "ana@example.com", "phone": "+34 600 111 222", "location": "Madrid"}
    resume_schema.save_master_resume(master, root=tmp_path)
    resume_schema.snapshot_master_resume(tmp_path)
    master_mut = dict(master, summary="MODIFIED SUMMARY")
    resume_schema.save_master_resume(master_mut, root=tmp_path)
    restored = resume_schema.restore_previous_master_resume(tmp_path)
    assert restored and restored["summary"] != "MODIFIED SUMMARY"

    # mask_contact drops phone before rendering Typst
    rend = cv_tailor.compile_and_verify_resume(master, template_id="modern", mask_contact=True, root=tmp_path)
    assert rend["mask_contact"] is True
    typ_content = (tmp_path / rend["typ_relpath"]).read_text(encoding="utf-8")
    assert "+34 600 111 222" not in typ_content

    # Evidence audit flags hallucinated percentages not in verified corpus
    tailored_bad = {
        "profile_summary": "Ingeniero con 99% de reducción inventada.",
        "highlighted_skills": ["Python", "Kubernetes"],
        "experience_bullets": [{"role_index": 0, "bullets": ["Ahorré 450% de costes usando Kubernetes."]}],
    }
    audit = cv_tailor.audit_tailored_evidence(
        tailored_bad,
        verified_text="Ana Demo Python De 14 s a 90 ms",
        forbidden_skills=["Kubernetes"],
    )
    assert audit["passed"] is False
    assert "Kubernetes" in audit["rejected_skills"]
    assert tailored_bad["experience_bullets"][0]["bullets"] == []

    # Proof-of-Work pitch uses verified story
    pitch = outreach_composer.build_proof_of_work_pitch(
        {"company": "Cabify", "title": "Python Engineer", "skills": ["Python"]},
        resume={"stories": saved, "contact": {"name": "Ana Demo"}, "skills": []},
        language="es",
        use_ai=False,
    )
    assert pitch["ok"] and pitch["source"] == "story" and "De 14 s a 90 ms" in pitch["pitch"]


def test_lifecycle_snapshots_and_open_source_spontaneous(tmp_path):
    snap_path = lifecycle.save_application_snapshot(
        "Tailscale",
        "Software Engineer",
        {"title": "Software Engineer", "url": "https://tailscale.com/careers/1", "location": "Remoto"},
        root=tmp_path,
    )
    assert snap_path is not None and snap_path.is_file()
    loaded = lifecycle.load_application_snapshots(root=tmp_path)
    assert len(loaded) == 1 and loaded[0]["company"] == "Tailscale"

    res = spontaneous_engine.target_companies(
        city="Remoto",
        radius_km=0,
        role_title="Software Engineer",
        data={"companies": [], "company_cells": {}},
        root=tmp_path,
    )
    names = {c["name"] for c in res["companies"]}
    assert "Airbyte" in names and "Supabase" in names
