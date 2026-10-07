# Avisos de Telegram para búsquedas guardadas

Guarda una búsqueda en el dashboard y cada **4 horas** (por defecto) un ciclo
automático busca novedades en los portales habilitados y te envía las ofertas
nuevas a tu cuenta de Telegram como mensajes agrupados (título, empresa, fecha,
portal y link).

## 1. Crea tu bot y obtén el token

1. Abre Telegram y busca a **@BotFather** (bot oficial).
2. Envía `/newbot`, dale un nombre (p. ej. `Mi buscador de empleo`) y un username
   acabado en `bot` (p. ej. `mi_buscador_empleo_bot`).
3. BotFather responde con el token, con este formato: `<token>` (números, dos
   puntos y una cadena alfanumérica). **Ese es tu `TELEGRAM_BOT_TOKEN`** — no lo
   compartas con nadie.

## 2. Obtén tu chat_id

1. En Telegram, pulsa **Start** en tu bot nuevo (o envíale cualquier mensaje).
2. Abre en tu navegador `https://api.telegram.org/bot<token>/getUpdates`
   (sustituye `<token>` por el tuyo).
3. En el JSON de respuesta busca `"chat":{"id":123456789,...}`.
   **Ese número es tu `TELEGRAM_CHAT_ID`.**

Alternativa: escribe a **@userinfobot** en Telegram y te dirá tu id directamente.

## 3. Configura `.env`

En la raíz del repo, crea (o edita) el fichero `.env` con tus dos valores:

```
TELEGRAM_BOT_TOKEN=<token>
TELEGRAM_CHAT_ID=<chat_id>
```

`.env` está en `.gitignore` — nunca se sube a ningún repositorio.

## 4. Prueba desde el dashboard

1. Arranca el dashboard: `python .opencode/dashboard/server.py`
2. En la tarjeta **Telegram**, el estado debe mostrar "configurado".
3. Pulsa **"Enviar mensaje de prueba"** → debe llegar a tu Telegram en segundos.
4. En la tarjeta **"Búsquedas guardadas"**, escribe nombre y query y pulsa
   **Guardar búsqueda**. Las búsquedas se pueden pausar, activar y borrar ahí.

## 5. Registra la Tarea Programada (cada 4 horas)

En PowerShell:

```powershell
schtasks /Create /TN "AI Job Search - Telegram" /SC HOURLY /MO 4 ^
  /TR "python C:\ruta\a\ai-job-search\tools\scheduled_scrape.py" ^
  /ST 08:00
```

- Sustituye la ruta por la tuya. El script corre el ciclo y sale.
- Cambiar la **frecuencia**: borra y recrea la tarea con otro `/MO` (p. ej.
  `/MO 2` para cada 2 horas, `/MO 12` para cada 12):

```powershell
schtasks /Delete /TN "AI Job Search - Telegram" /F
schtasks /Create /TN "AI Job Search - Telegram" /SC HOURLY /MO 2 ^
  /TR "python C:\ruta\a\ai-job-search\tools\scheduled_scrape.py" /ST 08:00
```

- En las propiedades de la tarea (GUI: `taskschd.msc`), activa
  **"Ejecutar la tarea lo antes posible si no se pudo programar"** y
  **"No iniciar una nueva instancia"** para evitar dos ciclos solapados.

## 6. Qué esperar en cada ciclo

- El ciclo lanza el scrape headless de opencode por cada búsqueda habilitada
  (gasta tokens de tu cuenta en cada pasada) y después envía **un mensaje
  agrupado por búsqueda**: `Nombre — N nuevas`, con hasta 8 ofertas por mensaje
  (si hay más, se parte en bloques).
- Tras cada envío correcto, la oferta queda marcada y no se reenvía.
- Si el envío falla, se reintenta en el ciclo siguiente.
- Log del ciclo: `job_scraper/telegram_log.txt`.

## Solución de problemas

- **401 en el log** → token inválido o revocado: re-crea el token con BotFather
  (`/token`) y actualiza `.env`.
- **429 en el log** → Telegram limita el ritmo: es transitorio, el ciclo
  siguiente lo reintenta. Si es persistente, sube el intervalo de la tarea.
- **No llega nada y no hay log** → revisa que `.env` existe en la raíz con los
  dos valores, y que el PC estaba **encendido** durante el ciclo (si estaba
  apagado, ese ciclo no corre; con la opción "lo antes posible" se recupera al
  encender).
- **"opencode no disponible"** → el script no encuentra el CLI: confirma que
  `opencode --version` funciona en una terminal normal (la tarea usa tu PATH).
- **Comparte el token por error** (lo pegaste en un sitio público): revócalo
  inmediatamente con `/revoke` en BotFather.
