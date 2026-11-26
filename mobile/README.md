# AutoJob Mobile (Android & iOS)

Aplicación móvil nativa para Android e iOS basada en **Capacitor**, que te permite gestionar el ciclo de empleo de AutoJob desde tu teléfono o tablet.

---

## 1. Arquitectura de Conexión

La aplicación móvil es una interfaz cliente segura que se conecta a tu servidor **AutoJob** en ejecución en tu ordenador o servidor privado.

```
[ Teléfono Android / iPhone ] 
          │ (HTTPS privado)
          ▼
   [ Tailscale Serve ]
          │ (Loopback seguro)
          ▼
   [ Servidor AutoJob en PC / VPS ] (puerto 8931)
```

### Configuración con Tailscale (Recomendada y Segura, sin abrir puertos)
1. Instala **Tailscale** en tu ordenador y en tu móvil.
2. Inicia el servidor de AutoJob en tu PC:
   ```bash
   python .opencode/dashboard/server.py
   ```
3. En otra terminal en tu PC, expón el puerto en tu tailnet privada con HTTPS:
   ```bash
   tailscale serve --bg 8931
   ```
4. Abre la app AutoJob en tu móvil e introduce la URL MagicDNS proporcionada por Tailscale (ejemplo: `https://tu-pc.tailnet.ts.net:8931`) en la pestaña **⚙️ Conexión**.

---

## 2. Preparación y Compilación

### Requisitos Previos
- **Node.js 20+**
- **Android:** [Android Studio](https://developer.android.com/studio) con SDK de Android instalado.
- **iOS:** macOS con [Xcode](https://developer.apple.com/xcode/) instalado.

### Paso a Paso

1. **Instalar dependencias:**
   ```bash
   cd mobile
   npm install
   ```

2. **Empaquetar los assets web actualizados:**
   ```bash
   npm run bundle
   ```

3. **Generar proyecto Android:**
   ```bash
   npx cap add android
   npx cap sync
   ```
   Para abrir el proyecto en Android Studio:
   ```bash
   npx cap open android
   ```
   *(Desde Android Studio podrás ejecutar la app en tu emulador o compilar el APK/AAB firmado).*

4. **Generar proyecto iOS (en macOS):**
   ```bash
   npx cap add ios
   npx cap sync
   ```
   Para abrir el proyecto en Xcode:
   ```bash
   npx cap open ios
   ```
