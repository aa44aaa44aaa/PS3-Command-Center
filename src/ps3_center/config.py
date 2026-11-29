"""Application configuration, constants, and runtime paths."""

from __future__ import annotations

import os
import sys

APP_TITLE = "PS3 Command Center PRO"
APP_SUBTITLE = "webMAN MOD Edition"
APP_VERSION = "5.0.0"


def get_base_dir() -> str:
    """Return writable base directory (works both in source mode and PyInstaller EXE)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_resource_path(relative_path: str) -> str:
    """Resolve bundled asset path for both development and PyInstaller (_MEIPASS)."""
    base = getattr(sys, "_MEIPASS", get_base_dir())
    return os.path.join(base, relative_path)


BASE_DIR = get_base_dir()
STATE_FILE = os.path.join(BASE_DIR, "ps3_live_queue_state.json")
SFO_CACHE_FILE = os.path.join(BASE_DIR, "ps3_games_sfo_cache.json")
ICON_CACHE_DIR = os.path.join(BASE_DIR, "_ps3_cache_icons")
SCREENSHOT_DIR = os.path.join(BASE_DIR, "_ps3_screenshots")
DOWNLOADS_DIR = os.path.join(BASE_DIR, "downloads")

DEFAULT_PS3_IP = "192.168.0.6"
DEFAULT_REMOTE_PATH = "/dev_hdd0/packages"

WEBMAN_GITHUB_API = "https://api.github.com/repos/aldostools/webman-mod/releases/latest"
WEBMAN_RELEASES_URL = "https://github.com/aldostools/webman-mod/releases"

IGNORE_SYSTEM_TITLE_IDS = {
    "BLES80608",
    "NPEA00374",
    "NPXS91337",
    "WMPROXY01",
    "PKGLAUNCH",
    "_INST_",
}

ISO_DIRECTORIES = [
    ("/dev_hdd0/PS3ISO", "PS3ISO", "PS3 ISO"),
    ("/dev_hdd0/PS2ISO", "PS2ISO", "PS2 ISO"),
    ("/dev_hdd0/PSXISO", "PSXISO", "PS1 ISO"),
    ("/dev_hdd0/PSPISO", "PSPISO", "PSP ISO"),
]

PKG_SCAN_PRESETS = [
    "Todas las rutas PKG (Auto)",
    "/dev_hdd0/packages",
    "/dev_hdd0/PKG",
    "/dev_hdd0/tmp/downloader",
]

CUSTOM_WEBMAN_ENDPOINTS = [
    "/cpursx.ps3",
    "/refresh.ps3",
    "/mount.ps3/unmount",
    "/xmb.ps3$reloadgame",
    "/xmb.ps3$ingame_screenshot",
    "/klic.ps3?log",
    "/setup.ps3",
    "/temperature.ps3",
]

HEADERS_BROWSER = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "es-CL,es;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
    "Connection": "keep-alive",
}

STAGE_STYLES = {
    "pendiente": ("En Cola", "#94A3B8", "#1E293B"),
    "analizando": ("Resolviendo", "#F59E0B", "#2D220D"),
    "reconectando": ("Reconectando", "#38BDF8", "#0C2538"),
    "descargando": ("Descargando", "#3B82F6", "#0F2242"),
    "descargado": ("En PC", "#06B6D4", "#0A2B36"),
    "subiendo_ftp": ("Subiendo FTP", "#8B5CF6", "#231942"),
    "instalando": ("Instalando PS3", "#EC4899", "#3B132B"),
    "completado": ("Completado", "#10B981", "#0B2B22"),
    "pausado_item": ("Pausado", "#F59E0B", "#2D220D"),
    "error": ("Error", "#EF4444", "#361216"),
}

ACTIVE_STAGES = {"analizando", "reconectando", "descargando", "subiendo_ftp", "instalando"}

try:
    import cloudscraper  # noqa: F401
    CLOUDSCRAPER_AVAILABLE = True
except ImportError:
    CLOUDSCRAPER_AVAILABLE = False

try:
    from PIL import Image  # noqa: F401
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
