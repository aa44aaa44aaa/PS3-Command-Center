# Changelog

Todos los cambios notables de **PS3 Command Center PRO** se documentan en este archivo.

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
