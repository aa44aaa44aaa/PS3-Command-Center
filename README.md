<div align="center">

<img src="assets/icon.png" alt="PS3 Command Center PRO Logo" width="110" />

# PS3 Command Center PRO

**Centro de mando de escritorio modular para PlayStation 3 (CFW / HEN + webMAN MOD)**

[![Release](https://img.shields.io/github/v/release/aa44aaa44aaa/PS3-Command-Center?style=for-the-badge&color=3B82F6&label=Release)](https://github.com/aa44aaa44aaa/PS3-Command-Center/releases/latest)
[![Build Status](https://img.shields.io/github/actions/workflow/status/aa44aaa44aaa/PS3-Command-Center/build.yml?style=for-the-badge&label=CI%20Build)](https://github.com/aa44aaa44aaa/PS3-Command-Center/actions/workflows/build.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-10B981?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011-06B6D4?style=for-the-badge&logo=windows&logoColor=white)](#instalación-rápida-windows-exe)
[![License](https://img.shields.io/badge/License-MIT-8B5CF6?style=for-the-badge)](LICENSE)

*Descarga Zero-Browser con auto-resume • Subida FTP optimizada con `TCP_NODELAY` • Auto-instalación PKG • Lector binario `PARAM.SFO` + `ICON0.PNG` • Virtual DualShock 3 • Seguridad PSN & Syscalls • Curva térmica en vivo & Control de ventilador.*

---

![PS3 Command Center PRO — Vista Principal](docs/screenshots/01_queue_ftp.png)

</div>

## ✨ Funcionalidades Principales

### 📥 1. Cola Interactiva, Extractor Zero-Browser & Pipeline FTP
- **Resolución automática de enlaces** MediaFire (HTML, `data-scrambled-url`, API interna y soporte `cloudscraper`), **Google Drive** (`drive.usercontent.google.com/download?id=...`, `drive.google.com/file/d/...`, `open?id=...`, `uc?id=...` con bypass automático de confirmación para archivos grandes) y descargas HTTP directas sin abrir navegador.
- **Descarga anti-cortes con Auto-Resume**: detecta expiración de tokens o micro-cortes de red, renueva la sesión automáticamente y retoma en el byte exacto vía HTTP `Range`.
- **Archivos locales desde PC**: encola archivos `.PKG` o `.ISO` locales para enviarlos directamente a `/dev_hdd0/packages` o `/dev_hdd0/PS3ISO`.
- **Cola interactiva Drag & Drop**: arrastra ítems desde `⠿` o usa `⏫ / ▲ / ▼` para reordenar prioridades en tiempo real, saltar ítems en curso o pausar con persistencia automática en JSON.
- **FTP de alta velocidad (`TCP_NODELAY`)**: transferencia binaria con buffer de 512 KB, reanudación automática vía `REST`, alertas de espacio en `/dev_hdd0` y **auto-instalación remota** mediante `/install.ps3`.

### 🧹 2. Gestor PKG & Liberador de Espacio
- Escanea automáticamente `/dev_hdd0/packages`, `/dev_hdd0/PKG` y `/dev_hdd0/tmp/downloader`.
- Calcula el espacio total recuperable y proyecta el almacenamiento libre tras la limpieza.
- Permite filtrar, ordenar por tamaño o nombre, **instalar cualquier PKG con un clic** o eliminar paquetes seleccionados/todos para recuperar gigabytes sin afectar juegos instalados.

### 🎮 3. Biblioteca PS3 con Lector Binario `PARAM.SFO`
- **Parser binario nativo** para archivos `PARAM.SFO` de Sony PS3 (extrae `TITLE`, `TITLE_ID`, `APP_VER` y `CATEGORY`).
- Descarga y cachea carátulas `ICON0.PNG` automáticamente por FTP.
- Detecta juegos instalados en `/dev_hdd0/game` e imágenes ISO en `PS3ISO`, `PS2ISO`, `PSXISO` y `PSPISO`.
- Permite **montar ISOs** (`/mount.ps3`), **lanzar títulos directamente** (`/play.ps3`) e **inyectar licencias `.RAP` / `.EDAT`** en `/dev_hdd0/exdata`.

### ⚡ 4. Suite webMAN MOD & Virtual DualShock 3
- **Mando Virtual DualShock 3** (`/pad.ps3`) con colores PlayStation auténticos y **control opcional desde el teclado del PC** (Flechas, `Enter` = ✕, `Backspace` = ○, `Esc` = PS).
- **Seguridad PSN & CFW/HEN**: desactivar Syscalls + borrar historial, conmutar Cobra/Mamba, bloquear/restaurar servidores PSN y reconstruir base de datos.
- **LEDs & Buzzer**: controla el LED frontal (Verde, Ámbar, Alerta) y emite 1/2/3 beeps acústicos.
- **Captura de pantalla XMB en vivo**: dispara `/xmb.ps3$screenshot`, descarga el `.BMP` por FTP y lo previsualiza al instante.
- **Auto-Updater de webMAN MOD**: consulta el último release oficial de [`aldostools/webman-mod`](https://github.com/aldostools/webman-mod/releases) en GitHub, descarga el `.PKG`, lo sube por FTP y ejecuta la instalación en tu consola.
- **Consola HTTP directa**: ejecuta cualquier endpoint personalizado de webMAN MOD y dispara descargas nativas en segundo plano (`/download.ps3`).

### 📊 5. Telemetría Profunda, Curva Térmica & Refrigeración
- **HUD superior en vivo (6 tarjetas)**: estado Online/Offline, CELL CPU °C, RSX GPU °C, velocidad de Cooler + RAM libre en XMB, espacio en `HDD0` y contador de biblioteca/PKGs.
- **Gráfico térmico dual en tiempo real** (CELL azul / RSX morado) con línea de referencia de límite ideal (`70°C`).
- **Control de ventilador (webMAN Fan API)**: perfiles rápidos (`Auto 65°C`, `Auto 68°C`, `SYSCON`, `Turbo 80%`) y control deslizante manual (`25% – 85%`).
- **Mensajes OSD en TV** (`/popup.ps3`) con sonido y **controles de energía protegidos** con interruptor de seguridad contra clics accidentales (Reinicio Suave, Reinicio Completo y Apagado).

### 📌 6. Mini-HUD Flotante & Escáner de IP LAN
- **Mini-HUD siempre visible**: minimiza la app a una tarjeta flotante compacta arrastrable que se expande al pasar el cursor, mostrando temperaturas CELL/RSX, HDD libre, velocidad y barra de progreso.
- **Auto-descubrimiento en red local**: pulsa `📡` junto a la IP para escanear tu subred automáticamente y encontrar tu PS3 con webMAN MOD.

---

## 📸 Capturas de Pantalla

<table>
  <tr>
    <td width="50%">
      <strong>📥 Cola Interactiva, MediaFire & FTP</strong>
      <img src="docs/screenshots/01_queue_ftp.png" alt="Cola de Descargas y FTP" />
    </td>
    <td width="50%">
      <strong>🧹 Gestor PKG & Liberador de Espacio</strong>
      <img src="docs/screenshots/02_pkg_manager.png" alt="Gestor PKG" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>🎮 Biblioteca PS3 (PARAM.SFO + ISOs + RAP)</strong>
      <img src="docs/screenshots/03_game_library.png" alt="Biblioteca PS3" />
    </td>
    <td width="50%">
      <strong>⚡ Suite webMAN MOD & Virtual DualShock 3</strong>
      <img src="docs/screenshots/04_webman_virtual_pad.png" alt="Suite webMAN y Virtual Pad" />
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>📊 Telemetría, Curva Térmica & Fan API</strong>
      <img src="docs/screenshots/05_telemetry_fan.png" alt="Telemetría y Control de Ventilador" />
    </td>
    <td width="50%" align="center">
      <strong>📌 Mini-HUD Flotante Expandible</strong><br/><br/>
      <img src="docs/screenshots/06_mini_hud.png" alt="Mini-HUD Flotante" width="380" />
    </td>
  </tr>
</table>

---

## 🚀 Instalación Rápida (Windows `.exe`)

1. Ve a la sección de [**Releases**](https://github.com/aa44aaa44aaa/PS3-Command-Center/releases/latest).
2. Descarga `PS3_Command_Center_PRO_vX.Y.Z_win64.exe` (ejecutable autónomo sin necesidad de instalar Python) o el paquete portable `.zip`.
3. Asegúrate de tener **webMAN MOD** activo en tu PS3 y que tanto tu PC como la PS3 estén en la misma red local (Wi-Fi o Ethernet).
4. Ejecuta la aplicación y pulsa `📡` para detectar automáticamente la IP de tu PS3.

---

## 🛠️ Ejecutar desde Código Fuente (Desarrollo)

```bash
# 1. Clonar repositorio
git clone https://github.com/aa44aaa44aaa/PS3-Command-Center.git
cd PS3-Command-Center

# 2. Crear entorno virtual (recomendado)
python -m venv .venv
.venv\Scripts\activate

# 3. Instalar dependencias
pip install -r requirements.txt

# 4. Ejecutar la aplicación
python main.py

# (Opcional) Probar la interfaz sin tener una PS3 encendida:
python main.py --demo
```

> **Compatibilidad:** `python ps3_command_center.py` sigue funcionando como lanzador directo hacia la nueva arquitectura modular.

### Compilar tu propio `.exe` localmente

```bash
pip install -r requirements-dev.txt
pyinstaller --noconfirm ps3_command_center.spec
```
El ejecutable aparecerá en `dist/PS3_Command_Center_PRO.exe`.

---

## 🤖 Releases Automáticos en GitHub Actions

El repositorio incluye dos flujos automatizados en `.github/workflows/`:

1. **CI Build (`build.yml`)**: En cada `push` o `pull_request` a `main`, ejecuta los tests unitarios y compila el `.exe` como artefacto de verificación.
2. **Automatic Release (`release.yml`)**: Crea automáticamente un **GitHub Release** con el `.exe`, el `.zip` portable y el archivo `SHA256SUMS.txt` de dos formas:
   - **Por etiqueta Git**:
     ```bash
     git tag v5.0.0
     git push origin v5.0.0
     ```
   - **Manualmente desde GitHub**: ve a *Actions → Automatic Release (Windows EXE) → Run workflow*, escribe la versión (ej. `v5.0.1`) y pulsa ejecutar.

---

## 🧩 Arquitectura Modular

La antigua aplicación monolítica de 3.600 líneas fue refactorizada en módulos independientes y mantenibles bajo `src/ps3_center/`:

```text
PS3-Command-Center/
├── main.py                              # Punto de entrada principal (--demo disponible)
├── ps3_command_center.py                # Wrapper de compatibilidad
├── ps3_command_center.spec              # Especificación PyInstaller (incluye icono y assets)
├── assets/                              # Icono oficial (.ico / .png)
├── docs/screenshots/                    # Capturas reales de la aplicación
├── src/ps3_center/
│   ├── config.py                        # Constantes, rutas seguras para EXE, endpoints
│   ├── models.py                        # Dataclasses (TelemetryData, RemotePkgItem, InstalledGame)
│   ├── core/                            # Lógica pura (sin dependencias de UI)
│   │   ├── param_sfo.py                 # Parser binario Sony PARAM.SFO
│   │   ├── ftp_client.py                # Cliente FTP TCP_NODELAY + auditoría PKG/SFO/RAP
│   │   ├── webman_client.py             # Cliente HTTP webMAN MOD + escáner LAN + updater
│   │   ├── downloader.py                # Extractor MediaFire/Directo + descarga anti-cortes
│   │   ├── queue_engine.py              # Orquestador thread-safe de la cola
│   │   └── state_store.py               # Persistencia JSON de estado y caché SFO
│   └── ui/                              # Interfaz CustomTkinter (Obsidian PlayStation Dark)
│       ├── theme.py                     # Paleta de colores y tipografía
│       ├── app.py                       # Shell principal (Sidebar, HUD, Router, Consola)
│       ├── widgets/                     # TelemetryHUD, FloatingMiniWidget, ThermalChart
│       └── views/                       # 5 vistas desacopladas (una por módulo)
└── tests/                               # Suite de pruebas unitarias (unittest)
```

Consulta [ARCHITECTURE.md](ARCHITECTURE.md) y [CONTRIBUTING.md](CONTRIBUTING.md) para ver cómo añadir nuevas pestañas, comandos webMAN o corregir módulos específicos fácilmente.

---

## ⌨️ Atajos de Teclado (Modo Virtual Pad)

Cuando activas **Teclado PC** en el módulo *webMAN & Pad*:

| Tecla PC | Botón DualShock 3 |
| :--- | :--- |
| `↑` `↓` `←` `→` | D-Pad (Cruceta) |
| `Enter` | ✕ (Confirmar) |
| `Backspace` | ○ (Atrás / Cancelar) |
| `Esc` | Botón `PS` |

*(Los atajos se desactivan automáticamente mientras escribes en cualquier campo de texto).*

---

## 📋 Requisitos en tu PlayStation 3

- PS3 con **CFW** (Evilnat, Rebug, etc.) o **PS3HEN**.
- **webMAN MOD** instalado y activo (puerto HTTP `80` y servidor FTP en puerto `21` habilitados).
- PC y PS3 conectados a la misma red local (se recomienda cable Ethernet para alcanzar ~18–22 MB/s por FTP).

---

## 📄 Licencia

Distribuido bajo licencia **MIT**. Consulta [LICENSE](LICENSE) para más información.

> *Aviso: Este proyecto es una herramienta de gestión local para consolas PlayStation 3 con software homebrew (webMAN MOD). PlayStation y DualShock son marcas registradas de Sony Interactive Entertainment Inc.*
