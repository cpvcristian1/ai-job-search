# Telegram Alerts for Saved Searches Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cuando el usuario guarda una búsqueda (nombre + query), un ciclo programado cada 4 h corre esa búsqueda headless y envía las ofertas nuevas a su Telegram personal como mensajes agrupados.

**Architecture:** Tarea Programada de Windows ejecuta `tools/scheduled_scrape.py`, que por cada búsqueda habilitada lanza `opencode run` (skill scrape con focus), diffea `seen_jobs.json` antes/después para etiquetar los nuevos (`query_tag`), y los envía vía `tools/telegram_notify.py` (Bot API, stdlib) marcándolos con `notified_date`. El dashboard añade tarjetas para guardar/gestionar búsquedas, estado del bot y mensaje de prueba.

**Tech Stack:** Python 3.10+ stdlib (`urllib`, `json`, `subprocess`), Telegram Bot API HTTPS, JS vanilla del dashboard, pytest.

**Spec:** `docs/superpowers/specs/2026-10-07-telegram-saved-searches-design.md`

## Global Constraints

- Stdlib only: ninguna dependencia nueva (telegram vía `urllib`, `.env` parseado a mano).
- Secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` solo en `.env` (ya gitignored); nunca en JSON de estado, logs ni commits.
- Red solo hacia `api.telegram.org` (HTTPS) y los portales ya habilitados del scraper; en tests, stub HTTP local en `127.0.0.1` (sin red real en CI).
- Los mensajes son texto plano sin `parse_mode` (los títulos de ofertas son datos no confiables: nada de HTML/Markdown que se pueda inyectar).
- `saved_searches.json` y `telegram_log.txt` en `job_scraper/` (gitignored, datos personales).
- Etiquetado determinista: el script etiqueta post-run diffeando claves; el skill scrape NO se modifica.
- 1 mensaje agrupado por ciclo y búsqueda; máx. 8 entradas por mensaje; las `status: expired` nunca se notifican; `opencode` ausente o sin config → log y salida sin scrape.

## Review Focus

- Un título de oferta con texto hostil (`<script>`, caracteres de control) debe llegar a Telegram como texto plano íntegro y nunca romper el parseo ni inyectar formato (Task 1).
- `.env` incompleto (falta token o chat_id) debe impedir el ciclo y dejar log claro, sin enviar nada ni tirar el run (Task 3).
- Un fallo 429/401 de Telegram debe registrar y reintentar el siguiente ciclo sin marcar `notified_date` ni bloquear las demás búsquedas (Task 3).
- `seen_jobs.json` corrupto o con entradas sin `url` debe tolerarse: sin crash, la entrada se notifica con "sin link" (Task 3).
- Mención parcial del token en el log de la Tarea Programada debe ser imposible (Task 3 assertion sobre el log) — el guion de la guía pega comandos que podrían filtrarlo (Task 5).

---

### Task 1: `tools/telegram_notify.py` — config, envío y mensajes

**Files:**
- Create: `tools/telegram_notify.py`
- Create: `.gitignore` reglas (2 líneas, junto a las de `job_scraper`)
- Test: `tests/test_telegram_notify.py`

**Interfaces:**
- Consumes: nada previo.
- Produces: `read_env(path: str) -> dict` (parse `KEY=VALUE`, ignora comentarios/vacío), `load_config(base_dir: str) -> dict | None` (lee `<base_dir>/.env`; `None` si falta token o chat_id), `send_message(token: str, chat_id: str, text: str, api_base: str = "https://api.telegram.org") -> dict` (`{"ok": bool, "status": int, "body": str}`; POST a `{api_base}/bot{token}/sendMessage`, JSON, timeout 30 s; sin `parse_mode`), `build_messages(name: str, entries: list[dict], max_blocks: int = 8) -> list[str]` (cabecera `"<name> — N nuevas"`, bloque por entrada `"• {title} — {company}\n  {date} · {portal}\n  {url}"`, `"sin link"` si no hay `url`; parte en varios mensajes si hace falta).

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_load_config_missing_token_returns_none(tmp_path): ...
def test_read_env_parses_and_ignores_comments(tmp_path): ...
def test_build_messages_groups_and_splits():
    entries = [{"title": f"Job {i}", "company": "Acme", "date": "2026-10-07",
                "portal": "freehire-search", "url": f"https://x/{i}"} for i in range(10)]
    msgs = build_messages("AI Engineer", entries)
    assert len(msgs) == 2 and "10 nuevas" in msgs[0]
def test_build_messages_handles_missing_url():
    msgs = build_messages("S", [{"title": "J", "company": "C", "date": None, "portal": "p", "url": None}])
    assert "sin link" in msgs[0]
def test_build_messages_passes_hostile_title_verbatim():
    # Plain text, no parse_mode: the title arrives intact, no tags added
    title = "<script>alert('x')</script> BONUS \u0007"
    msgs = build_messages("S", [{"title": title, "company": "C", "date": "d", "portal": "p", "url": "u"}])
    assert title in msgs[0] and "<b>" not in msgs[0] and "\x1b" not in msgs[0]
def test_send_message_posts_json_and_returns_result():  # stub HTTP server en 127.0.0.1
def test_send_message_survives_429_and_401():
```

- [ ] **Step 2: Ejecutar y verificar RED**

Run: `python -m pytest tests/test_telegram_notify.py -v`
Expected: FAIL (`module not found`).

- [ ] **Step 3: Implementar los cuatro helpers**

Parseo de `.env` a mano (split primera `=`, `strip`, sin shells); `urllib.request` con `Request` JSON y `urlopen(timeout=30)`; captura `HTTPError` (status), `URLError`/`OSError` (status 0, `ok=False`). Texto plano sin `parse_mode`.

- [ ] **Step 4: Ejecutar y verificar GREEN**

Run: `python -m pytest tests/test_telegram_notify.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/telegram_notify.py tests/test_telegram_notify.py .gitignore
git commit -m "feat(notify): telegram config, sender and message builder"
```

### Task 2: `tools/saved_searches.py` — CRUD de búsquedas guardadas

**Files:**
- Create: `tools/saved_searches.py`
- Test: `tests/test_saved_searches.py`

**Interfaces:**
- Consumes: nada previo.
- Produces: `SAVED_FILE = os.path.join("job_scraper", "saved_searches.json")`; `list_searches(base_dir: str) -> list[dict]` (`[]` si no existe/corrupto), `save_search(base_dir: str, name: str, query: str) -> dict` (id = `uuid4().hex[:8]`; `ValueError` si name/query vacíos o name duplicado), `delete_search(base_dir: str, sid: str) -> bool`, `set_enabled(base_dir: str, sid: str, enabled: bool) -> bool`, `update_last_run(base_dir: str, sid: str, date: str) -> None`. Entrada: `{id, name, query, created, last_run: None, enabled: True}`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_save_and_list_roundtrip(tmp_path): ...
def test_save_rejects_empty_and_duplicate(tmp_path): ...
def test_delete_and_toggle(tmp_path): ...
def test_list_tolerates_missing_and_corrupt(tmp_path): ...
```

- [ ] **Step 2: Ejecutar y verificar RED**

Run: `python -m pytest tests/test_saved_searches.py -v`
Expected: FAIL.

- [ ] **Step 3: Implementar el módulo**

JSON `{"searches": [...]}`; escritura atómica simple (escribir y reemplazar); `created`/`last_run` en ISO `YYYY-MM-DD`.

- [ ] **Step 4: Ejecutar y verificar GREEN**

Run: `python -m pytest tests/test_saved_searches.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/saved_searches.py tests/test_saved_searches.py
git commit -m "feat(notify): saved searches CRUD"
```

### Task 3: `tools/scheduled_scrape.py` — ciclo programado

**Files:**
- Create: `tools/scheduled_scrape.py`
- Test: `tests/test_scheduled_scrape.py`

**Interfaces:**
- Consumes: Task 1 (`load_config`, `send_message`, `build_messages`), Task 2 (todas), `seen_jobs.json` existente (clave `seen`), `tools/saved_searches.SAVED_FILE`.
- Produces: `snapshot_keys(base_dir: str) -> set[str]`, `tag_new_entries(base_dir: str, before: set[str], sid: str, today: str) -> list[dict]` (etiqueta las entradas nuevas con `query_tag: sid` y `notified_date: None`; las devuelve), `collect_unnotified(entries) -> list[dict]` (filtra `notified_date` vacío y `status != "expired"`), `mark_notified(base_dir: str, keys: list[str], today: str) -> None`, `log_line(base_dir: str, text: str) -> None` (append a `job_scraper/telegram_log.txt`), `run_cycle(base_dir: str, runner=None, sender=None, today: str = None) -> dict` (`{"runs": n, "notified": n, "failed": n}`; `runner(search, base_dir) -> int` default subprocess a `opencode run --auto <prompt scrape focus query>`; `sender(text) -> dict` default `send_message` con config), `main(argv) -> int`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_run_cycle_refuses_without_config(tmp_path): ...   # log + runs 0, exit 0
def test_run_cycle_tags_diffs_and_sends(tmp_path): ...     # runner fake que escribe 2 entradas nuevas en seen_jobs.json; sender fake; assert query_tag/notified_date/mensajes agrupados
def test_run_cycle_retries_failed_sends(tmp_path): ...     # sender falla una vez; segunda llamada run_cycle reenvía lo no marcado
def test_run_cycle_never_notifies_expired(tmp_path): ...
def test_run_cycle_skips_missing_opencode(tmp_path): ...   # runner retorna no-cero: log, sigue
def test_tag_tolerates_corrupt_state(tmp_path): ...        # seen_jobs.json corrupto: snapshot vacío, tag no crash
def test_log_never_contains_token(tmp_path): ...           # config con token "secreto123"; assert log no lo contiene
```

- [ ] **Step 2: Ejecutar y verificar RED**

Run: `python -m pytest tests/test_scheduled_scrape.py -v`
Expected: FAIL.

- [ ] **Step 3: Implementar el ciclo**

Por búsqueda habilitada: snapshot → `runner` → tag → colectar → `build_messages` → enviar cada mensaje con `sender` → `mark_notified` solo de las enviadas con `ok` → `update_last_run` → log resumen (sin token; nunca imprime la config). `main`: sin config → log "configura TELEGRAM_BOT_TOKEN/CHAT_ID (ver TELEGRAM.md)" y return 0.

- [ ] **Step 4: Ejecutar y verificar GREEN**

Run: `python -m pytest tests/test_scheduled_scrape.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/scheduled_scrape.py tests/test_scheduled_scrape.py
git commit -m "feat(notify): scheduled scrape-to-telegram cycle"
```

### Task 4: Endpoints y tarjetas del dashboard

**Files:**
- Modify: `.opencode/dashboard/server.py` (import de `tools` vía `sys.path`; ramas en `do_GET`/`do_POST` siguiendo el patrón `handle_upload(body, base_dir)`)
- Modify: `.opencode/dashboard/index.html` (tarjeta "Búsquedas guardadas" + tarjeta "Telegram")
- Test: `tests/test_dashboard_saved_searches.py`

**Interfaces:**
- Consumes: Task 1 (`telegram_status` via `load_config`), Task 2 (CRUD).
- Produces: `saved_list(base_dir) -> dict`, `saved_post(body, base_dir) -> dict` (400 con `ValueError`), `saved_delete(body, base_dir) -> dict`, `saved_toggle(body, base_dir) -> dict`, `telegram_status(base_dir) -> {"configured": bool}`, `telegram_test(base_dir) -> {"ok": bool, "error": str | None}`. Endpoints: `GET /api/saved-searches`, `POST /api/saved-searches`, `POST /api/saved-searches/delete`, `POST /api/saved-searches/toggle`, `GET /api/telegram/status`, `POST /api/telegram-test`. UI: card "Búsquedas guardadas" (input nombre + query, botón Guardar, lista con toggle/borrar), card "Telegram" (estado configurado/no, botón "Enviar mensaje de prueba" que muestra el resultado).

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_saved_post_list_toggle_delete(tmp_path):
    import server
    created = server.saved_post({"name": "AI", "query": "ai engineer"}, str(tmp_path))
    assert server.saved_list(str(tmp_path))["searches"][0]["id"] == created["search"]["id"]
def test_saved_post_rejects_empty(tmp_path):
    with pytest.raises(ValueError): server.saved_post({"name": "", "query": "x"}, str(tmp_path))
def test_telegram_status_and_test(tmp_path): ...  # status False sin .env; test con sender falso ok/err
```

- [ ] **Step 2: Ejecutar y verificar RED**

Run: `python -m pytest tests/test_dashboard_saved_searches.py -v`
Expected: FAIL.

- [ ] **Step 3: Implementar handlers + ramas + UI**

Handlers delegan en `tools/saved_searches.py`; `telegram_test` usa `build_messages("Prueba", [...])` + `send_message` real (config desde `.env`). UI con `esc()` para todo dato renderizado.

- [ ] **Step 4: Ejecutar y verificar GREEN**

Run: `python -m pytest tests/test_dashboard_saved_searches.py tests/test_dashboard_upload.py tests/test_dashboard_offers.py -v`
Expected: PASS (desktop sin regresiones).

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/server.py .opencode/dashboard/index.html tests/test_dashboard_saved_searches.py
git commit -m "feat(dashboard): saved searches and telegram cards"
```

### Task 5: `TELEGRAM.md` — guía de setup

**Files:**
- Create: `TELEGRAM.md`
- Test: `tests/test_telegram_docs.py`

**Interfaces:**
- Consumes: Tasks 1-4 (nombres de ficheros y endpoints exactos).
- Produces: guía con: crear bot (@BotFather) y obtener `bot_token`; obtener `chat_id` (mensaje al bot + `getUpdates`); plantilla `.env` (`TELEGRAM_BOT_TOKEN=...`, `TELEGRAM_CHAT_ID=...`); probar con el botón del dashboard; registrar la Tarea Programada con `schtasks` (`/SC HOURLY /MO 4`, "no iniciar nueva instancia si ya corre"); cambiar frecuencia; advertencia de que el PC debe estar encendido en el ciclo.

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_guide_covers_bot_setup_env_and_schedule():
    text = Path("TELEGRAM.md").read_text(encoding="utf-8")
    for needle in ("BotFather", "chat_id", "TELEGRAM_BOT_TOKEN", "schtasks", "scheduled_scrape.py", "dashboard"):
        assert needle in text
def test_guide_does_not_hardcode_a_token():
    text = Path("TELEGRAM.md").read_text(encoding="utf-8")
    assert "<token>" in text and "1234567890:AA" not in text
```

- [ ] **Step 2: Ejecutar y verificar RED**

Run: `python -m pytest tests/test_telegram_docs.py -v`
Expected: FAIL (fichero ausente).

- [ ] **Step 3: Escribir la guía**

Pasos numerados en español, comandos PowerShell reales, plantilla `.env` con placeholders `<token>`/`<chat_id>`, sección de solución de problemas (401, 429, PC apagado, opencode ausente).

- [ ] **Step 4: Ejecutar y verificar GREEN**

Run: `python -m pytest tests/test_telegram_docs.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add TELEGRAM.md tests/test_telegram_docs.py
git commit -m "docs(notify): Telegram bot and scheduled task guide"
```

### Task 6: Regresión completa y prueba en vivo

**Files:**
- Test: todas las suites anteriores.

**Interfaces:**
- Consumes: Tasks 1-5.
- Produces: rama verificada; lista de pasos que quedan para el usuario (los que requieren red/cuentas reales).

- [ ] **Step 1: Suite Python completa**

Run: `python -m pytest tests/ -q --tb=short -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 2: Smoke del dashboard**

Run: servidor en `--port 8940 --no-browser`; `GET /api/saved-searches` y `GET /api/telegram/status` responden 200; tarjetas visibles en el HTML.
Expected: 200 + cards en el HTML.

- [ ] **Step 3: Prueba e2e manual (requiere cuenta real, la ejecuta el usuario)**

Con `.env` relleno: botón "Enviar mensaje de prueba" → llega a su Telegram; registrar la Tarea Programada con el comando de `TELEGRAM.md`; dejar una búsqueda guardada habilitada y esperar el ciclo. Se registra en la guía, no en CI.
```
