#!/usr/bin/env python3
"""Fast local BM25 + Spanglish retrieval over data/system-design-kb.json (stdlib only)."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
DEFAULT_KB_PATH = ROOT / "data" / "system-design-kb.json"

_STOP_WORDS = {
    "design", "system", "service", "platform", "build", "how", "would", "you",
    "the", "and", "for", "with", "from", "that", "this", "into", "your",
    "disena", "sistema", "servicio", "como", "para", "con", "una", "uno", "del", "los", "las", "que",
}

_SPANGLISH_SYNONYMS = {
    "cachear": "cache",
    "colas": "queue",
    "cola": "queue",
    "mensajeria": "messaging",
    "notificaciones": "notification",
    "acortador": "url",
    "enlaces": "url",
    "pagos": "payment",
    "pago": "payment",
    "tarifa": "rate",
    "limite": "limit",
    "busqueda": "search",
    "autocompletado": "autocomplete",
    "ubicacion": "location",
    "conductores": "driver",
    "viajes": "ride",
    "transmision": "streaming",
    "colaborativo": "collaborative",
    "reserva": "reservation",
    "asientos": "seat",
    "entradas": "ticket",
    "particionado": "sharding",
    "fragmentacion": "sharding",
    "equilibrador": "balancer",
}

_KB_CACHE: dict[str, Any] = {"path": None, "mtime": None, "index": None}


def tokenize(text: str) -> list[str]:
    """Normalize text (accent-strip + lowercase + Spanglish synonym map)."""
    nfd = unicodedata.normalize("NFD", str(text or "").lower())
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"[^a-z0-9]+", " ", stripped).strip()
    if not cleaned:
        return []
    out: list[str] = []
    for part in cleaned.split():
        if len(part) < 2 or part in _STOP_WORDS:
            continue
        out.append(_SPANGLISH_SYNONYMS.get(part, part))
    return out


class SystemDesignKB:
    """In-memory BM25 + company-boost index over `system-design-kb.json`."""

    def __init__(self, entries: list[dict[str, Any]] | None = None):
        self.entries: list[dict[str, Any]] = []
        self.doc_freq: dict[str, int] = {}
        self.doc_terms: list[tuple[dict[str, int], int]] = []
        self.avg_doc_len: float = 1.0
        if entries:
            self.load(entries)

    def load(self, entries: list[dict[str, Any]]) -> None:
        self.entries = list(entries)
        self.doc_freq = {}
        self.doc_terms = []
        total_len = 0
        for entry in self.entries:
            bag = tokenize(" ".join([
                str(entry.get("title") or ""),
                str(entry.get("title") or ""),
                str(entry.get("domain") or ""),
                " ".join(str(x) for x in (entry.get("keywords") or [])),
                " ".join(str(x) for x in (entry.get("companies") or [])),
                " ".join(str(x) for x in (entry.get("components") or [])),
            ]))
            tf: dict[str, int] = {}
            for tok in bag:
                tf[tok] = tf.get(tok, 0) + 1
            for utok in tf:
                self.doc_freq[utok] = self.doc_freq.get(utok, 0) + 1
            self.doc_terms.append((tf, len(bag)))
            total_len += len(bag)
        self.avg_doc_len = (total_len / len(self.entries)) if self.entries else 1.0

    def search(self, query: str = "", *, company: str = "", limit: int = 6) -> list[dict[str, Any]]:
        if not self.entries:
            return []
        q_tokens = tokenize(f"{query or ''} {company or ''}")
        comp_low = str(company or "").strip().lower()
        n_docs = len(self.entries)
        k1, b = 1.5, 0.75

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, entry in enumerate(self.entries):
            tf_map, doc_len = self.doc_terms[idx]
            score = 0.0
            for q in q_tokens:
                tf = tf_map.get(q, 0)
                if not tf:
                    continue
                df = self.doc_freq.get(q, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (doc_len / max(1.0, self.avg_doc_len)))
                score += idf * ((tf * (k1 + 1.0)) / denom)
            if comp_low:
                cos = [str(c).lower() for c in (entry.get("companies") or [])]
                if any(comp_low in c or c in comp_low for c in cos):
                    score += 3.5
            if score > 0 or not q_tokens:
                scored.append((score, entry))

        scored.sort(key=lambda x: (x[0], len(x[1].get("companies") or [])), reverse=True)
        return [item for _, item in scored[:max(1, min(20, int(limit or 6)))]]


def get_kb(kb_path: Path | None = None) -> SystemDesignKB:
    p = Path(kb_path) if kb_path else DEFAULT_KB_PATH
    if not p.is_file():
        return SystemDesignKB([])
    try:
        mtime = p.stat().st_mtime_ns
    except OSError:
        return SystemDesignKB([])
    if _KB_CACHE["path"] == str(p) and _KB_CACHE["mtime"] == mtime and _KB_CACHE["index"] is not None:
        return _KB_CACHE["index"]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        entries = raw.get("entries") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    except (OSError, ValueError):
        entries = []
    idx = SystemDesignKB(entries if isinstance(entries, list) else [])
    _KB_CACHE.update({"path": str(p), "mtime": mtime, "index": idx})
    return idx


def search_kb(query: str = "", *, company: str = "", limit: int = 6, kb_path: Path | None = None) -> dict[str, Any]:
    kb = get_kb(kb_path)
    hits = kb.search(query, company=company, limit=limit)
    return {"ok": True, "total_kb": len(kb.entries), "count": len(hits), "cards": hits}
