#!/usr/bin/env python3
"""Saved-searches CRUD for the Telegram alerts (stdlib only).

State lives in job_scraper/saved_searches.json (gitignored personal
data). All functions take base_dir so tests run against temp dirs.
"""
import json
import os
import uuid
from datetime import date

SAVED_FILE = os.path.join("job_scraper", "saved_searches.json")


def _path(base_dir):
    return os.path.join(base_dir, SAVED_FILE)


def _load(base_dir):
    path = _path(base_dir)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    searches = data.get("searches") if isinstance(data, dict) else None
    return searches if isinstance(searches, list) else []


def _write(base_dir, searches):
    path = _path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"searches": searches}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def list_searches(base_dir):
    return _load(base_dir)


def save_search(base_dir, name, query):
    name = (name or "").strip()
    query = (query or "").strip()
    if not name or not query:
        raise ValueError("Nombre y query son obligatorios.")
    searches = _load(base_dir)
    for row in searches:
        if row.get("name", "").casefold() == name.casefold():
            raise ValueError("Ya existe una búsqueda con ese nombre.")
    entry = {
        "id": uuid.uuid4().hex[:8],
        "name": name,
        "query": query,
        "created": date.today().isoformat(),
        "last_run": None,
        "enabled": True,
    }
    searches.append(entry)
    _write(base_dir, searches)
    return entry


def delete_search(base_dir, sid):
    searches = _load(base_dir)
    remaining = [row for row in searches if row.get("id") != sid]
    if len(remaining) == len(searches):
        return False
    _write(base_dir, remaining)
    return True


def _find(searches, sid):
    for row in searches:
        if row.get("id") == sid:
            return row
    return None


def set_enabled(base_dir, sid, enabled):
    searches = _load(base_dir)
    row = _find(searches, sid)
    if row is None:
        return False
    row["enabled"] = bool(enabled)
    _write(base_dir, searches)
    return True


def update_last_run(base_dir, sid, iso_date):
    searches = _load(base_dir)
    row = _find(searches, sid)
    if row is None:
        return
    row["last_run"] = iso_date
    _write(base_dir, searches)
