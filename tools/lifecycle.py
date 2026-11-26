#!/usr/bin/env python3
"""Canonical Lifecycle & State Machine Engine for AutoJob.

Formalizes the implicit state machines across the application:
1. Application Tracker State Machine (ApplicationState, transitions, guards, terminal states)
2. Follow-Up Cadence State Machine (Fresh, Due 1, Waiting 1, Due 2, Waiting 2, Exhausted)
3. Dashboard Task State Machine (Pending, Running, Awaiting Input, Done, Error, Interrupted)

Provides:
- DX: Clean, typed, single-source-of-truth Python API with validation and guards.
- AX: Deterministic CLI (`status`, `validate`, `transition`, `next-actions`) with --json.
- UX: Direct backend helpers for dashboard visualization, alerts, and one-click transitions.

Zero external dependencies (Python standard library only).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
TRACKER_PATH = ROOT / "job_search_tracker.csv"

# ---------------------------------------------------------------------------
# 1. Tracker Header & Column Contract
# ---------------------------------------------------------------------------
TRACKER_HEADER: Tuple[str, ...] = (
    "date", "company", "sector", "role", "role_type", "channel",
    "status", "contact_person", "fit_rating", "notes",
    "cv_file", "cover_letter_file", "source", "deadline"
)

# ---------------------------------------------------------------------------
# 2. Application Lifecycle States & Transitions
# ---------------------------------------------------------------------------
class ApplicationState(str, Enum):
    DRAFTED = "drafted"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    HIRED = "hired"
    REJECTED = "rejected"
    NO_RESPONSE = "no_response"
    OFFER_DECLINED = "offer_declined"
    WITHDRAWN = "withdrawn"


# Canonical spellings & legacy aliases mapping
CANONICAL_STATES: Tuple[str, ...] = tuple(s.value for s in ApplicationState)

FINAL_STATES: Set[str] = {
    ApplicationState.HIRED.value,
    ApplicationState.REJECTED.value,
    ApplicationState.NO_RESPONSE.value,
    ApplicationState.OFFER_DECLINED.value,
    ApplicationState.WITHDRAWN.value,
}

OPEN_STATES: Set[str] = {s for s in CANONICAL_STATES if s not in FINAL_STATES}

LEGACY_ALIASES: Dict[str, str] = {
    "no response": ApplicationState.NO_RESPONSE.value,
    "offer declined": ApplicationState.OFFER_DECLINED.value,
    "interviewing": ApplicationState.INTERVIEW.value,
    "interviewed": ApplicationState.INTERVIEW.value,
}

# Explicit Allowed Transitions Map
# Key: current state, Value: set of allowable next states
ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
    ApplicationState.DRAFTED.value: {
        ApplicationState.APPLIED.value,
        ApplicationState.WITHDRAWN.value,
    },
    ApplicationState.APPLIED.value: {
        ApplicationState.INTERVIEW.value,
        ApplicationState.OFFER.value,  # Some companies make direct offers without formal rounds
        ApplicationState.REJECTED.value,
        ApplicationState.NO_RESPONSE.value,
        ApplicationState.WITHDRAWN.value,
    },
    ApplicationState.INTERVIEW.value: {
        ApplicationState.OFFER.value,
        ApplicationState.REJECTED.value,
        ApplicationState.WITHDRAWN.value,
        ApplicationState.NO_RESPONSE.value,
    },
    ApplicationState.OFFER.value: {
        ApplicationState.HIRED.value,
        ApplicationState.OFFER_DECLINED.value,
        ApplicationState.WITHDRAWN.value,
        ApplicationState.REJECTED.value,  # Rare, e.g. offer rescinded
    },
    # Terminal/Final states cannot transition under normal flow without explicit force
    ApplicationState.HIRED.value: set(),
    ApplicationState.REJECTED.value: set(),
    ApplicationState.NO_RESPONSE.value: {
        # Allowed reopening if employer replies late
        ApplicationState.INTERVIEW.value,
        ApplicationState.OFFER.value,
        ApplicationState.REJECTED.value,
    },
    ApplicationState.OFFER_DECLINED.value: set(),
    ApplicationState.WITHDRAWN.value: set(),
}

# Hierarchy of advancement for funnel & metrics
STAGE_RANK: Dict[str, int] = {
    ApplicationState.DRAFTED.value: 0,
    ApplicationState.APPLIED.value: 1,
    ApplicationState.INTERVIEW.value: 2,
    ApplicationState.OFFER.value: 3,
    ApplicationState.HIRED.value: 4,
    ApplicationState.REJECTED.value: 1,       # Reached applied at least
    ApplicationState.NO_RESPONSE.value: 1,
    ApplicationState.OFFER_DECLINED.value: 3, # Reached offer stage
    ApplicationState.WITHDRAWN.value: 1,
}

# ---------------------------------------------------------------------------
# 3. Follow-Up Cadence Sub-State Machine
# ---------------------------------------------------------------------------
class FollowupCadenceState(str, Enum):
    DRAFT = "draft"
    FRESH = "fresh"
    DUE_FOLLOWUP_1 = "due_followup_1"
    WAITING_FOLLOWUP_1 = "waiting_followup_1"
    DUE_FOLLOWUP_2 = "due_followup_2"
    WAITING_FOLLOWUP_2 = "waiting_followup_2"
    EXHAUSTED = "exhausted"
    SETTLED = "settled"


_FOLLOWUP_MARK = re.compile(r"followed\s+up\s+(\d{4}-\d{2}-\d{2})", re.I)
_DATED_NOTE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def normalize_status(value: Optional[str]) -> str:
    """Normalize any raw status string to its canonical form."""
    if not value:
        return ApplicationState.APPLIED.value
    cleaned = value.strip().lower()
    return LEGACY_ALIASES.get(cleaned, cleaned)


def is_final_status(status: Optional[str]) -> bool:
    """True if status represents a terminal/closed outcome."""
    return normalize_status(status) in FINAL_STATES


def parse_iso_date(value: Any) -> Optional[date]:
    """Parse YYYY-MM-DD date safely."""
    if not value or not isinstance(value, str):
        return None
    val = value.strip()
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", val)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def count_followups(notes: Optional[str]) -> int:
    """Count how many times 'followed up YYYY-MM-DD' appears in notes."""
    if not notes:
        return 0
    return len(_FOLLOWUP_MARK.findall(notes))


def get_last_contact_date(row: Dict[str, str]) -> Optional[date]:
    """Find the most recent date of application or note interaction."""
    candidates: List[date] = []
    primary = parse_iso_date(row.get("date"))
    if primary:
        candidates.append(primary)
    notes = row.get("notes") or ""
    for token in _FOLLOWUP_MARK.findall(notes) + _DATED_NOTE.findall(notes):
        parsed = parse_iso_date(token)
        if parsed:
            candidates.append(parsed)
    return max(candidates) if candidates else None


def evaluate_followup_cadence(
    row: Dict[str, str],
    threshold_days: int = 10,
    max_followups: int = 2,
    today: Optional[date] = None
) -> Dict[str, Any]:
    """Evaluate the exact follow-up cadence state of an application row."""
    status = normalize_status(row.get("status"))
    if status in FINAL_STATES:
        return {
            "state": FollowupCadenceState.SETTLED.value,
            "days_quiet": None,
            "followups_sent": count_followups(row.get("notes")),
            "is_due": False,
            "label": "Finalizada",
            "recommended_action": None,
        }
    if status == ApplicationState.DRAFTED.value:
        return {
            "state": FollowupCadenceState.DRAFT.value,
            "days_quiet": None,
            "followups_sent": 0,
            "is_due": False,
            "label": "Borrador (no enviada)",
            "recommended_action": "Enviar postulación",
        }

    ref_date = today or date.today()
    last = get_last_contact_date(row)
    days_quiet = (ref_date - last).days if last else None
    sent = count_followups(row.get("notes"))

    if sent >= max_followups:
        return {
            "state": FollowupCadenceState.EXHAUSTED.value,
            "days_quiet": days_quiet,
            "followups_sent": sent,
            "is_due": False,
            "label": f"Sin respuesta tras {sent} follow-ups",
            "recommended_action": "Marcar como no_response o archivar",
        }

    if days_quiet is None:
        return {
            "state": FollowupCadenceState.FRESH.value,
            "days_quiet": None,
            "followups_sent": sent,
            "is_due": False,
            "label": "Fecha no disponible",
            "recommended_action": None,
        }

    if days_quiet >= threshold_days:
        cadence_state = (
            FollowupCadenceState.DUE_FOLLOWUP_1.value if sent == 0
            else FollowupCadenceState.DUE_FOLLOWUP_2.value
        )
        round_num = sent + 1
        return {
            "state": cadence_state,
            "days_quiet": days_quiet,
            "followups_sent": sent,
            "is_due": True,
            "label": f"Silencio {days_quiet}d · Toca Follow-up #{round_num}",
            "recommended_action": f"Redactar y enviar follow-up #{round_num}",
        }

    # Within quiet threshold
    cadence_state = (
        FollowupCadenceState.FRESH.value if sent == 0
        else (
            FollowupCadenceState.WAITING_FOLLOWUP_1.value if sent == 1
            else FollowupCadenceState.WAITING_FOLLOWUP_2.value
        )
    )
    days_left = threshold_days - days_quiet
    return {
        "state": cadence_state,
        "days_quiet": days_quiet,
        "followups_sent": sent,
        "is_due": False,
        "label": f"En espera ({days_left}d para próximo follow-up)",
        "recommended_action": None,
    }


# ---------------------------------------------------------------------------
# 4. State Transition Engine & Validators
# ---------------------------------------------------------------------------
@dataclass
class ValidationResult:
    allowed: bool
    from_state: str
    to_state: str
    reason: str
    is_terminal: bool
    requires_override: bool = False


def validate_transition(from_status: str, to_status: str, force: bool = False) -> ValidationResult:
    """Validate whether transitioning from from_status to to_status is permitted."""
    src = normalize_status(from_status)
    dst = normalize_status(to_status)

    if dst not in CANONICAL_STATES:
        return ValidationResult(
            allowed=False,
            from_state=src,
            to_state=dst,
            reason=f"Estado destino '{dst}' no es válido. Opciones: {', '.join(CANONICAL_STATES)}",
            is_terminal=False,
        )

    if src == dst:
        return ValidationResult(
            allowed=True,
            from_state=src,
            to_state=dst,
            reason="Sin cambio de estado",
            is_terminal=dst in FINAL_STATES,
        )

    allowed_targets = ALLOWED_TRANSITIONS.get(src, set())

    # Final states protection
    if src in FINAL_STATES:
        if not force and dst not in allowed_targets:
            return ValidationResult(
                allowed=False,
                from_state=src,
                to_state=dst,
                reason=(
                    f"No se puede cambiar el estado cerrado '{src}' a '{dst}'. "
                    f"Los estados cerrados son finales (usa force=True si es corrección)."
                ),
                is_terminal=True,
                requires_override=True,
            )

    if dst not in allowed_targets and not force:
        return ValidationResult(
            allowed=False,
            from_state=src,
            to_state=dst,
            reason=(
                f"Transición no permitida de '{src}' a '{dst}'. "
                f"Destinos válidos: {', '.join(sorted(allowed_targets)) or 'ninguno (estado terminal)'}"
            ),
            is_terminal=dst in FINAL_STATES,
            requires_override=True,
        )

    return ValidationResult(
        allowed=True,
        from_state=src,
        to_state=dst,
        reason="Transición válida según la máquina de estados",
        is_terminal=dst in FINAL_STATES,
    )


def get_available_transitions(current_status: str) -> List[str]:
    """Return the list of valid next status strings for a given current status."""
    norm = normalize_status(current_status)
    return sorted(list(ALLOWED_TRANSITIONS.get(norm, set())))


# ---------------------------------------------------------------------------
# 5. Tracker Mutators & File Operations
# ---------------------------------------------------------------------------
def load_tracker(path: Path = TRACKER_PATH) -> List[Dict[str, str]]:
    """Load all rows from the tracker CSV with dict keys."""
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader)


def save_tracker(rows: List[Dict[str, str]], path: Path = TRACKER_PATH) -> None:
    """Save rows back to tracker CSV atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tracker.", suffix=".tmp")
    try:
        with open(fd, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(TRACKER_HEADER))
            writer.writeheader()
            for r in rows:
                clean_row = {col: r.get(col, "") for col in TRACKER_HEADER}
                writer.writerow(clean_row)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def apply_transition(
    company: str,
    role: str,
    to_status: str,
    note: str = "",
    force: bool = False,
    path: Path = TRACKER_PATH,
    today: Optional[date] = None
) -> Dict[str, Any]:
    """Execute a validated transition on an application in the tracker."""
    rows = load_tracker(path)
    if not rows:
        raise ValueError(f"El tracker está vacío o no existe en {path}")

    comp_clean = company.strip().lower()
    role_clean = role.strip().lower()

    target_idx: Optional[int] = None
    target_row: Optional[Dict[str, str]] = None

    for idx, r in enumerate(rows):
        c = (r.get("company") or "").strip().lower()
        ro = (r.get("role") or "").strip().lower()
        if c == comp_clean and (not role_clean or ro == role_clean):
            target_idx = idx
            target_row = r
            break

    if target_row is None or target_idx is None:
        raise KeyError(f"No se encontró candidatura para '{company}' - '{role}'")

    current_status = target_row.get("status") or "applied"
    validation = validate_transition(current_status, to_status, force=force)

    if not validation.allowed:
        raise ValueError(validation.reason)

    ref_date = today or date.today()
    dst_canon = validation.to_state
    target_row["status"] = dst_canon

    # Append note audit trail if provided
    date_str = ref_date.isoformat()
    existing_notes = (target_row.get("notes") or "").strip()
    new_parts = []
    if existing_notes:
        new_parts.append(existing_notes)

    if note:
        new_parts.append(f"{date_str}: {note.strip()}")
    elif dst_canon == ApplicationState.INTERVIEW.value:
        new_parts.append(f"{date_str}: Invitación a entrevista registrada.")
    elif dst_canon == ApplicationState.OFFER.value:
        new_parts.append(f"{date_str}: Oferta recibida.")
    elif dst_canon == ApplicationState.REJECTED.value:
        new_parts.append(f"{date_str}: Rechazo registrado.")

    target_row["notes"] = " | ".join(new_parts)
    rows[target_idx] = target_row
    save_tracker(rows, path)

    cadence = evaluate_followup_cadence(target_row, today=ref_date)
    return {
        "ok": True,
        "company": target_row.get("company"),
        "role": target_row.get("role"),
        "previous_status": current_status,
        "new_status": dst_canon,
        "is_terminal": validation.is_terminal,
        "cadence": cadence,
        "notes": target_row["notes"],
    }


def record_followup(
    company: str,
    role: str,
    channel: str = "email",
    path: Path = TRACKER_PATH,
    today: Optional[date] = None
) -> Dict[str, Any]:
    """Record that a follow-up was sent to the employer (resets the quiet clock)."""
    rows = load_tracker(path)
    comp_clean = company.strip().lower()
    role_clean = role.strip().lower()

    target_idx: Optional[int] = None
    target_row: Optional[Dict[str, str]] = None
    for idx, r in enumerate(rows):
        c = (r.get("company") or "").strip().lower()
        ro = (r.get("role") or "").strip().lower()
        if c == comp_clean and (not role_clean or ro == role_clean):
            target_idx = idx
            target_row = r
            break

    if target_row is None or target_idx is None:
        raise KeyError(f"No se encontró candidatura para '{company}' - '{role}'")

    ref_date = today or date.today()
    date_str = ref_date.isoformat()
    existing_notes = (target_row.get("notes") or "").strip()

    followup_entry = f"followed up {date_str} ({channel})"
    updated_notes = f"{existing_notes} | {followup_entry}" if existing_notes else followup_entry

    target_row["notes"] = updated_notes
    rows[target_idx] = target_row
    save_tracker(rows, path)

    cadence = evaluate_followup_cadence(target_row, today=ref_date)
    return {
        "ok": True,
        "company": target_row.get("company"),
        "role": target_row.get("role"),
        "status": target_row.get("status"),
        "followups_sent": cadence["followups_sent"],
        "cadence": cadence,
    }


# ---------------------------------------------------------------------------
# 6. Structured Inspection for UI & Agents
# ---------------------------------------------------------------------------
def inspect_applications(path: Path = TRACKER_PATH, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Return all applications enriched with state machine metrics and next actions."""
    rows = load_tracker(path)
    ref_date = today or date.today()
    out = []
    for r in rows:
        status = normalize_status(r.get("status"))
        cadence = evaluate_followup_cadence(r, today=ref_date)
        valid_transitions = get_available_transitions(status)
        out.append({
            "company": r.get("company") or "",
            "role": r.get("role") or "",
            "date": r.get("date") or "",
            "status": status,
            "raw_status": r.get("status") or "",
            "is_final": status in FINAL_STATES,
            "fit_rating": r.get("fit_rating") or "",
            "channel": r.get("channel") or "",
            "cv_file": r.get("cv_file") or "",
            "cover_letter_file": r.get("cover_letter_file") or "",
            "notes": r.get("notes") or "",
            "cadence": cadence,
            "valid_transitions": valid_transitions,
            "stage_rank": STAGE_RANK.get(status, 1),
        })
    return out


def save_application_snapshot(
    company: str,
    role: str,
    offer_snapshot: Optional[Dict[str, Any]] = None,
    *,
    root: Path = ROOT,
) -> Optional[Path]:
    """Freeze durable application metadata so dead/expired postings never erase history (freehire pattern)."""
    if not isinstance(offer_snapshot, dict) or not (company or role):
        return None
    snap_dir = Path(root) / "documents" / "applications" / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", f"{company}_{role}".lower()).strip("_")[:64] or "application"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = snap_dir / f"{slug}_{stamp}.json"
    payload = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "company": company,
        "role": role,
        "title": offer_snapshot.get("title") or role,
        "url": offer_snapshot.get("url") or "",
        "location": offer_snapshot.get("location") or offer_snapshot.get("hiring_jurisdiction") or "",
        "salary": offer_snapshot.get("salary"),
        "description": str(offer_snapshot.get("description") or "")[:3000],
        "cv_pdf": offer_snapshot.get("pdf_relpath") or "",
    }
    fd, tmp = tempfile.mkstemp(dir=str(snap_dir), prefix=f".{slug}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return dest


def load_application_snapshots(root: Path = ROOT) -> List[Dict[str, Any]]:
    """Return frozen application snapshots ordered newest first."""
    snap_dir = Path(root) / "documents" / "applications" / "snapshots"
    if not snap_dir.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for fp in sorted(snap_dir.glob("*.json"), reverse=True)[:100]:
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                doc.setdefault("file", str(fp.relative_to(Path(root))).replace("\\", "/"))
                out.append(doc)
        except (OSError, ValueError):
            continue
    return out


# ---------------------------------------------------------------------------
# 7. CLI Interface (AX: Agent Experience)
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="AutoJob Canonical Lifecycle & State Machine Engine"
    )
    subparsers = parser.add_subparsers(dest="command")

    # validate
    val_p = subparsers.add_parser("validate", help="Validate a state transition")
    val_p.add_argument("--from", dest="from_state", required=True, help="Current state")
    val_p.add_argument("--to", dest="to_state", required=True, help="Target state")
    val_p.add_argument("--force", action="store_true", help="Force override rules")

    # status / inspect
    stat_p = subparsers.add_parser("status", help="Inspect all applications with lifecycle metrics")
    stat_p.add_argument("--tracker", default=str(TRACKER_PATH), help="Path to tracker CSV")
    stat_p.add_argument("--json", action="store_true", help="Output JSON")

    # transition
    trans_p = subparsers.add_parser("transition", help="Transition an application status safely")
    trans_p.add_argument("--company", required=True, help="Company name")
    trans_p.add_argument("--role", default="", help="Role name")
    trans_p.add_argument("--to", dest="to_state", required=True, help="New status")
    trans_p.add_argument("--note", default="", help="Note to append")
    trans_p.add_argument("--force", action="store_true", help="Force override")
    trans_p.add_argument("--tracker", default=str(TRACKER_PATH))

    # followup
    fo_p = subparsers.add_parser("followup", help="Record that a follow-up was sent")
    fo_p.add_argument("--company", required=True, help="Company name")
    fo_p.add_argument("--role", default="", help="Role name")
    fo_p.add_argument("--channel", default="email", help="Communication channel")
    fo_p.add_argument("--tracker", default=str(TRACKER_PATH))

    args = parser.parse_args(argv)

    if args.command == "validate":
        res = validate_transition(args.from_state, args.to_state, force=args.force)
        out = {
            "allowed": res.allowed,
            "from_state": res.from_state,
            "to_state": res.to_state,
            "reason": res.reason,
            "is_terminal": res.is_terminal,
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if res.allowed else 1

    elif args.command == "status":
        apps = inspect_applications(Path(args.tracker))
        if args.json:
            print(json.dumps(apps, indent=2, ensure_ascii=False))
            return 0
        if not apps:
            print(f"No hay candidaturas registradas en {args.tracker}")
            return 0
        print(f"AutoJob Applications Lifecycle ({len(apps)} candidaturas):")
        for a in apps:
            cad = a["cadence"]
            cad_str = f" [{cad['label']}]" if cad["label"] else ""
            print(f"  {a['company'][:20]:<20} {a['role'][:25]:<25} -> {a['status']:<12}{cad_str}")
        return 0

    elif args.command == "transition":
        try:
            res = apply_transition(
                company=args.company,
                role=args.role,
                to_status=args.to_state,
                note=args.note,
                force=args.force,
                path=Path(args.tracker),
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)}, indent=2), file=sys.stderr)
            return 1

    elif args.command == "followup":
        try:
            res = record_followup(
                company=args.company,
                role=args.role,
                channel=args.channel,
                path=Path(args.tracker),
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)}, indent=2), file=sys.stderr)
            return 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
