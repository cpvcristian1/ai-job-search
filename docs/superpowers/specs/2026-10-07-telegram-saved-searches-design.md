# Design: Avisos Telegram de búsquedas guardadas

Fecha: 2026-10-07
Estado: arquitectura aprobada en chat (3/3 secciones), pendiente revisión del documento
Path: architectural
Sustituye a: `2026-10-07-native-app-capacitor-design.md` (app Android/iOS, cancelada por el usuario; se mantiene en privado, sin publicar)

## 1. Entendimiento acordado

- **Lo que pidió el usuario:** botón de favorito/marcador para guardar una búsqueda (p. ej. "AI Engineer"), y que cualquier resultado nuevo de esa búsqueda le llegue como mensaje de Telegram a su cuenta, sin abrir la app a consultar manualmente.
- **Decisiones de las preguntas:** driver automático programado (Tarea Programada de Windows, funciona con el PC encendido y sin abrir dashboard); mensaje agrupado por ciclo (cabecera con el nombre de la búsqueda + entrada por oferta); contenido básico + metadatos (título, empresa, link, fecha, portal); frecuencia por defecto **cada 4 horas** (aprobada); no tiene bot aún → guía de setup incluida.
- **Supuestos:** el PC debe estar encendido en el momento del ciclo; si está apagado, no hay avisos de ese ciclo (la Tarea Programada de Windows tiene "ejecutar lo perdido cuanto antes", que atenúa pero no garantiza). Notificaciones solo al chat personal del usuario; nada publicado a terceros.
- **Éxito:** el usuario guarda la búsqueda una vez y cada ciclo automático le avisa de lo nuevo por Telegram.

## 2. Arquitectura y componentes (Sección 1, aprobada)

- **`job_scraper/saved_searches.json`** (gitignored, datos personales): lista de búsquedas guardadas `{id, name, query, created, last_run, enabled}`.
- **`tools/scheduled_scrape.py`**: script ejecutable por la Tarea Programada que (a) para cada búsqueda habilitada lanza un run headless (`opencode run`, skill scrape, focus = query guardada), (b) al terminar, escanea `seen_jobs.json` y marca cada oferta nueva con campo aditivo `query_tag` (schema del scraper ya permite campos aditivos, como hizo `/rank`), (c) envía por Telegram las no notificadas y escribe `notified_date`.
- **`tools/telegram_notify.py`**: módulo stdlib (`urllib`) con `send_message(token, chat_id, text)` contra la Bot API de Telegram; token/chat_id desde `.env`.
- **Dashboard**: tarjeta "Búsquedas guardadas" con campo de texto de query, botón "Guardar búsqueda" (nombre + query → entrada en `saved_searches.json`), lista de guardadas con toggle habilitada/deshabilitada y botón de borrado; + tarjeta Telegram con guía de setup y botón "Enviar mensaje de prueba".

## 3. Flujo de datos (Sección 2, aprobada)

- **Ciclo (por defecto cada 4 h):** `scheduled_scrape.py` lanza el scrape headless por búsqueda habilitada → los nuevos entran en `seen_jobs.json` con `query_tag` y `notified_date: null` → el script agrupa lo no notificado de esa búsqueda → **1 mensaje agrupado por ciclo** (no 10 mensajes por 10 ofertas): cabecera "AI Engineer — 3 nuevas", y por oferta título, empresa, fecha, portal, link. Si hay más de 8 ofertas, se parten en bloques (+7 más...).
- **Marcado:** tras cada envío exitoso, `notified_date: <hoy>`. Los fallidos se reintentan en el ciclo siguiente. Las ofertas con `status: expired` nunca se notifican.
- **Sin configurar:** si `.env` no tiene token/chat_id, el script no lanza scrape y registra el motivo en el log (`job_scraper/telegram_log.txt`, gitignored): nunca envía datos fuera sin configuración explícita.

## 4. Seguridad (Sección 3, aprobada)

- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` en `.env` (gitignore existente). Nunca en el JSON de estado, logs ni commits. Lectura solo en runtime.
- Red: solo `api.telegram.org` (HTTPS) y los portales ya habilitados del scraper. Nada a dominios desconocidos.
- El contenido de los mensajes son datos públicos de las ofertas: nunca se envían datos de perfil (CV/contacto) por Telegram en este flujo.

## 5. Errores y pruebas (Sección 3, aprobada)

- **Errores:** 429/sin red → log + reintento siguiente ciclo (no bloquea el run); 401 token inválido → log "revisa la guía"; portal caído → saltar y seguir (patrón existente del scraper).
- **Pruebas unitarias** (servidor HTTP stub local, sin red real en CI): formato del mensaje, `notified_date` tras envío, reintento de fallidos, agrupado por ciclo y tope de bloques por mensaje, negativa a correr sin `.env` completo.
- **Prueba e2e manual:** botón "mensaje de prueba" en el dashboard → llega a tu Telegram; luego un ciclo en vivo con el scheduler.

## 6. Guía de setup (`TELEGRAM.md`, Sección 3, aprobada)

- Crear el bot con @BotFather y obtener `bot_token`.
- Obtener tu `chat_id` (enviar un mensaje al bot y consultar `getUpdates`, o @userinfobot).
- Rellenar `.env`; botón de prueba en el dashboard.
- Registrar la Tarea Programada con `schtasks` (cada 4 h por defecto, "ejecutar lo perdido cuanto antes"), y cómo cambiar la frecuencia.

## 7. Fuera de alcance (YAGNI)

- Publicar nada de la app en tiendas (mantener en privado, como pidió el usuario).
- Notificaciones push de la App Store / Google Play (canceladas con la app nativa).
- Filtrar por fit o llamar /rank desde el ciclo (más caro; queda para después).
- Bots interactivos (comandos en Telegram para relanzar búsquedas, etc.).
- Multiusuario / chats grupales / varios destinos.

## 8. Siguiente paso

- Plan de implementación: `docs/superpowers/plans/2026-10-07-telegram-saved-searches.md`.
