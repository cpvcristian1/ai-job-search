#!/usr/bin/env python3
"""Local dashboard for ai-job-search: run opencode workflows from the browser.

stdlib only. No dependencies. Listens on 127.0.0.1 only.

Usage:
    python .opencode/dashboard/server.py [--port 8931] [--no-browser]
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS_DIR)

from upload_cv import save_cv, validate_cv_upload
import portal_fetch
import profile_writer
from profile_skills import load_profile_skills
import saved_searches
import telegram_notify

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
    meta = launch_job("setup", "")
    return {"saved": os.path.relpath(saved, base_dir),
            "job": public_meta(meta)}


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
        "Prueba", [{"title": "Mensaje de prueba", "company": "AI Job Search",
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


def read_offers(path=None):
    path = path or seen_jobs_path()
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    seen = data.get("seen", {}) if isinstance(data, dict) else {}
    offers = []
    for key, e in seen.items():
        if not isinstance(e, dict):
            continue
        offers.append(
            {
                "key": key,
                "title": e.get("title"),
                "company": e.get("company"),
                "url": e.get("url"),
                "fit": e.get("fit"),
                "status": e.get("status"),
                "portal": e.get("portal"),
                "first_seen": e.get("first_seen"),
                "deadline": e.get("deadline"),
                "location": e.get("location"),
                "remote": bool(e.get("remote")),
                "rank_score": e.get("rank_score"),
                "rank_verdict": e.get("rank_verdict"),
                "skills": [s for s in (e.get("skills") or [])
                           if isinstance(s, str)],
            }
        )

    def sort_key(o):
        score = o.get("rank_score")
        score = score if isinstance(score, (int, float)) else -1
        fit_rank = {"high": 0, "medium": 1, "low": 2}.get((o.get("fit") or ""), 3)
        return (-score, fit_rank, o.get("first_seen") or "")

    offers.sort(key=sort_key, reverse=False)
    return offers[:500]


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


# ---------------------------------------------------------------- HTTP layer

class Handler(BaseHTTPRequestHandler):
    server_version = "JobDash/1.0"

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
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
        elif path == "/api/jobs":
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
        elif path == "/api/offers":
            offers = read_offers()
            self._json({"empty": offers is None, "offers": offers or []})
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
        elif path == "/api/saved-searches":
            self._json(saved_list(ROOT))
        elif path == "/api/telegram/status":
            self._json(telegram_status(ROOT))
        elif path == "/api/report":
            self._json({"exists": os.path.exists(REPORT_PATH)})
        elif path == "/api/settings":
            self._json(read_settings())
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
        elif path == "/report":
            if not os.path.exists(REPORT_PATH):
                return self._send(404, "no report yet - run /html-report first", "text/plain")
            with open(REPORT_PATH, "rb") as f:
                self._send(200, f.read(), "text/html")
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        origin = self.headers.get("Origin") or self.headers.get("Referer")
        if origin:
            try:
                p = urlparse(origin)
                port = self.server.server_address[1]
                if p.hostname not in ("localhost", "127.0.0.1") or (p.port or 80) != port:
                    return self._json({"error": "forbidden"}, 403)
            except ValueError:
                return self._json({"error": "forbidden"}, 403)
        url = urlparse(self.path)
        path = url.path
        if path == "/api/upload-cv":
            body = self._body()
            try:
                self._json(handle_upload(body, ROOT))
            except (ValueError, FileExistsError) as exc:
                print("upload-cv: %s" % exc, file=sys.stderr)
                return self._json({"error": "invalid upload"}, 400)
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
            model = (body.get("model") or "").strip()
            data = read_settings()
            if model:
                data["model"] = model
            else:
                data.pop("model", None)
            write_settings(data)
            self._json(data)
        elif path == "/api/profile":
            body = self._body()
            try:
                self._json(profile_writer.write_profile(body))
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
        elif path == "/api/auth/login":
            try:
                open_provider_login()
            except OSError:
                traceback.print_exc(file=sys.stderr)
                return self._json({"error": "internal error"}, 500)
            self._json({"started": True})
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


def main():
    port = 8931
    open_browser = True
    for a in sys.argv[1:]:
        if a == "--no-browser":
            open_browser = False
        elif a.startswith("--port"):
            port = int(a.split("=", 1)[1] if "=" in a else sys.argv[sys.argv.index(a) + 1])
    load_jobs()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("dashboard: http://127.0.0.1:%d  (repo: %s)" % (port, ROOT))
    if open_browser:
        webbrowser.open("http://127.0.0.1:%d/" % port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
