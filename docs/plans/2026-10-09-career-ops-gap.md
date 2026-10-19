# Plan: cerrar el gap con career-ops

Fecha: 2026-10-09
Estado: implementado en su mayor parte (2026-10-19). Ver "Estado de
implementación" más abajo.

## Estado de implementación

- **Lote 1** — hecho: verificación de oferta viva (`tools/check_posting_live.py`),
  detección de reposts y ofertas fantasma (`/patterns`), análisis de patrones de
  rechazo, escalada con `curl` impersonando navegador, cadencia de follow-up
  (`tools/due_followups.py`).
- **Lote 2** — hecho: contacto con hiring manager, suite de entrevista, batch con
  workers, calibración de puntuaciones, títulos adyacentes y brecha de
  competencias.
- **Lote 3** — hecho: escáner de APIs de ATS (`tools/ats_scan.py` +
  `ats_portals.json`), auto-relleno de formularios con Playwright
  (`tools/playwright_autofill.py`).
- **Cambio de rumbo (2026-10-19)** — el mercado objetivo pasa de
  "Dinamarca + remoto internacional" a **remoto internacional**: los cuatro
  portales daneses se eliminan del repo y de las allowlists, y
  `search-queries.md` se reescribe alrededor de ofertas remotas. El motor de
  documentos pasa de LaTeX a **Typst** (`cv/main_example.typ`,
  `cover_letters/cover_example.typ`), porque la máquina objetivo no tiene
  distribución TeX y el paso obligatorio de compilación y revisión de `/apply`
  no podía pasar.
- **Pendiente** — la versión móvil (`docs/superpowers/plans/2026-10-07-mobile-capacitor.md`).

## Contexto

`ai-job-search` y `career-ops` (MIT) resuelven el mismo problema: agente local de
búsqueda de empleo que evalúa ofertas, redacta documentos y lleva un tracker, sin
autoenviar nada. Este plan implementa lo que career-ops tiene y este repo no.

Decisiones ya tomadas por el usuario:

- Mercado objetivo: **remoto internacional** (cambiado el 2026-10-19; era
  "Dinamarca + remoto internacional"). El escáner de APIs de ATS entra en el
  alcance.
- **Playwright se instala.** El auto-relleno de formularios entra en el alcance.
- Orden: **plan escrito primero**, luego implementación.

## Lo que NO se copia

Su código. Son 2.675 commits con otro modelo de datos
(`data/applications.md` y YAML) frente a nuestro CSV de 14 columnas. Copiar
arrastraría un sistema completo y habría que mantener dos fuentes de verdad. Se
portan **ideas**, y donde toca código nuevo se escribe sobre lo que ya existe.

Principio de integración: cada pieza nueva pasa por las mismas guardas que el
código existente — tests en `tests/`, `tools/lint_skills.py`,
`tools/security_guards.py` y la prohibición de inventar datos.

---

## Lote 1 — bajo coste, alto valor, sin dependencias

### 1.1 Verificación de oferta viva (`/apply` Step 0b)

Antes de gastar tokens redactando, confirmar que la oferta sigue publicada.

- Nuevo `tools/check_posting_live.py`: `HEAD`/GET al `$ARGUMENTS`, con la misma
  lógica de escalada de `.claude/skills/job-application-assistant/09-web-research.md`
  (WebFetch → curl con headers de navegador → buscar el careers de la empresa).
- Reutiliza `tools/robots_check.py` tal cual: ya distingue WAF default de un 403
  real. No duplicar esa lógica.
- Salida: `live` | `closed` | `unreachable`, más el estado HTTP.
- `/apply` inserta un bloque nuevo tras el Step 0. Si sale `closed`, **para** y lo
  dice. Si sale `unreachable`, sigue y lo registra como observación, no como hecho.
- Test: URLs sintéticas servidas por un `http.server` local — `200`, `404`, `410`,
  redirect a cierre. Cubrir el caso "cerrada pero el ATS devuelve 200 con texto de
  vacancy filled", que es el que distingue esta pieza de un simple GET.

### 1.2 Detección de reposts y ofertas fantasma (`/patterns`)

- Nuevo `tools/detect_reposts.py`: lee `job_scraper/seen_jobs.json` y el tracker,
  agrupa por empresa + título normalizado y reporta los que aparecieron varias
  veces con fecha de publicación distinta.
- Un repost no es una oferta nueva: se marca y `/rank` lo excluye de la cola.
- Test con fixtures de `seen_jobs.json`.

### 1.3 Análisis de patrones de rechazo (`/patterns`)

Ya tienes los datos; falta el análisis. Calcula sobre `job_search_tracker.csv`:

- tasa de avance por canal (`portal` / `online` / `referral` / `other`)
- distribución de rechazos por empresa, por sector y por mes
- embudo completo, reutilizando la regla de funnel de `/html-report` (estado
  actual **más** las casillas de `outcome.md`, nunca el estado solo)
-立案 la tasa de rechazo real: `rejected` + `no_response` sobre las que tienen
  desenlace final. `offer_declined` y `withdrawn` quedan fuera del numerador.

Ojo al detalle ya documentado en tu `/html-report`: el embudo calcul solo con el
estado actual infravalora estructuralmente las etapas anteriores. Reutilizar esa
misma función, no reescribirla.

### 1.5 curl-impersonate en la escalada (1.5b decisión del usuario)

El 403-on-WebFetch documentado en `09-web-research.md` se resuelve hoy con curl
+ headers de navegador. Eso no siempre basta: el TLS fingerprint sigue siendo el
de curl, y un WAF estricto lo rechaza igual. curl-impersonate cierra ese hueco.

- Binario, sin framework. Se usa como paso 2.5 de la escalada:
  `WebFetch` → `robots_check` → curl con headers → **curl-impersonate** →
  buscar el careers de la empresa.
- **Nunca sustituye a `robots_check.py`.** Si robots.txt dice que no, no se
  reintenta con ninguna técnica. Se documenta en el propio punto de uso para que
  no se lea como un escalado de permiso.
- Detección de disponibilidad: si el binario no está, la escalada sigue su curso
  sin él. Ausencia = degradación silenciosa de un paso opcional, nunca un fallo.

### 1.6 Scrapling para detección de selectores rotos (decisión del usuario)

El health check (Step 4.75) detecta parsers medio-rotos por señales
heurísticas. Scrapling puede localizar el selector sustituto cuando el markup
cambia, que es el trabajo manual más caro hoy.

- Se evalúa **solo** como herramienta de reparación invocada por el health check,
  nunca en el camino de ejecución normal de `/scrape`.
- Si el autodiagnóstico acierta, la propuesta de selector nuevo se muestra al
  usuario; no se escribe el parser automáticamente. Un parser reparado solo y sin
  revisión es un parser roto en otra forma.

### 1.4 Cadencia de follow-up y clasificación de respuestas

- `/outcome` ya tiene las ramas `followup` (10 días, máximo dos) y `stale` (60
  días). Lo que falta es exponerlas de forma regular.
- Nuevo flag en `/outcome`: sin argumentos, listar los follow-ups vencidos y en
  curso sin preguntar nada. Hoy solo se llega ahí pasando `followup` o `stale`.
- `tools/reply_classify.py`: clasificador **por reglas**, no por modelo — palabra
  clave → categoría (`interview`, `rejected`, `no_response`, `offer`, `info`) y
  propone el `status` del tracker. Sin modelo: una llamada de red no debe costar
  tokens, y aquí las reglas son seguras porque el texto es corto y el usuario
  confirma.
- Test: corpus de correos reales anonimizados con su etiqueta esperada.

---

## Lote 2 — medio, sin dependencias nuevas

### 2.1 Contacto: hiring manager + mensaje

**Recortado tras revisar el repo.** `/apply` Steps 6-7 ya buscan el contacto en
LinkedIn. El hallazgo no falta. Lo único que falta es **redactar** el mensaje.

- `/contacto` no reimplementa la búsqueda: consume el resultado que `/apply` ya
  produce y añade el mensaje.
- Salida: un mensaje de LinkedIn de **≤300 caracteres** ajustado al tipo de
  contacto (recruiter ≠ hiring manager ≠ peer). Nunca envía nada.
- Regla dura: el mensaje no puede introducir experiencia que no esté en
  `01-candidate-profile.md`. Mismo principio anti-fabricación del standing rule de
  `/apply`.

### 2.2 Suite de entrevista

Dividir el `/interview` actual (405 líneas en el spec) en modos:

| Modo | Qué hace |
|---|---|
| `/interview plan` | Agenda por bloques antes de una fecha concreta |
| `/interview practice` | Una pregunta cada vez, con feedback |
| `/interview debrief` | Cierra huecos y anticipa la siguiente ronda |
| `/interview redflag` | Señales de alerta del empleador antes de aceptar |

La lógica de las preguntas STAR ya existe en tu skill; el trabajo es reorganizar y
añadir el feedback por respuesta.

### 2.3 Batch con workers en paralelo

- `/rank` ya puntúa lotes de 10. `/batch` amplía a N con concurrencia acotada.
- Nuevo `tools/batch_state.py`: estados `pending` / `running` / `done` / `failed` en
  un TSV, para poder reanudar tras una interrupción en vez de perder el lote.
- El límite de concurrencia debe ser configurable y bajo por defecto (4): cada
  worker es un `opencode run` con su propio contexto.

### 2.4 Calibración de puntuaciones

- `/calibrate`: ¿mis puntuaciones de `/rank` predicen mis resultados reales?
- Lee tracker + `outcome.md`, correlaciona, y **no modifica** los pesos de
  puntuación. Es un informe. Cambiar pesos automáticamente con pocos datos
  produce sobreajuste.

### 2.5 Títulos adyacentes y brecha de competencias

- `/titles`: puestos vecinos a los de tu CV para ampliar la búsqueda. Se apoya en
  `expand` (ya existente) más el vocabulario de `upskill`.
- Salida: títulos agrupados por близость al perfil, no una lista plana.

---

## Lote 3 — dependencias nuevas

### 3.1 Escáner de APIs de ATS (remoto internacional)

- Nuevo `portals.yml` con empresas **de remoto internacional**, apuntando a sus
  endpoints de ATS públicos.
- Orden de implementación, por docs disponibles:
  1. **Greenhouse** — `boards-api.greenhouse.io/v1/boards/{token}/jobs`
  2. **Lever** — `api.lever.co/v0/postings/{company}?mode=json`
  3. **Workday** — más frágil; requiere(cx)(site, tenant, ruta) y suele necesitar
     POST. Último, y solo si aparece una empresa concreta que lo necesite.
- Salida en el mismo esquema que tus CLIs actuales (`title`, `company`, `url`,
  `date`, `location`), para que `/rank` y el dashboard no cambien.
- Rate limiting por host: educado y explícito, porque son APIs públicas de terceros.
- `--verify` opcional: pasarlo por Playwright para descartar postings caducados que
  el ATS sigue sirviendo. Es un problema real y conocido en Greenhouse.
- Tests: HTML/API fixtures grabados, no llamadas de red.

### 3.2 Auto-relleno de formularios con Playwright

Única pieza que instala `playwright` + navegador.

- Orden: **escribir eldraft primero, rellenar después**. career-ops también lo
  hace así (`prepare-application.mjs` nunca hace POST).
- Flujo: abrir la URL del formulario → extraer campos → generar respuestas con el
  modelo → rellenar → **parar antes del botón de submit** →Captura de pantalla y
  resumen de lo rellenado.
- Nunca hace POST. Eso no es negociable y hay que dejarlo claro en el código.
- Selectores frágiles por definición: los formularios cambian. Fallar debe ser
  visible y dejar el formulario intacto para que lo rellenes a mano, nunca
  dejarlo a medias.
- Instalación: `npm i -D playwright` + `npx playwright install chromium`. Anotar en
  el README porque son dos pasos y el segundo descarga ~150 MB.
- Test: un HTML de formulario local servido por `http.server`, verificando que
  rellena y **que no** envía.

---

## Orden de ejecución y dependencias

```
Lote 1  (sin deps)          → verificable ya, mejora inmediata de /apply
  1.1 check_posting_live
  1.2 detect_reposts
  1.3 patrones de rechazo
  1.4 follow-up + classify

Lote 2  (sin deps)          → depende de tener datos de Lote 1 para poder medirse
  2.1 contacto
  2.2 suite entrevista
  2.3 batch
  2.4 calibrate        (necesita historial: useless sin datos)
  2.5 titles

Lote 3  (deps nuevas)       → instalable en paralelo
  3.1 escáner ATS
  3.2 Playwright auto-fill
```

Cada pieza entra con su test y pasa `python3 tools/lint_skills.py`,
`python3 tools/security_guards.py` y
`python3 -m unittest discover -s tests` en verde antes de pasar a la siguiente.

## Superficie del dashboard

Estos comandos nuevos también deberían ser botones, con las respuestas en el mismo
chat que ya funciona. `/contacto` y `/patterns` son los más obvios.

## Riesgos

- **Lote 3.1**: los endpoints de ATS son públicos pero no documentados como API
  estable. Un parser roto devuelve lista vacía en silencio, igual que tus parsers
  actuales — por eso el health check con consulta testigo tiene que extenderse a
  los nuevos portales.
- **Lote 3.2**: es la pieza con más probabilidad de romperse sola. Si un
  formulario cambia, hay que actualizar selectores. Es el precio de la comodidad.
- **Lote 1.1**: un `closed` falso costaría tiempo. Por eso el valor por defecto ante
  duda es *seguir*, nunca *parar*.
- **Lote 2.4**: con pocas candidaturas la correlación no significa nada. El
  informe debe decirlo en voz alta cuando el número de filas es bajo.

## Ya existe en el repo (no duplicar)

Relevado antes de escribir código, porque invalida parte de la lista de career-ops:

| Ya presente | Archivo | Consecuencia en el plan |
|---|---|---|
| Scraping programado cada 4h, con diff de `seen_jobs.json` y alertas a Telegram | `tools/scheduled_scrape.py` | La ejecución programada de career-ops ya existe |
| Búsquedas guardadas con tags y fecha de notificación | `tools/saved_searches.py` | Base para las 35+ consultas; no hay que crearlas |
| Notificación a Telegram sin parsear texto de proveedor | `tools/telegram_notify.py` | El canal de alertas está resuelto |
| Verificación de robots.txt antes de reintentar | `tools/robots_check.py` | Base de 1.5; no se toca su lógica |
| Validación de PDF y de maquetación | `tools/verify_pdf.py`, `tools/verify_layout.py` | Su fact-check es más fuerte que el de career-ops |
| Búsqueda de contactos en LinkedIn | `.claude/commands/apply.md` Steps 6-7 | 2.1 se reduce a redactar el mensaje |
| Ramas follow-up (10 días, máx 2) y stale (60 días) | `.claude/commands/outcome.md` Steps 2b/2c | 1.4 las expone, no las escribe |

Lo que career-ops tiene y aquí sigue faltando de verdad: verificación de oferta
viva, análisis de patrones, auto-relleno, escáner de ATS, y la suite de
entrevista separada.

## Dependencias evaluadas y rechazadas

Propuestas por el usuario para el Lote 2, evaluadas contra lo que el repo ya
resuelve con CLIs por portal y stdlib:

| Repo | Veredicto |
|---|---|
| **curl-impersonate** | **Adoptada** → 1.5 |
| **Scrapling** | **Adoptada** → 1.6 |
| markitdown | Descartado. Solo para ofertas en PDF; hoy se guardan en `job_posting.md` |
| browser-use | Descartado. Un agente LLM para navegar; ya hay un agente LLM |
| crawl4ai, firecrawl | Descartados. Motores completos; sustituirían los CLIs por portal |
| scrapy, crawlee | Descartados. Frameworks para rastreo a escala, no para 6 portales |
| apify | Descartado. Hosting cloud; contradice local-first |
| scrcpy | Descartado. Control de Android, sin relación |
| autoscraper | Descartado. Extracción por plantilla; los portales ya tienen esquema fijo |

Criterio: una dependencia entra solo si resuelve algo que el código actual no
resuelve. Dos de nueve loSuperaron.

## Fuera de alcance

- Traducir las skills a danés (ya se gestionan por idioma de la oferta).
- El dashboard TUI en Go de career-ops; ya tienes el tuyo web y funciona.
- Autoenvío de solicitudes. Fuera en ambos proyectos, por diseño.

## Cómo se verifica el plan completo

1. Los 16 comandos nuevos aparecen en `opencode debug config` y en el dashboard.
2. La suite completa en verde (531 tests hoy, más los nuevos).
3. Un caso real: `/apply` sobre una oferta cerrada para, y sobre una viva sigue.
4. `/batch` con 20 ofertas se reanuda tras interrupción sin repetir trabajo.
5. El auto-relleno deja el formulario listo y **sin enviar**.