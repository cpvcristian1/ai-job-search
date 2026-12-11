#!/usr/bin/env python3
"""Local dashboard for ai-job-search: run opencode workflows from the browser.

stdlib only. No dependencies. Listens on 127.0.0.1 only.

Usage:
    python .opencode/dashboard/server.py [--port 8931] [--no-browser]
"""
import base64
import csv
from datetime import date, datetime, timezone
import hashlib
import hmac
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS_DIR)

from upload_cv import save_cv, validate_cv_upload
import ats_scan
import bullet_refiner
import check_posting_live
import company_intel
import contact_verifier
import cv_profile_parser
import yc_directory_sync
import cv_scorer
import cv_tailor
import detect_reposts
import email_permutator
import feedback_ranker
import flashcards_engine
import form_inspector
import geo_offers
import hiring_manager_finder
import interview_coach
import keyword_scanner
import lifecycle as lc
import linkedin_intake
import llm_gateway as lg
import notifications
import offer_classify
import outreach_composer
import autofill_profile_exporter
import leetcode_kb
import portfolio_builder
import system_design_kb
import portal_fetch
import portal_sync
import profile_writer
from profile_skills import load_profile_skills
import resume_schema
import saved_searches
import spain_salary_sync
import spontaneous_engine
import telegram_notify
import vector_engine as ve

JOBS_DIR = os.path.join(HERE, "jobs")
os.makedirs(JOBS_DIR, exist_ok=True)

COMMANDS = ("scrape", "rank", "apply", "html-report", "patterns", "scan", "setup",
            "contacto", "calibrate", "titles", "batch",
            "interview-plan", "interview-practice", "interview-debrief", "interview-redflag")
REPORT_PATH = os.path.join(ROOT, "reports", "application-dashboard.html")
SETTINGS_PATH = os.path.join(HERE, "settings.json")

SKILL_COMMANDS = {
    "scrape": "Use the skill tool to load the `scrape` skill (job-scraper) and run "
              "its full workflow end-to-end, including writing new postings to "
              "job_scraper/seen_jobs.json.",
}


def opencode_bin():
    # Prefer the real exe: the PATH wrapper (opencode.cmd) truncates long
    # command lines at cmd.exe's 8191-char limit.
    cand = os.path.expanduser("~/.opencode/bin/opencode.exe")
    if os.path.exists(cand):
        return cand
    found = shutil.which("opencode")
    if found:
        return found
    return "opencode"


# ---------------------------------------------------------------- jobs state

jobs_lock = threading.Lock()
jobs = {}


def save_meta(meta):
    path = os.path.join(JOBS_DIR, meta["id"] + ".json")
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".meta.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise
    except OSError as e:
        print("save_meta: %s" % e, file=sys.stderr)


def load_jobs():
    try:
        names = os.listdir(JOBS_DIR)
    except OSError:
        return
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(JOBS_DIR, name), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        if meta.get("status") == "running":
            meta["status"] = "interrupted"
            save_meta(meta)
        jobs[meta["id"]] = meta


def log_path(jid):
    return os.path.join(JOBS_DIR, jid + ".log")


def spawn(argv, meta, message):
    """Run opencode headless with `message` on stdin, stream NDJSON into the log."""
    path = log_path(meta["id"])
    proc = subprocess.Popen(
        argv, cwd=ROOT, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        proc.stdin.write(message.encode("utf-8"))
    except OSError:
        pass
    finally:
        proc.stdin.close()
    with jobs_lock:
        meta["status"] = "running"
        meta["pid"] = proc.pid
        save_meta(meta)

    def pump():
        sid = meta.get("session_id")
        try:
            with open(path, "ab") as f:
                for raw in proc.stdout:
                    f.write(raw)
                    f.flush()
                    if sid is None:
                        try:
                            ev = json.loads(raw.decode("utf-8", "replace"))
                        except ValueError:
                            ev = None
                        if isinstance(ev, dict) and ev.get("sessionID"):
                            sid = ev["sessionID"]
                            with jobs_lock:
                                meta["session_id"] = sid
                                save_meta(meta)
        finally:
            rc = proc.wait()
            if proc.stdout:
                proc.stdout.close()
            with jobs_lock:
                meta["status"] = "done" if rc == 0 else "error"
                meta["returncode"] = rc
                meta["ended"] = time.time()
                meta.pop("pid", None)
                save_meta(meta)

    threading.Thread(target=pump, daemon=True).start()


ALLOWED_LEVELS = ("nativo", "a1", "a2", "b1", "b2", "c1", "c2",
                  "profesional")
ALLOWED_MODES = ("remoto", "híbrido", "hibrido", "presencial", "cualquiera")


def _replace_marker_block(text, marker, block):
    pattern = re.compile(
        r"<!-- %s -->.*?<!-- /%s -->" % (marker, marker), re.S)
    if pattern.search(text):
        return pattern.sub(block.strip(), text)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + "\n" + block.strip() + "\n"


def write_profile_updates(base_dir, languages, work_mode, location, notes):
    """Persist wizard data into the profile files (idempotent).

    languages: [{lang, level}] with level in ALLOWED_LEVELS (case-insensitive).
    work_mode: one of ALLOWED_MODES. Raises ValueError on closed-vocab breach.
    """
    langs = []
    for entry in languages or []:
        lang = (entry.get("lang") or "").strip()
        level = (entry.get("level") or "").strip()
        if not lang:
            continue
        if level.casefold() not in ALLOWED_LEVELS:
            raise ValueError("Nivel de idioma no válido: %r." % level)
        langs.append((lang, level))
    mode = (work_mode or "cualquiera").strip()
    if mode.casefold() not in ALLOWED_MODES:
        raise ValueError("Modo de trabajo no válido: %r." % work_mode)

    rows = "\n".join("| %s | %s |" % kv for kv in langs)
    lang_block = ("<!-- DASHBOARD-LANGUAGES -->\n| Language | Level |\n"
                  "|----------|-------|\n" + rows +
                  "\n<!-- /DASHBOARD-LANGUAGES -->")
    for rel in ("CLAUDE.md",
                os.path.join(".claude", "skills", "job-application-assistant",
                             "01-candidate-profile.md")):
        path = os.path.join(base_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        current = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                current = f.read()
        content = _replace_marker_block(current, "DASHBOARD-LANGUAGES",
                                       lang_block)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".lang.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise

    search_block = ("<!-- DASHBOARD-SEARCH -->\n- Modo: %s\n- Ubicación: %s\n"
                    "- Notas: %s\n<!-- /DASHBOARD-SEARCH -->"
                    % (mode, (location or "").strip(), (notes or "").strip()))
    qpath = os.path.join(base_dir, ".claude", "skills", "job-scraper",
                         "search-queries.md")
    os.makedirs(os.path.dirname(qpath), exist_ok=True)
    qcurrent = ""
    if os.path.exists(qpath):
        with open(qpath, encoding="utf-8") as f:
            qcurrent = f.read()
    content = _replace_marker_block(qcurrent, "DASHBOARD-SEARCH",
                                   search_block)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(qpath), prefix=".search.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, qpath)
    except BaseException:
        os.unlink(tmp)
        raise


def read_settings():
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_settings(data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(SETTINGS_PATH), prefix=".settings.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, SETTINGS_PATH)
    except BaseException:
        os.unlink(tmp)
        raise


def run_capture(argv, timeout=60):
    try:
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")


def list_models():
    text = run_capture([opencode_bin(), "models"])
    models = []
    for line in text.splitlines():
        line = line.strip()
        if "/" in line and not line.startswith(("http", "Usage", "Commands")) and " " not in line:
            models.append(line)
    # Include the project's configured model even when it is not in models.dev's
    # list (for example a private/local provider or a newly released model).
    try:
        with open(os.path.join(ROOT, "opencode.json"), encoding="utf-8") as f:
            configured = json.load(f).get("model")
        if configured and configured not in models:
            models.insert(0, configured)
    except (OSError, ValueError, TypeError):
        pass
    return models


def list_providers():
    text = run_capture([opencode_bin(), "providers", "list"])
    # The CLI uses ANSI colors; strip them before returning diagnostics to UI.
    clean = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).strip()
    return {"raw": clean}


def open_provider_login():
    argv = [opencode_bin(), "providers", "login"]
    if os.name == "nt":
        subprocess.Popen(argv, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen(argv, cwd=ROOT, start_new_session=True)


def build_message(command, args_text):
    """`opencode run` does not expand /commands, so materialize the prompt here."""
    if command in SKILL_COMMANDS:
        msg = SKILL_COMMANDS[command]
        if args_text:
            msg += " Focus: " + args_text
        return msg
    path = os.path.join(ROOT, ".claude", "commands", command + ".md")
    if not os.path.exists(path):
        raise OSError("canonical command spec missing: " + path)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.S)
    text = text.replace("$ARGUMENTS", args_text)
    return text.strip()


def handle_upload(body, base_dir):
    """Validate-then-save upload pipeline. Returns {"saved", "job"}.

    Raises ValueError/FileExistsError (→ 400) or OSError (→ 500, e.g.
    missing setup spec in launch_job). Nothing is written unless every
    validation passes.
    """
    languages = body.get("languages") or []
    mode = (body.get("workMode") or "cualquiera").strip()
    for entry in languages:
        level = ((entry or {}).get("level") or "").strip()
        if level.casefold() not in ALLOWED_LEVELS:
            raise ValueError("Nivel de idioma no válido: %r." % level)
    if mode.casefold() not in ALLOWED_MODES:
        raise ValueError("Modo de trabajo no válido: %r." % mode)
    safe, raw = validate_cv_upload(
        body.get("filename") or "cv.pdf", body.get("data_b64") or "")
    saved = save_cv(safe, raw, os.path.join(base_dir, "documents", "cv"),
                    overwrite=bool(body.get("overwrite")))
    write_profile_updates(base_dir, languages, mode,
                          body.get("location") or "", body.get("notes") or "")

    profile_updated = False
    gate = None
    setup_required = False
    install_guide = {}
    try:
        parsed = cv_profile_parser.extract_profile_from_pdf(
            Path(saved),
            languages=languages,
            work_mode=mode,
            location=body.get("location") or "",
            notes=body.get("notes") or "",
        )
        setup_required = bool(parsed.get("setup_required"))
        install_guide = parsed.get("install_guide") or {}
        prof = parsed.get("profile") or {}
        claude_md = Path(base_dir) / "CLAUDE.md"
        skill_md = Path(base_dir) / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
        if (prof.get("name") or prof.get("email")) and claude_md.is_file() and "### Identity" in claude_md.read_text(encoding="utf-8"):
            wr = profile_writer.write_profile(prof, claude_path=claude_md, skill_path=skill_md)
            profile_updated = True
            gate = wr.get("gate")
            try:
                base_master = resume_schema.load_or_build_master_resume(Path(base_dir), persist=False)
                merged_master = resume_schema.merge_parsed_pdf_into_resume(base_master, prof)
                resume_schema.save_master_resume(merged_master, root=Path(base_dir))
                _OFFERS_CACHE["key"] = None
            except Exception:
                pass
    except Exception:
        pass

    job_meta = None
    if not body.get("local_only"):
        job_meta = public_meta(launch_job("setup", ""))

    return {
        "saved": os.path.relpath(saved, base_dir),
        "job": job_meta,
        "profile_updated": profile_updated,
        "gate": gate,
        "setup_required": setup_required,
        "install_guide": install_guide,
    }


def saved_list(base_dir):
    return {"searches": saved_searches.list_searches(base_dir)}


def saved_post(body, base_dir):
    search = saved_searches.save_search(base_dir, body.get("name") or "",
                                        body.get("query") or "")
    return {"search": search}


def saved_delete(body, base_dir):
    return {"deleted": saved_searches.delete_search(base_dir,
                                                    body.get("id") or "")}


def saved_toggle(body, base_dir):
    return {"ok": saved_searches.set_enabled(base_dir, body.get("id") or "",
                                             bool(body.get("enabled")))}


_TAG_BREAK_RE = re.compile(r"(?:<br\s*/?>|</(?:p|div|li|h[1-6]|tr)>)", re.IGNORECASE)
_TAG_LI_RE = re.compile(r"<li[^>]*>", re.IGNORECASE)
_TAG_ANY_RE = re.compile(r"<[^>]+>")
_NOISE_HTML_RE = re.compile(
    r"<(?:script|style|noscript|svg|nav|header|footer)[^>]*>.*?</(?:script|style|noscript|svg|nav|header|footer)>",
    re.IGNORECASE | re.DOTALL,
)
_JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_META_DESC_RE = re.compile(
    r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_DESCRIBE_FETCH_CACHE = {}


def _fmt_eur_thousands(val):
    try:
        n = int(round(float(val)))
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    return f"{n:,}".replace(",", ".")


def _format_salary(val):
    """Normalize string or dict salary payloads into readable human text."""
    if val is None:
        return ""
    if isinstance(val, str):
        s = val.strip()
        if not s or (s.startswith("{") and s.endswith("}")):
            return ""
        return s
    if isinstance(val, (int, float)):
        f = _fmt_eur_thousands(val)
        return f"{f} €" if f else ""
    if not isinstance(val, dict):
        return ""

    cur_raw = str(val.get("currency") or "EUR").strip().upper()
    sym = "€" if cur_raw in ("EUR", "€", "") else cur_raw
    p25 = _fmt_eur_thousands(val.get("p25_eur"))
    p75 = _fmt_eur_thousands(val.get("p75_eur"))
    med = _fmt_eur_thousands(val.get("median_eur") or val.get("median"))
    if p25 and p75:
        base = f"{p25} - {p75} €/año"
        return f"{base} (mediana {med} €)" if med else base
    if med:
        return f"~{med} €/año"

    smin = _fmt_eur_thousands(val.get("min") or val.get("salary_min"))
    smax = _fmt_eur_thousands(val.get("max") or val.get("salary_max"))
    if smin and smax:
        return f"{smin} - {smax} {sym}"
    if smin:
        return f"Desde {smin} {sym}"
    if smax:
        return f"Hasta {smax} {sym}"
    return ""


def _is_public_job_url(raw_url):
    try:
        parsed = urlparse(str(raw_url or "").strip())
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "::1") or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    except ValueError:
        if host.startswith(("127.", "10.", "192.168.", "169.254.")):
            return False
    return True


def _find_jobposting_desc(node):
    if isinstance(node, list):
        for item in node:
            found = _find_jobposting_desc(item)
            if found:
                return found
        return ""
    if not isinstance(node, dict):
        return ""
    tp = node.get("@type")
    is_job = (tp == "JobPosting") or (isinstance(tp, list) and "JobPosting" in tp)
    if is_job and node.get("description"):
        return str(node.get("description") or "")
    if "@graph" in node:
        return _find_jobposting_desc(node["@graph"])
    return ""


def _fetch_remote_job_description(url, timeout=4.0):
    url_str = str(url or "").strip()
    if url_str in _DESCRIBE_FETCH_CACHE:
        return _DESCRIBE_FETCH_CACHE[url_str]
    if not _is_public_job_url(url_str):
        return ""
    desc = ""
    try:
        req = urllib.request.Request(
            url_str,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; AutoJob/1.0)",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "html" not in ctype and "json" not in ctype and "text" not in ctype:
                return ""
            raw = resp.read(512 * 1024).decode("utf-8", "replace")
        for block in _JSONLD_RE.findall(raw):
            try:
                parsed = json.loads(block.strip())
                jp_desc = _find_jobposting_desc(parsed)
                if jp_desc:
                    desc = _clean_description_text(jp_desc)
                    break
            except Exception:
                continue
        if not desc:
            m_art = re.search(r"<(?:article|main)\b[^>]*>(.*?)</(?:article|main)>", raw, re.IGNORECASE | re.DOTALL)
            fragment = m_art.group(1) if m_art else raw
            cleaned_html = _NOISE_HTML_RE.sub(" ", fragment)
            candidate = _clean_description_text(cleaned_html)
            if len(candidate) >= 120:
                desc = candidate
        if not desc:
            m_meta = _META_DESC_RE.search(raw)
            if m_meta:
                desc = _clean_description_text(m_meta.group(1))
    except Exception:
        desc = ""
    if len(_DESCRIBE_FETCH_CACHE) > 200:
        _DESCRIBE_FETCH_CACHE.clear()
    _DESCRIBE_FETCH_CACHE[url_str] = desc
    return desc


def _clean_description_text(raw, max_chars=8000):
    """Strip HTML markup and normalize whitespace for readable mobile display."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = html.unescape(html.unescape(text))
    text = _TAG_LI_RE.sub("\n- ", text)
    text = _TAG_BREAK_RE.sub("\n", text)
    text = _TAG_ANY_RE.sub("", text)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln)
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def _favorites_path(base_dir):
    return os.path.join(base_dir, "job_scraper", "favorites.json")


def _favorite_key(offer):
    if isinstance(offer, str):
        return offer.strip()
    if not isinstance(offer, dict):
        return ""
    return str(offer.get("key") or offer.get("url") or "").strip()


def read_favorites(base_dir):
    path = _favorites_path(base_dir)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("favorites") if isinstance(data, dict) else data
        return [x for x in (items or []) if isinstance(x, dict) and _favorite_key(x)]
    except (OSError, ValueError, TypeError):
        return []


def write_favorites(base_dir, items):
    path = _favorites_path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    payload = {"favorites": items}
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def toggle_favorite(base_dir, payload):
    body = payload if isinstance(payload, dict) else {}
    offer = body.get("offer") if isinstance(body.get("offer"), dict) else body
    key = str(body.get("key") or _favorite_key(offer)).strip()
    if not key:
        raise ValueError("key or offer is required")

    items = read_favorites(base_dir)
    remaining = [x for x in items if _favorite_key(x) != key]
    if len(remaining) != len(items):
        write_favorites(base_dir, remaining)
        return {
            "ok": True,
            "favorited": False,
            "key": key,
            "favorites": remaining,
            "keys": [_favorite_key(x) for x in remaining],
        }

    src = dict(offer) if isinstance(offer, dict) else {}
    if not src.get("description") or not src.get("title"):
        try:
            for cand in read_offers() or []:
                if _favorite_key(cand) == key or (src.get("url") and cand.get("url") == src.get("url")):
                    merged = dict(cand)
                    merged.update({k: v for k, v in src.items() if v})
                    src = merged
                    break
        except Exception:
            pass

    clean_desc = _clean_description_text(src.get("description") or "", max_chars=2400)
    entry = {
        "key": key,
        "title": str(src.get("title") or "Oferta"),
        "company": str(src.get("company") or "Empresa"),
        "location": str(src.get("location") or ""),
        "hiring_jurisdiction": str(src.get("hiring_jurisdiction") or src.get("location") or ""),
        "remote": bool(src.get("remote")),
        "salary": _format_salary(src.get("salary")),
        "url": str(src.get("url") or ""),
        "portal": str(src.get("portal") or ""),
        "date": str(src.get("date") or src.get("first_seen") or ""),
        "unified_match_pct": src.get("unified_match_pct") or src.get("rank_score") or 75,
        "skills": list(src.get("skills") or [])[:12],
        "description": clean_desc,
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    updated = [entry] + remaining
    write_favorites(base_dir, updated)
    return {
        "ok": True,
        "favorited": True,
        "key": key,
        "favorites": updated,
        "keys": [_favorite_key(x) for x in updated],
    }


def check_favorite_links(base_dir, checker=None):
    """Verify whether saved favorite URLs are still live, closed, or unreachable."""
    import concurrent.futures
    items = read_favorites(base_dir)
    if not items:
        return {"ok": True, "checked": 0, "live": 0, "closed": 0, "unreachable": 0, "favorites": []}

    check_fn = checker or check_posting_live.check
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _one(idx_item):
        idx, it = idx_item
        url = str(it.get("url") or "").strip()
        if not url or not url.startswith(("http://", "https://")):
            return idx, "unreachable", "Sin URL"
        try:
            res = check_fn(url, expected_title=it.get("title"))
            verdict = str((res or {}).get("verdict") or "unreachable")
            if verdict not in ("live", "closed", "unreachable"):
                verdict = "unreachable"
            return idx, verdict, str((res or {}).get("reason") or "")
        except Exception:
            return idx, "unreachable", "No confirmado"

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
        for idx, verdict, reason in pool.map(_one, enumerate(items)):
            items[idx]["link_status"] = verdict
            items[idx]["link_reason"] = reason[:120]
            items[idx]["checked_at"] = now_iso

    write_favorites(base_dir, items)
    return {
        "ok": True,
        "checked": len(items),
        "live": sum(1 for x in items if x.get("link_status") == "live"),
        "closed": sum(1 for x in items if x.get("link_status") == "closed"),
        "unreachable": sum(1 for x in items if x.get("link_status") == "unreachable"),
        "favorites": items,
    }


def prune_closed_favorites(base_dir):
    """Remove only favorites confirmed as closed (HTTP 404/410 or closed marker)."""
    items = read_favorites(base_dir)
    kept = [x for x in items if x.get("link_status") != "closed"]
    removed = len(items) - len(kept)
    if removed:
        write_favorites(base_dir, kept)
    return {
        "ok": True,
        "removed": removed,
        "favorites": kept,
        "keys": [_favorite_key(x) for x in kept],
    }


def set_favorite_priority(base_dir, key, priority):
    """Set 1..5 priority on a saved favorite item by key and return updated list."""
    k = str(key or "").strip()
    if not k:
        raise ValueError("key es obligatorio")
    try:
        prio = int(priority)
    except (TypeError, ValueError):
        raise ValueError("priority debe ser un entero entre 1 y 5")
    prio = max(1, min(5, prio))
    items = read_favorites(base_dir)
    found = False
    for it in items:
        if _favorite_key(it) == k:
            it["priority"] = prio
            found = True
            break
    if not found:
        raise ValueError("favorito no encontrado")
    items.sort(key=lambda x: (-int(x.get("priority") or 3), str(x.get("saved_at") or "")), reverse=False)
    write_favorites(base_dir, items)
    return {
        "ok": True,
        "key": k,
        "priority": prio,
        "favorites": items,
        "keys": [_favorite_key(x) for x in items],
    }


def build_pipeline_summary(base_dir):
    """Aggregate candidate funnel metrics and today's recommended actions."""
    base = Path(base_dir)
    favs = read_favorites(base_dir)
    tracker_path = base / "job_search_tracker.csv"
    rows = []
    if tracker_path.is_file():
        try:
            with open(tracker_path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except (OSError, csv.Error):
            rows = []

    counts = {"favorites": len(favs), "applied": 0, "interview": 0, "offer": 0, "hired": 0, "rejected": 0}
    applied_companies = set()
    followup_candidates = []
    today = date.today()

    for r in rows:
        comp = str(r.get("company") or "").strip()
        role = str(r.get("role") or "").strip()
        raw_st = str(r.get("status") or "").strip()
        norm_st = lc.normalize_status(raw_st) or raw_st.lower()
        if norm_st in counts:
            counts[norm_st] += 1
        elif norm_st == "drafted":
            pass
        if comp:
            applied_companies.add(notifications.normalize_company(comp) or comp.lower())
        if norm_st == "applied" and comp:
            dt_str = str(r.get("date") or "").strip()
            days_waiting = None
            if dt_str:
                try:
                    days_waiting = (today - date.fromisoformat(dt_str[:10])).days
                except ValueError:
                    days_waiting = None
            if days_waiting is not None and days_waiting >= 7:
                followup_candidates.append({
                    "type": "followup",
                    "company": comp,
                    "role": role,
                    "days": days_waiting,
                    "label": f"Seguimiento a {comp} ({days_waiting} d sin respuesta)",
                })

    pending_favs = []
    for fav in favs:
        comp = str(fav.get("company") or "").strip()
        nc = notifications.normalize_company(comp) or comp.lower()
        if nc and nc not in applied_companies:
            pending_favs.append({
                "type": "apply_favorite",
                "key": _favorite_key(fav),
                "company": comp,
                "role": str(fav.get("title") or "Oferta"),
                "priority": int(fav.get("priority") or 3),
                "label": f"Enviar CV a {comp} — {fav.get('title') or 'Oferta'}",
            })
    pending_favs.sort(key=lambda x: -x["priority"])

    action_items = (followup_candidates[:2] + pending_favs[:3])[:4]
    new_offers_3d = 0
    try:
        sp = seen_jobs_path()
        if sp and os.path.isfile(sp):
            cached_offers = _OFFERS_CACHE.get("offers")
            if isinstance(cached_offers, list):
                new_offers_3d = sum(1 for o in cached_offers if o.get("is_new_3d"))
            else:
                with open(sp, encoding="utf-8") as sf:
                    sdoc = json.load(sf)
                seen_map = sdoc.get("seen") if isinstance(sdoc, dict) else {}
                if isinstance(seen_map, dict):
                    new_offers_3d = sum(1 for e in seen_map.values() if isinstance(e, dict) and _new_offer_window(e, today, 3)[0])
    except Exception:
        new_offers_3d = 0
    return {
        "ok": True,
        "new_offers_3d": new_offers_3d,
        "funnel": counts,
        "actions_today": {
            "favorites_not_applied": len(pending_favs),
            "followups_due": len(followup_candidates),
            "items": action_items,
        },
    }


def compare_offers_payload(offers_in=None, keys_in=None):
    """Compare 2..4 offers side-by-side on weighted match, salary, remote, ATS, and freshness."""
    items = []
    if isinstance(offers_in, list) and offers_in:
        items = [o for o in offers_in if isinstance(o, dict)][:4]
    elif isinstance(keys_in, list) and keys_in:
        want = [str(k).strip() for k in keys_in if str(k).strip()][:4]
        catalog = read_offers() or []
        by_k = {_favorite_key(o): o for o in catalog}
        for fav in read_favorites(ROOT):
            fk = _favorite_key(fav)
            if fk and fk not in by_k:
                by_k[fk] = fav
        items = [by_k[k] for k in want if k in by_k]

    if len(items) < 2:
        raise ValueError("Se necesitan al menos 2 ofertas para comparar")

    scored = []
    for o in items:
        match_val = float(o.get("unified_match_pct") or o.get("rank_score") or o.get("keyword_coverage_pct") or 60.0)
        sal_str = _format_salary(o.get("salary"))
        sal_pts = 100.0 if sal_str else 35.0
        rem_pts = 100.0 if o.get("remote") else (70.0 if str(o.get("workplace") or "").lower() == "hybrid" else 40.0)
        ats_pts = 100.0 if o.get("is_direct_ats") else 50.0
        fresh_pts = 100.0 if o.get("is_new_3d") else 60.0
        total_score = round(0.40 * match_val + 0.20 * sal_pts + 0.15 * rem_pts + 0.15 * ats_pts + 0.10 * fresh_pts, 1)
        scored.append({
            "key": _favorite_key(o),
            "title": str(o.get("title") or "Oferta"),
            "company": str(o.get("company") or "Empresa"),
            "match_pct": round(match_val, 1),
            "salary": sal_str or "No indicado",
            "modality": "Remoto" if o.get("remote") else str(o.get("workplace") or "Presencial / Híbrido"),
            "direct_ats": bool(o.get("is_direct_ats")),
            "is_new_3d": bool(o.get("is_new_3d")),
            "comparison_score": total_score,
        })
    scored.sort(key=lambda x: (-x["comparison_score"], -x["match_pct"]))
    return {"ok": True, "winner_key": scored[0]["key"], "comparison": scored}


def build_negotiation_playbook(body):
    """Build a salary anchor, counter-offer script, and 30s elevator pitch from offer & market data."""
    offer = body.get("offer") if isinstance(body.get("offer"), dict) else {}
    company = str(body.get("company") or offer.get("company") or "la empresa").strip()
    role = str(body.get("role") or body.get("title") or offer.get("title") or "este puesto").strip()
    sen = str(body.get("seniority") or offer.get("seniority") or "senior").strip()
    is_es = bool(body.get("spain") if "spain" in body else _is_spain_offer(offer))

    intel = spain_salary_sync.lookup_company_intel(company) if company else {}
    intel_sal = _format_salary((intel or {}).get("salary_range") or (intel or {}).get("salary"))
    offer_sal = _format_salary(offer.get("salary"))
    est = spain_salary_sync.estimate_role_salary(role, seniority=sen, country="España" if is_es else "Europa")
    est_min = int((est or {}).get("min") or 42000)
    est_max = int((est or {}).get("max") or 62000)
    curr = str((est or {}).get("currency") or "EUR")
    target_anchor = int(round(est_max * 1.08 / 1000.0) * 1000)
    walk_away = int(round((est_min + (est_max - est_min) * 0.25) / 1000.0) * 1000)
    band_label = offer_sal or intel_sal or f"{est_min:,}-{est_max:,} {curr}".replace(",", ".")

    master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
    pitch_res = outreach_composer.build_proof_of_work_pitch(
        {"company": company, "title": role, "skills": offer.get("skills") or []},
        resume=master,
        language="es",
        tone="concise",
        use_ai=False,
        root=Path(ROOT),
    )

    return {
        "ok": True,
        "company": company,
        "role": role,
        "market_band": band_label,
        "target_anchor": f"{target_anchor:,} {curr}".replace(",", "."),
        "walk_away": f"{walk_away:,} {curr}".replace(",", "."),
        "counter_script": (
            f"Agradezco mucho la oferta para {role} en {company}. Revisando el alcance técnico del puesto y la "
            f"banda de mercado actual ({band_label}), mi objetivo salarial para dar el paso está en torno a "
            f"{target_anchor:,} {curr} brutos anuales. ¿Tenéis margen para acercarnos a esa cifra o compensarlo con variable/flexibilidad?".replace(",", ".")
        ),
        "benefits_checklist": [
            "Teletrabajo por escrito o flexibilidad híbrida real",
            "Revisión salarial garantizada a los 6/12 meses + formación",
            "Guardias/disponibilidad compensadas explícitamente si aplican",
        ],
        "elevator_pitch_30s": pitch_res.get("pitch") or "",
    }


def build_market_trends(base_dir):
    """Aggregate live catalog skill demand, remote share, and recent daily trend snapshots."""
    offers = read_offers() or []
    total = len(offers)
    rem_n = sum(1 for o in offers if o.get("remote") or o.get("workplace") == "remote")
    new_n = sum(1 for o in offers if o.get("is_new_3d"))
    skill_counts = {}
    for o in offers:
        for sk in (o.get("skills") or [])[:10]:
            s = str(sk).strip()
            if s and len(s) <= 28:
                skill_counts[s] = skill_counts.get(s, 0) + 1
    top_skills = [
        {"skill": k, "count": v}
        for k, v in sorted(skill_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    history = []
    trends_path = Path(base_dir) / "job_scraper" / "trends_daily.jsonl"
    if trends_path.is_file():
        try:
            for line in trends_path.read_text(encoding="utf-8").splitlines()[-10:]:
                s = line.strip()
                if s:
                    history.append(json.loads(s))
        except Exception:
            pass
    return {
        "ok": True,
        "total_offers": total,
        "remote_pct": round(100.0 * rem_n / max(1, total), 1),
        "new_3d_count": new_n,
        "top_skills": top_skills,
        "daily_snapshots": history,
    }


def telegram_status(base_dir):
    return {"configured": telegram_notify.load_config(base_dir) is not None}


def _telegram_sender(text):
    config = telegram_notify.load_config(ROOT)
    if config is None:
        return {"ok": False, "status": 0, "body": ""}
    return telegram_notify.send_message(config["token"],
                                        config["chat_id"], text)


def telegram_test(base_dir):
    if telegram_notify.load_config(base_dir) is None:
        return {"ok": False,
                "error": "Sin configurar: rellena TELEGRAM_BOT_TOKEN y "
                         "TELEGRAM_CHAT_ID en .env (ver TELEGRAM.md)"}
    text = telegram_notify.build_messages(
        "Prueba", [{"title": "Mensaje de prueba", "company": "AutoJob",
                     "date": "", "portal": "", "url": ""}])[0]
    res = _telegram_sender(text)
    if res.get("ok"):
        return {"ok": True, "error": None}
    return {"ok": False,
            "error": "Envío falló (status %s). Revisa el token en TELEGRAM.md."
                     % res.get("status")}


def launch_job(command, args_text="", model=None):
    jid = uuid.uuid4().hex[:8]
    message = build_message(command, args_text)
    model = model or (read_settings().get("model") or None)
    meta = {
        "id": jid,
        "command": command,
        "args": args_text,
        "model": model,
        "created": time.time(),
        "status": "running",
        "session_id": None,
        "returncode": None,
    }
    with jobs_lock:
        jobs[jid] = meta
        save_meta(meta)
    argv = [opencode_bin(), "run", "--auto", "--format", "json"]
    if model:
        argv += ["-m", model]
    try:
        spawn(argv, meta, message)
    except OSError as exc:
        with jobs_lock:
            meta["status"] = "error"
            meta["error"] = str(exc)
            save_meta(meta)
    return meta


def answer_job(jid, text):
    with jobs_lock:
        meta = jobs.get(jid)
    if meta is None:
        raise KeyError("unknown job")
    if meta.get("status") == "running":
        raise RuntimeError("job is still running")
    sid = meta.get("session_id")
    if not sid:
        raise RuntimeError("no session id captured for this job")
    argv = [opencode_bin(), "run", "-s", sid, "--auto", "--format", "json"]
    if meta.get("model"):
        argv += ["-m", meta["model"]]
    with open(log_path(jid), "ab") as f:
        f.write(("\n--- reply sent ---\n" + text + "\n").encode("utf-8"))
    spawn(argv, meta, text)
    return meta


# ---------------------------------------------------------------- event parse

def to_item(line):
    try:
        ev = json.loads(line)
    except ValueError:
        s = line.rstrip("\n")
        return {"kind": "raw", "text": s[:2000]} if s else None
    if not isinstance(ev, dict):
        return None
    t = ev.get("timestamp")
    part = ev.get("part") or {}
    ptype = part.get("type", "")
    if ptype == "text":
        txt = part.get("text", "")
        return {"kind": "text", "text": txt, "t": t} if txt else None
    if ptype == "step-finish":
        tok = part.get("tokens") or {}
        if isinstance(tok, dict) and tok:
            return {
                "kind": "meta",
                "text": "tokens in=%s out=%s" % (tok.get("input"), tok.get("output")),
                "t": t,
            }
        return None
    if ptype == "step-start":
        return None
    if ptype == "tool":
        state = part.get("state") or {}
        inp = state.get("input") or {}
        label = part.get("tool") or "tool"
        detail = part.get("title") or inp.get("command") or inp.get("pattern") or inp.get("filePath") or ""
        return {"kind": "chip", "label": label, "detail": str(detail)[:300], "t": t}
    detail = part.get("title") or part.get("name") or ""
    if not detail:
        try:
            detail = json.dumps(part)[:300]
        except (TypeError, ValueError):
            detail = ""
        if detail in ("{}", "null"):
            return None
    return {"kind": "chip", "label": ptype or ev.get("type", "event"), "detail": detail, "t": t}


def read_log_tail(jid, offset):
    try:
        with open(log_path(jid), "rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return 0, [], False
    last_nl = data.rfind(b"\n")
    if last_nl == -1:
        return offset, [], _job_running(jid)
    new_offset = offset + last_nl + 1
    segments = data[:last_nl].split(b"\n")
    if offset > 0 and segments:
        segments = segments[1:]  # first segment starts mid-line
    items = []
    for raw in segments:
        if not raw.strip():
            continue
        item = to_item(raw.decode("utf-8", "replace"))
        if item is not None:
            items.append(item)
    return new_offset, items, _job_running(jid)


def _job_running(jid):
    with jobs_lock:
        return jobs.get(jid, {}).get("status") == "running"


# ---------------------------------------------------------------- data views

def read_tracker():
    path = os.path.join(ROOT, "job_search_tracker.csv")
    if not os.path.exists(path):
        return None
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            rows.append(row)
            if len(rows) >= 500:
                break
    return rows


# Where the scraper writes its state. The job-scraper skill resolves
# `job_scraper/` relative to its own directory, so the live file is under
# .claude/skills/job-scraper/job_scraper/; the repository-root copy is the
# older location and is still read when it is the only one there.
SEEN_JOBS_CANDIDATES = (
    os.path.join(ROOT, ".claude", "skills", "job-scraper", "job_scraper", "seen_jobs.json"),
    os.path.join(ROOT, "job_scraper", "seen_jobs.json"),
)


def seen_jobs_path(candidates=None):
    """The state file the scraper actually wrote, or None."""
    for candidate in candidates or SEEN_JOBS_CANDIDATES:
        if os.path.exists(candidate):
            return candidate
    return None


def portal_list(root=None):
    """The portal catalogue, ready for the panel."""
    try:
        portals = portal_fetch.load_registry()
    except portal_fetch.PortalError as exc:
        return {"error": str(exc), "portals": []}
    summary = []
    for portal in portals:
        summary.append({
            "id": portal.get("id"),
            "name": portal.get("name") or portal.get("id"),
            "type": portal.get("type"),
            "enabled": bool(portal.get("enabled", True)),
            "url": portal.get("url") or portal.get("boards_file") or "",
            "remote": portal.get("remote"),
        })
    return {"portals": summary}


def portal_set_enabled(portal_id, enabled, root=None):
    """Turn a source on or off and write the catalogue back."""
    portals = portal_fetch.load_registry()
    for portal in portals:
        if portal.get("id") == portal_id:
            portal["enabled"] = bool(enabled)
            portal_fetch.save_registry(portals)
            return {"id": portal_id, "enabled": bool(enabled)}
    raise ValueError(f"portal desconocido: {portal_id}")


_OFFERS_CACHE = {"key": None, "offers": None}
_OFFERS_DISK_CACHE = os.path.join(ROOT, "job_scraper", ".offers_enriched_cache.json")
_SYNC_LOCK = threading.Lock()
_SYNC_RUNNING = False


def _offers_resume_context():
    """Return (ats_plaintext, deterministic digest_token) for transparent offer keyword matching."""
    try:
        master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
        ats_txt = resume_schema.render_ats_plaintext(master)
        digest = hashlib.sha1(ats_txt.encode("utf-8", errors="replace")).hexdigest()[:12]
        return ats_txt, f"{len(ats_txt)}:{digest}"
    except Exception:
        return "", "empty"


_READ_OFFERS_LOCK = threading.RLock()


def _new_offer_window(entry, today_date, max_days=3):
    """Return (is_new, days_left, discovered_str) for offers within max_days."""
    disc = str(entry.get("discovered_at") or entry.get("first_seen") or entry.get("posted_date") or "").strip()[:10]
    if not disc:
        return False, 0, ""
    try:
        dt = date.fromisoformat(disc)
    except ValueError:
        return False, 0, disc
    age_days = (today_date - dt).days
    if 0 <= age_days < max_days:
        return True, max_days - age_days, disc
    return False, 0, disc


def read_offers(path=None):
    with _READ_OFFERS_LOCK:
        return _read_offers_locked(path=path)


def _read_offers_locked(path=None):
    is_default_path = path is None
    path = path or seen_jobs_path()
    if not path or not os.path.exists(path):
        return None
    ats_text, res_digest = _offers_resume_context()
    try:
        db_rules = (read_settings() or {}).get("dealbreakers") or {}
    except Exception:
        db_rules = {}
    rules_digest = hashlib.sha1(json.dumps(db_rules, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    fb_events = feedback_ranker.load_feedback(ROOT)
    fb_scores = feedback_ranker.build_feature_scores(fb_events) if fb_events else {}
    fb_digest = hashlib.sha1(json.dumps(fb_events, sort_keys=True).encode("utf-8")).hexdigest()[:10] if fb_events else "0"
    today_date = date.today()
    try:
        st = os.stat(path)
        cache_key = ("v7-gighunter", today_date.isoformat(), os.path.abspath(path), st.st_mtime_ns, st.st_size, res_digest, rules_digest, fb_digest)
        if _OFFERS_CACHE["key"] == cache_key and _OFFERS_CACHE["offers"] is not None:
            return _OFFERS_CACHE["offers"]
        if is_default_path and os.path.isfile(_OFFERS_DISK_CACHE):
            try:
                with open(_OFFERS_DISK_CACHE, encoding="utf-8") as cf:
                    disk_doc = json.load(cf)
                if isinstance(disk_doc, dict) and disk_doc.get("key") == list(cache_key) and isinstance(disk_doc.get("offers"), list):
                    _OFFERS_CACHE["key"] = cache_key
                    _OFFERS_CACHE["offers"] = disk_doc["offers"]
                    return disk_doc["offers"]
            except (OSError, ValueError):
                pass
    except OSError:
        cache_key = None

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    seen = data.get("seen", {}) if isinstance(data, dict) else {}
    fp_counts = {}
    fps_by_key = {}
    for _k, _e in seen.items():
        if isinstance(_e, dict):
            fp = detect_reposts.role_fingerprint(_e.get("company") or "", _e.get("title") or "")
            fps_by_key[_k] = fp
            fp_counts[fp] = fp_counts.get(fp, 0) + 1
    today_date = date.today()
    resume_hits = keyword_scanner._get_resume_taxonomy_hits(ats_text) if ats_text else set()
    resume_hits_low = {s.lower() for s in resume_hits}
    large_mode = len(seen) > 800
    geo_memo = {}
    cls_memo = {}
    canon_memo = {}

    def _canon_cached(sk):
        c = canon_memo.get(sk)
        if c is None:
            c = keyword_scanner.canonicalize_skill(sk)
            canon_memo[sk] = c
        return c

    offers = []
    for key, e in seen.items():
        if not isinstance(e, dict):
            continue
        raw_skills = [s for s in (e.get("skills") or []) if isinstance(s, str)]
        is_new_3d, days_left_3d, disc_str = _new_offer_window(e, today_date, max_days=3)
        is_new_24h, _, _ = _new_offer_window(e, today_date, max_days=1)
        age_days = None
        if disc_str:
            try:
                age_days = max(0, (today_date - date.fromisoformat(disc_str)).days)
            except ValueError:
                age_days = None
        item = {
            "key": key,
            "title": e.get("title"),
            "company": e.get("company"),
            "url": e.get("url"),
            "fit": e.get("fit"),
            "status": e.get("status"),
            "portal": e.get("portal"),
            "discovered_at": disc_str,
            "is_new_3d": is_new_3d,
            "is_new_24h": is_new_24h,
            "age_days": age_days,
            "new_days_left": days_left_3d,
            "first_seen": e.get("first_seen") or e.get("posted_date"),
            "posted_date": e.get("posted_date") or e.get("first_seen"),
            "deadline": e.get("deadline"),
            "location": e.get("location"),
            "remote": bool(e.get("remote")),
            "rank_score": e.get("rank_score"),
            "rank_verdict": e.get("rank_verdict"),
            "skills": raw_skills,
            "salary": e.get("salary"),
            "budget": e.get("budget"),
            "opportunity_type": e.get("opportunity_type"),
            "seniority": e.get("seniority"),
            "workplace": e.get("workplace"),
            "regions": e.get("regions"),
        }
        desc_text = str(e.get("description") or e.get("snippet") or "")
        item["is_recruiter"] = offer_classify.is_recruiter_company(str(e.get("company") or ""), desc_text[:400] if large_mode else desc_text)
        if not (large_mode and item["seniority"] and item["workplace"] and item["workplace"] != "unknown" and item["regions"]):
            ck = (str(item.get("title") or ""), str(item.get("location") or ""), str(item.get("workplace") or ""), desc_text[:200] if large_mode else desc_text)
            cls = cls_memo.get(ck)
            if cls is None:
                cls = offer_classify.classify_offer(item, desc_text[:400] if large_mode else desc_text)
                if len(cls_memo) < 8000:
                    cls_memo[ck] = cls
            if not item["seniority"]:
                item["seniority"] = cls.get("seniority")
            if not item["workplace"] or item["workplace"] == "unknown":
                item["workplace"] = cls.get("workplace")
            if not item["regions"]:
                item["regions"] = cls.get("regions")
            if not item["salary"]:
                item["salary"] = cls.get("salary")
            if not item["deadline"] and cls.get("deadline"):
                item["deadline"] = cls.get("deadline")
            if cls.get("is_recruiter"):
                item["is_recruiter"] = True
        try:
            # Fast-path structured keyword matching on large catalogs (full scan runs on /api/offers/describe)
            if large_mode and (raw_skills or len(desc_text) == 0):
                matched_fast = []
                gap_fast = []
                seen_sk = set()
                for sk in raw_skills:
                    canon = _canon_cached(sk)
                    cl = canon.lower()
                    if cl in seen_sk:
                        continue
                    seen_sk.add(cl)
                    if canon in resume_hits or cl in resume_hits_low:
                        matched_fast.append(canon)
                    else:
                        gap_fast.append(canon)
                if not matched_fast and not gap_fast and item.get("title"):
                    t_low = f" {str(item['title']).lower()} "
                    for lbl in resume_hits:
                        if len(lbl) >= 2 and lbl.lower() in t_low:
                            matched_fast.append(lbl)
                tot_sk = max(1, len(matched_fast) + len(gap_fast))
                cov = round(100.0 * len(matched_fast) / tot_sk, 1) if (matched_fast or gap_fast) else 0.0
                item["matched_skills"] = matched_fast[:5]
                item["gap_skills"] = gap_fast[:5]
                item["keyword_coverage_pct"] = cov
                item["match_tier"] = "strong" if cov >= 70 else ("good" if cov >= 45 else ("okay" if cov >= 25 else "stretch"))
            else:
                kw = keyword_scanner.scan_resume_against_job(
                    ats_text,
                    job_title=str(item.get("title") or ""),
                    job_description=desc_text[:450] if large_mode else desc_text,
                    explicit_skills=raw_skills or None,
                )
                item["matched_skills"] = kw["matched_skills"][:5]
                item["gap_skills"] = kw["gap_skills"][:5]
                item["keyword_coverage_pct"] = kw["coverage_pct"]
                item["match_tier"] = kw["match_tier"]
        except Exception:
            item["matched_skills"] = []
            item["gap_skills"] = []
            item["keyword_coverage_pct"] = 0.0
            item["match_tier"] = "stretch"
        try:
            u_str = str(item.get("url") or "")
            u_host = u_str.split("/", 3)[2].lower() if "://" in u_str and len(u_str.split("/", 3)) > 2 else ""
            gkey = (str(item.get("location") or ""), str(item.get("workplace") or ""), bool(item.get("remote")), str(item.get("portal") or ""), u_host, tuple(item.get("regions") or ()))
            geo = geo_memo.get(gkey)
            if geo is None:
                geo = geo_offers.geolocate_offer(item)
                if len(geo_memo) < 6000:
                    geo_memo[gkey] = geo
            item["geo"] = geo
            item["hiring_jurisdiction"] = geo["hiring_jurisdiction"]
            item["ats_provider"] = geo["ats_provider"]
            item["ats_label"] = geo["ats_label"]
            item["is_direct_ats"] = geo["is_direct_ats"]
        except Exception:
            pass
        if desc_text:
            item["description"] = desc_text[:2000]
        try:
            fp = fps_by_key.get(key) or ""
            gs = detect_reposts.evaluate_ghost_signal(e, occurrences=fp_counts.get(fp, 1), today=today_date)
            item["ghost_level"] = gs["level"]
            item["ghost_reason"] = gs["evidence"]
        except Exception:
            item["ghost_level"] = "none"
            item["ghost_reason"] = ""
        try:
            item["dealbreaker_violations"] = offer_classify.evaluate_dealbreakers(item, db_rules)
        except Exception:
            item["dealbreaker_violations"] = []
        item["unified_match_pct"] = geo_offers._offer_match_score(item)
        if fb_scores:
            try:
                delta = feedback_ranker.score_adjustment(item, fb_scores)
                if delta:
                    base_val = float(item.get("unified_match_pct") or 55.0)
                    adj = max(1, min(99, round(base_val + delta)))
                    item["unified_match_pct"] = adj
                    item["feedback_delta"] = delta
            except Exception:
                pass
        try:
            tr = offer_classify.evaluate_triage(
                item,
                desc_text,
                unified_match_pct=item.get("unified_match_pct"),
                dealbreakers=item.get("dealbreaker_violations") or [],
            )
            item["geo_eligibility"] = tr["geo_eligibility"]
            item["triage_bucket"] = tr["triage_bucket"]
            item["triage_reasons"] = tr["triage_reasons"]
            item["scam_signals"] = tr.get("scam_signals") or []
            if not item.get("opportunity_type"):
                item["opportunity_type"] = offer_classify.classify_opportunity_type(item, desc_text)
        except Exception:
            item["geo_eligibility"] = "unknown"
            item["triage_bucket"] = "needs_review"
            item["triage_reasons"] = []
            item["scam_signals"] = []
            if not item.get("opportunity_type"):
                item["opportunity_type"] = "direct_role"
        offers.append(item)

    def sort_key(o):
        unified = float(o.get("unified_match_pct") or 0.0)
        matched_n = len(o.get("matched_skills") or [])
        cov = float(o.get("keyword_coverage_pct") or 0.0)
        direct = 1 if o.get("is_direct_ats") else 0
        dt = str(o.get("first_seen") or o.get("posted_date") or "")
        return (unified, matched_n, cov, direct, dt)

    offers.sort(key=sort_key, reverse=True)
    if cache_key is not None:
        _OFFERS_CACHE["key"] = cache_key
        _OFFERS_CACHE["offers"] = offers
        if is_default_path and large_mode:
            try:
                os.makedirs(os.path.dirname(_OFFERS_DISK_CACHE), exist_ok=True)
                fd, tmp_c = tempfile.mkstemp(dir=os.path.dirname(_OFFERS_DISK_CACHE), prefix=".ocache.", suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as cf:
                    json.dump({"key": list(cache_key), "offers": offers}, cf, ensure_ascii=False)
                os.replace(tmp_c, _OFFERS_DISK_CACHE)
            except Exception:
                pass
    return offers


# ---------------------------------------------------------------- documents

# The files the tracker points at: a tailored CV, its cover letter, and the
# archived application folder. A path is served only when it is repo-relative,
# free of traversal, and inside one of these roots.
DOCUMENT_ROOTS = ("cv", "cover_letters", "documents/applications")
DOCUMENT_RE = re.compile(
    r"^(cv|cover_letters|documents/applications)/[A-Za-z0-9._\-/ ]+\.(pdf|typ|tex|md|txt)$"
)
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".typ": "text/plain; charset=utf-8",
    ".tex": "text/plain; charset=utf-8",
}


def resolve_document(relpath):
    """Return the absolute path of a document the app may serve.

    Raises ValueError for anything that is not a plain repo-relative path
    inside DOCUMENT_ROOTS, and FileNotFoundError when the file is not there.
    """
    rel = (relpath or "").strip()
    if not rel or ".." in rel or "\\" in rel or rel.startswith("/"):
        raise ValueError("bad path")
    if not DOCUMENT_RE.match(rel):
        raise ValueError("bad path")
    full = os.path.normpath(os.path.join(ROOT, rel))
    if not full.startswith(ROOT + os.sep):
        raise ValueError("bad path")
    if not os.path.isfile(full):
        raise FileNotFoundError(rel)
    return full


def run_autofill(form_url):
    """Run form autofill via Playwright when available."""
    try:
        import playwright_autofill
    except ImportError:
        return {"ok": False, "error": "Módulo playwright_autofill no disponible"}
    if not getattr(playwright_autofill, "_PLAYWRIGHT_AVAILABLE", False):
        return {
            "ok": False,
            "error": "Playwright no está instalado. Ejecuta: pip install playwright && playwright install chromium",
        }
    try:
        result = playwright_autofill.autofill_form(form_url)
        screenshot_b64 = ""
        sc_path = result.get("screenshot")
        if sc_path and os.path.exists(sc_path):
            try:
                with open(sc_path, "rb") as sf:
                    screenshot_b64 = "data:image/png;base64," + base64.b64encode(sf.read()).decode("ascii")
            except OSError:
                pass
        result["screenshot_b64"] = screenshot_b64
        return {"ok": True, "result": result}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------- HTTP layer

ALLOWED_MOBILE_ORIGINS = {
    "https://localhost",        # Capacitor Android (androidScheme: "https")
    "capacitor://localhost",    # Capacitor iOS (iosScheme: "capacitor")
}


def is_allowed_origin(origin, server_port):
    """Check if an Origin is authorized for CORS and POST requests."""
    if not origin:
        return True
    if origin in ALLOWED_MOBILE_ORIGINS:
        return True
    try:
        p = urlparse(origin)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if host.endswith(".ts.net"):  # Tailscale MagicDNS
        return True
    if host in ("localhost", "127.0.0.1"):
        origin_port = p.port or 80
        return origin_port == server_port or origin_port in (80, 8931, 3000, 5173)
    return False


class PayloadTooLargeError(ValueError):
    """Raised when an HTTP request body exceeds the allowed size."""


def get_api_token():
    """Return configured API token from env or settings.json, or empty string."""
    env_tok = (os.environ.get("AUTOJOB_API_TOKEN") or "").strip()
    if env_tok:
        return env_tok
    try:
        return (read_settings().get("api_token") or "").strip()
    except Exception:
        return ""


_SPAIN_MARKERS = (
    "españa", "spain", "madrid", "barcelona", "valencia", "bilbao",
    "málaga", "malaga", "sevilla", "vigo", "galicia", "coruña",
    "zaragoza", "alicante", "murcia", "granada", "oviedo", "gijón",
    "donostia", "san sebastián", "pamplona", "palma",
)


def _is_spain_offer(o):
    """Return True if offer belongs to Spain (in-person, hybrid, or Spain-remote)."""
    if not isinstance(o, dict):
        return False
    geo = o.get("geo") if isinstance(o.get("geo"), dict) else {}
    if geo.get("country") == "España" or geo.get("hub_id") == "es-remote":
        return True
    txt = " ".join([
        str(o.get("location") or ""),
        str(o.get("hiring_jurisdiction") or ""),
    ]).lower()
    return any(m in txt for m in _SPAIN_MARKERS)


class Handler(BaseHTTPRequestHandler):
    server_version = "AutoJob/1.0"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json", extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if isinstance(extra_headers, dict):
            for hk, hv in extra_headers.items():
                self.send_header(str(hk), str(hv))
        if getattr(self, "close_connection", False):
            self.send_header("Connection", "close")
        origin = self.headers.get("Origin")
        port = self.server.server_address[1] if self.server else 80
        if origin and is_allowed_origin(origin, port):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        origin = self.headers.get("Origin")
        port = self.server.server_address[1] if self.server else 80
        if origin and is_allowed_origin(origin, port):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Token")
            self.send_header("Vary", "Origin")
            self.end_headers()
        else:
            self.send_response(403)
            self.end_headers()

    def _authorized(self):
        token = get_api_token()
        if not token:
            return True
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            cand = auth[7:].strip()
            if hmac.compare_digest(cand, token):
                return True
        x_tok = (self.headers.get("X-API-Token") or "").strip()
        if x_tok and hmac.compare_digest(x_tok, token):
            return True
        return False

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _body(self, max_bytes=1024 * 1024):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length < 0:
            length = 0
        if length > max_bytes:
            drain = min(length, max_bytes + 4 * 1024 * 1024)
            rem = drain
            while rem > 0:
                chunk = self.rfile.read(min(65536, rem))
                if not chunk:
                    break
                rem -= len(chunk)
            self.close_connection = True
            raise PayloadTooLargeError(f"payload exceeds {max_bytes} bytes")
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            return {}

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html")
            return
        if path in ("/classic", "/classic.html"):
            classic_path = os.path.join(HERE, "classic.html")
            if not os.path.isfile(classic_path):
                return self._json({"error": "not found"}, 404)
            with open(classic_path, "rb") as f:
                self._send(200, f.read(), "text/html")
            return
        static_assets = {
            "/mobile-config.js": ("mobile-config.js", "application/javascript"),
            "/journey-machine.js": ("journey-machine.js", "application/javascript"),
            "/easont-icons.js": ("easont-icons.js", "application/javascript"),
            "/leaflet-map.js": ("leaflet-map.js", "application/javascript"),
            "/slides-app.js": ("slides-app.js", "application/javascript"),
            "/tokens-easont.css": ("tokens-easont.css", "text/css"),
        }
        if path in static_assets:
            fname, ctype = static_assets[path]
            asset_path = os.path.join(HERE, fname)
            if not os.path.isfile(asset_path):
                return self._json({"error": "not found"}, 404)
            with open(asset_path, "rb") as f:
                self._send(200, f.read(), ctype)
            return
        if path.startswith("/vendor/"):
            rel = path[len("/vendor/"):]
            if not rel or ".." in rel or "\\" in rel or rel.startswith("/"):
                return self._json({"error": "forbidden"}, 403)
            vendor_root = os.path.normpath(os.path.join(HERE, "vendor"))
            target_path = os.path.normpath(os.path.join(vendor_root, rel))
            if not target_path.startswith(vendor_root + os.sep) or not os.path.isfile(target_path):
                return self._json({"error": "not found"}, 404)
            ext = os.path.splitext(target_path)[1].lower()
            ctype_map = {
                ".js": "application/javascript",
                ".css": "text/css",
                ".png": "image/png",
                ".svg": "image/svg+xml",
            }
            ctype = ctype_map.get(ext, "application/octet-stream")
            with open(target_path, "rb") as f:
                data = f.read()
            if ext in (".js", ".css", ".svg"):
                self._send(200, data, ctype)
            else:
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            return
        if path == "/api/health":
            self._json({
                "ok": True,
                "name": "AutoJob",
                "version": "1.0.0",
                "auth_required": bool(get_api_token()),
            })
            return
        if path.startswith("/api/") and not self._authorized():
            return self._json({"error": "unauthorized"}, 401)
        if path == "/api/jobs":
            with jobs_lock:
                items = sorted(jobs.values(), key=lambda m: m.get("created", 0), reverse=True)
            self._json([public_meta(m) for m in items])
        elif path.startswith("/api/jobs/") and path.endswith("/log"):
            jid = path[len("/api/jobs/"):-len("/log")]
            if not valid_id(jid):
                return self._json({"error": "bad id"}, 404)
            try:
                offset = int(qs.get("offset", ["0"])[0])
            except ValueError:
                offset = 0
            new_offset, items, running = read_log_tail(jid, offset)
            with jobs_lock:
                meta = jobs.get(jid)
            self._json(
                {
                    "offset": new_offset,
                    "running": running,
                    "status": (meta or {}).get("status"),
                    "session_id": (meta or {}).get("session_id"),
                    "items": items,
                }
            )
        elif path == "/api/tracker":
            rows = read_tracker()
            self._json({"empty": rows is None, "rows": rows or []})
        elif path == "/api/tracker/lifecycle":
            tracker_file = Path(ROOT) / "job_search_tracker.csv"
            if not tracker_file.exists():
                self._json({"empty": True, "rows": []})
            else:
                apps = lc.inspect_applications(tracker_file)
                self._json({"empty": len(apps) == 0, "rows": apps})
        elif path == "/api/offers":
            offers = read_offers()
            if offers is None:
                return self._json({"empty": True, "total_available": 0, "offers": [], "by_portal": {}})
            filtered = offers
            q = (qs.get("q", [""])[0] or "").strip().lower()
            exclude_raw = (qs.get("exclude", [""])[0] or "").strip().lower()
            exclude_terms = [t.strip() for t in re.split(r"[,\s]+", exclude_raw) if t.strip()]
            portal_f = (qs.get("portal", [""])[0] or "").strip().lower()
            sen_f = (qs.get("seniority", [""])[0] or "").strip().lower()
            wp_f = (qs.get("workplace", [""])[0] or "").strip().lower()
            rem_f = (qs.get("remote", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            spain_f = (
                (qs.get("spain", [""])[0] or "").strip().lower() in ("1", "true", "yes")
                or (qs.get("country", [""])[0] or "").strip().lower() in ("es", "spain", "españa")
            )
            dir_f = (qs.get("direct_ats", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_rec_f = (qs.get("hide_recruiters", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_gh_f = (qs.get("hide_ghosts", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_db_f = (qs.get("hide_dealbreakers", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            new_only_f = (qs.get("new_only", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            new_24h_f = (qs.get("new_24h", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            triage_f = (qs.get("triage", [""])[0] or "").strip().lower()
            opp_type_f = (qs.get("opp_type", [""])[0] or "").strip().lower()
            try:
                new_days_f = max(1, int(qs.get("new_days", ["3"])[0] or "3"))
            except ValueError:
                new_days_f = 3
            today_f = date.today()
            by_portal_counts = {}
            new_count_3d = 0
            for o in offers:
                p_name = str(o.get("portal") or "unknown")
                by_portal_counts[p_name] = by_portal_counts.get(p_name, 0) + 1
                if o.get("is_new_3d"):
                    new_count_3d += 1
            if q or exclude_terms or portal_f or sen_f or wp_f or rem_f or spain_f or dir_f or hide_rec_f or hide_gh_f or hide_db_f or new_only_f or new_24h_f or triage_f or opp_type_f:
                out_f = []
                for o in offers:
                    if new_24h_f and not o.get("is_new_24h"):
                        continue
                    if triage_f and str(o.get("triage_bucket") or "needs_review").lower() != triage_f:
                        continue
                    if opp_type_f and str(o.get("opportunity_type") or "direct_role").lower() != opp_type_f:
                        continue
                    if new_only_f:
                        is_recent = bool(o.get("is_new_3d")) if new_days_f == 3 else _new_offer_window(o, today_f, max_days=new_days_f)[0]
                        if not is_recent:
                            continue
                    if rem_f and not o.get("remote") and o.get("workplace") != "remote":
                        continue
                    if spain_f and not _is_spain_offer(o):
                        continue
                    if dir_f and not o.get("is_direct_ats"):
                        continue
                    if hide_rec_f and o.get("is_recruiter"):
                        continue
                    if hide_gh_f and o.get("ghost_level") == "high":
                        continue
                    if hide_db_f and o.get("dealbreaker_violations"):
                        continue
                    if portal_f and str(o.get("portal") or "").lower() != portal_f:
                        continue
                    if sen_f and str(o.get("seniority") or "").lower() != sen_f:
                        continue
                    if wp_f and str(o.get("workplace") or "").lower() != wp_f:
                        continue
                    if q or exclude_terms:
                        hay = " ".join([
                            str(o.get("title") or ""),
                            str(o.get("company") or ""),
                            str(o.get("location") or ""),
                            str(o.get("hiring_jurisdiction") or ""),
                            str(o.get("description") or "")[:400],
                            str(o.get("ats_label") or ""),
                            " ".join(o.get("skills") or []),
                            " ".join(o.get("matched_skills") or []),
                        ]).lower()
                        if q:
                            or_terms = [part.strip() for part in q.split("|") if part.strip()] if "|" in q else [q]
                            if not any(term in hay for term in or_terms):
                                continue
                        if exclude_terms and any(term in hay for term in exclude_terms):
                            continue
                    out_f.append(o)
                filtered = out_f
            try:
                offset_n = max(0, int(qs.get("offset", ["0"])[0]))
            except ValueError:
                offset_n = 0
            try:
                limit_raw = qs.get("limit", [None])[0]
                limit_n = int(limit_raw) if limit_raw is not None else 600
            except ValueError:
                limit_n = 600
            slice_offers = filtered[offset_n: offset_n + limit_n] if limit_n > 0 else filtered[offset_n:]
            self._json({
                "empty": False,
                "total_available": len(offers),
                "total_filtered": len(filtered),
                "new_count_3d": new_count_3d,
                "by_portal": by_portal_counts,
                "offers": slice_offers,
            })
        elif path == "/api/offers/map":
            offers = read_offers() or []
            q = (qs.get("q", [""])[0] or "").strip()
            exclude_raw = (qs.get("exclude", [""])[0] or "").strip().lower()
            exclude_terms = [t.strip() for t in re.split(r"[,\s]+", exclude_raw) if t.strip()]
            workplace = (qs.get("workplace", [""])[0] or "").strip()
            seniority = (qs.get("seniority", [""])[0] or "").strip()
            skill = (qs.get("skill", [""])[0] or "").strip()
            portal = (qs.get("portal", [""])[0] or "").strip()
            ats_provider = (qs.get("ats_provider", [""])[0] or "").strip()
            hub_id = (qs.get("hub_id", [""])[0] or "").strip()
            only_remote = (qs.get("remote", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            only_spain = (
                (qs.get("spain", [""])[0] or "").strip().lower() in ("1", "true", "yes")
                or (qs.get("country", [""])[0] or "").strip().lower() in ("es", "spain", "españa")
            )
            only_direct_ats = (qs.get("direct_ats", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_recruiters = (qs.get("hide_recruiters", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_ghosts = (qs.get("hide_ghosts", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            hide_dealbreakers = (qs.get("hide_dealbreakers", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            new_only_m = (qs.get("new_only", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            sort_by = (qs.get("sort", ["best_match"])[0] or "best_match").strip()
            compact = (qs.get("compact", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            limit_raw = (qs.get("limit", [""])[0] or "").strip()
            try:
                limit_n = min(250, max(0, int(limit_raw))) if limit_raw else (40 if compact else 250)
            except ValueError:
                limit_n = 40 if compact else 250
            try:
                offset_n = max(0, int(qs.get("offset", ["0"])[0]))
            except ValueError:
                offset_n = 0
            if only_spain or exclude_terms or hide_recruiters or hide_ghosts or hide_dealbreakers or new_only_m:
                filtered_map = []
                for o in offers:
                    if new_only_m and not o.get("is_new_3d"):
                        continue
                    if only_spain and not _is_spain_offer(o):
                        continue
                    if hide_recruiters and o.get("is_recruiter"):
                        continue
                    if hide_ghosts and o.get("ghost_level") == "high":
                        continue
                    if hide_dealbreakers and o.get("dealbreaker_violations"):
                        continue
                    if exclude_terms:
                        ex_hay = " ".join([
                            str(o.get("title") or ""),
                            str(o.get("company") or ""),
                            str(o.get("location") or ""),
                            str(o.get("description") or "")[:300],
                        ]).lower()
                        if any(term in ex_hay for term in exclude_terms):
                            continue
                    filtered_map.append(o)
                offers = filtered_map
            payload = geo_offers.build_offers_map_payload(
                offers,
                query=q,
                workplace=workplace,
                seniority=seniority,
                skill=skill,
                portal=portal,
                ats_provider=ats_provider,
                hub_id=hub_id,
                only_remote=only_remote,
                only_direct_ats=only_direct_ats,
                sort_by=sort_by,
            )
            all_visible = payload.get("offers") or []
            payload["offers"] = all_visible[offset_n: offset_n + limit_n] if limit_n > 0 else []
            payload["offset"] = offset_n
            payload["has_more"] = (offset_n + len(payload["offers"])) < int(payload.get("visible_offers_count") or len(all_visible))
            if compact:
                payload["clusters"] = [
                    {k: v for k, v in c.items() if k != "offer_keys"}
                    for c in (payload.get("clusters") or [])
                ]
                compact_keys = (
                    "key", "title", "company", "location", "hiring_jurisdiction",
                    "url", "portal", "remote", "workplace", "salary", "is_direct_ats",
                    "ats_provider", "ats_label", "unified_match_pct", "rank_score",
                    "keyword_coverage_pct", "matched_skills", "gap_skills", "skills", "geo",
                    "discovered_at", "is_new_3d", "new_days_left",
                    "is_recruiter", "ghost_level", "ghost_reason", "dealbreaker_violations",
                )
                compact_offers = []
                for o in payload["offers"]:
                    item = {k: o[k] for k in compact_keys if k in o}
                    if "salary" in item:
                        item["salary"] = _format_salary(item["salary"])
                    compact_offers.append(item)
                payload["offers"] = compact_offers
            self._json(payload)
        elif path == "/api/offers/describe":
            key = (qs.get("key", [""])[0] or "").strip()
            url_q = (qs.get("url", [""])[0] or "").strip()
            if not key and not url_q:
                return self._json({"ok": False, "error": "key or url is required"}, 400)
            offers = read_offers() or []
            target = next(
                (o for o in offers if (key and o.get("key") == key) or (url_q and o.get("url") == url_q)),
                None,
            )
            if not target:
                return self._json({"ok": False, "error": "offer not found"}, 404)
            desc_text = str(
                target.get("description")
                or (("Skills requeridas: " + ", ".join(target.get("skills") or [])) if target.get("skills") else target.get("title") or "")
            )
            force_eval = (qs.get("force", ["0"])[0] or "0").strip().lower() in ("1", "true", "yes")
            ats_txt, res_digest = _offers_resume_context()
            try:
                db_rules = (read_settings() or {}).get("dealbreakers") or {}
            except Exception:
                db_rules = {}
            rules_digest = hashlib.sha1(json.dumps(db_rules, sort_keys=True).encode("utf-8")).hexdigest()[:10]
            cfg_fp = f"{res_digest}:{rules_digest}"
            content_blob = json.dumps({
                "title": target.get("title") or "",
                "desc": desc_text[:2000],
                "loc": target.get("location") or "",
                "sal": target.get("salary") or "",
            }, sort_keys=True, ensure_ascii=False)
            content_hash = hashlib.sha1(content_blob.encode("utf-8")).hexdigest()[:12]

            eval_cache_path = Path(ROOT) / "job_scraper" / "fit_eval_cache.json"
            eval_cache = {}
            if eval_cache_path.is_file():
                try:
                    loaded_ec = json.loads(eval_cache_path.read_text(encoding="utf-8"))
                    if isinstance(loaded_ec, dict):
                        eval_cache = loaded_ec
                except Exception:
                    eval_cache = {}
            eval_key = str(target.get("key") or target.get("url") or "").strip()
            prev_eval = eval_cache.get(eval_key) if (eval_key and isinstance(eval_cache.get(eval_key), dict)) else None

            if prev_eval and not force_eval:
                old_settings = str(prev_eval.get("config_fingerprint") or "") != cfg_fp
                posting_updated = str(prev_eval.get("content_hash") or "") != content_hash
                kw = prev_eval.get("keyword_scan") or keyword_scanner.scan_resume_against_job(
                    ats_txt,
                    job_title=str(target.get("title") or ""),
                    job_description=desc_text,
                    explicit_skills=target.get("skills") or None,
                )
                fit_breakdown_saved = prev_eval.get("fit_breakdown")
                eval_freshness = {
                    "stale": bool(old_settings or posting_updated),
                    "old_settings": bool(old_settings),
                    "posting_updated": bool(posting_updated),
                    "evaluated_at": str(prev_eval.get("evaluated_at") or ""),
                }
            else:
                kw = keyword_scanner.scan_resume_against_job(
                    ats_txt,
                    job_title=str(target.get("title") or ""),
                    job_description=desc_text,
                    explicit_skills=target.get("skills") or None,
                )
                fit_breakdown_saved = None
                eval_freshness = {
                    "stale": False,
                    "old_settings": False,
                    "posting_updated": False,
                    "evaluated_at": date.today().isoformat(),
                }
            cls = offer_classify.classify_offer(target, desc_text)
            intel = {}
            if target.get("company"):
                try:
                    cached_path = Path(ROOT) / "company_research" / f"{company_intel._slugify(target['company'])}.json"
                    if cached_path.is_file():
                        intel = json.loads(cached_path.read_text(encoding="utf-8"))
                    else:
                        reg = (target.get("regions") or [""])[0] if isinstance(target.get("regions"), list) and target.get("regions") else ""
                        intel = spain_salary_sync.lookup_company_intel(target["company"], region=reg)
                except Exception:
                    intel = {}
            fav_keys = {_favorite_key(x) for x in read_favorites(ROOT)}
            target_key = _favorite_key(target)
            clean_desc = _clean_description_text(target.get("description") or "")
            if not clean_desc and target.get("url"):
                clean_desc = _fetch_remote_job_description(target.get("url"))
            live_status = {"verdict": "unchecked", "reason": ""}
            target_url = str(target.get("url") or "").strip()
            want_live = (qs.get("check_live", ["1"])[0] or "1").strip() != "0"
            if want_live and target_url.startswith(("http://", "https://")):
                u_host = urlparse(target_url).hostname or ""
                is_synthetic = u_host in ("example.org", "example.com", "localhost", "127.0.0.1") and getattr(check_posting_live.check, "__module__", "") == "check_posting_live"
                if not is_synthetic:
                    try:
                        chk = check_posting_live.check(target_url, expected_title=target.get("title"))
                        if isinstance(chk, dict):
                            live_status = {
                                "verdict": str(chk.get("verdict") or "unreachable"),
                                "reason": str(chk.get("reason") or "")[:120],
                            }
                    except Exception:
                        pass
            offer_sal = _format_salary(target.get("salary"))
            intel_sal = _format_salary(intel.get("salary_range") or intel.get("salary"))
            est_sal = ""
            if not offer_sal and not intel_sal:
                est_cell = spain_salary_sync.estimate_role_salary(
                    str(target.get("title") or ""),
                    seniority=str(cls.get("seniority") or target.get("seniority") or ""),
                    country="España" if _is_spain_offer(target) else "Europa",
                )
                est_fmt = _format_salary(est_cell)
                if est_fmt:
                    est_sal = f"{est_fmt} (estimación mercado)"
            sal = offer_sal or intel_sal or est_sal
            loc_str = str(target.get("hiring_jurisdiction") or target.get("location") or "").strip()
            highlights = []
            if loc_str or target.get("remote"):
                if target.get("remote") and loc_str.lower().startswith("remoto"):
                    highlights.append(loc_str)
                else:
                    mod = "Remoto" if target.get("remote") else "Presencial / Híbrido"
                    highlights.append(f"{mod}" + (f" · {loc_str}" if loc_str else ""))
            if target.get("is_direct_ats"):
                highlights.append("Contratación directa en el portal oficial de la empresa")
            if target.get("skills"):
                highlights.append("Tecnologías clave: " + ", ".join(str(s) for s in (target.get("skills") or [])[:8]))
            if offer_sal:
                highlights.append(f"Salario indicado: {offer_sal}")
            elif intel_sal:
                highlights.append(f"Referencia salarial del mercado: {intel_sal}")
            elif est_sal:
                highlights.append(f"Banda salarial estimada: {est_sal}")

            if fit_breakdown_saved and isinstance(fit_breakdown_saved, dict):
                fit_breakdown = fit_breakdown_saved
            else:
                stack_score = int(round(max(18, min(99, float(kw.get("coverage_pct") or target.get("keyword_coverage_pct") or 58)))))
                sen_val = str(cls.get("seniority") or target.get("seniority") or "").lower()
                seniority_score = 88 if sen_val in ("mid", "senior", "mid-senior") else (62 if sen_val in ("junior", "principal") else 78)
                logistics_score = 96 if (target.get("remote") or _is_spain_offer(target)) else 64
                gap_n = len(kw.get("gap_skills") or [])
                growth_score = int(round(max(32, min(98, 96 - gap_n * 8))))
                fit_breakdown = {
                    "stack": stack_score,
                    "seniority": seniority_score,
                    "logistics": logistics_score,
                    "growth": growth_score,
                }
                if eval_key:
                    try:
                        eval_cache_path.parent.mkdir(parents=True, exist_ok=True)
                        eval_cache[eval_key] = {
                            "config_fingerprint": cfg_fp,
                            "content_hash": content_hash,
                            "keyword_scan": kw,
                            "fit_breakdown": fit_breakdown,
                            "evaluated_at": eval_freshness["evaluated_at"],
                        }
                        if len(eval_cache) > 500:
                            for k_old in list(eval_cache.keys())[:-400]:
                                eval_cache.pop(k_old, None)
                        fd_ec, tmp_ec = tempfile.mkstemp(dir=str(eval_cache_path.parent), prefix=".fit_", suffix=".tmp")
                        with os.fdopen(fd_ec, "w", encoding="utf-8") as f_ec:
                            json.dump(eval_cache, f_ec, ensure_ascii=False)
                        os.replace(tmp_ec, str(eval_cache_path))
                    except Exception:
                        pass
            details = {
                "description_text": clean_desc,
                "highlights": highlights,
                "fit_breakdown": fit_breakdown,
                "salary": sal,
                "location": loc_str,
                "remote": bool(target.get("remote")),
                "portal": str(target.get("portal") or ""),
                "posted": str(target.get("date") or target.get("first_seen") or ""),
                "url": str(target.get("url") or ""),
                "is_favorite": bool(target_key and target_key in fav_keys),
                "live_status": live_status,
            }
            self._json({
                "ok": True,
                "offer": target,
                "keyword_scan": kw,
                "classification": cls,
                "company_intel": intel,
                "details": details,
                "eval_freshness": eval_freshness,
            })
        elif path == "/api/profile-skills":
            self._json({"skills": load_profile_skills(ROOT)})
        elif path == "/api/profile":
            try:
                profile = profile_writer.read_profile()
            except OSError:
                profile = {}
            self._json({"profile": profile, "gate": profile_writer.gate_status(profile)})
        elif path == "/api/portals":
            self._json(portal_list(ROOT))
        elif path == "/api/portals/sync-status":
            st = portal_sync.read_sync_status(Path(ROOT), settings=read_settings())
            st["running"] = _SYNC_RUNNING
            self._json(st)
        elif path == "/api/alerts/first5":
            import notifications as _notif
            offers = read_offers() or []
            try:
                lim = max(1, min(15, int(qs.get("limit", ["5"])[0] or "5")))
            except ValueError:
                lim = 5
            alerts = _notif.select_first5_fast_alerts(offers, limit=lim, root=Path(ROOT))
            self._json({"ok": True, "count": len(alerts), "alerts": alerts})
        elif path == "/api/market/reality":
            offers = read_offers() or []
            rem_only = (qs.get("remote", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            sp_only = (qs.get("spain", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            sen_f = (qs.get("seniority", [""])[0] or "").strip().lower()
            try:
                min_sal = int(qs.get("min_salary", ["0"])[0] or "0")
            except ValueError:
                min_sal = 0
            total = len(offers)
            matched = 0
            for o in offers:
                if rem_only and not o.get("remote") and o.get("workplace") != "remote":
                    continue
                if sp_only and not _is_spain_offer(o):
                    continue
                if sen_f and str(o.get("seniority") or "").lower() != sen_f:
                    continue
                if min_sal > 0:
                    sal = o.get("salary")
                    s_max = 0
                    if isinstance(sal, dict):
                        s_max = int(sal.get("max") or sal.get("min") or 0)
                    elif isinstance(sal, (int, float)):
                        s_max = int(sal)
                    if s_max < min_sal:
                        continue
                matched += 1
            pct = round((100.0 * matched / total), 1) if total else 0.0
            self._json({"ok": True, "total_catalog": total, "matching_count": matched, "market_pct": pct})
        elif path == "/api/flashcards/due":
            raw_sk = (qs.get("skills", [""])[0] or "").strip()
            focus = [s.strip() for s in raw_sk.split(",") if s.strip()]
            try:
                lim = max(1, min(10, int(qs.get("limit", ["5"])[0] or "5")))
            except ValueError:
                lim = 5
            fc_state = flashcards_engine.load_flashcards_state(root=Path(ROOT))
            self._json(flashcards_engine.select_due_cards(fc_state, focus_skills=focus, limit=lim))
        elif path == "/api/portfolio/export":
            master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
            try:
                prof = profile_writer.read_profile()
            except OSError:
                prof = {}
            html_out = portfolio_builder.build_portfolio_html(master, profile=prof)
            self._json({"ok": True, "filename": "portfolio.html", "html": html_out})
        elif path == "/api/profile/export-autofill":
            master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
            try:
                prof = profile_writer.read_profile()
            except OSError:
                prof = {}
            settings = read_settings()
            db = settings.get("dealbreakers") if isinstance(settings.get("dealbreakers"), dict) else {}
            payload = autofill_profile_exporter.export_job_autofill_profile(prof, master_resume=master, dealbreakers=db)
            self._json({"ok": True, "filename": "autojob-autofill-profile.json", "profile": payload})
        elif path == "/api/interview/system-design":
            q_txt = (qs.get("q", [""])[0] or "").strip()
            comp = (qs.get("company", [""])[0] or "").strip()
            try:
                lim = max(1, min(15, int(qs.get("limit", ["6"])[0] or "6")))
            except ValueError:
                lim = 6
            self._json(system_design_kb.search_kb(q_txt, company=comp, limit=lim))
        elif path == "/api/interview/company-coding":
            comp = (qs.get("company", [""])[0] or "").strip()
            diff = (qs.get("difficulty", [""])[0] or "").strip()
            topic = (qs.get("topic", [""])[0] or "").strip()
            try:
                lim = max(1, min(20, int(qs.get("limit", ["8"])[0] or "8")))
            except ValueError:
                lim = 8
            self._json(leetcode_kb.query_company_coding(company=comp, difficulty=diff, topic=topic, limit=lim))
        elif path == "/api/portals/doctor":
            st = portal_sync.read_sync_status(Path(ROOT), settings=read_settings())
            reg = portal_list(ROOT).get("portals", [])
            health_map = st.get("portal_health") if isinstance(st.get("portal_health"), dict) else {}
            by_portal_tot = st.get("by_portal") if isinstance(st.get("by_portal"), dict) else {}
            rows = []
            for p in reg:
                pid = str(p.get("id") or "")
                h = health_map.get(pid) or {}
                enabled = bool(p.get("enabled", True))
                status = h.get("status") or ("disabled" if not enabled else ("ok" if by_portal_tot.get(pid, 0) > 0 else "pending"))
                rows.append({
                    "id": pid,
                    "name": p.get("name") or pid,
                    "type": p.get("type") or "api",
                    "enabled": enabled,
                    "status": status,
                    "fetched": int(h.get("count") or 0),
                    "total_seen": int(by_portal_tot.get(pid) or 0),
                    "latency_ms": int(h.get("latency_ms") or 0),
                    "error": str(h.get("error") or ""),
                })
            self._json({
                "ok": True,
                "last_sync_at": st.get("last_sync_at"),
                "total_seen": int(st.get("total_seen") or 0),
                "portals": rows,
            })
        elif path == "/api/saved-searches":
            self._json(saved_list(ROOT))
        elif path == "/api/favorites":
            favs = read_favorites(ROOT)
            self._json({"ok": True, "favorites": favs, "keys": [_favorite_key(x) for x in favs]})
        elif path == "/api/pipeline/summary":
            self._json(build_pipeline_summary(ROOT))
        elif path == "/api/market/trends":
            self._json(build_market_trends(ROOT))
        elif path == "/api/telegram/status":
            self._json(telegram_status(ROOT))
        elif path == "/api/report":
            self._json({"exists": os.path.exists(REPORT_PATH)})
        elif path == "/api/settings":
            self._json(read_settings())
        elif path == "/api/preferences/dealbreakers":
            rules = (read_settings() or {}).get("dealbreakers") or {}
            self._json({"ok": True, "dealbreakers": rules})
        elif path == "/api/document":
            rel = (qs.get("path", [""])[0] or "")
            try:
                full = resolve_document(rel)
            except ValueError:
                return self._json({"error": "bad path"}, 400)
            except FileNotFoundError:
                return self._json({"error": "not found"}, 404)
            ext = os.path.splitext(full)[1].lower()
            ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)
        elif path == "/api/models":
            self._json({"models": list_models()})
        elif path == "/api/auth":
            self._json(list_providers())
        elif path == "/api/ai/status":
            gateway = lg.LLMGateway()
            self._json(gateway.get_status())
        elif path == "/api/ai/cloud-models":
            prov = (qs.get("provider", [""])[0] or "").strip().lower()
            cfg = lg.GatewayConfig.load(Path(ROOT))
            if prov and prov in lg.CLOUD_PROVIDERS:
                cfg["cloud_provider"] = prov
                cfg["cloud_base_url"] = lg.CLOUD_PROVIDERS[prov]["base_url"]
                cfg["cloud_model"] = lg.CLOUD_PROVIDERS[prov]["default_model"]
                cfg["cloud_api_key"] = lg.resolve_cloud_api_key(prov, root=Path(ROOT))
            gateway = lg.LLMGateway(config=cfg)
            models = gateway.list_cloud_models()
            self._json({
                "ok": True,
                "provider": gateway.cloud_provider,
                "models": models,
                "configured": gateway.has_cloud_api_key(),
            })
        elif path == "/api/salary":
            company = (qs.get("company", [""])[0] or "").strip()
            role = (qs.get("role", ["software-engineer"])[0] or "software-engineer").strip()
            region = (qs.get("region", [""])[0] or "").strip()
            if not company:
                return self._json({"ok": False, "error": "company is required"}, 400)
            res = spain_salary_sync.lookup_company_intel(company, role=role, region=region)
            res["ok"] = True
            self._json(res)
        elif path == "/api/company/intel":
            company = (qs.get("company", [""])[0] or "").strip()
            role = (qs.get("role", ["software-engineer"])[0] or "software-engineer").strip()
            region = (qs.get("region", [""])[0] or "").strip()
            if not company:
                return self._json({"ok": False, "error": "company is required"}, 400)
            res = company_intel.get_company_brief(company, role=role, region=region, root=Path(ROOT))
            res["ok"] = True
            self._json(res)
        elif path == "/api/ai/vector-profile":
            engine = ve.LocalVectorEngine(root=Path(ROOT))
            rep = engine.get_profile_representation()
            self._json({
                "mode": rep.get("mode"),
                "digest": rep.get("digest"),
                "summary_length": rep.get("summary_length"),
                "has_dense_vector": bool(rep.get("dense_vector")),
                "sparse_terms_count": len(rep.get("sparse_vector", {})),
                "ollama_alive": engine.ollama.is_alive(),
            })
        elif path == "/api/cv/master":
            resume = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
            self._json({"ok": True, "resume": resume})
        elif path == "/api/cv/stories":
            resume = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
            self._json({"ok": True, "stories": resume.get("stories") or []})
        elif path == "/api/tracker/snapshots":
            self._json({"ok": True, "snapshots": lc.load_application_snapshots(Path(ROOT))})
        elif path == "/api/cv/templates":
            self._json({"ok": True, "templates": cv_tailor.list_templates()})
        elif path == "/api/interview/history":
            slug = (qs.get("slug", [""])[0] or "").strip()
            if slug:
                sess = interview_coach.load_interview_session(slug, root=Path(ROOT))
                if not sess:
                    return self._json({"ok": False, "error": "sesión no encontrada"}, 404)
                return self._json({
                    "ok": True,
                    "session": sess,
                    "summary": interview_coach.compute_session_summary(sess),
                })
            sessions = interview_coach.list_interview_sessions(root=Path(ROOT))
            self._json({"ok": True, "sessions": sessions})
        elif path == "/api/campaigns":
            self._json({
                "ok": True,
                "variables": list(outreach_composer.AVAILABLE_VARIABLES),
                "templates": outreach_composer.DEFAULT_TEMPLATES,
                "campaigns": outreach_composer.list_campaigns(root=Path(ROOT)),
            })
        elif path.startswith("/api/campaigns/"):
            m = re.fullmatch(r"/api/campaigns/([A-Za-z0-9_-]+)(?:/(eml|export\.csv))?", path)
            if not m:
                return self._json({"ok": False, "error": "campaña no válida"}, 404)
            cslug, sub = m.group(1), m.group(2)
            camp = outreach_composer.load_campaign(cslug, root=Path(ROOT))
            if not camp:
                return self._json({"ok": False, "error": "campaña no encontrada"}, 404)
            if sub == "export.csv":
                csv_text = outreach_composer.export_campaign_csv(camp)
                return self._send(
                    200,
                    csv_text.encode("utf-8"),
                    "text/csv; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="outreach_{cslug}.csv"'},
                )
            if sub == "eml":
                comp_q = (qs.get("company", [""])[0] or "").strip()
                item = next(
                    (it for it in (camp.get("items") or []) if it.get("company_id") == comp_q or (it.get("company") or "").lower() == comp_q.lower()),
                    None,
                )
                if not item:
                    return self._json({"ok": False, "error": "empresa no encontrada en campaña"}, 404)
                subj = item.get("subject") or f"Candidatura espontánea · {camp.get('role_title', '')} | {item.get('company', '')}"
                body_txt = item.get("body") or ""
                if not body_txt:
                    master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                    sample = outreach_composer.render_outreach_sample(
                        {"id": item.get("company_id"), "name": item.get("company"), "cities": item.get("cities") or [], "sector": item.get("sector") or ""},
                        role_title=str(camp.get("role_title") or "AI Engineer"),
                        subject_tpl=camp.get("subject_tpl"),
                        body_tpl=camp.get("body_tpl"),
                        resume=master,
                        language=str(camp.get("language") or "es"),
                        to_email=str(item.get("to_email") or ""),
                        root=Path(ROOT),
                    )
                    subj, body_txt = sample["subject"], sample["body"]
                master_res = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                ct = master_res.get("contact") if isinstance(master_res.get("contact"), dict) else {}
                eml_bytes = outreach_composer.build_eml_bytes(
                    subj,
                    body_txt,
                    to_email=str(item.get("to_email") or ""),
                    sender_name=str(ct.get("name") or ""),
                    sender_email=str(ct.get("email") or ""),
                )
                safe_fname = re.sub(r"[^A-Za-z0-9_-]+", "_", str(item.get("company_id") or "draft")).strip("_")
                return self._send(
                    200,
                    eml_bytes,
                    "message/rfc822",
                    extra_headers={"Content-Disposition": f'attachment; filename="borrador_{safe_fname}.eml"'},
                )
            self._json({"ok": True, "campaign": camp})
        elif path == "/api/yc/companies":
            q = (qs.get("q", [""])[0] or "").strip()
            batch = (qs.get("batch", [""])[0] or "").strip()
            industry = (qs.get("industry", [""])[0] or "").strip()
            country = (qs.get("country", [""])[0] or "").strip()
            hiring_only = (qs.get("hiring", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            eu_remote_only = (qs.get("eu_remote", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            has_email_only = (qs.get("has_email", [""])[0] or "").strip().lower() in ("1", "true", "yes")
            sort_by = (qs.get("sort", ["batch_desc"])[0] or "batch_desc").strip()
            try:
                off_n = max(0, int(qs.get("offset", ["0"])[0]))
            except ValueError:
                off_n = 0
            try:
                lim_n = min(100, max(1, int(qs.get("limit", ["30"])[0])))
            except ValueError:
                lim_n = 30
            yc_res = yc_directory_sync.load_yc_companies(root=Path(ROOT), auto_sync=True)
            if not yc_res.get("ok"):
                return self._json({"ok": False, "error": yc_res.get("error") or "Error cargando YC"}, 502)
            vc_map = contact_verifier.load_verified_contacts_cache(root=Path(ROOT))
            payload = yc_directory_sync.query_yc_companies(
                yc_res.get("companies") or [],
                q=q,
                batch=batch,
                industry=industry,
                country=country,
                hiring_only=hiring_only,
                eu_remote_only=eu_remote_only,
                verified_contacts=vc_map,
                has_email_only=has_email_only,
                sort=sort_by,
                offset=off_n,
                limit=lim_n,
            )
            payload["synced_at"] = yc_res.get("synced_at")
            self._json(payload)
        elif path == "/report":
            if not os.path.exists(REPORT_PATH):
                return self._send(404, "no report yet - run /html-report first", "text/plain")
            with open(REPORT_PATH, "rb") as f:
                self._send(200, f.read(), "text/html")
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        origin = self.headers.get("Origin") or self.headers.get("Referer")
        port = self.server.server_address[1] if self.server else 80
        if origin and not is_allowed_origin(origin, port):
            return self._json({"error": "forbidden"}, 403)
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/api/") and not self._authorized():
            return self._json({"error": "unauthorized"}, 401)
        try:
            return self._dispatch_post(path)
        except PayloadTooLargeError:
            return self._json({"error": "payload too large"}, 413)

    def _dispatch_post(self, path):
        if path == "/api/upload-cv":
            body = self._body(max_bytes=20 * 1024 * 1024)
            try:
                self._json(handle_upload(body, ROOT))
            except (ValueError, FileExistsError) as exc:
                print("upload-cv: %s" % exc, file=sys.stderr)
                return self._json({"error": str(exc)}, 400)
            except OSError:
                traceback.print_exc(file=sys.stderr)
                return self._json({"error": "internal error"}, 500)
        elif path == "/api/saved-searches":
            body = self._body()
            try:
                self._json(saved_post(body, ROOT))
            except ValueError as exc:
                print("saved-searches: %s" % exc, file=sys.stderr)
                return self._json({"error": "invalid request"}, 400)
        elif path == "/api/saved-searches/delete":
            self._json(saved_delete(self._body(), ROOT))
        elif path == "/api/saved-searches/toggle":
            self._json(saved_toggle(self._body(), ROOT))
        elif path == "/api/telegram-test":
            self._json(telegram_test(ROOT))
        elif path == "/api/settings":
            body = self._body()
            data = read_settings()
            if "model" in body:
                model = (body.get("model") or "").strip()
                if model:
                    data["model"] = model
                else:
                    data.pop("model", None)
            if "discord_webhook_url" in body:
                wurl = str(body.get("discord_webhook_url") or "").strip()
                if wurl:
                    data["discord_webhook_url"] = wurl
                else:
                    data.pop("discord_webhook_url", None)
            if "dream_companies" in body:
                dreams = notifications.parse_dream_companies(body.get("dream_companies"))
                if dreams:
                    data["dream_companies"] = dreams
                else:
                    data.pop("dream_companies", None)
            write_settings(data)
            self._json(data)
        elif path == "/api/preferences/dealbreakers":
            body = self._body()
            data = read_settings()
            raw_blocked = body.get("blocked_companies")
            if isinstance(raw_blocked, str):
                blocked = [x.strip() for x in raw_blocked.split(",") if x.strip()]
            elif isinstance(raw_blocked, list):
                blocked = [str(x).strip() for x in raw_blocked if str(x).strip()]
            else:
                blocked = []
            try:
                min_sal = int(body.get("min_salary_eur") or 0)
            except (TypeError, ValueError):
                min_sal = 0
            rules = {
                "min_salary_eur": max(0, min_sal),
                "no_onsite": bool(body.get("no_onsite", False)),
                "remote_only": bool(body.get("remote_only", False)),
                "hide_recruiters": bool(body.get("hide_recruiters", False)),
                "blocked_companies": blocked[:30],
            }
            data["dealbreakers"] = rules
            write_settings(data)
            _OFFERS_CACHE["key"] = None
            self._json({"ok": True, "dealbreakers": rules})
        elif path == "/api/profile":
            body = self._body()
            try:
                res = profile_writer.write_profile(body)
                try:
                    base_master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                    merged = resume_schema.merge_parsed_pdf_into_resume(base_master, body)
                    resume_schema.save_master_resume(merged, root=Path(ROOT))
                    _OFFERS_CACHE["key"] = None
                except Exception:
                    pass
                self._json(res)
            except (KeyError, ValueError) as exc:
                return self._json({"error": str(exc)}, 400)
            except OSError as exc:
                return self._json({"error": str(exc)}, 500)
        elif path == "/api/portals":
            body = self._body()
            portal_id = (body.get("id") or "").strip()
            if not portal_id:
                return self._json({"error": "id required"}, 400)
            try:
                self._json(portal_set_enabled(portal_id, bool(body.get("enabled"))))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
        elif path == "/api/portals/preview":
            body = self._body()
            query = (body.get("query") or "").strip()
            limit = int(body.get("limit") or 5)
            try:
                offers, errors = portal_fetch.fetch_all(query=query, limit=limit)
            except Exception as exc:  # a portal must not take the panel down
                return self._json({"error": str(exc), "offers": [], "errors": []}, 500)
            self._json({"offers": offers, "errors": errors})
        elif path == "/api/portals/sync":
            body = self._body()
            settings = read_settings()
            changed_settings = False
            if "auto_sync_enabled" in body:
                settings["auto_sync_enabled"] = bool(body["auto_sync_enabled"])
                changed_settings = True
            if "auto_sync_interval_hours" in body and body["auto_sync_interval_hours"] is not None:
                try:
                    settings["auto_sync_interval_hours"] = max(0.5, float(body["auto_sync_interval_hours"]))
                    changed_settings = True
                except (TypeError, ValueError):
                    pass
            if changed_settings:
                write_settings(settings)

            if body.get("config_only"):
                st = portal_sync.read_sync_status(Path(ROOT), settings=settings)
                st["running"] = _SYNC_RUNNING
                return self._json(st)

            raw_queries = body.get("queries")
            queries = [str(q).strip() for q in raw_queries if str(q).strip()] if isinstance(raw_queries, list) else None
            wait_sync = bool(body.get("wait", False))
            if wait_sync:
                res = trigger_portal_sync(queries=queries, background=False)
                return self._json(res)
            started = trigger_portal_sync(queries=queries, background=True)
            st = portal_sync.read_sync_status(Path(ROOT), settings=settings)
            st["running"] = _SYNC_RUNNING or started
            st["started"] = started
            return self._json(st)
        elif path == "/api/ai/config":
            body = self._body()
            data = read_settings()
            prov_id = (body.get("cloud_provider") or data.get("cloud_provider") or lg.DEFAULT_CLOUD_PROVIDER).strip().lower()
            if prov_id not in lg.CLOUD_PROVIDERS:
                prov_id = lg.DEFAULT_CLOUD_PROVIDER
            prov_meta = lg.CLOUD_PROVIDERS[prov_id]

            data["cloud_provider"] = prov_id
            if "cloud_base_url" in body:
                base_u = str(body.get("cloud_base_url") or "").strip() or prov_meta["base_url"]
                if not lg.is_safe_cloud_url(base_u):
                    return self._json({"ok": False, "error": "URL de API externa debe usar HTTPS válido"}, 400)
                data["cloud_base_url"] = base_u
            elif not data.get("cloud_base_url"):
                data["cloud_base_url"] = prov_meta["base_url"]

            if "cloud_model" in body and str(body.get("cloud_model") or "").strip():
                data["cloud_model"] = str(body.get("cloud_model")).strip()
            elif not data.get("cloud_model"):
                data["cloud_model"] = prov_meta["default_model"]

            raw_mode = str(body.get("ai_mode") or "").strip().lower()
            if raw_mode in lg.VALID_AI_MODES:
                data["ai_mode"] = raw_mode

            raw_key = str(body.get("api_key") or "").strip()
            if body.get("clear_key"):
                lg.upsert_dotenv_keys(Path(ROOT), {prov_meta["env_key"]: None})
                os.environ.pop(prov_meta["env_key"], None)
            elif raw_key:
                lg.upsert_dotenv_keys(Path(ROOT), {prov_meta["env_key"]: raw_key})
                os.environ[prov_meta["env_key"]] = raw_key
                if not raw_mode:
                    data["ai_mode"] = "api_first"

            write_settings(data)
            gateway = lg.LLMGateway()
            self._json({"ok": True, "status": gateway.get_status()})
        elif path == "/api/ai/test":
            body = self._body()
            cfg = lg.GatewayConfig.load(Path(ROOT))
            if body.get("cloud_provider") in lg.CLOUD_PROVIDERS:
                cfg["cloud_provider"] = body["cloud_provider"]
            if body.get("cloud_base_url"):
                cfg["cloud_base_url"] = str(body["cloud_base_url"]).strip()
            if body.get("cloud_model"):
                cfg["cloud_model"] = str(body["cloud_model"]).strip()
            if body.get("api_key"):
                cfg["cloud_api_key"] = str(body["api_key"]).strip()
            try:
                gateway = lg.LLMGateway(config=cfg)
                self._json(gateway.test_cloud_connection())
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/auth/login":
            try:
                open_provider_login()
            except OSError:
                traceback.print_exc(file=sys.stderr)
                return self._json({"error": "internal error"}, 500)
            self._json({"started": True})
        elif path == "/api/autofill":
            body = self._body()
            form_url = (body.get("url") or "").strip()
            if not form_url:
                return self._json({"ok": False, "error": "url required"}, 400)
            self._json(run_autofill(form_url))
        elif path == "/api/tracker/transition":
            body = self._body()
            company = (body.get("company") or "").strip()
            role = (body.get("role") or "").strip()
            to_status = (body.get("to_status") or "").strip()
            note = (body.get("note") or "").strip()
            force = bool(body.get("force", False))
            if not company or not to_status:
                return self._json({"ok": False, "error": "company y to_status son obligatorios"}, 400)
            try:
                res = lc.apply_transition(company=company, role=role, to_status=to_status, note=note, force=force)
                snap = body.get("snapshot")
                if isinstance(snap, dict):
                    try:
                        snap_path = lc.save_application_snapshot(company, role, snap, root=Path(ROOT))
                        if snap_path:
                            res["snapshot_path"] = str(snap_path.relative_to(Path(ROOT))).replace("\\", "/")
                    except Exception:
                        pass
                self._json(res)
            except (ValueError, KeyError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._json({"ok": False, "error": "internal error"}, 500)
        elif path == "/api/tracker/followup":
            body = self._body()
            company = (body.get("company") or "").strip()
            role = (body.get("role") or "").strip()
            channel = (body.get("channel") or "email").strip()
            if not company:
                return self._json({"ok": False, "error": "company es obligatorio"}, 400)
            try:
                res = lc.record_followup(company=company, role=role, channel=channel)
                self._json(res)
            except (ValueError, KeyError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._json({"ok": False, "error": "internal error"}, 500)
        elif path == "/api/jobs":
            body = self._body()
            command = (body.get("command") or "").strip()
            args_text = (body.get("args") or "").strip()
            model = (body.get("model") or "").strip() or None
            if command not in COMMANDS:
                return self._json({"error": "unknown command"}, 400)
            if command == "apply" and not args_text:
                return self._json({"error": "apply needs a posting URL"}, 400)
            meta = launch_job(command, args_text, model)
            self._json(public_meta(meta))
        elif path.startswith("/api/jobs/") and path.endswith("/answer"):
            jid = path[len("/api/jobs/"):-len("/answer")]
            if not valid_id(jid):
                return self._json({"error": "bad id"}, 404)
            text = (self._body().get("text") or "").strip()
            if not text:
                return self._json({"error": "empty answer"}, 400)
            try:
                meta = answer_job(jid, text)
            except KeyError:
                return self._json({"error": "unknown job"}, 404)
            except RuntimeError as exc:
                print("answer_job: %s" % exc, file=sys.stderr)
                return self._json({"error": "conflict"}, 409)
            self._json(public_meta(meta))
        elif path == "/api/ai/vector-rank":
            body = self._body()
            engine = ve.LocalVectorEngine(root=Path(ROOT))
            jobs_input = body.get("jobs")
            if not isinstance(jobs_input, list):
                resolved = seen_jobs_path()
                if resolved and os.path.isfile(resolved):
                    try:
                        with open(resolved, encoding="utf-8") as f:
                            doc = json.load(f)
                        seen = doc.get("seen") if isinstance(doc, dict) and "seen" in doc else doc
                        jobs_input = list(seen.values()) if isinstance(seen, dict) else (seen if isinstance(seen, list) else [])
                    except Exception:
                        jobs_input = []
                else:
                    jobs_input = []
            min_score = float(body.get("min_score", 0.0))
            limit = int(body.get("limit", 20))
            ranked = engine.rank_jobs(jobs_input, min_score=min_score)
            if limit > 0:
                ranked = ranked[:limit]
            self._json({"ranked": ranked, "total_ranked": len(ranked)})
        elif path == "/api/linkedin/inspect":
            body = self._body()
            raw_input = (body.get("url_or_text") or body.get("url") or "").strip()
            if not raw_input:
                return self._json({"ok": False, "error": "url_or_text es obligatorio"}, 400)
            try:
                job = linkedin_intake.fetch_linkedin_job(raw_input)
                engine = ve.LocalVectorEngine(root=Path(ROOT))
                ranked = engine.rank_jobs([job], min_score=0.0)
                if ranked:
                    job["vector_similarity"] = ranked[0].get("vector_similarity", 0.0)
                job["classification"] = offer_classify.classify_offer(job, job.get("description") or "")
                try:
                    master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                    ats_txt = resume_schema.render_ats_plaintext(master)
                    job["keyword_scan"] = keyword_scanner.scan_resume_against_job(
                        ats_txt,
                        job_title=str(job.get("title") or ""),
                        job_description=str(job.get("description") or ""),
                        explicit_skills=job.get("skills") if isinstance(job.get("skills"), list) else None,
                    )
                except Exception:
                    pass
                try:
                    if job.get("company"):
                        job["company_intel"] = company_intel.get_company_brief(
                            job["company"], root=Path(ROOT)
                        )
                except Exception:
                    pass
                self._json({"ok": True, "job": job})
            except linkedin_intake.LinkedInIntakeError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._json({"ok": False, "error": "internal error"}, 500)
        elif path == "/api/offer/inspect-form":
            body = self._body()
            form_url = (body.get("url") or "").strip()
            if not form_url:
                return self._json({"ok": False, "error": "url es obligatorio"}, 400)
            self._json(form_inspector.inspect_ats_form(form_url))
        elif path == "/api/cv/master":
            body = self._body()
            payload = body.get("resume")
            if not isinstance(payload, dict):
                return self._json({"ok": False, "error": "resume debe ser un objeto JSON"}, 400)
            try:
                resume_schema.save_master_resume(payload, root=Path(ROOT))
                _OFFERS_CACHE["key"] = None
                saved_resume = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                score = cv_scorer.score_resume(saved_resume)
                self._json({"ok": True, "resume": saved_resume, "score": score})
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/cv/score":
            body = self._body()
            resume_obj = body.get("resume")
            if resume_obj is not None and not isinstance(resume_obj, dict):
                return self._json({"ok": False, "error": "resume debe ser un objeto JSON"}, 400)
            target_resume = resume_obj or resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)

            pdf_path = None
            pdf_rel = (body.get("pdf_relpath") or "").strip()
            if pdf_rel:
                try:
                    pdf_path = Path(resolve_document(pdf_rel))
                except ValueError:
                    return self._json({"ok": False, "error": "ruta PDF no permitida"}, 400)
                except FileNotFoundError:
                    return self._json({"ok": False, "error": "PDF no encontrado"}, 404)

            typ_path = None
            typ_rel = (body.get("typ_relpath") or "").strip()
            if typ_rel:
                try:
                    typ_path = Path(resolve_document(typ_rel))
                except ValueError:
                    return self._json({"ok": False, "error": "ruta .typ no permitida"}, 400)
                except FileNotFoundError:
                    return self._json({"ok": False, "error": "archivo .typ no encontrado"}, 404)

            explicit_skills = [str(s).strip() for s in (body.get("explicit_skills") or []) if str(s).strip()] or None
            report = cv_scorer.score_resume(
                target_resume,
                job_description=str(body.get("job_description") or ""),
                job_title=str(body.get("job_title") or ""),
                explicit_skills=explicit_skills,
                pdf_path=pdf_path,
                typ_path=typ_path,
            )
            self._json({"ok": True, **report})
        elif path == "/api/cv/keyword-scan":
            body = self._body()
            job_title = str(body.get("job_title") or body.get("title") or "").strip()
            job_desc = str(body.get("job_description") or body.get("description") or "").strip()
            explicit = [str(s).strip() for s in (body.get("explicit_skills") or []) if str(s).strip()] or None
            resume_text = body.get("resume_text")
            if not isinstance(resume_text, str) or not resume_text.strip():
                master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                resume_text = resume_schema.render_ats_plaintext(master)
            scan = keyword_scanner.scan_resume_against_job(
                resume_text,
                job_title=job_title,
                job_description=job_desc,
                explicit_skills=explicit,
            )
            self._json({"ok": True, **scan})
        elif path == "/api/cv/render":
            body = self._body()
            resume_obj = body.get("resume")
            if resume_obj is not None and not isinstance(resume_obj, dict):
                return self._json({"ok": False, "error": "resume debe ser un objeto JSON"}, 400)
            target_resume = resume_obj or resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
            if body.get("persist_master") and isinstance(resume_obj, dict):
                resume_schema.save_master_resume(target_resume, root=Path(ROOT))
                _OFFERS_CACHE["key"] = None
            template_id = str(body.get("template_id") or "modern").strip()
            output_slug = str(body.get("output_slug") or target_resume.get("name_slug") or "studio").strip()
            job_title = str(body.get("job_title") or "").strip()
            job_desc = str(body.get("job_description") or "").strip()
            mask_contact = bool(body.get("mask_contact", False))
            res = cv_tailor.compile_and_verify_resume(
                target_resume,
                template_id=template_id,
                output_slug=output_slug,
                job_title=job_title,
                job_description=job_desc,
                mask_contact=mask_contact,
                root=Path(ROOT),
            )
            self._json(res)
        elif path == "/api/cv/stories":
            body = self._body()
            stories = body.get("stories")
            if not isinstance(stories, list):
                return self._json({"ok": False, "error": "stories debe ser una lista"}, 400)
            saved = resume_schema.add_or_update_stories(stories, root=Path(ROOT))
            self._json({"ok": True, "stories": saved})
        elif path == "/api/cv/undo":
            body = self._body()
            restored = resume_schema.restore_previous_master_resume(root=Path(ROOT))
            if not restored:
                return self._json({"ok": False, "error": "No hay una versión anterior guardada"}, 404)
            _OFFERS_CACHE["key"] = None
            tid = str(body.get("template_id") or "modern").strip()
            res = cv_tailor.compile_and_verify_resume(restored, template_id=tid, root=Path(ROOT))
            res["restored"] = True
            self._json(res)
        elif path == "/api/outreach/pitch":
            body = self._body()
            offer_obj = body.get("offer") if isinstance(body.get("offer"), dict) else {
                "company": body.get("company") or "",
                "title": body.get("title") or body.get("role") or "",
                "skills": body.get("skills") or [],
            }
            lang = str(body.get("language") or "es").strip()
            tone = str(body.get("tone") or "professional").strip().lower()
            use_ai = bool(body.get("use_ai", False))
            res = outreach_composer.build_proof_of_work_pitch(
                offer_obj,
                language=lang,
                tone=tone,
                use_ai=use_ai,
                root=Path(ROOT),
            )
            self._json(res)
        elif path == "/api/offers/compare":
            body = self._body()
            try:
                self._json(compare_offers_payload(body.get("offers"), body.get("keys")))
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/interview/negotiation":
            body = self._body()
            self._json(build_negotiation_playbook(body))
        elif path == "/api/cv/refine-bullet":
            body = self._body()
            bullet_txt = str(body.get("bullet") or "").strip()
            lang = str(body.get("language") or "es").strip()
            if body.get("diagnose_only"):
                diag = bullet_refiner.diagnose_bullet(bullet_txt, language=lang)
                return self._json({"ok": True, "diagnosis": diag})
            if not bullet_txt:
                return self._json({"ok": False, "error": "bullet es obligatorio"}, 400)
            kws = [str(s).strip() for s in (body.get("target_keywords") or []) if str(s).strip()] or None
            res = bullet_refiner.refine_bullet_local(
                bullet_txt,
                role=str(body.get("role") or "").strip(),
                company=str(body.get("company") or "").strip(),
                language=lang,
                target_keywords=kws,
                extra_context=str(body.get("extra_context") or "").strip(),
            )
            self._json(res)
        elif path == "/api/cv/skill-explore":
            body = self._body()
            role_title = str(body.get("role_title") or body.get("role") or "").strip()
            res = bullet_refiner.explore_role_skills(role_title, root=Path(ROOT))
            self._json(res)
        elif path == "/api/interview/start":
            body = self._body()
            company = str(body.get("company") or "").strip()
            role = str(body.get("role") or body.get("title") or "").strip()
            desc = str(body.get("description") or "").strip()
            skills = [str(s).strip() for s in (body.get("skills") or []) if str(s).strip()]
            lang = str(body.get("language") or "es").strip()
            mode = str(body.get("mode") or "technical").strip().lower()
            count = int(body.get("count") or 6)
            use_ai = bool(body.get("use_ai", True))
            if not role and not company:
                return self._json({"ok": False, "error": "role o company es obligatorio"}, 400)
            gen = interview_coach.generate_interview_questions(
                {"company": company, "title": role, "description": desc, "skills": skills},
                count=count,
                language=lang,
                mode=mode,
                root=Path(ROOT),
                use_ai=use_ai,
            )
            slug = str(body.get("slug") or interview_coach.slugify_session(company, role)).strip()
            session_data = {
                "slug": slug,
                "company": company,
                "role": role,
                "description": desc[:2000],
                "language": lang,
                "from_ai": gen.get("from_ai", False),
                "matched_skills": gen.get("matched_skills", []),
                "gap_skills": gen.get("gap_skills", []),
                "questions": gen.get("questions", []),
                "attempts": [],
            }
            try:
                interview_coach.save_interview_session(slug, session_data, root=Path(ROOT))
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            saved_session = interview_coach.load_interview_session(slug, root=Path(ROOT)) or session_data
            self._json({"ok": True, "slug": slug, "session": saved_session})
        elif path == "/api/interview/evaluate":
            body = self._body()
            slug = str(body.get("slug") or "").strip()
            qid = str(body.get("question_id") or "q1").strip()
            answer = str(body.get("answer") or "").strip()
            if not answer:
                return self._json({"ok": False, "error": "answer es obligatorio"}, 400)
            lang = str(body.get("language") or "es").strip()
            dur = body.get("duration_seconds")
            use_ai = bool(body.get("use_ai", False))
            sess = interview_coach.load_interview_session(slug, root=Path(ROOT)) if slug else None
            q_obj = None
            prev_score = None
            if sess:
                q_obj = next((q for q in (sess.get("questions") or []) if q.get("id") == qid), None)
                prev_attempts = [a for a in (sess.get("attempts") or []) if isinstance(a, dict) and a.get("question_id") == qid]
                if prev_attempts:
                    prev_score = prev_attempts[-1].get("total_score")
            if not q_obj:
                q_obj = {
                    "id": qid,
                    "question": str(body.get("question") or ""),
                    "target_keywords": [str(k).strip() for k in (body.get("target_keywords") or []) if str(k).strip()],
                }
            ev = interview_coach.evaluate_answer(
                q_obj,
                answer,
                duration_seconds=float(dur) if dur is not None else None,
                previous_score=float(prev_score) if prev_score is not None else None,
                language=lang,
                use_ai=use_ai,
            )
            summary = None
            if sess is not None:
                attempts = list(sess.get("attempts") or [])
                attempts.append({
                    "question_id": qid,
                    "answer": answer,
                    "total_score": ev["total_score"],
                    "grade": ev["grade"],
                    "redo_gain": ev.get("redo_gain"),
                    "star": ev["star"],
                    "keywords": ev["keywords"],
                    "fillers": ev["fillers"],
                    "pace": ev["pace"],
                    "has_metric": ev["has_metric"],
                    "tips": ev["tips"],
                    "ai_feedback": ev.get("ai_feedback"),
                })
                sess["attempts"] = attempts[-50:]
                interview_coach.save_interview_session(slug, sess, root=Path(ROOT))
                sess = interview_coach.load_interview_session(slug, root=Path(ROOT)) or sess
                summary = interview_coach.compute_session_summary(sess)
            self._json({"ok": True, "evaluation": ev, "session": sess, "summary": summary})
        elif path == "/api/campaigns/preview-market":
            body = self._body()
            city = str(body.get("city") or "").strip()
            radius_km = float(body.get("radius_km") if body.get("radius_km") is not None else 50.0)
            role_title = str(body.get("role_title") or body.get("role") or "AI Engineer").strip()
            secs = [str(s).strip() for s in (body.get("sectors_excluded") or []) if str(s).strip()]
            man_ex = [str(s).strip() for s in (body.get("manual_excluded") or []) if str(s).strip()]
            man_in = [str(s).strip() for s in (body.get("manual_included") or []) if str(s).strip()]
            lang = str(body.get("language") or "es").strip()
            use_ai_al = bool(body.get("use_ai_aliases", False))
            res = spontaneous_engine.target_companies(
                city=city,
                radius_km=radius_km,
                role_title=role_title,
                sectors_excluded=secs,
                manual_excluded=man_ex,
                manual_included=man_in,
                language=lang,
                use_ai_aliases=use_ai_al,
                root=Path(ROOT),
            )
            # Also preview 3 outreach samples on top eligible companies
            if res.get("ok"):
                master = resume_schema.load_or_build_master_resume(Path(ROOT), persist=False)
                subj_tpl = body.get("subject_tpl") or None
                body_tpl = body.get("body_tpl") or None
                samples = [
                    outreach_composer.render_outreach_sample(
                        comp,
                        role_title=role_title,
                        subject_tpl=subj_tpl,
                        body_tpl=body_tpl,
                        resume=master,
                        language=lang,
                        use_ai=bool(body.get("use_ai", False)),
                        root=Path(ROOT),
                    )
                    for comp in (res.get("companies") or [])[:3]
                ]
                res["samples"] = samples
            self._json(res)
        elif path == "/api/campaigns/create":
            body = self._body()
            role_title = str(body.get("role_title") or body.get("role") or "").strip()
            if not role_title:
                return self._json({"ok": False, "error": "role_title es obligatorio"}, 400)
            try:
                camp = outreach_composer.create_campaign(
                    role_title=role_title,
                    city=str(body.get("city") or "").strip(),
                    radius_km=float(body.get("radius_km") if body.get("radius_km") is not None else 50.0),
                    language=str(body.get("language") or "es").strip(),
                    sectors_excluded=[str(s).strip() for s in (body.get("sectors_excluded") or []) if str(s).strip()],
                    manual_excluded=[str(s).strip() for s in (body.get("manual_excluded") or []) if str(s).strip()],
                    manual_included=[str(s).strip() for s in (body.get("manual_included") or []) if str(s).strip()],
                    subject_tpl=body.get("subject_tpl") or None,
                    body_tpl=body.get("body_tpl") or None,
                    sample_limit=int(body.get("sample_limit") or 6),
                    use_ai=bool(body.get("use_ai", False)),
                    slug=(str(body.get("slug") or "").strip() or None),
                    root=Path(ROOT),
                )
                self._json({"ok": True, "campaign": camp})
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/campaigns/add-company":
            body = self._body()
            try:
                camp = outreach_composer.add_company_to_campaign(
                    body,
                    slug=str(body.get("slug") or "yc_outreach").strip(),
                    role_title=str(body.get("role_title") or "Software / AI Engineer").strip(),
                    language=str(body.get("language") or "es").strip(),
                    use_ai=bool(body.get("use_ai", False)),
                    root=Path(ROOT),
                )
                self._json({"ok": True, "campaign": camp})
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path.startswith("/api/campaigns/"):
            m = re.fullmatch(r"/api/campaigns/([A-Za-z0-9_-]+)/(exclusions|samples|item-status)", path)
            if not m:
                return self._json({"ok": False, "error": "ruta de campaña no válida"}, 404)
            cslug, action = m.group(1), m.group(2)
            body = self._body()
            try:
                if action == "exclusions":
                    camp = outreach_composer.update_campaign_exclusions(
                        cslug,
                        sectors_excluded=body.get("sectors_excluded"),
                        manual_excluded=body.get("manual_excluded"),
                        manual_included=body.get("manual_included"),
                        root=Path(ROOT),
                    )
                elif action == "samples":
                    camp = outreach_composer.refresh_campaign_samples(
                        cslug,
                        subject_tpl=str(body.get("subject_tpl") or ""),
                        body_tpl=str(body.get("body_tpl") or ""),
                        company_id=(str(body.get("company_id") or "").strip() or None),
                        use_ai=bool(body.get("use_ai", False)),
                        root=Path(ROOT),
                    )
                else:  # item-status
                    comp_id = str(body.get("company_id") or body.get("company") or "").strip()
                    st = str(body.get("status") or "").strip()
                    if not comp_id or not st:
                        return self._json({"ok": False, "error": "company_id y status son obligatorios"}, 400)
                    camp = outreach_composer.update_campaign_item_status(
                        cslug,
                        company_id=comp_id,
                        status=st,
                        subject=body.get("subject"),
                        body=body.get("body"),
                        sync_tracker=bool(body.get("sync_tracker", True)),
                        root=Path(ROOT),
                    )
                self._json({"ok": True, "campaign": camp})
            except FileNotFoundError as exc:
                self._json({"ok": False, "error": str(exc)}, 404)
            except (ValueError, KeyError) as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/cv/tailor":
            body = self._body()
            job = body.get("job")
            if not isinstance(job, dict):
                raw_input = (body.get("url_or_text") or body.get("url") or "").strip()
                if not raw_input:
                    return self._json({"ok": False, "error": "job o url_or_text es obligatorio"}, 400)
                try:
                    job = linkedin_intake.fetch_linkedin_job(raw_input)
                except linkedin_intake.LinkedInIntakeError as exc:
                    return self._json({"ok": False, "error": str(exc)}, 400)
            confirmed_skills = [str(s).strip() for s in (body.get("confirmed_skills") or []) if str(s).strip()] or None
            forbidden_skills = [str(s).strip() for s in (body.get("forbidden_skills") or []) if str(s).strip()] or None
            extra_context = str(body.get("extra_context") or "").strip()
            template_id = str(body.get("template_id") or "").strip() or None
            try:
                res = cv_tailor.tailor_cv(
                    job,
                    root=Path(ROOT),
                    confirmed_skills=confirmed_skills,
                    forbidden_skills=forbidden_skills,
                    extra_context=extra_context,
                    template_id=template_id,
                )
                self._json(res)
            except cv_tailor.CVTailorError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
            except ConnectionError as exc:
                self._json({"ok": False, "error": str(exc)}, 503)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._json({"ok": False, "error": "internal error"}, 500)
        elif path == "/api/ai/generate":
            body = self._body()
            prompt = (body.get("prompt") or "").strip()
            if not prompt:
                return self._json({"error": "prompt is required"}, 400)
            system_prompt = (body.get("system") or "").strip()
            tier = int(body.get("tier", 2))
            gateway = lg.LLMGateway()
            try:
                res = gateway.generate(prompt, system_prompt=system_prompt, tier=tier)
                self._json({"response": res, "tier": tier})
            except Exception:
                traceback.print_exc(file=sys.stderr)
                self._json({"error": "internal error"}, 500)
        elif path == "/api/favorites/toggle":
            body = self._body()
            try:
                res = toggle_favorite(ROOT, body)
                if res.get("favorited"):
                    target_fav = (res.get("favorites") or [{}])[0]
                    try:
                        feedback_ranker.record_feedback(ROOT, target_fav or body.get("offer") or body, "favorite")
                        _OFFERS_CACHE["key"] = None
                    except Exception:
                        pass
                self._json(res)
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/favorites/check":
            self._json(check_favorite_links(ROOT))
        elif path == "/api/favorites/prune":
            self._json(prune_closed_favorites(ROOT))
        elif path == "/api/favorites/priority":
            body = self._body()
            try:
                res = set_favorite_priority(ROOT, body.get("key"), body.get("priority"))
                self._json(res)
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/notifications/test":
            body = self._body()
            settings = read_settings()
            wurl = str(body.get("webhook_url") or settings.get("discord_webhook_url") or os.environ.get("DISCORD_WEBHOOK_URL") or "").strip()
            if not wurl:
                return self._json({"ok": False, "error": "Configura primero la URL del webhook Discord"}, 400)
            sample_offer = [{
                "title": "Alerta de prueba (AI / Software Engineer)",
                "company": "AutoJob Notificaciones",
                "location": "Remoto · España",
                "unified_match_pct": 95,
                "url": "https://github.com/cpvcristian1/ai-job-search",
                "_alert_reason": "dream_company",
            }]
            res = notifications.send_discord_webhook(wurl, sample_offer, title="Prueba de alerta AutoJob")
            self._json(res, 200 if res.get("ok") else 400)
        elif path == "/api/feedback":
            body = self._body()
            label = str(body.get("label") or "").strip().lower()
            offer = body.get("offer") if isinstance(body.get("offer"), dict) else body
            try:
                res = feedback_ranker.record_feedback(ROOT, offer, label)
                _OFFERS_CACHE["key"] = None
                self._json(res)
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/feedback/reset":
            res = feedback_ranker.reset_feedback(ROOT)
            _OFFERS_CACHE["key"] = None
            self._json(res)
        elif path == "/api/yc/sync":
            body = self._body()
            res = yc_directory_sync.sync_yc_directory(
                include_all=bool(body.get("all", False)),
                force=bool(body.get("force", True)),
                root=Path(ROOT),
            )
            self._json(res, 200 if res.get("ok") else 502)
        elif path == "/api/contacts/discover":
            body = self._body()
            batch_in = body.get("companies")
            force_f = bool(body.get("force", False))
            if isinstance(batch_in, list) and batch_in:
                results = []
                for entry in batch_in[:5]:
                    if not isinstance(entry, dict):
                        continue
                    target = str(entry.get("website") or entry.get("domain") or "").strip()
                    comp = str(entry.get("company") or entry.get("name") or "").strip()
                    if not target:
                        continue
                    try:
                        results.append(contact_verifier.discover_company_contacts(target, company=comp, root=Path(ROOT), force=force_f))
                    except ValueError as exc:
                        results.append({"ok": False, "domain": target, "error": str(exc)})
                return self._json({"ok": True, "contacts": results})
            target = str(body.get("website") or body.get("domain") or "").strip()
            comp = str(body.get("company") or body.get("name") or "").strip()
            if not target:
                return self._json({"ok": False, "error": "domain o website es obligatorio"}, 400)
            try:
                res = contact_verifier.discover_company_contacts(target, company=comp, root=Path(ROOT), force=force_f)
                self._json({"ok": True, "contact": res})
            except ValueError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/yc/add-ats":
            body = self._body()
            provider = str(body.get("ats_provider") or body.get("provider") or "").strip().lower()
            token = str(body.get("ats_token") or body.get("token") or "").strip()
            company = str(body.get("company") or token).strip()
            note = str(body.get("note") or "YC Direct Careers ATS").strip()
            allowed_providers = {"greenhouse", "ashby", "lever", "workable", "smartrecruiters", "personio", "recruitee", "bamboohr"}
            if provider not in allowed_providers:
                return self._json({"ok": False, "error": f"Proveedor ATS no soportado: {provider}"}, 400)
            try:
                ats_scan._validate_greenhouse_token(token)
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            ats_path = Path(ROOT) / "ats_portals.json"
            data = {"version": 1, "boards": []}
            if ats_path.is_file():
                try:
                    loaded = json.loads(ats_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict) and isinstance(loaded.get("boards"), list):
                        data = loaded
                except (OSError, ValueError):
                    pass
            boards = data["boards"]
            exists = any(
                isinstance(b, dict)
                and str(b.get("provider") or "").lower() == provider
                and str(b.get("token") or "").lower() == token.lower()
                for b in boards
            )
            added = False
            if not exists:
                boards.append({"company": company, "token": token, "provider": provider, "note": note})
                fd, tmp = tempfile.mkstemp(dir=str(ats_path.parent), prefix=".ats_", suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    os.replace(tmp, str(ats_path))
                except BaseException:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                    raise
                added = True
            self._json({"ok": True, "added": added, "already_exists": exists, "total_boards": len(boards)})
        elif path == "/api/offers/decision-maker":
            body = self._body()
            offer_in = body.get("offer") if isinstance(body.get("offer"), dict) else None
            key_q = str(body.get("key") or "").strip()
            catalog = _OFFERS_CACHE.get("offers") or []
            if offer_in is None and key_q:
                catalog = read_offers() or []
                offer_in = next((o for o in catalog if o.get("key") == key_q), None)
            if not isinstance(offer_in, dict):
                return self._json({"ok": False, "error": "offer o key válido es obligatorio"}, 400)
            res = hiring_manager_finder.resolve_decision_maker(
                offer_in,
                root=Path(ROOT),
                force=bool(body.get("force", False)),
                check_public_pages=bool(body.get("check_public_pages", True)),
                catalog=catalog or None,
            )
            self._json(res)
        elif path == "/api/contacts/permutate":
            body = self._body()
            first = str(body.get("first_name") or "").strip()
            last = str(body.get("last_name") or "").strip()
            dom = str(body.get("domain") or "").strip()
            if not first or not dom:
                return self._json({"ok": False, "error": "first_name y domain son obligatorios"}, 400)
            try:
                cands = email_permutator.generate_email_permutations(
                    first,
                    last,
                    dom,
                    detected_pattern=str(body.get("detected_pattern") or ""),
                )
            except ValueError as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            verify_flag = bool(body.get("verify_mailbox", False))
            mx_ok = False
            if verify_flag and cands:
                for idx, cand in enumerate(cands[:3]):
                    try:
                        v = email_permutator.verify_email_candidate(cand["email"], dom, root=Path(ROOT))
                        cand["mx_verified"] = v["mx_verified"]
                        cand["mailbox_status"] = v["mailbox_status"]
                        if idx == 0:
                            mx_ok = bool(v["mx_verified"])
                    except Exception:
                        cand["mx_verified"] = False
                        cand["mailbox_status"] = "unknown"
            self._json({"ok": True, "domain": dom, "mx_verified": mx_ok, "candidates": cands})
        elif path == "/api/outreach/followups":
            body = self._body()
            offer_in = body.get("offer") if isinstance(body.get("offer"), dict) else {}
            res = outreach_composer.build_followup_sequence(
                offer_in,
                recipient_name=str(body.get("recipient_name") or ""),
                to_email=str(body.get("to_email") or ""),
                language=str(body.get("language") or "es"),
                root=Path(ROOT),
            )
            self._json(res)
        elif path == "/api/outreach/freelance-proposal":
            body = self._body()
            offer_in = body.get("offer") if isinstance(body.get("offer"), dict) else {}
            res = outreach_composer.build_freelance_proposal(
                offer_in,
                language=str(body.get("language") or "es"),
                root=Path(ROOT),
            )
            self._json(res)
        elif path == "/api/flashcards/answer":
            body = self._body()
            cid = str(body.get("card_id") or "").strip()
            if not cid:
                return self._json({"ok": False, "error": "card_id es obligatorio"}, 400)
            is_ok = bool(body.get("correct", False))
            fc_state = flashcards_engine.load_flashcards_state(root=Path(ROOT))
            flashcards_engine.record_answer(cid, is_ok, fc_state)
            flashcards_engine.save_flashcards_state(fc_state, root=Path(ROOT))
            self._json({"ok": True, "streak_days": fc_state.get("streak_days", 0), "card": fc_state["cards"].get(cid)})
        else:
            self._json({"error": "not found"}, 404)


def valid_id(jid):
    return bool(jid) and all(c in "0123456789abcdef" for c in jid) and len(jid) <= 16


def public_meta(meta):
    return {
        "id": meta.get("id"),
        "command": meta.get("command"),
        "args": meta.get("args"),
        "created": meta.get("created"),
        "status": meta.get("status"),
        "session_id": meta.get("session_id"),
        "returncode": meta.get("returncode"),
    }


def trigger_portal_sync(queries=None, background=True):
    """Run portal_sync.sync_all_portals safely without overlapping runs."""
    global _SYNC_RUNNING
    if not _SYNC_LOCK.acquire(blocking=False):
        return False

    def _run():
        global _SYNC_RUNNING
        _SYNC_RUNNING = True
        try:
            settings = read_settings()
            res = portal_sync.sync_all_portals(
                root=Path(ROOT),
                queries=queries,
                interval_hours=settings.get("auto_sync_interval_hours"),
                auto_sync_enabled=settings.get("auto_sync_enabled"),
            )
            _OFFERS_CACHE["key"] = None
            try:
                read_offers()
            except Exception:
                pass
            return res
        except Exception as exc:
            print("portal_sync error: %s" % exc, file=sys.stderr)
            return {"ok": False, "error": str(exc)}
        finally:
            _SYNC_RUNNING = False
            _SYNC_LOCK.release()

    if background:
        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return True
    return _run()


def _start_auto_sync_daemon():
    """Background daemon that pre-warms offers cache and periodically refreshes sources."""
    def _loop():
        try:
            read_offers()
        except Exception:
            pass
        time.sleep(6.0)
        while True:
            try:
                settings = read_settings()
                if portal_sync.is_sync_due(Path(ROOT), settings=settings):
                    trigger_portal_sync(background=False)
            except Exception as exc:
                print("auto_sync_daemon: %s" % exc, file=sys.stderr)
            time.sleep(900.0)  # Check every 15 minutes

    threading.Thread(target=_loop, daemon=True).start()


def main():
    try:
        port = int(os.environ.get("PORT") or os.environ.get("AUTOJOB_PORT") or 8931)
    except ValueError:
        port = 8931
    bind_host = (os.environ.get("AUTOJOB_BIND") or "127.0.0.1").strip() or "127.0.0.1"
    open_browser = True
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--no-browser":
            open_browser = False
        elif a.startswith("--port="):
            port = int(a.split("=", 1)[1])
        elif a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
            i += 1
        elif a.startswith("--bind="):
            bind_host = a.split("=", 1)[1]
        elif a == "--bind" and i + 1 < len(args):
            bind_host = args[i + 1]
            i += 1
        i += 1
    load_jobs()
    _start_auto_sync_daemon()
    if bind_host not in ("127.0.0.1", "localhost", "::1") and not get_api_token():
        print(
            "WARNING: Binding to non-loopback address without AUTOJOB_API_TOKEN set. "
            "Set AUTOJOB_API_TOKEN or settings.json api_token to protect API endpoints.",
            file=sys.stderr,
        )
    server = ThreadingHTTPServer((bind_host, port), Handler)
    print("⚡ AutoJob dashboard: http://%s:%d  (repo: %s)" % (bind_host, port, ROOT))
    if open_browser and bind_host in ("127.0.0.1", "localhost"):
        webbrowser.open("http://127.0.0.1:%d/" % port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
