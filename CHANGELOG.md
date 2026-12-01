# Changelog

Todos los cambios notables de **PS3 Command Center PRO** se documentan en este archivo.

## [5.1.1] - 2026-12-01

### Correcciones
- **Opciones de cola en tiempo real**: `QueueEngine` ahora relee la configuración en vivo antes de cada etapa (FTP, Auto-Instalar PKG y borrado temporal), de modo que activar o desactivar checkboxes durante una descarga o subida FTP en curso surte efecto inmediato sobre el ítem actual.
- **Sincronización thread-safe de controles UI**: los checkboxes y campos (`IP`, carpeta remota) actualizan una copia protegida con `Lock` desde el hilo principal, eliminando lecturas directas de Tkinter desde hilos en segundo plano y mostrando confirmación en vivo en la consola.
- Añadidas pruebas unitarias en `tests/test_queue_engine.py` para cambios de configuración durante ejecución activa (21 pruebas en total).

## [5.1.0] - 2026-11-30

### Soporte Integrado para Google Drive
- **Resolución automática de enlaces de Google Drive** sin navegador: compatible con `drive.usercontent.google.com/download?id=...`, `drive.google.com/file/d/...`, `drive.google.com/open?id=...`, `drive.google.com/uc?id=...` y `docs.google.com/uc?id=...` (preservando `resourcekey` y parámetros de sesión).
- **Bypass del aviso de archivos grandes (>100 MB)**: parsea automáticamente el formulario moderno `#download-form` (`uuid`, `confirm`, `at`), enlaces clásicos `#uc-download-link`, `downloadUrl` embebido y cookies `download_warning_*`.
- **Normalización de enlaces sin esquema**: al pegar URLs sin `https://` (ej. `drive.usercontent.google.com/download?id=...`), se normalizan automáticamente al encolar.
- **Nombres reales UTF-8 y detección de errores permanentes**: parser mejorado de `Content-Disposition` (RFC 5987 `filename*=UTF-8''...`) y detección clara de archivos privados, inexistentes (404), carpetas no soportadas o cuota excedida (`NonRetryableDownloadError`) sin bucles infinitos.
- **Auto-Resume & Anti-Corte compatible con Google Drive**: regenera tokens frescos y retoma la descarga vía HTTP `Range` ante cortes o expiración del enlace temporal.
- Ampliada la suite de pruebas unitarias en `tests/test_downloader.py` (18 pruebas en total).

## [5.0.0] - 2026-11-29

### Refactorización Modular & Arquitectura
- Refactorización completa del script monolítico `ps3_command_center.py` (3.607 líneas) en un paquete modular estándar `src/ps3_center/` con separación limpia entre `core/` (lógica pura) y `ui/` (vistas y widgets).
- Nuevo punto de entrada `main.py` con soporte `--demo` para previsualización sin consola PS3, manteniendo `ps3_command_center.py` como lanzador compatible.
- Añadida configuración estándar del proyecto (`pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `ps3_command_center.spec`).
- Añadida suite de pruebas unitarias en `tests/` cubriendo parser `PARAM.SFO`, telemetría webMAN MOD, extractor MediaFire y persistencia JSON.

### Rediseño Visual (UI / UX)
- Nueva interfaz **Obsidian PlayStation Dark** con navegación lateral fija (Sidebar), indicador de conexión rápida, selector de IP + escáner LAN integrado y consola inferior plegable.
- Mejora de ergonomía y distribución para pantallas 1080p con escalado Windows (eliminando desbordamientos verticales).
- Gráfico térmico dual mejorado (`ThermalChart`) con grilla de referencia, etiquetas de eje Y, leyenda clara y línea de alerta en `70°C`.
- Interruptor de bloqueo de seguridad para acciones destructivas de energía (Reinicio Suave, Reinicio Completo y Apagado remoto).
- Icono vectorial personalizado multi-resolución (`assets/icon.ico` y `assets/icon.png`).

### Correcciones & Automatización GitHub
- Corregido potencial `UnboundLocalError` en reintentos de subida FTP cuando falla la conexión inicial.
- Eliminado enlace de demostración hardcodeado en el primer arranque.
- Añadido workflow `release.yml` para generación automática de **GitHub Releases** con ejecutable Windows `.exe`, paquete portable `.zip` y checksums `SHA256SUMS.txt`.
- Documentación completa con capturas reales de la aplicación (`README.md`, `ARCHITECTURE.md`, `CONTRIBUTING.md`, plantillas de Issues/PRs).

## [4.5.0] - Versión Monolítica Anterior
- Script único `ps3_command_center.py` con soporte webMAN MOD, Virtual DualShock 3, Syscalls PSN, parser `PARAM.SFO`, descarga MediaFire anti-cortes, FTP y Mini-HUD flotante.
