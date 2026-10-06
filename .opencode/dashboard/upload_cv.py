#!/usr/bin/env python3
"""CV upload validator for the local dashboard (stdlib only).

Uploads arrive as base64 JSON (no multipart parsing in stdlib), so this
module validates and stores them: real-PDF check by %PDF header, 10 MB
cap, filename sanitization, no silent overwrites.
"""
import base64
import binascii
import os
import re

MAX_BYTES = 10 * 1024 * 1024

_SAFE_CHARS = re.compile(r"[^a-z0-9._-]+")


def validate_cv_upload(filename: str, data_b64: str,
                       max_bytes: int = MAX_BYTES) -> tuple:
    """Return (safe_name, raw_bytes) or raise ValueError with a clear message."""
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("El archivo no llegó como base64 válido.")
    if len(raw) > max_bytes:
        raise ValueError("El PDF supera el máximo de 10 MB.")
    if not raw.startswith(b"%PDF"):
        raise ValueError("El archivo no es un PDF válido (falta la cabecera %PDF).")
    base = os.path.basename(filename or "").strip().lower()
    base = _SAFE_CHARS.sub("-", base).strip("-._")
    if not base:
        base = "cv"
    if not base.endswith(".pdf"):
        base += ".pdf"
    return base, raw


def save_cv(safe_name: str, data: bytes, dest_dir: str,
            overwrite: bool = False) -> str:
    """Write data into dest_dir/safe_name. Returns the saved path."""
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, os.path.basename(safe_name))
    if os.path.exists(path) and not overwrite:
        raise FileExistsError(
            "Ya existe un CV con ese nombre; confirma la sobrescritura.")
    with open(path, "wb") as f:
        f.write(data)
    return path
