#!/usr/bin/env python3
"""Telegram notify helpers for the saved-search alerts (stdlib only).

reads .env for TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID, posts to the Bot
API with urllib, and formats grouped notification messages. Message text
is plain ASCII/Latin without parse_mode: scraped titles are untrusted
data and must pass through verbatim.
"""
import json
import urllib.error
import urllib.request

from pathlib import Path

TELEGRAM_API = "https://api.telegram.org"


def read_env(path):
    """Parse KEY=VALUE lines; ignore blanks and # comments. Tolerates absence."""
    out = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def load_config(base_dir):
    """Return {"token": ..., "chat_id": ...} or None when incomplete."""
    env = read_env(str(Path(base_dir) / ".env"))
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = env.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return None
    return {"token": token, "chat_id": chat_id}


def _validate_api_base(api_base):
    """Ensure api_base is exactly https://api.telegram.org (ignoring trailing slash)."""
    if api_base.rstrip("/") != TELEGRAM_API:
        raise ValueError("api_base must be https://api.telegram.org, got: %r" % api_base)


def send_message(token, chat_id, text, api_base=TELEGRAM_API):
    """POST one message to the Bot API. Returns {"ok": bool, "status": int, "body": str}."""
    _validate_api_base(api_base)
    url = "%s/bot%s/sendMessage" % (api_base.rstrip("/"), token)
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return {"ok": True, "status": resp.status,
                    "body": resp.read().decode("utf-8", "replace")}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code,
                "body": exc.read().decode("utf-8", "replace")}
    except (urllib.error.URLError, OSError):
        return {"ok": False, "status": 0, "body": ""}


def _block(entry):
    url = entry.get("url") or "sin link"
    date = (entry.get("posted_date") or entry.get("date")) or "sin fecha"
    portal = entry.get("portal") or "?"
    title = entry.get("title") or "(sin título)"
    company = entry.get("company") or "(sin empresa)"
    return "• %s — %s\n  %s · %s\n  %s" % (title, company, date, portal, url)


def build_messages(name, entries, max_blocks=8):
    """Group entries into plain-text messages: header + up to max_blocks blocks."""
    if not entries:
        return []
    blocks = [_block(e) for e in entries]
    header = "%s — %d nuevas" % (name, len(entries))
    messages = []
    for start in range(0, len(blocks), max_blocks):
        chunk = blocks[start:start + max_blocks]
        body = header
        if start > 0:
            body = "%s (+%d más)" % (header, start)
        messages.append(body + "\n\n" + "\n\n".join(chunk))
    return messages
