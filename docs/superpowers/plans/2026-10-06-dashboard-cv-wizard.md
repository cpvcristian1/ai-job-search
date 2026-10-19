# Dashboard CV Wizard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Añadir al dashboard local un wizard de 3 pasos que sube el CV en PDF, recoge idiomas + modo de trabajo + notas, actualiza el perfil y lanza `/setup` como job visible.

**Architecture:** Frontend con tarjeta nueva en `index.html` que envía el PDF como base64 en JSON; backend stdlib-only en `server.py` con `POST /api/upload-cv` que valida, guarda en `documents/cv/` y reutiliza `launch_job("setup")` sin tocar los CLIs ni el Language Gate.

**Tech Stack:** Python 3.10+ stdlib (`http.server`, `base64`, `json`), JS vanilla, pytest para pruebas.

**Spec:** `docs/superpowers/specs/2026-10-06-dashboard-cv-wizard-design.md`

## Global Constraints

- Servidor solo-stdlib: sin dependencias nuevas en `.opencode/dashboard/server.py`.
- Escucha solo en `127.0.0.1`; sin auth multiusuario (fuera de alcance).
- PDF máx. 10 MB, validado por cabecera `%PDF` además de extensión.
- Niveles de idioma cerrados: Nativo / A1 / A2 / B1 / B2 / C1 / C2 / Profesional.
- Modo de trabajo cerrado: remoto / híbrido / presencial / cualquiera.
- Sin auto-scrape: `upload-cv` lanza solo `setup`; `scrape` lo lanza el usuario después.
- No tocar `linkedin-search`, `freehire-search` ni `04-job-evaluation.md`.

## Review Focus

- PDF renombrado (un `.txt` con extensión `.pdf`): se rechaza por cabecera `%PDF` ausente con mensaje claro.
- Archivo >10 MB: se rechaza antes de guardar con mensaje claro.
- Nombre con `../` o separadores Windows: se sanea y nunca sale de `documents/cv/`.
- Ya existe un CV en `documents/cv/`: se pide confirmación, no se sobrescribe en silencio.
- `/setup` queda esperando respuestas interactivas: el job sigue visible y contestable vía `/answer` en vez de colgarse.
- Oferta sin `skills` (LinkedIn): no se muestran chips, solo la fila normal.
- Perfil vacío (sin `/setup`): el endpoint devuelve lista vacía y la UI muestra aviso en vez de chips.

---

### Task 5: Chips matched/missing en la pestaña Ofertas (Fase 2, item 1)

**Files:**
- Create: `.opencode/dashboard/profile_skills.py`, `tests/test_dashboard_offers.py`
- Modify: `.opencode/dashboard/server.py` (`read_offers`, ~línea 346-380: añadir `skills`; `do_GET`, añadir rama `/api/profile-skills`), `.opencode/dashboard/index.html` (`loadOffers`, ~línea 241-252)

**Interfaces:**
- Consumes: `seen_jobs.json` (vía `read_offers`), `01-candidate-profile.md` + `CLAUDE.md` (vía helper nuevo).
- Produces: `load_profile_skills(base_dir: str) -> list[str]` (lee la sección Technical Skills de `01-candidate-profile.md`, fallback a `CLAUDE.md`; devuelve lista vacía si no hay perfil), `match_offer_skills(offer_skills: list[str], profile_skills: list[str]) -> dict` (`{"matched": [...], "missing": [...]}` con comparación case-insensitive normalizada), `GET /api/profile-skills` → `{"skills": [...]}`.

- [ ] **Step 1: Escribir el test que falla**

```python
def test_match_offer_skills_splits_matched_missing():
    res = match_offer_skills(["Python", "Go", "Rust"], ["python", "rust"])
    assert res == {"matched": ["Python", "Rust"], "missing": ["Go"]}

def test_load_profile_skills_empty_without_setup(tmp_path):
    assert load_profile_skills(str(tmp_path)) == []
```

- [ ] **Step 2: Ejecutar el test y comprobar que falla**

Run: `python -m pytest tests/test_dashboard_offers.py -v`
Expected: FAIL con `match_offer_skills not defined`.

- [ ] **Step 3: Implementar `load_profile_skills` y `match_offer_skills` en `.opencode/dashboard/profile_skills.py`**

Parsea las líneas `**Primary:**`, `**Secondary:**`, `**Domain:**`, `**Software:**` separando por comas; normaliza con `strip().casefold()` para comparar.

- [ ] **Step 4: Ejecutar el test y comprobar que pasa**

Run: `python -m pytest tests/test_dashboard_offers.py -v`
Expected: PASS.

- [ ] **Step 5: Cablear `read_offers` + `/api/profile-skills` + chips en `loadOffers()`**

`read_offers` añade `"skills": e.get("skills") or []`. `loadOffers()` pide `/api/profile-skills`, calcula matched/missing en cliente solo si la oferta trae skills y hay perfil; si no, fila normal o aviso.

- [ ] **Step 6: Verificar y commit**

Run: `python -m pytest tests/test_dashboard_offers.py -v` + recarga manual del panel.
Expected: PASS.
```bash
git add .opencode/dashboard/profile_skills.py .opencode/dashboard/server.py .opencode/dashboard/index.html tests/test_dashboard_offers.py
git commit -m "feat(dashboard): matched-missing skill chips in offers"
```

### Task 6: Regla de métricas + checklist ATS (Fase 2, items 2-3)

**Files:**
- Modify: `.claude/skills/job-application-assistant/05-cv-templates.md`, `CLAUDE.md`
- Test: `tests/test_dashboard_offers.py` (o nuevo `tests/test_rezi_guidance.py` si se prefiere separar)

**Interfaces:**
- Consumes: nada de tasks previas.
- Produces: regla de bullets con métrica en `05-cv-templates.md`, checklist ATS condensado en la sección ATS de `CLAUDE.md`.

- [ ] **Step 1: Escribir el test que falla**

```python
def test_cv_templates_require_metric_per_bullet():
    text = Path(".claude/skills/job-application-assistant/05-cv-templates.md").read_text(encoding="utf-8")
    assert "métrica" in text or "metric" in text.lower()

def test_apply_checklist_has_condensed_ats_rules():
    text = Path("CLAUDE.md").read_text(encoding="utf-8")
    assert "1 columna" in text or "una columna" in text
```

- [ ] **Step 2: Ejecutar el test y comprobar que falla**

Run: `python -m pytest tests/test_rezi_guidance.py -v`
Expected: FAIL (reglas aún no escritas).

- [ ] **Step 3: Añadir la regla y el checklist en los dos ficheros**

En `05-cv-templates.md`: fórmula verbo + qué + stack + número; prohibido inventar métricas. En `CLAUDE.md` (sección ATS): 1 columna, sin tablas/headers, fuente estándar 10-12pt, bullets ≤2 líneas, secciones Header/Experience/Education/Skills, fechas estándar, sin typos.

- [ ] **Step 4: Ejecutar el test y comprobar que pasa**

Run: `python -m pytest tests/test_rezi_guidance.py -v`
Expected: PASS.

- [ ] **Step 5: Ejecutar el lint del repo y commit**

Run: `python -m pytest tests/test_lint_skills.py tests/test_rezi_guidance.py -q`
Expected: PASS (los ficheros de skills pasan el lint existente).
```bash
git add .claude/skills/job-application-assistant/05-cv-templates.md CLAUDE.md tests/test_rezi_guidance.py
git commit -m "feat(apply): metric-per-bullet rule and condensed ATS checklist"
```

---

### Task 1: Validador y guardado de CV en el backend

**Files:**
- Create: `.opencode/dashboard/upload_cv.py`
- Test: `tests/test_dashboard_upload.py`

**Interfaces:**
- Consumes: nada previo.
- Produces: `validate_cv_upload(filename: str, data_b64: str, max_bytes: int = 10485760) -> tuple[str, bytes]` (devuelve nombre saneado + bytes; lanza `ValueError` con mensaje claro si falla) y `save_cv(safe_name: str, data: bytes, dest_dir: str) -> str` (devuelve ruta guardada; lanza `FileExistsError` si ya existe y no se permite sobrescribir). Usadas por la Task 2.

- [ ] **Step 1: Escribir el test que falla**

```python
def test_rejects_non_pdf_with_pdf_extension():
    with pytest.raises(ValueError):
        validate_cv_upload("cv.pdf", base64.b64encode(b"hola mundo").decode())

def test_rejects_over_limit():
    with pytest.raises(ValueError):
        validate_cv_upload("cv.pdf", base64.b64encode(b"%PDF-1.4\n" + b"x" * (10 * 1024 * 1024 + 1)).decode())

def test_sanitizes_traversal(tmp_path):
    name, _ = validate_cv_upload("../evil.pdf", base64.b64encode(b"%PDF-1.4\nok").decode())
    assert ".." not in name and "/" not in name and "\\" not in name
    with pytest.raises(FileExistsError):
        (tmp_path / "cv.pdf").write_bytes(b"x")
        save_cv("cv.pdf", b"%PDF-1.4\nok", str(tmp_path))
```

- [ ] **Step 2: Ejecutar el test y comprobar que falla**

Run: `python -m pytest tests/test_dashboard_upload.py -v`
Expected: FAIL con `validate_cv_upload not defined` / `save_cv not defined`.

- [ ] **Step 3: Implementar `validate_cv_upload` y `save_cv` en `.opencode/dashboard/upload_cv.py`**

Decodifica base64, comprueba tamaño ≤ 10 MB, comprueba que los bytes empiezan por `%PDF`, sanea el nombre a `[a-z0-9._-]` en minúsculas con `cv_` por defecto si queda vacío; `save_cv` crea el dir si falta y no sobrescribe.

- [ ] **Step 4: Ejecutar el test y comprobar que pasa**

Run: `python -m pytest tests/test_dashboard_upload.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/upload_cv.py tests/test_dashboard_upload.py
git commit -m "feat(dashboard): validate and save CV upload"
```

### Task 2: Endpoint `/api/upload-cv` + alta de `setup` en COMMANDS

**Files:**
- Modify: `.opencode/dashboard/server.py:28` (`COMMANDS`), `do_POST` (~línea 486-496, añadir rama `/api/upload-cv`)
- Test: `tests/test_dashboard_upload.py` (añadir test de perfil)

**Interfaces:**
- Consumes: `validate_cv_upload`, `save_cv` de la Task 1.
- Produces: `POST /api/upload-cv` con body `{filename, data_b64, languages, workMode, location, notes, overwrite?: bool}` → `{saved: <ruta relativa>, job: <public_meta de setup>}`; `COMMANDS` pasa a incluir `"setup"`; `write_profile_updates(base_dir: str, languages: list[dict], work_mode: str, location: str, notes: str) -> None` (actualiza la tabla `Languages` de `CLAUDE.md` y `01-candidate-profile.md`, más modo/notas en perfil y `search-queries.md` bajo `base_dir`).

- [ ] **Step 1: Escribir el test que falla**

```python
def test_upload_endpoint_writes_languages(tmp_path):
    write_profile_updates(str(tmp_path), [{"lang": "Español", "level": "Nativo"}, {"lang": "Inglés", "level": "B2"}], "remoto", "", "quiero reorientarme a datos")
    text = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Español" in text and "B2" in text
```

- [ ] **Step 2: Ejecutar el test y comprobar que falla**

Run: `python -m pytest tests/test_dashboard_upload.py -v`
Expected: FAIL con helper de perfil no definido.

- [ ] **Step 3: Implementar en `server.py` la rama `/api/upload-cv` y el helper de perfil**

La rama decodifica con Task 1, guarda en `documents/cv/`, actualiza la tabla `Languages` de `CLAUDE.md` y `01-candidate-profile.md` más modo/notas en perfil y `search-queries.md`, añade `"setup"` a `COMMANDS` (línea 28) y devuelve `launch_job("setup", "")`. Sin multipart, sin dependencias.

- [ ] **Step 4: Ejecutar el test y comprobar que pasa**

Run: `python -m pytest tests/test_dashboard_upload.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/server.py tests/test_dashboard_upload.py
git commit -m "feat(dashboard): upload-cv endpoint launching setup"
```

### Task 3: Tarjeta wizard de 3 pasos en el frontend

**Files:**
- Modify: `.opencode/dashboard/index.html` (tarjeta "Perfil / CV" + función `uploadCV()`)

**Interfaces:**
- Consumes: `POST /api/upload-cv` de la Task 2.
- Produces: wizard visible (paso 1 fichero, paso 2 idiomas + modo + ubicación, paso 3 notas, botón "Generar mi CV y buscar") que muestra el job de `setup` con `select(job.id)`.

- [ ] **Step 1: Escribir la prueba manual como checklist que falla**

Abrir `http://127.0.0.1:8931/`, comprobar que existe la tarjeta "Perfil / CV" con input `.pdf`, selector de nivel cerrado, selector de modo y textarea. Hoy no existe → FAIL.

- [ ] **Step 2: Confirmar el fallo**

Run: inspección visual del panel.
Expected: FAIL (tarjeta ausente).

- [ ] **Step 3: Implementar `uploadCV()` en `index.html`**

Lee el fichero con `FileReader` como dataURL, extrae base64, valida extensión/tamaño en cliente (10 MB), hace `POST /api/upload-cv` con `{filename, data_b64, languages, workMode, location, notes}` y al OK llama a `select(job.id)` + `refreshJobs()`; muestra errores del servidor en la tarjeta.

- [ ] **Step 4: Verificar que pasa**

Run: recargar panel, subir un PDF real ≤10 MB, comprobar guardado en `documents/cv/` y job `/setup` en Historial.
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/index.html
git commit -m "feat(dashboard): CV wizard card"
```

### Task 4: Verificación e2e local

**Files:**
- Test: `tests/test_dashboard_upload.py` (suite completa)

**Interfaces:**
- Consumes: Tasks 1-3.
- Produces: rama verificada lista para revisión.

- [ ] **Step 1: Ejecutar la suite del wizard**

Run: `python -m pytest tests/test_dashboard_upload.py -v`
Expected: PASS (si falla, volver a la task dueña, no añadir parches aquí).

- [ ] **Step 2: Prueba manual e2e**

Run: `python .opencode/dashboard/server.py --port 8931 --no-browser`, subir CV desde el wizard, responder a `/setup` en el chat si pregunta, pulsar "Buscar empleos" y comprobar ofertas en la pestaña Ofertas.
Expected: CV en `documents/cv/`, perfil con idiomas, ofertas listadas o mensaje de rate-limit de LinkedIn (aceptable).

- [ ] **Step 3: Commit final si hay ajustes**

```bash
git add -A
git commit -m "test(dashboard): verify CV wizard e2e"
```
