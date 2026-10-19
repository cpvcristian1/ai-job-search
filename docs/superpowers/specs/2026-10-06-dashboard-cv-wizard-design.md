# Design: Wizard de CV en el dashboard (APP)

Fecha: 2026-10-06
Estado: propuesta aprobada en chat (3/3 secciones), pendiente revisión del archivo
Path: bounded→architectural (subsistema nuevo en `.opencode/dashboard`)

## 1. Entendimiento acordado

- **Lo que pidió el usuario:** en la APP subir el CV, indicar idiomas que habla (no país), modo remoto ajustable + ubicación opcional, y observaciones en texto libre (p. ej. reorientar carrera). La IA genera el CV base nuevo y desde ahí se muestran puestos asociados, reutilizando lo que ya tiene ai-job-search (reescritura de CV de `/apply`, `/scrape`, `/rank`, Language Gate).
- **Supuestos explicitados:** wizard de 3 pasos en el dashboard local (`127.0.0.1`, stdlib-only). No se tocan los CLIs de portales ni el Language Gate; se reutilizan. Alcance: solo CV (no LinkedIn/diplomas en esta fase).
- **Éxito:** el usuario completa el wizard → CV guardado en `documents/cv/` + perfil actualizado → `/setup` corre como job visible → `/scrape` posterior muestra ofertas filtradas por idiomas y modo de trabajo.

## 2. Arquitectura y componentes (Sección 1, aprobada)

- Frontend (`index.html`): nueva tarjeta "Perfil / CV" con:
  - Paso 1: `<input type=file accept=.pdf>` + estado.
  - Paso 2: lista de idiomas + nivel con valores cerrados (Nativo / A1 / A2 / B1 / B2 / C1 / C2 / Profesional), modo (remoto / híbrido / presencial / cualquiera), ubicación opcional (texto para `-l` de LinkedIn).
  - Paso 3: `<textarea>` de observaciones.
  - Botón final "Generar mi CV y buscar".
- Backend (`server.py`): `COMMANDS += ("setup",)`. Nuevo `POST /api/upload-cv`. Tras guardar, llama al `launch_job("setup")` existente y devuelve su job id. No hay auto-scrape: tras el OK el wizard muestra el job de setup y el botón existente "Buscar empleos" lanza `scrape` cuando el usuario quiera (evita gastar tokens si `/setup` queda esperando respuestas). El chat/polling y `/answer` existentes soportan las preguntas interactivas de `/setup` sin cambios.

## 3. Datos y reutilización (Sección 2, aprobada)

- Payload JSON (enfoque B, base64 — evita multipart frágil en stdlib):
  `{filename, data_b64, languages:[{lang, level}], workMode, location, notes}`
- Validación: cabecera `%PDF`, extensión `.pdf`, máx. 10 MB, saneo de nombre (sin path traversal), confirmación si ya existe CV en `documents/cv/`.
- Escrituras:
  - `documents/cv/<nombre-saneado>.pdf`
  - Tabla `Languages` en `CLAUDE.md` + `01-candidate-profile.md` (fuente del Language Gate en `04-job-evaluation.md`).
  - Modo de trabajo y notas → perfil (objetivos / deal-breakers) y `search-queries.md` (filtros `linkedin-search --remote`, `freehire-search --remote` / región).
- Sin cambios en `linkedin-search`, `freehire-search` ni `04-job-evaluation.md`.

## 4. Errores y pruebas (Sección 3, aprobada)

- Errores con mensaje claro en la tarjeta: no-PDF, >10 MB, nombre inválido, `documents/cv/` no escribible, spec de `setup` ausente, fallo de `setup`/`scrape` visible como job `error` en el chat.
- Seguridad: solo `127.0.0.1`, valida tipo real por contenido (no solo extensión), sin sobrescritura silenciosa.
- Pruebas: unitarias stdlib del validador (PDF/no-PDF/límite/saneo) y del guardado en dir temporal; prueba manual e2e (subir CV → setup → scrape en local). No se añaden dependencias.

## 5. Fuera de alcance (YAGNI)

- LinkedIn/diplomas/referencias en el wizard, edición del CV generado en la APP, cola de `/apply` desde la APP, auth multiusuario, despliegue remoto del dashboard.

## 6. Siguiente paso

- Invocar `writing-plans` para plan de implementación tras aprobación de esta spec.

## 7. Fase 2 — ideas Rezi (aprobada 2026-10-06, pasa a alcance)

Fuente: `map.rezi.ai` (ficha de oferta estructurada) + `rezi.ai/tools/resume-keyword-scanner` + `resume-checker`. Tres items, YAGNI: nada de MCP, nada de reescritura a ATS nativo.

1. **Chips matched/missing en la pestaña Ofertas.** `freehire-search` ya devuelve `skills[]` estructurados por oferta. El dashboard calcula el diff contra las skills del perfil (`01-candidate-profile.md`) y muestra chips verdes (matched) / rojos (missing, high-priority primero). Ofertas sin `skills` (LinkedIn) no muestran chips. Si el perfil está vacío (sin `/setup`), se muestra aviso en vez de chips.
2. **Regla "todo bullet lleva métrica" en `05-cv-templates.md`.** Fórmula Rezi: verbo de acción + qué + con qué stack + número (`%`, `$`, volumen, tiempo, latencia). `/apply` la exige al redactar bullets de experiencia; sin métrica real no se inventa: se pide al usuario o se reformula sin número pero nunca con número inventado.
3. **Checklist ATS condensado en la verificación de `/apply` (`CLAUDE.md`).** Basado en los 23 checkpoints de Rezi, versión corta: 1 columna, sin tablas/headers, fuente estándar 10-12pt, bullets ≤2 líneas, secciones Header/Experience/Education/Skills, fechas estándar, sin typos. Se suma a la sección ATS existente (que ya cubre text-layer y keywords).
