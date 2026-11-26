#!/usr/bin/env python3
"""Three-bucket classifier for Gmail Promotions tab rescue scanning.

Recovers legitimate recruitment messages (OA invites, transcript requests,
interviews, offers) that Gmail occasionally routes into Promotions/Updates
without flooding alerts with general marketing newsletters.
"""
from __future__ import annotations

import argparse
import json
import re
from typing import Any

from notifications import normalize_company

_INTERVIEW_SIGNALS = (
    "interview",
    "entrevista",
    "online assessment",
    "hackerrank",
    "codility",
    "codesignal",
    "take-home",
    "technical screen",
    "phone screen",
    "coding challenge",
    "transcript",
    "expediente",
    "recruiter",
    "talent acquisition",
    "selección",
    "candidatura",
    "your application",
    "tu candidatura",
    "offer letter",
    "next steps in your",
)

_MARKETING_SIGNALS = (
    "unsubscribe",
    "darse de baja",
    "job alert",
    "jobs you may like",
    "weekly digest",
    "recommended jobs",
    "discount",
    "promo code",
    "flash sale",
    "newsletter",
    "webinar",
)


def classify_promotion_email(
    subject: str,
    sender: str = "",
    snippet: str = "",
    tracked_companies: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Classify an email from Promotions into `matched`, `review`, or `ignore`."""
    subj = str(subject or "").strip()
    snd = str(sender or "").strip()
    snip = str(snippet or "").strip()
    hay = f"{subj}\n{snd}\n{snip}".lower()

    matched_company = None
    for comp in tracked_companies or []:
        nc = normalize_company(comp)
        if not nc or len(nc) < 3:
            continue
        if re.search(rf"\b{re.escape(nc)}\b", hay):
            matched_company = str(comp).strip()
            break

    has_recruit = any(sig in hay for sig in _INTERVIEW_SIGNALS)
    has_marketing = any(sig in hay for sig in _MARKETING_SIGNALS)

    if matched_company and has_recruit:
        return {
            "bucket": "matched",
            "matched_company": matched_company,
            "reason": f"Señal de selección vinculada a candidatura en {matched_company}",
        }
    if has_recruit and not has_marketing:
        return {
            "bucket": "review",
            "matched_company": matched_company,
            "reason": "Posible mensaje de selección/entrevista en Promociones; revisar manualmente",
        }
    if matched_company and not has_marketing:
        return {
            "bucket": "review",
            "matched_company": matched_company,
            "reason": f"Menciona empresa en seguimiento ({matched_company}); revisar manualmente",
        }
    return {
        "bucket": "ignore",
        "matched_company": matched_company,
        "reason": "Newsletter / marketing general",
    }


def scan_messages(
    messages: list[dict[str, Any]],
    tracked_companies: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Classify a batch of email dicts and group results into the 3 buckets."""
    buckets: dict[str, list[dict[str, Any]]] = {"matched": [], "review": [], "ignore": []}
    for msg in messages or []:
        if not isinstance(msg, dict):
            continue
        res = classify_promotion_email(
            subject=str(msg.get("subject") or ""),
            sender=str(msg.get("sender") or msg.get("from") or ""),
            snippet=str(msg.get("snippet") or msg.get("body") or ""),
            tracked_companies=tracked_companies,
        )
        enriched = dict(msg)
        enriched.update(res)
        buckets[res["bucket"]].append(enriched)
    return {
        "ok": True,
        "counts": {k: len(v) for k, v in buckets.items()},
        "matched": buckets["matched"],
        "review": buckets["review"],
        "ignore": buckets["ignore"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify Gmail Promotions messages for rescue triage")
    parser.add_argument("--input", required=True, help="Path to JSON array of emails")
    parser.add_argument("--companies", default="", help="Comma-separated tracked companies")
    args = parser.parse_args(argv)
    with open(args.input, encoding="utf-8") as f:
        msgs = json.load(f)
    comps = [c.strip() for c in args.companies.split(",") if c.strip()]
    out = scan_messages(msgs if isinstance(msgs, list) else [], comps)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
