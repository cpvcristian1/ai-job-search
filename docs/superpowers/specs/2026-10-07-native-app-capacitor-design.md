# Design: App Nativa Android + iOS (Capacitor + Tailscale)

Fecha: 2026-10-07
Estado: arquitectura aprobada en chat; refinamientos de red/transporte y requisitos de tienda añadidos durante planificación
Path: architectural

## 1. Entendimiento acordado

- **Lo que pidió el usuario:** app nativa para Android y iOS publicada en las tiendas, con control total del dashboard (lanzar /scrape, /apply, /setup, ver ofertas, tracker).
- **Supuestos:** el servidor corre en el PC del usuario; acceso remoto vía Tailscale (mesh VPN, sin abrir puertos). El frontend actual consume endpoints JSON, pero requiere viewport y layout móvil antes de empaquetarse.
- **Éxito de esta fase:** se generan builds/proyectos instalables Android/iOS, se configura el acceso privado Tailscale HTTPS y se evalúa la preparación para tienda. La publicación efectiva queda detrás de una revisión de requisitos y aprobación explícita.

## 2. Arquitectura (Sección 1, aprobada)

Capacitor wrap del `index.html` existente como app nativa (Android + iOS). Los web assets se preparan en un directorio móvil dedicado para no copiar `server.py`, los logs del dashboard ni datos locales al bundle. Cambios en el frontend:
- `serverUrl` configurable en localStorage; la app muestra conexión/configuración inicial y persiste la URL HTTPS del host Tailscale.
- `api()` antepone esa URL en la app móvil y conserva rutas relativas cuando el dashboard corre en el navegador de escritorio.
- Viewport meta tag + `theme-color`, breakpoint responsive y controles táctiles para teléfono/tablet.
- Capacitor carga el web bundle local desde `webDir`; **no requiere service worker ni `manifest.json`** (son requisitos de PWA, no del bundle nativo).
- Iconos nativos PNG derivados del primer frame del GIF `assets/mascot/pip_flight_loop.gif`.
- El WebView llama a un servidor remoto HTTPS; el backend debe permitir por CORS únicamente los origins de Capacitor Android/iOS y localhost de desarrollo, nunca `*`.

## 3. Backend (Sección 2, aprobada)

`server.py` mantiene `127.0.0.1` por defecto. El flag opcional `--bind` no cambia ese default. La guía recomienda mantener loopback y publicar el puerto mediante **Tailscale Serve** (`tailscale serve --bg 8931`): crea HTTPS accesible solo desde el tailnet y evita exponer el server en todas las interfaces. No recomendar `0.0.0.0` ni afirmar que el daemon de Tailscale autentifica clientes que entren por la IP LAN.
- CORS permite solo origins exactos usados por el WebView Capacitor (Android/iOS) y localhost en desarrollo; métodos/headers mínimos para los JSON APIs.
- Nuevo `GET /api/health` → `{"ok": true, "version": "..."}` para verificar conectividad.
- No se añade login del producto en esta fase; el acceso remoto requiere tailnet privado con los dispositivos del usuario autorizados. HTTPS es obligatorio desde la app.

## 4. Build + publicación + Tailscale (Sección 3, aprobada)

### Capacitor project
- `package.json` nuevo en la raíz con `@capacitor/core`, `@capacitor/cli`, `@capacitor/android`, `@capacitor/ios` (misma major version).
- Config (`capacitor.config.ts`) con `webDir: mobile/www`; script de build copia solo `index.html`, `mobile-config.js` y assets visuales necesarios desde `.opencode/dashboard/`. Define `androidScheme: "https"` y `iosScheme: "capacitor"` para que los origins CORS nativos sean explícitos.
- `npx cap add android` / `npx cap add ios` crea cada proyecto; `npx cap sync` copia el web bundle y actualiza dependencias nativas.

### Android
- `android/` folder generado por Capacitor.
- Build: Android Studio o `npx cap build android`.
- Firma: keystore propio.
- Publicación: Google Play Console ($25 una vez).

### iOS
- `ios/` folder generado por Capacitor.
- Build: Xcode (necesita Mac).
- Firma: Apple Developer Program ($99/año).
- Publicación: App Store Connect.

### Tailscale (guía de setup)
1. Instalar Tailscale en el PC (`tailscale login`).
2. Instalar Tailscale en el móvil (App Store / Google Play) y autorizarlo en el mismo tailnet.
3. Con el dashboard en su bind por defecto, publicar HTTPS privado: `tailscale serve --bg 8931`; copiar el MagicDNS URL HTTPS que imprime Tailscale.
4. Configurar esa URL HTTPS (sin `/api`) en la app.
5. Verificar `GET <url>/api/health`; el servicio permanece en loopback y no se expone con Funnel ni `0.0.0.0`.

### Guía de publicación
- Checklist de requisitos de cada tienda (iconos, screenshots, descripción, política de privacidad).
- Template de descripción de la app.
- Borrador de política de privacidad que no afirme falsamente que no se procesan datos: debe explicar el flujo CV/perfil → servidor propio → proveedor de IA configurado, el acceso por Tailscale, datos guardados localmente y ausencia/presencia de telemetría. El usuario verifica y completa el texto antes de cualquier envío a tienda.
- La guía debe advertir que publicación no está garantizada: Apple App Review 4.2 exige más que un sitio reempaquetado y 4.2.3(i) dice que una app debe funcionar sin exigir instalar otra app. El wrapper personal que depende del cliente Tailscale puede no superar review; evaluar TestFlight/distribución privada y valor nativo antes de pagar o enviar.

## 5. Fuera de alcance (YAGNI)

- Push notifications (requiere Firebase/APNS, complejo, no es MVP).
- Background sync (la app solo funciona abierta).
- Auth en el server (Tailscale ya autentifica).
- App standalone sin servidor (el servidor es el cerebro).
- Múltiples perfiles de usuario.
- UI nativa con React Native (Capacitor wrap es suficiente para MVP).
- Envío real a App Store Connect o Google Play desde esta implementación; se preparan builds, checklist y requisitos, pero el usuario conserva firma, cuentas, metadatos y decisión de someter.

## 6. Pruebas

- **Manual:** instalar la app en un dispositivo real, configurar URL de Tailscale, lanzar /scrape, ver ofertas, lanzar /apply.
- **Automatizada:** los tests existentes del dashboard cubren los endpoints; los tests de Capacitor son los del propio framework (build + sync sin errores).
- **E2E:** subir CV desde la app → /setup → /scrape → ver ofertas.

## 7. Siguiente paso

- Plan de implementación: `docs/superpowers/plans/2026-10-07-mobile-capacitor.md`.
