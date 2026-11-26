# AutoJob 24/7 Self-Hosting Guide (PC apagado)

AutoJob funciona sin depender de tu PC encendido usando **solo IA en la nube** (`AUTOJOB_AI_MODE=api_only` con NVIDIA NIM, Gemini o OpenAI) y protección obligatoria mediante **Bearer token** (`AUTOJOB_API_TOKEN`).

---

## 1. Despliegue con Docker en un VPS (Oracle Cloud Free Tier, Hetzner, DigitalOcean)

1. Copia tu `.env` (o crea uno en el VPS) con:
   ```env
   AUTOJOB_API_TOKEN=pon-aqui-un-token-largo-y-aleatorio
   AUTOJOB_AI_MODE=api_only
   NVIDIA_API_KEY=nvapi-...
   DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
   ```
2. Levanta el servicio persistente:
   ```bash
   docker compose up -d --build
   docker compose logs -f autojob
   ```
3. Expón el puerto `8931` por HTTPS (nunca HTTP plano en Internet):
   - **Opción rápida sin abrir puertos:** [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) (`tailscale funnel 8931`) o **Cloudflare Tunnel** (`cloudflared tunnel --url http://localhost:8931`).
   - **Opción Caddy/Nginx:** proxy inverso TLS hacia `127.0.0.1:8931`.

---

## 2. Despliegue rápido en Fly.io

1. Instala `flyctl` y ejecuta `fly launch --no-deploy` (detectará el `Dockerfile` automáticamente).
2. Añade los secretos:
   ```bash
   fly secrets set AUTOJOB_API_TOKEN="tu-token-seguro" NVIDIA_API_KEY="nvapi-..." AUTOJOB_AI_MODE="api_only"
   ```
3. Crea un volumen persistente para `/app/job_scraper` y despliega con `fly deploy`.

---

## 3. Usando tu LG V30 como servidor 24/7 (Termux)

El **LG V30** (ARM64, Android 8/9) sirve AutoJob sin problemas porque el backend usa solo Python estándar y `AUTOJOB_AI_MODE=api_only` delega la IA en NVIDIA NIM/Gemini (sin compilaciones pesadas ni Ollama).

1. **Ajustes en Android del LG V30 (una sola vez):**
   - Usa **Termux de F-Droid / GitHub** (no la versión antigua de Play Store).
   - *Ajustes -> Batería -> Ahorro / Exclusiones*: excluye **Termux** (y **Tailscale**) de optimización de batería.
2. **Instalación rápida en Termux:**
   ```bash
   pkg update && pkg install -y python git tmux cloudflared
   git clone https://github.com/cpvcristian1/ai-job-search.git
   cd ai-job-search
   ```
   *(Opcional si quieres lector Excel `.xlsx` / `.yaml`: `pip install pyyaml` — el dashboard y los 19 portales funcionan incluso con Python stdlib puro.)*
3. **Configura `.env` en `~/ai-job-search/.env`:**
   ```env
   AUTOJOB_API_TOKEN=pon-aqui-un-token-largo-y-aleatorio
   AUTOJOB_BIND=0.0.0.0
   PORT=8931
   AUTOJOB_AI_MODE=api_only
   NVIDIA_API_KEY=nvapi-...
   DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
   ```
4. **Arranque persistente 24/7 con auto-reinicio (`tmux` + `termux-wake-lock`):**
   ```bash
   termux-wake-lock
   tmux new -d -s autojob 'cd ~/ai-job-search && set -a && . ./.env && set +a && while true; do python .opencode/dashboard/server.py --no-browser --bind 0.0.0.0 --port 8931; sleep 3; done'
   ```
   *(Para ver logs en cualquier momento: `tmux attach -t autojob`, salir sin cerrar: `Ctrl+B` luego `D`.)*
5. **Exponer por HTTPS hacia tu Galaxy A52s (elige una opción):**
   - **Opción A — Tailscale (recomendado si ya lo usas en red privada / Serve):** activa la app Tailscale en ambos móviles o expón HTTPS en el mismo puerto.
   - **Opción B — Cloudflare Tunnel rápido (sin abrir puertos ni cuenta si solo pruebas):**
     ```bash
     tmux new -d -s tunnel 'cloudflared tunnel --url http://127.0.0.1:8931'
     ```
     *(Con dominio propio en Cloudflare Zero Trust obtienes una URL fija `https://autojob.tudominio.com`.)*

---

## 4. Conectar tu app Android (APK) al servidor 24/7

1. Abre AutoJob en tu teléfono principal -> icono de **Ajustes**.
2. En **Servidor remoto / PC**:
   - **URL del servidor:** `https://tu-vps-o-tailscale.ts.net` (HTTPS obligatorio para servidores remotos).
   - **Token Bearer:** el mismo valor de `AUTOJOB_API_TOKEN`.
3. Pulsa **Conectar**. Verás *"Conectado al servidor"* y podrás consultar ofertas, guardar favoritos, recibir alertas Discord y generar CVs con el PC completamente apagado.
