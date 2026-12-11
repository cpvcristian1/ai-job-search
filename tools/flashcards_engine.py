#!/usr/bin/env python3
"""Micro-quiz flashcards with simplified SM-2 spaced repetition (stdlib only)."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
DEFAULT_STATE_REL = Path("job_scraper") / "flashcards_state.json"

DECK: tuple[dict[str, Any], ...] = (
    {
        "id": "py-gil",
        "topic": "Python",
        "tags": ["python", "concurrency", "backend"],
        "question": "En CPython, ¿cuándo conviene usar multiprocessing frente a threading?",
        "options": [
            "Para peticiones HTTP concurrentes (I/O-bound)",
            "Para cálculos intensivos de CPU (CPU-bound) que requieren paralelismo real",
            "Para compartir memoria mutable sin serialización",
            "Para reducir el uso de RAM por worker",
        ],
        "correct_index": 1,
        "explanation": "El GIL serializa bytecode Python dentro de un proceso. En tareas I/O-bound el GIL se libera, pero en CPU-bound solo multiprocessing usa múltiples núcleos en paralelo.",
    },
    {
        "id": "py-gen",
        "topic": "Python",
        "tags": ["python", "memory", "data"],
        "question": "¿Qué ventaja principal aporta una expresión generadora frente a una list comprehension al procesar un fichero de 5 GB?",
        "options": [
            "Evalúa cada elemento bajo demanda (lazy) con consumo O(1) de memoria",
            "Permite indexación aleatoria O(1) como gen[42]",
            "Se ejecuta automáticamente en varios hilos",
            "Persiste en caché entre llamadas",
        ],
        "correct_index": 0,
        "explanation": "Un generador produce un elemento por iteración sin materializar toda la lista en RAM, evitando picos O(N) de memoria.",
    },
    {
        "id": "ai-rag-chunk",
        "topic": "AI / LLM / RAG",
        "tags": ["ai", "llm", "rag", "python"],
        "question": "En un sistema RAG, ¿por qué se añade solapamiento (overlap) entre chunks de texto?",
        "options": [
            "Para reducir el número total de vectores en la base",
            "Para evitar cortar frases o contexto clave justo en la frontera entre dos fragmentos",
            "Para eliminar la necesidad de embeddings",
            "Para garantizar respuestas deterministas del LLM",
        ],
        "correct_index": 1,
        "explanation": "Un overlap del 10-20% preserva la continuidad semántica cuando una idea o entidad cruza el límite de un chunk.",
    },
    {
        "id": "ai-evals",
        "topic": "AI / LLM / RAG",
        "tags": ["ai", "llm", "mlops"],
        "question": "¿Cuál es la métrica más fiable para detectar regresiones antes de desplegar un nuevo prompt o modelo?",
        "options": [
            "Longitud media de la respuesta",
            "Un conjunto dorado (golden dataset) versionado con aserciones deterministas y jueces reproducibles",
            "La temperatura configurada en 0.7",
            "El número de tokens del system prompt",
        ],
        "correct_index": 1,
        "explanation": "Sin un golden eval set versionado, cualquier cambio de prompt o modelo puede romper casos críticos en silencio.",
    },
    {
        "id": "sql-idx",
        "topic": "Backend & SQL",
        "tags": ["sql", "postgres", "backend"],
        "question": "Tienes un índice compuesto B-Tree en (company_id, created_at). ¿Qué consulta lo aprovecha peor?",
        "options": [
            "WHERE company_id = 42 AND created_at > '2026-01-01'",
            "WHERE company_id = 42 ORDER BY created_at DESC",
            "WHERE created_at > '2026-01-01' sin filtrar por company_id",
            "WHERE company_id = 42",
        ],
        "correct_index": 2,
        "explanation": "Por la regla del prefijo izquierdo en B-Tree, filtrar solo por la segunda columna (created_at) suele impedir un Index Seek eficiente sobre el índice compuesto.",
    },
    {
        "id": "api-idem",
        "topic": "Backend & SQL",
        "tags": ["backend", "api", "distributed"],
        "question": "¿Qué garantiza una clave de idempotencia (Idempotency-Key) en un endpoint POST de pagos?",
        "options": [
            "Que el cliente reciba respuesta en menos de 10 ms",
            "Que reintentos de red con la misma clave no ejecuten el cobro dos veces",
            "Que el payload viaje cifrado sin TLS",
            "Que la base de datos no necesite transacciones",
        ],
        "correct_index": 1,
        "explanation": "Si un timeout obliga al cliente a reintentar el POST, el servidor detecta la clave ya procesada y devuelve el resultado guardado sin duplicar el efecto.",
    },
    {
        "id": "k8s-probe",
        "topic": "DevOps & Cloud",
        "tags": ["kubernetes", "docker", "devops"],
        "question": "¿Qué diferencia práctica hay entre readinessProbe y livenessProbe en Kubernetes?",
        "options": [
            "readinessProbe saca el Pod del tráfico del Service; livenessProbe reinicia el contenedor si falla",
            "Ambos reinician el nodo completo",
            "livenessProbe solo corre una vez al arrancar",
            "readinessProbe borra el Deployment",
        ],
        "correct_index": 0,
        "explanation": "Si un Pod está sobrecargado temporalmente, fallar readiness lo protege quitándole tráfico sin matarlo; liveness solo debe reiniciar procesos bloqueados.",
    },
    {
        "id": "emb-volatile",
        "topic": "Embedded / C++",
        "tags": ["embedded", "c", "c++", "firmware"],
        "question": "En C/C++ embebido, ¿para qué sirve el calificador volatile al leer un registro de periférico o una variable modificada por una ISR?",
        "options": [
            "Hace la variable thread-safe y atómica entre núcleos",
            "Impide que el compilador optimice/cachee la lectura en un registro de CPU",
            "Coloca la variable en memoria Flash",
            "Acelera el bus SPI",
        ],
        "correct_index": 1,
        "explanation": "volatile obliga al compilador a emitir lecturas/escrituras reales a memoria cada vez, aunque no garantiza atomicidad ni barreras de memoria por sí solo.",
    },
    {
        "id": "ts-narrow",
        "topic": "Frontend / TS",
        "tags": ["typescript", "react", "frontend"],
        "question": "¿Por qué conviene preferir unknown frente a any al tipar una respuesta JSON externa en TypeScript?",
        "options": [
            "unknown ocupa menos bytes en tiempo de ejecución",
            "unknown obliga a validar/estrechar (narrowing) el tipo antes de acceder a sus propiedades",
            "any no existe en TypeScript estricto",
            "unknown convierte el JSON automáticamente en clases",
        ],
        "correct_index": 1,
        "explanation": "any desactiva el comprobador de tipos; unknown fuerza guardas explícitas (typeof, in, schemas) evitando errores en runtime.",
    },
    {
        "id": "sd-cache",
        "topic": "System Design",
        "tags": ["system_design", "architecture", "backend"],
        "question": "¿Qué problema mitiga el patrón singleflight / request coalescing delante de una caché?",
        "options": [
            "Cache stampede (thundering herd) cuando expira una clave muy consultada",
            "Fugas de memoria en el navegador",
            "Colisiones SHA-256",
            "Latencia DNS del cliente",
        ],
        "correct_index": 0,
        "explanation": "Singleflight agrupa múltiples peticiones concurrentes por la misma clave faltante en una única consulta al origen, protegiendo la base de datos.",
    },
)


def _state_path(root: Path | None = None) -> Path:
    return (Path(root) if root else ROOT) / DEFAULT_STATE_REL


def load_flashcards_state(root: Path | None = None) -> dict[str, Any]:
    p = _state_path(root)
    if p.is_file():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                doc.setdefault("cards", {})
                doc.setdefault("streak_days", 0)
                doc.setdefault("last_study_date", "")
                return doc
        except (OSError, ValueError):
            pass
    return {"cards": {}, "streak_days": 0, "last_study_date": ""}


def save_flashcards_state(state_doc: dict[str, Any], root: Path | None = None) -> None:
    p = _state_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".fc_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state_doc, f, ensure_ascii=False, indent=2)
        os.replace(tmp, str(p))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def record_answer(
    card_id: str,
    is_correct: bool,
    state_doc: dict[str, Any],
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Update SM-2 interval, 3-state status (`mastered|review|weak`), and daily streak."""
    now_d = today or date.today()
    today_s = now_d.isoformat()
    cards = state_doc.setdefault("cards", {})
    cur = dict(cards.get(card_id) or {"reps": 0, "interval_days": 0, "ease": 2.5})

    if is_correct:
        reps = int(cur.get("reps") or 0) + 1
        interval = 1 if reps == 1 else (3 if reps == 2 else max(4, round(int(cur.get("interval_days") or 3) * float(cur.get("ease") or 2.5))))
        ease = min(2.8, float(cur.get("ease") or 2.5) + 0.08)
        status = "mastered" if reps >= 2 else "review"
    else:
        reps = 0
        interval = 1
        ease = max(1.3, float(cur.get("ease") or 2.5) - 0.25)
        status = "weak"

    cards[card_id] = {
        "reps": reps,
        "interval_days": interval,
        "ease": round(ease, 2),
        "due_date": (now_d + timedelta(days=interval)).isoformat(),
        "status": status,
        "last_correct": bool(is_correct),
    }

    last_s = str(state_doc.get("last_study_date") or "")
    if last_s != today_s:
        if last_s == (now_d - timedelta(days=1)).isoformat():
            state_doc["streak_days"] = int(state_doc.get("streak_days") or 0) + 1
        else:
            state_doc["streak_days"] = 1
        state_doc["last_study_date"] = today_s
    return state_doc


def _deck_stats(state_doc: dict[str, Any]) -> dict[str, int]:
    cards = state_doc.get("cards") or {}
    counts = {"mastered": 0, "review": 0, "weak": 0, "unseen": 0}
    for c in DECK:
        st = str((cards.get(c["id"]) or {}).get("status") or "unseen")
        counts[st] = counts.get(st, 0) + 1
    return counts


def select_due_cards(
    state_doc: dict[str, Any],
    *,
    focus_skills: list[str] | None = None,
    limit: int = 5,
    today: date | None = None,
) -> dict[str, Any]:
    """Select up to `limit` due flashcards, prioritizing `focus_skills` (e.g. offer gap_skills)."""
    today_s = (today or date.today()).isoformat()
    cards = state_doc.get("cards") or {}
    skills_low = {str(s).strip().lower() for s in (focus_skills or []) if str(s).strip()}

    scored: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for idx, c in enumerate(DECK):
        st_entry = cards.get(c["id"]) or {}
        due = str(st_entry.get("due_date") or "")
        is_due = 1 if (not due or due <= today_s) else 0
        is_weak = 1 if st_entry.get("status") == "weak" else 0
        tag_hit = 1 if skills_low and any(t in skills_low or any(sk in t or t in sk for sk in skills_low) for t in c["tags"]) else 0
        scored.append(((is_due, tag_hit, is_weak, -idx), {**c, "card_status": st_entry.get("status") or "unseen"}))

    scored.sort(key=lambda x: x[0], reverse=True)
    selected = [item for _, item in scored[:max(1, min(len(DECK), int(limit or 5)))]]
    return {
        "ok": True,
        "streak_days": int(state_doc.get("streak_days") or 0),
        "stats": _deck_stats(state_doc),
        "cards": selected,
    }
