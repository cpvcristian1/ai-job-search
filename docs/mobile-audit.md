# Auditoría Técnica & Visual Móvil — AutoJob (`Capacitor + Dashboard`)

Documento de hallazgos detectados al cruzar la arquitectura móvil de AutoJob (`.opencode/dashboard/`, `mobile/`, `tools/bundle_mobile.py`) con las guías de calidad de **`Easont`** (`ui-policy.json`, `unslop-ui`, `modernWebGuidance`, `appllama-skills`).

---

## Tabla de Carencias, Bugs y Problemas

| ID | Severidad | Archivo / Ruta | Problema Detectado | Medida Adoptada | Estado |
|---|---|---|---|---|---|
| **BUG-01** | **Crítica** | `.opencode/dashboard/index.html` (`api()`) | `MobileConfig.shouldPromptForServer()` espera `(isNative, baseUrl)` pero `api()` enviaba `(localStorage.getItem('autojob_server_url') \|\| '', window.location)`. En Android/iOS sin servidor guardado devolvía `false` (porque `baseUrl` evaluaba a `window.location` *truthy*) e intentaba `fetch` contra `https://localhost/api/...`. | Pasar `(MobileConfig.isCapacitorNative(), getServerUrl())` y añadir test de regresión en `tests/mobile-config.test.cjs`. | Corregido (Fase 10) |
| **BUG-02** | **Crítica** | `mobile/android/app/src/main/AndroidManifest.xml` y `MainActivity.java` | El receptor JS (`autojob:share`) existía en `index.html`, pero Android no declaraba `<intent-filter>` para `android.intent.action.SEND` ni `MainActivity` reenviaba `EXTRA_TEXT` al WebView. AutoJob no aparecía en la hoja «Compartir» de LinkedIn Android. | Añadido `<intent-filter>` `ACTION_SEND` (`text/plain`) y bridge Java en `MainActivity.onCreate` / `onNewIntent` (escapado JSON seguro con `JSONObject.quote`). | Corregido (Fase 10) |
| **BUG-03** | **Alta** | `mobile/package.json` + navegación móvil | `@capacitor/app` no figura en `dependencies`, por lo que `Capacitor.Plugins.App` era `undefined` y el botón físico Atrás podía cerrar la app sin retroceder dentro del flujo de AutoJob. | Enlazado `window.history.pushState` / `popstate` con `AutoJobJourney.prevStep()` (cierre de modal o paso atrás del rail) y listener condicional `App.addListener('backButton')` si `@capacitor/app` está instalado en el build nativo. | Corregido (Fase 10/11) |
| **BUG-04** | **Alta** | `.opencode/dashboard/index.html` (`#offersSvgMap`) | La interacción de arrastrar/zoom del mapa SVG escuchaba solo `mousedown`/`mousemove`/`wheel`. En pantallas táctiles Android/iOS el mapa quedaba bloqueado sin drag ni pinch-zoom. | Reescrito sobre **Pointer Events** unificados (`pointerdown`/`pointermove`/`pointerup` + pinch-zoom 2 dedos) con `touch-action: none` y controles de zoom 44×44px. | Corregido (Fase 10) |
| **BUG-05** | **Alta** | `.opencode/dashboard/index.html` (`previewDoc`, `#studioPdfFrame`) | Android System WebView no renderiza PDFs dentro de `<iframe src="...pdf">` (muestra lienzo en blanco o descarga silenciosa). | Helper `isMobileWebView()`: en móvil muestra tarjeta clara con botón nativo `↗ Abrir PDF en lector móvil` + `⬇️ Descargar PDF`, priorizando la vista legible `🤖 Texto ATS`. | Corregido (Fase 10) |
| **GAP-06** | **Media** | `.opencode/dashboard/index.html` (CSS anterior) | Botones `.btn-sm` de ~28px (`< 44px` requeridos por `ui-policy.json`), textos de `10–11.5px` (`< 14px`), barra superior saturada con 10 pestañas y tablas con scroll horizontal forzado. | Sistema **Easont `Tech Cobalt`** en `.opencode/dashboard/tokens-easont.css`: `>= 14px` legible, targets táctiles `>= 44px`, Bottom Nav fija con `safe-area-inset-bottom`, tablas convertidas en cards móviles sin overflow-X y limpieza Anti-Slop. | Corregido (Fase 10/12) |
| **GAP-07** | **Media** | `mobile/capacitor.config.ts` | `cleartext: true` habilitado por defecto en el proyecto Capacitor (necesario en desarrollo local, pero riesgoso si se compila APK final hacia servidores remotos). | Documentado aquí como requisito de release: cambiar `cleartext: false` al compilar APK de producción contra Tailscale HTTPS (`https://*.ts.net`). `mobile-config.js` ya bloquea HTTP plano en URLs no-localhost. | Documentado / Guardado en JS |
| **GAP-08** | **Media** | `.opencode/dashboard/index.html` + `tools/bundle_mobile.py` | Monolito HTML único (`~4.000` líneas) difícil de mantener y sin separación entre tokens visuales, máquina de estados y vistas. | Extraídos `tokens-easont.css` y `journey-machine.js`, servidos por `server.py` y empaquetados por `tools/bundle_mobile.py` manteniendo la lista de exclusión de secretos. | Corregido (Fase 10) |

---

## Recomendaciones Futuras antes de Generar APK Release (`gradlew assembleRelease`)

1. **HTTPS obligado en `capacitor.config.ts`:** pasar `server.cleartext` a `false` antes de firmar la build final (Tailwind/Tailscale MagicDNS ya sirve HTTPS válido).
2. **Permisos Gradle offline / Android SDK:** cuando compiles el APK en Android Studio (`cd mobile && npm run sync && npm run open:android`), verificar `compileSdk >= 35` y probar explícitamente compartir una vacante desde la app nativa de LinkedIn hacia **AutoJob**.
3. **Almacenamiento sin conexión de PDFs:** en móviles con Android ≥ 13, los enlaces `⬇️ Descargar PDF` delegan al gestor de descargas del sistema siempre que el servidor doméstico AutoJob sea accesible en la red Tailscale.
