#!/usr/bin/env python3
"""100% Local Model Context Protocol (MCP) Server over stdio for AutoJob (stdlib only).

Exposes 7 verified local tools to any MCP-compatible AI client (Antigravity,
Claude Desktop, Cursor, VS Code, Opencode) using JSON-RPC 2.0 over stdin/stdout:
  1. autojob_score_cv       - Deterministic 27-check ATS score & layout audit
  2. autojob_keyword_gap    - 2-tier exact + semantic keyword match/gap scanner
  3. autojob_refine_bullet  - Single-bullet diagnostics & local Ollama rewrite
  4. autojob_tailor_cv      - Anti-hallucination local CV tailoring + Typst PDF
  5. autojob_search_offers  - Search & geo-filter local offers (Map + Jurisdiction)
  6. autojob_company_intel  - Spain EUR salaries (Levels.fyi) & verified news brief
  7. autojob_interview_prep - Role-tailored STAR questions & answer evaluation

All tool stdout noise is redirected to stderr so stdout carries strictly valid
single-line JSON-RPC 2.0 frames.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import traceback
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
DASHBOARD_DIR = ROOT / ".opencode" / "dashboard"

for p in (str(TOOLS_DIR), str(DASHBOARD_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import bullet_refiner
import company_intel
import cv_scorer
import cv_tailor
import geo_offers
import interview_coach
import keyword_scanner
import offer_classify
import outreach_composer
import resume_schema
import spontaneous_engine

SERVER_NAME = "autojob-local"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "autojob_score_cv",
        "description": "Audit the candidate's canonical resume (or supplied resume JSON) with AutoJob's 27-check ATS rubric (Content, Format, Optimization, Best Practices) and optional PDF layout inspection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_title": {"type": "string", "description": "Optional target job title for title-presence check."},
                "job_description": {"type": "string", "description": "Optional target job description for keyword matching."},
                "explicit_skills": {"type": "array", "items": {"type": "string"}, "description": "Optional required skill tags."},
                "pdf_relpath": {"type": "string", "description": "Optional repo-relative PDF path (e.g. cv/main_example.pdf) to check for ATS PDF risks."},
                "resume": {"type": "object", "description": "Optional canonical resume JSON object (defaults to profile/master_resume.json)."},
            },
        },
    },
    {
        "name": "autojob_keyword_gap",
        "description": "Compare the candidate CV against a target job description/skills to produce En tu CV matches vs A reforzar gaps without hallucinations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job_title": {"type": "string", "description": "Job posting title."},
                "job_description": {"type": "string", "description": "Full job posting text."},
                "explicit_skills": {"type": "array", "items": {"type": "string"}},
                "resume_text": {"type": "string", "description": "Optional resume plaintext (defaults to master_resume.json ATS plaintext)."},
            },
            "required": ["job_title"],
        },
    },
    {
        "name": "autojob_refine_bullet",
        "description": "Diagnose a single CV bullet (verbs, pronouns, passive voice, fillers, metrics) and optionally rewrite it into 3 scored variants (impact, concise, keywords) using local Ollama without inventing numbers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bullet": {"type": "string", "description": "Resume bullet text to diagnose/improve."},
                "role": {"type": "string", "description": "Target role title."},
                "company": {"type": "string", "description": "Company context."},
                "language": {"type": "string", "enum": ["es", "en"], "default": "es"},
                "target_keywords": {"type": "array", "items": {"type": "string"}},
                "extra_context": {"type": "string"},
                "diagnose_only": {"type": "boolean", "default": False},
            },
            "required": ["bullet"],
        },
    },
    {
        "name": "autojob_tailor_cv",
        "description": "Tailor a CV to a target job posting using strictly verified candidate facts (100% local AI + GBNF) and compile to Typst PDF.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "job": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "company": {"type": "string"},
                        "description": {"type": "string"},
                        "location": {"type": "string"},
                        "skills": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["title", "company"],
                },
                "confirmed_skills": {"type": "array", "items": {"type": "string"}, "description": "Candidate-confirmed gap skills safe to include."},
                "forbidden_skills": {"type": "array", "items": {"type": "string"}, "description": "Skills the candidate does NOT possess (strictly blocked)."},
                "extra_context": {"type": "string"},
                "template_id": {"type": "string", "enum": ["modern", "standard", "compact_jake", "harvard"], "default": "modern"},
            },
            "required": ["job"],
        },
    },
    {
        "name": "autojob_search_offers",
        "description": "Search and filter AutoJob's locally cached job offers with geo-clustering, hiring jurisdiction, direct ATS flags, and CV keyword coverage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Free-text search over title, company, city, or skills."},
                "workplace": {"type": "string", "enum": ["", "remote", "hybrid", "onsite"]},
                "seniority": {"type": "string"},
                "skill": {"type": "string"},
                "hub_id": {"type": "string", "description": "Optional geo hub id (e.g. es-madrid, es-barcelona, es-remote, eu-emea)."},
                "only_remote": {"type": "boolean", "default": False},
                "only_direct_ats": {"type": "boolean", "default": False},
                "sort_by": {"type": "string", "enum": ["best_match", "newest_first"], "default": "best_match"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "autojob_company_intel",
        "description": "Fetch Spain EUR compensation benchmarks (median, P25, P75 from Levels.fyi / Spanish Top Tech) and recent verified business news for a company.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "Company name (e.g. Indra, Glovo, Cabify, Factorial)."},
                "role": {"type": "string", "default": "software-engineer"},
                "region": {"type": "string", "description": "Optional 2-letter Spanish autonomous community code (MD, CT, GA, AN, PV...)."},
            },
            "required": ["company"],
        },
    },
    {
        "name": "autojob_interview_prep",
        "description": "Generate 6 STAR interview questions tailored to the candidate CV + target job, or evaluate an answer for STAR completeness, keywords, filler words, WPM pace, and metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["generate", "evaluate"], "default": "generate"},
                "company": {"type": "string"},
                "role": {"type": "string"},
                "description": {"type": "string"},
                "skills": {"type": "array", "items": {"type": "string"}},
                "language": {"type": "string", "enum": ["es", "en"], "default": "es"},
                "use_ai": {"type": "boolean", "default": False},
                "save": {"type": "boolean", "default": False},
                "question": {"type": "string", "description": "Required when action='evaluate'."},
                "answer": {"type": "string", "description": "Candidate answer text when action='evaluate'."},
                "target_keywords": {"type": "array", "items": {"type": "string"}},
                "duration_seconds": {"type": "number"},
            },
        },
    },
    {
        "name": "autojob_spontaneous_campaign",
        "description": "Target Spain's hidden tech market by city + Haversine radius with 4 automatic exclusion layers (CV employers, contacted tracker companies, sectors, manual) and generate human-reviewed outreach drafts (.eml/mailto, never auto-sent).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["preview", "create"], "default": "preview"},
                "role_title": {"type": "string", "default": "AI Engineer"},
                "city": {"type": "string", "description": "Center city (e.g. Madrid, Barcelona, Vigo). Empty for all Spain."},
                "radius_km": {"type": "number", "default": 50},
                "sectors_excluded": {"type": "array", "items": {"type": "string"}},
                "manual_excluded": {"type": "array", "items": {"type": "string"}},
                "manual_included": {"type": "array", "items": {"type": "string"}},
                "language": {"type": "string", "enum": ["es", "en"], "default": "es"},
                "sample_limit": {"type": "integer", "default": 3},
                "use_ai": {"type": "boolean", "default": False},
            },
        },
    },
]


def _resolve_safe_root_path(relpath: str, base_root: Path) -> Path | None:
    rel = (relpath or "").strip()
    if not rel or ".." in rel or rel.startswith(("/", "\\")):
        return None
    full = (base_root / rel).resolve()
    try:
        full.relative_to(base_root.resolve())
    except ValueError:
        return None
    return full if full.is_file() else None


def _load_local_offers(base_root: Path, ats_text: str) -> list[dict[str, Any]]:
    candidates = (
        base_root / ".claude" / "skills" / "job-scraper" / "job_scraper" / "seen_jobs.json",
        base_root / "job_scraper" / "seen_jobs.json",
    )
    target = next((c for c in candidates if c.is_file()), None)
    if not target:
        return []
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    seen = doc.get("seen") if isinstance(doc, dict) else {}
    if not isinstance(seen, dict):
        return []

    out: list[dict[str, Any]] = []
    for key, e in list(seen.items())[:500]:
        if not isinstance(e, dict):
            continue
        desc = str(e.get("description") or e.get("snippet") or "")
        skills = [s for s in (e.get("skills") or []) if isinstance(s, str)]
        item = {
            "key": key,
            "title": e.get("title"),
            "company": e.get("company"),
            "url": e.get("url"),
            "fit": e.get("fit"),
            "portal": e.get("portal"),
            "first_seen": e.get("first_seen"),
            "location": e.get("location"),
            "remote": bool(e.get("remote")),
            "rank_score": e.get("rank_score"),
            "skills": skills,
            "salary": e.get("salary"),
            "seniority": e.get("seniority"),
            "workplace": e.get("workplace"),
            "regions": e.get("regions"),
        }
        cls = offer_classify.classify_offer(item, desc)
        if not item["seniority"]:
            item["seniority"] = cls.get("seniority")
        if not item["workplace"] or item["workplace"] == "unknown":
            item["workplace"] = cls.get("workplace")
        if not item["regions"]:
            item["regions"] = cls.get("regions")
        if not item["salary"]:
            item["salary"] = cls.get("salary")
        kw = keyword_scanner.scan_resume_against_job(
            ats_text,
            job_title=str(item.get("title") or ""),
            job_description=desc,
            explicit_skills=skills or None,
        )
        item["matched_skills"] = kw["matched_skills"][:5]
        item["gap_skills"] = kw["gap_skills"][:5]
        item["keyword_coverage_pct"] = kw["coverage_pct"]
        item["match_tier"] = kw["match_tier"]
        out.append(item)
    return out


def call_tool(name: str, arguments: dict[str, Any] | None = None, *, root: Path | None = None) -> dict[str, Any]:
    """Execute one named AutoJob MCP tool safely and return structured dict result."""
    args = arguments if isinstance(arguments, dict) else {}
    base_root = Path(root) if root else ROOT

    with contextlib.redirect_stdout(sys.stderr):
        if name == "autojob_score_cv":
            resume_obj = args.get("resume")
            target = resume_obj if isinstance(resume_obj, dict) else resume_schema.load_or_build_master_resume(base_root, persist=False)
            pdf_path = _resolve_safe_root_path(str(args.get("pdf_relpath") or ""), base_root)
            skills = [str(s).strip() for s in (args.get("explicit_skills") or []) if str(s).strip()] or None
            return cv_scorer.score_resume(
                target,
                job_title=str(args.get("job_title") or ""),
                job_description=str(args.get("job_description") or ""),
                explicit_skills=skills,
                pdf_path=pdf_path,
            )

        if name == "autojob_keyword_gap":
            res_text = args.get("resume_text")
            if not isinstance(res_text, str) or not res_text.strip():
                master = resume_schema.load_or_build_master_resume(base_root, persist=False)
                res_text = resume_schema.render_ats_plaintext(master)
            skills = [str(s).strip() for s in (args.get("explicit_skills") or []) if str(s).strip()] or None
            return keyword_scanner.scan_resume_against_job(
                res_text,
                job_title=str(args.get("job_title") or ""),
                job_description=str(args.get("job_description") or ""),
                explicit_skills=skills,
            )

        if name == "autojob_refine_bullet":
            bullet = str(args.get("bullet") or "").strip()
            lang = str(args.get("language") or "es").strip()
            if args.get("diagnose_only"):
                return {"ok": True, "diagnosis": bullet_refiner.diagnose_bullet(bullet, language=lang)}
            kws = [str(k).strip() for k in (args.get("target_keywords") or []) if str(k).strip()] or None
            return bullet_refiner.refine_bullet_local(
                bullet,
                role=str(args.get("role") or ""),
                company=str(args.get("company") or ""),
                language=lang,
                target_keywords=kws,
                extra_context=str(args.get("extra_context") or ""),
            )

        if name == "autojob_tailor_cv":
            job = args.get("job")
            if not isinstance(job, dict):
                raise ValueError("'job' object with title and company is required")
            conf = [str(s).strip() for s in (args.get("confirmed_skills") or []) if str(s).strip()] or None
            forb = [str(s).strip() for s in (args.get("forbidden_skills") or []) if str(s).strip()] or None
            return cv_tailor.tailor_cv(
                job,
                root=base_root,
                confirmed_skills=conf,
                forbidden_skills=forb,
                extra_context=str(args.get("extra_context") or ""),
                template_id=args.get("template_id"),
            )

        if name == "autojob_search_offers":
            master = resume_schema.load_or_build_master_resume(base_root, persist=False)
            ats_txt = resume_schema.render_ats_plaintext(master)
            raw_offers = _load_local_offers(base_root, ats_txt)
            payload = geo_offers.build_offers_map_payload(
                raw_offers,
                query=str(args.get("query") or ""),
                workplace=str(args.get("workplace") or ""),
                seniority=str(args.get("seniority") or ""),
                skill=str(args.get("skill") or ""),
                hub_id=str(args.get("hub_id") or ""),
                only_remote=bool(args.get("only_remote", False)),
                only_direct_ats=bool(args.get("only_direct_ats", False)),
                sort_by=str(args.get("sort_by") or "best_match"),
            )
            limit = max(1, min(100, int(args.get("limit") or 20)))
            return {
                "ok": True,
                "total_matching": payload["visible_offers_count"],
                "total_clusters": payload["total_clusters"],
                "top_clusters": payload["clusters"][:10],
                "offers": [
                    {
                        "key": o.get("key"),
                        "title": o.get("title"),
                        "company": o.get("company"),
                        "url": o.get("url"),
                        "hiring_jurisdiction": o.get("hiring_jurisdiction"),
                        "ats_provider": o.get("ats_provider"),
                        "is_direct_ats": o.get("is_direct_ats"),
                        "unified_match_pct": o.get("unified_match_pct"),
                        "matched_skills": o.get("matched_skills"),
                        "gap_skills": o.get("gap_skills"),
                        "salary": o.get("salary"),
                        "first_seen": o.get("first_seen"),
                    }
                    for o in payload["offers"][:limit]
                ],
            }

        if name == "autojob_company_intel":
            comp = str(args.get("company") or "").strip()
            if not comp:
                raise ValueError("'company' is required")
            return company_intel.get_company_brief(
                comp,
                role=str(args.get("role") or "software-engineer"),
                region=str(args.get("region") or ""),
                root=base_root,
            )

        if name == "autojob_interview_prep":
            action = str(args.get("action") or "generate").strip().lower()
            lang = str(args.get("language") or "es").strip()
            use_ai = bool(args.get("use_ai", False))
            if action == "evaluate":
                ans = str(args.get("answer") or "").strip()
                if not ans:
                    raise ValueError("'answer' is required when action='evaluate'")
                q_obj = {
                    "id": "q1",
                    "question": str(args.get("question") or ""),
                    "target_keywords": [str(k).strip() for k in (args.get("target_keywords") or []) if str(k).strip()],
                }
                dur = args.get("duration_seconds")
                return interview_coach.evaluate_answer(
                    q_obj,
                    ans,
                    duration_seconds=float(dur) if dur is not None else None,
                    language=lang,
                    use_ai=use_ai,
                )

            comp = str(args.get("company") or "").strip()
            role = str(args.get("role") or "AI Engineer").strip()
            desc = str(args.get("description") or "").strip()
            skills = [str(s).strip() for s in (args.get("skills") or []) if str(s).strip()]
            res = interview_coach.generate_interview_questions(
                {"company": comp, "title": role, "description": desc, "skills": skills},
                language=lang,
                root=base_root,
                use_ai=use_ai,
            )
            if args.get("save"):
                slug = interview_coach.slugify_session(comp, role)
                interview_coach.save_interview_session(
                    slug,
                    {
                        "slug": slug,
                        "company": comp,
                        "role": role,
                        "language": lang,
                        "from_ai": res.get("from_ai", False),
                        "questions": res.get("questions", []),
                        "attempts": [],
                    },
                    root=base_root,
                )
                res["slug"] = slug
            return res

        if name == "autojob_spontaneous_campaign":
            action = str(args.get("action") or "preview").strip().lower()
            role_title = str(args.get("role_title") or args.get("role") or "AI Engineer").strip()
            city = str(args.get("city") or "").strip()
            rad = float(args.get("radius_km") if args.get("radius_km") is not None else 50.0)
            lang = str(args.get("language") or "es").strip()
            secs = [str(s).strip() for s in (args.get("sectors_excluded") or []) if str(s).strip()]
            man_ex = [str(s).strip() for s in (args.get("manual_excluded") or []) if str(s).strip()]
            man_in = [str(s).strip() for s in (args.get("manual_included") or []) if str(s).strip()]
            sample_lim = max(1, min(10, int(args.get("sample_limit") or 3)))
            use_ai = bool(args.get("use_ai", False))
            if action == "create":
                camp = outreach_composer.create_campaign(
                    role_title=role_title,
                    city=city,
                    radius_km=rad,
                    language=lang,
                    sectors_excluded=secs,
                    manual_excluded=man_ex,
                    manual_included=man_in,
                    sample_limit=sample_lim,
                    use_ai=use_ai,
                    root=base_root,
                )
                return {"ok": True, "campaign": camp}

            targeted = spontaneous_engine.target_companies(
                city=city,
                radius_km=rad,
                role_title=role_title,
                sectors_excluded=secs,
                manual_excluded=man_ex,
                manual_included=man_in,
                language=lang,
                root=base_root,
            )
            if not targeted.get("ok"):
                return targeted
            master = resume_schema.load_or_build_master_resume(base_root, persist=False)
            samples = [
                outreach_composer.render_outreach_sample(
                    c,
                    role_title=role_title,
                    resume=master,
                    language=lang,
                    use_ai=use_ai,
                    root=base_root,
                )
                for c in (targeted.get("companies") or [])[:sample_lim]
            ]
            return {
                "ok": True,
                "query": targeted["query"],
                "aliases": targeted["aliases"],
                "market_highlights": targeted["market_highlights"],
                "exclusions_summary": targeted["exclusions_summary"],
                "sector_breakdown": targeted["sector_breakdown"],
                "top_companies": (targeted.get("companies") or [])[:15],
                "samples": samples,
            }

    raise KeyError(f"Unknown tool: {name}")


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(msg: dict[str, Any], *, root: Path | None = None) -> dict[str, Any] | None:
    """Process one parsed JSON-RPC 2.0 request object and return response dict (or None for notifications)."""
    if not isinstance(msg, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request")
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    # Notifications (no id) or initialized ack need no response
    if method == "notifications/initialized" or (req_id is None and str(method or "").startswith("notifications/")):
        return None

    if method == "initialize":
        client_proto = str(params.get("protocolVersion") or PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_proto if client_proto.startswith("2024-") or client_proto.startswith("2025-") else PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": TOOLS_SPEC},
        }

    if method == "tools/call":
        tname = str(params.get("name") or "").strip()
        targs = params.get("arguments")
        if not tname:
            return _jsonrpc_error(req_id, -32602, "Missing tool name")
        try:
            res = call_tool(tname, targs if isinstance(targs, dict) else {}, root=root)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}],
                    "structuredContent": res,
                    "isError": False,
                },
            }
        except KeyError as exc:
            return _jsonrpc_error(req_id, -32601, str(exc))
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None
    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


def run_stdio(*, root: Path | None = None) -> int:
    """Read newline-delimited JSON-RPC 2.0 messages from stdin and write responses to stdout."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            resp = handle_request(msg, root=root)
        except ValueError as exc:
            resp = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            resp = _jsonrpc_error(None, -32603, f"Internal error: {exc}")
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob 100% Local stdio MCP Server.")
    parser.add_argument("--self-check", action="store_true", help="Verify imports & tool catalog without entering stdio loop")
    args = parser.parse_args(argv)
    if args.self_check:
        print(json.dumps({"ok": True, "server": SERVER_NAME, "version": SERVER_VERSION, "tools": [t["name"] for t in TOOLS_SPEC]}))
        return 0
    return run_stdio()


if __name__ == "__main__":
    sys.exit(main())
