#!/usr/bin/env python3
"""Local swipe-feedback ranker for AutoJob (stdlib only).

Inspired by `justhireme`'s FeedbackRanker: learns positive and negative affinity
weights from the user's explicit swipe actions (favorite, applied, dismissed)
and produces a bounded adjustment [-15, +15] per job offer.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FEEDBACK_REL = Path("job_scraper") / "feedback_signals.json"

LABEL_WEIGHTS: dict[str, float] = {
    "favorite": 1.0,
    "applied": 1.2,
    "dismissed": -1.0,
}

FEATURE_SCALES: dict[str, float] = {
    "company": 5.0,
    "portal": 3.5,
    "ats": 4.0,
    "workplace": 3.0,
    "skill": 2.5,
}

MAX_EVENTS = 600


def _norm(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip().lower()[:64]


def _feedback_path(root: Path | str | None = None) -> Path:
    base = Path(root) if root else ROOT
    return base / FEEDBACK_REL


def load_feedback(root: Path | str | None = None) -> list[dict[str, Any]]:
    path = _feedback_path(root)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        events = data.get("events") if isinstance(data, dict) else []
        return [e for e in (events or []) if isinstance(e, dict)]
    except (OSError, ValueError, TypeError):
        return []


def _write_feedback(events: list[dict[str, Any]], root: Path | str | None = None) -> None:
    path = _feedback_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps({"events": events[-MAX_EVENTS:]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def extract_features(offer: dict[str, Any]) -> list[str]:
    """Extract normalized categorical features for lightweight preference learning."""
    if not isinstance(offer, dict):
        return []
    feats: list[str] = []
    comp = _norm(offer.get("company"))
    if comp:
        feats.append(f"company:{comp}")
    portal = _norm(offer.get("portal") or offer.get("source"))
    if portal and portal not in ("unknown", "portal_sync"):
        feats.append(f"portal:{portal}")
    if offer.get("ats_provider"):
        feats.append(f"ats:{_norm(offer.get('ats_provider'))}")
    elif offer.get("is_direct_ats"):
        feats.append("ats:direct")
    wp = "remote" if offer.get("remote") else _norm(offer.get("workplace") or "onsite")
    if wp:
        feats.append(f"workplace:{wp}")
    raw_skills = list(offer.get("matched_skills") or []) + list(offer.get("skills") or [])
    seen_sk: set[str] = set()
    for sk in raw_skills:
        s = _norm(sk)
        if s and s not in seen_sk:
            seen_sk.add(s)
            feats.append(f"skill:{s}")
            if len(seen_sk) >= 8:
                break
    return feats


def record_feedback(
    root: Path | str | None,
    offer: dict[str, Any],
    label: str,
) -> dict[str, Any]:
    lbl = str(label or "").strip().lower()
    if lbl not in LABEL_WEIGHTS:
        raise ValueError(f"Unsupported feedback label: {label!r}")
    key = str((offer or {}).get("key") or (offer or {}).get("url") or "").strip()
    feats = extract_features(offer or {})
    events = load_feedback(root)
    if key:
        events = [e for e in events if str(e.get("key") or "") != key]
    events.append({
        "key": key,
        "label": lbl,
        "weight": LABEL_WEIGHTS[lbl],
        "features": feats,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    _write_feedback(events, root)
    return {"ok": True, "count": min(len(events), MAX_EVENTS), "label": lbl}


def reset_feedback(root: Path | str | None = None) -> dict[str, Any]:
    path = _feedback_path(root)
    if path.is_file():
        path.unlink()
    return {"ok": True, "count": 0}


def build_feature_scores(events: list[dict[str, Any]]) -> dict[str, float]:
    """Compute shrunk mean affinity in [-1, 1] per feature across feedback events."""
    sums: dict[str, float] = {}
    counts: dict[str, int] = {}
    for ev in events:
        if not isinstance(ev, dict):
            continue
        w = float(ev.get("weight") if ev.get("weight") is not None else LABEL_WEIGHTS.get(str(ev.get("label") or ""), 0.0))
        for feat in ev.get("features") or []:
            f = str(feat)
            sums[f] = sums.get(f, 0.0) + w
            counts[f] = counts.get(f, 0) + 1
    out: dict[str, float] = {}
    for f, total in sums.items():
        # Bayesian shrinkage (+2 pseudo-counts at neutral 0) avoids overfitting on 1 swipe
        out[f] = max(-1.0, min(1.0, total / (counts[f] + 2.0)))
    return out


def score_adjustment(
    offer: dict[str, Any],
    events_or_scores: list[dict[str, Any]] | dict[str, float],
    max_delta: float = 15.0,
) -> float:
    """Return bounded score delta [-15, +15] based on learned swipe preferences."""
    if not events_or_scores:
        return 0.0
    scores = build_feature_scores(events_or_scores) if isinstance(events_or_scores, list) else events_or_scores
    if not scores:
        return 0.0
    delta = 0.0
    for feat in extract_features(offer):
        if feat in scores:
            prefix = feat.split(":", 1)[0]
            delta += scores[feat] * FEATURE_SCALES.get(prefix, 2.0)
    return round(max(-max_delta, min(max_delta, delta)), 2)
