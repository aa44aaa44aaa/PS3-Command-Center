"""Domain data models for telemetry, queue items, remote PKGs, and installed games."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TelemetryData:
    online: bool = False
    cpu_c: Optional[int] = None
    rsx_c: Optional[int] = None
    fan_pct: Optional[int] = None
    hdd_free_gb: Optional[float] = None
    hdd_total_gb: float = 298.0
    mem_free_kb: Optional[int] = None
    games_count: Optional[int] = None
    pkgs_remote_count: int = 0
    pkgs_remote_gb: float = 0.0
    firmware: str = "--"
    webman_ver: str = "--"
    uptime: str = "--"
    total_on_time: str = "--"
    syscalls_state: str = "Desconocido"
    current_game: str = "XMB / Menú Principal"


@dataclass
class RemotePkgItem:
    name: str
    folder: str
    full_path: str
    size_bytes: int
    selected: bool = False


@dataclass
class InstalledGame:
    code: str
    title: str
    version: str
    category_label: str
    path: str
    icon_path: Optional[str] = None
    mountable: bool = False


@dataclass
class AppSettings:
    ip: str = "192.168.0.6"
    remote_path: str = "/dev_hdd0/packages"
    auto_ftp: bool = True
    auto_install: bool = True
    notify_ps3: bool = True
    passive_ftp: bool = True
    debug_ftp: bool = False
    delete_after_ftp: bool = False
    infinite_retry: bool = True
    download_icons: bool = True
    extra: dict = field(default_factory=dict)
