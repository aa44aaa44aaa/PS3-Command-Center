# Arquitectura de PS3 Command Center PRO

Esta guía explica cómo está organizado el proyecto para que puedas **mantenerlo, corregirlo y expandirlo fácilmente** con el paso del tiempo sin mezclar interfaz gráfica con lógica de red o protocolos PS3.

---

## Principio de Diseño: Separación `core/` vs `ui/`

```mermaid
flowchart LR
    UI["ui/ (CustomTkinter Views & Widgets)"] --> APP["ui/app.py (App Shell & Controller)"]
    APP --> QUEUE["core/queue_engine.py"]
    APP --> FTP["core/ftp_client.py"]
    APP --> WM["core/webman_client.py"]
    APP --> STATE["core/state_store.py"]
    QUEUE --> DL["core/downloader.py"]
    QUEUE --> FTP
    QUEUE --> WM
    FTP --> SFO["core/param_sfo.py"]
```

- **`src/ps3_center/core/`**: Contiene **cero código de CustomTkinter/Tkinter**. Toda la lógica de red, FTP, webMAN, MediaFire, `PARAM.SFO` y persistencia se puede probar de forma independiente con `unittest`.
- **`src/ps3_center/ui/`**: Contiene únicamente presentación, eventos de usuario y actualización de widgets. Cada pestaña/módulo vive en su propio archivo dentro de `ui/views/`.

---

## Mapa de Archivos y Responsabilidades

| Archivo | Qué hace | Cuándo editarlo |
| :--- | :--- | :--- |
| `src/ps3_center/config.py` | Versión, rutas compatibles con PyInstaller (`_MEIPASS`), headers HTTP, constantes y estilos de estado. | Para subir la versión, cambiar rutas por defecto o añadir presets de carpetas/endpoints. |
| `src/ps3_center/models.py` | Dataclasses tipadas (`TelemetryData`, `RemotePkgItem`, `InstalledGame`, `AppSettings`). | Para añadir nuevos campos de telemetría o metadatos de juegos. |
| `src/ps3_center/core/param_sfo.py` | Parser binario nativo del formato Sony `\x00PSF`. | Si quieres leer más campos del `PARAM.SFO` (ej. `RESOLUTION`, `SOUND_FORMAT`, `PS3_SYSTEM_VER`). |
| `src/ps3_center/core/ftp_client.py` | Conexión FTP, `CustomDebugFTP`, subida reanudable con `TCP_NODELAY`, listado, borrado de PKGs, subida de `.RAP` y escaneo de juegos/ISOs. | Si cambias timeouts FTP, tamaño de buffer, soporte para USB externo (`/dev_usb000`) o nuevas carpetas ISO. |
| `src/ps3_center/core/webman_client.py` | Cliente HTTP de webMAN MOD, parser de `/cpursx.ps3`, escáner LAN, instalación de PKG, capturas XMB y consulta a GitHub releases. | Si webMAN MOD añade nuevos endpoints o cambia el formato HTML de `/cpursx.ps3`. |
| `src/ps3_center/core/downloader.py` | Sesión HTTP/Cloudscraper, extractor de enlaces MediaFire y descargador reanudable anti-cortes. | Si MediaFire cambia su HTML o si deseas añadir soporte para otro host (ej. Pixeldrain, Mega, etc.). |
| `src/ps3_center/core/queue_engine.py` | Bucle de cola en segundo plano (Descarga → FTP → Auto-Instalación → Limpieza). | Para añadir pasos al pipeline (ej. verificación MD5/SHA256 o extracción automática de `.zip`/`.rar`). |
| `src/ps3_center/core/state_store.py` | Carga/guardado de `ps3_live_queue_state.json` y `ps3_games_sfo_cache.json`. | Si añades nuevas preferencias persistentes del usuario. |
| `src/ps3_center/ui/theme.py` | Paleta de colores centralizada (`THEME`), colores por temperatura y helpers de fuente. | Para ajustar colores, contraste o añadir un tema claro/alternativo en el futuro. |
| `src/ps3_center/ui/app.py` | Ventana principal, barra lateral, enrutador de vistas, barra de progreso y consola desplegable. | Para registrar una nueva vista en `NAV_ITEMS` o añadir controles globales en el sidebar. |
| `src/ps3_center/ui/widgets/` | Componentes reutilizables (`TelemetryHUD`, `FloatingMiniWidget`, `ThermalChart`). | Para mejorar métricas del HUD, el gráfico térmico o el widget flotante. |
| `src/ps3_center/ui/views/` | 5 vistas desacopladas (`queue_view`, `pkg_view`, `library_view`, `webman_view`, `telemetry_view`). | Para editar el diseño o botones de una sección puntual sin tocar el resto de la app. |

---

## Cómo añadir un nuevo módulo (ej. Gestor de Save Data o Trofeos)

1. Crea `src/ps3_center/ui/views/saves_view.py` heredando de `ctk.CTkFrame`.
2. Instáncialo en `PS3CommandCenterApp._build_shell()` dentro de `src/ps3_center/ui/app.py`.
3. Añade una tupla `("saves", "💾  Partidas Guardadas")` a `PS3CommandCenterApp.NAV_ITEMS` y regístralo en `self.views["saves"]`.
4. (Opcional) Añade el módulo a `hiddenimports` en `ps3_command_center.spec`.
5. Prueba visualmente con `python main.py --demo`.
