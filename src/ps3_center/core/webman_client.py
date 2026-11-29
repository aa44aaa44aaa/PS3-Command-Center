"""webMAN MOD HTTP API client: telemetry parsing, LAN discovery, remote commands, updater."""

from __future__ import annotations

import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Optional
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from ps3_center.config import SCREENSHOT_DIR, WEBMAN_GITHUB_API
from ps3_center.models import TelemetryData

LogFn = Callable[[str], None]


def estimate_hdd_capacity_gb(free_gb: float) -> float:
    typical_caps = [37.0, 55.0, 74.0, 111.0, 149.0, 232.0, 298.0, 465.0, 698.0, 931.0, 1397.0]
    for cap in typical_caps:
        if free_gb <= cap:
            return cap
    return max(free_gb * 1.25, 931.0)


def parse_cpursx_html(
    html_raw: str,
    sfo_cache: Optional[dict[str, dict[str, Any]]] = None,
    previous: Optional[TelemetryData] = None,
) -> TelemetryData:
    """Parse `/cpursx.ps3` HTML output into structured `TelemetryData`."""
    soup = BeautifulSoup(html_raw, "html.parser")
    clean_text = soup.get_text(" ", strip=True)
    prev = previous or TelemetryData()
    cache = sfo_cache or {}

    cpu_c = None
    rsx_c = None
    m_cpu = re.search(r"CPU[:\s]*(\d{2,3})\s*°?C", clean_text, re.IGNORECASE)
    m_rsx = re.search(r"RSX[:\s]*(\d{2,3})\s*°?C", clean_text, re.IGNORECASE)
    if m_cpu:
        cpu_c = int(m_cpu.group(1))
    if m_rsx:
        rsx_c = int(m_rsx.group(1))

    fan_pct = None
    m_fan = re.search(r"FAN[:\s]*(\d{1,3})\s*%", clean_text, re.IGNORECASE)
    if m_fan:
        fan_pct = int(m_fan.group(1))

    mem_kb = None
    m_mem = re.search(r"MEM[:\s]*([0-9\.,]+)\s*KB", clean_text, re.IGNORECASE)
    if m_mem:
        try:
            mem_kb = int(re.sub(r"[^\d]", "", m_mem.group(1)))
        except ValueError:
            pass

    hdd_gb = None
    hdd_total = prev.hdd_total_gb
    m_hdd_pair = re.search(
        r"(?:HDD0?|Free|Libre)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*(?:GB)?\s*/\s*([0-9]+(?:[\.,][0-9]+)?)\s*GB",
        clean_text,
        re.IGNORECASE,
    )
    if m_hdd_pair:
        hdd_gb = float(m_hdd_pair.group(1).replace(",", "."))
        hdd_total = float(m_hdd_pair.group(2).replace(",", "."))
    else:
        m_hdd_gb = re.search(
            r"(?:HDD0?|dev_hdd0|Free|Libre|Espacio)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*GB",
            clean_text,
            re.IGNORECASE,
        )
        if m_hdd_gb:
            hdd_gb = float(m_hdd_gb.group(1).replace(",", "."))
            hdd_total = estimate_hdd_capacity_gb(hdd_gb)
        else:
            m_hdd_mb = re.search(
                r"(?:HDD0?|dev_hdd0|Free|Libre)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*MB",
                clean_text,
                re.IGNORECASE,
            )
            if m_hdd_mb:
                hdd_gb = float(m_hdd_mb.group(1).replace(",", ".")) / 1024.0
                hdd_total = estimate_hdd_capacity_gb(hdd_gb)

    fw = "--"
    m_fw = re.search(
        r"(?:Firmware|FW)[:\s]*([0-9\.]+(?:\s*[A-Za-z0-9\.\-]+)?)", clean_text, re.IGNORECASE
    )
    if m_fw:
        fw = m_fw.group(1).strip()[:18]

    wm_ver = prev.webman_ver
    m_wm = re.search(r"webMAN\s*(?:MOD)?\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)", clean_text, re.IGNORECASE)
    if m_wm:
        wm_ver = m_wm.group(1)

    uptime = "--"
    times = re.findall(r"(\d+d\s*\d+:\d+:\d+|\d+:\d+:\d+)", clean_text)
    if times:
        uptime = times[0]
    total_on = times[1] if len(times) > 1 else prev.total_on_time

    current_game = "XMB / Menú Principal"
    m_game = re.search(
        r"\b(B[LC][A-Z]{2}\d{5}|NP[A-Z]{2}\d{5})\b[\s\-:]*([^\n\r<]{0,35})", clean_text
    )
    if m_game:
        tid_running = m_game.group(1).upper()
        cached_title = cache.get(tid_running, {}).get("title")
        current_game = (
            f"{tid_running} • {cached_title}"
            if cached_title
            else f"{tid_running} {m_game.group(2).strip()}".strip()
        )

    return TelemetryData(
        online=True,
        cpu_c=cpu_c,
        rsx_c=rsx_c,
        fan_pct=fan_pct,
        hdd_free_gb=hdd_gb,
        hdd_total_gb=hdd_total,
        mem_free_kb=mem_kb,
        games_count=prev.games_count,
        pkgs_remote_count=prev.pkgs_remote_count,
        pkgs_remote_gb=prev.pkgs_remote_gb,
        firmware=fw,
        webman_ver=wm_ver,
        uptime=uptime,
        total_on_time=total_on,
        syscalls_state=prev.syscalls_state,
        current_game=current_game,
    )


class WebMANClient:
    """HTTP client for webMAN MOD endpoints and GitHub release checks."""

    def __init__(self, log_fn: LogFn):
        self.log = log_fn

    def fetch_telemetry(
        self,
        ip_ps3: str,
        sfo_cache: Optional[dict[str, dict[str, Any]]] = None,
        previous: Optional[TelemetryData] = None,
        timeout: float = 2.8,
    ) -> TelemetryData:
        resp = requests.get(f"http://{ip_ps3}/cpursx.ps3", timeout=timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}")
        return parse_cpursx_html(resp.text, sfo_cache=sfo_cache, previous=previous)

    def send_command(self, ip_ps3: str, endpoint: str, timeout: float = 5.0) -> requests.Response:
        ep = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        return requests.get(f"http://{ip_ps3}{ep}", timeout=timeout)

    def notify_tv(self, ip_ps3: str, message: str, sound: int = 1) -> None:
        try:
            requests.get(f"http://{ip_ps3}/popup.ps3/{quote(message)}&snd={sound}", timeout=3.5)
        except Exception:
            pass

    def install_and_monitor_pkg(
        self,
        ip_ps3: str,
        remote_dir: str,
        pkg_name: str,
        notify_tv: bool = True,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> None:
        clean_path = remote_dir.rstrip("/") + "/" + pkg_name
        self.log(f"💿 [PS3-INSTALL] Ordenando instalación de '{pkg_name}'...")

        if notify_tv:
            self.notify_tv(ip_ps3, f"Instalando: {pkg_name[:25]}")

        try:
            requests.get(f"http://{ip_ps3}/install.ps3{quote(clean_path)}", timeout=10)
        except Exception as exc:
            self.log(f"⚠️ [PS3-INSTALL] Advertencia HTTP: {exc}")

        self.log("⏳ [PS3-MONITOR] Monitoreando instalación en la consola...")
        start_wait = time.time()
        while time.time() - start_wait < 180:
            if should_stop and should_stop():
                break
            try:
                resp = requests.get(f"http://{ip_ps3}/cpursx.ps3", timeout=3)
                if resp.status_code == 200:
                    if "install" not in resp.text.lower() and time.time() - start_wait > 15:
                        self.log("✅ [PS3-MONITOR] La consola ha procesado el paquete correctamente.")
                        break
            except Exception:
                pass
            time.sleep(3)

    def scan_lan_for_ps3(self, fallback_ip: str = "192.168.0.6") -> Optional[str]:
        ip_base = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
            parts = local_ip.split(".")
            if len(parts) == 4:
                ip_base = ".".join(parts[:3])
        except Exception:
            parts = fallback_ip.split(".")
            if len(parts) == 4:
                ip_base = ".".join(parts[:3])

        ip_base = ip_base or "192.168.0"
        self.log(f"📡 Escaneando subred {ip_base}.1 - {ip_base}.254 en busca de PS3 (webMAN MOD)...")

        def _probe(host_ip: str) -> Optional[str]:
            try:
                r = requests.get(f"http://{host_ip}/cpursx.ps3", timeout=0.65)
                if r.status_code == 200 and any(
                    k in r.text.upper() for k in ("RSX", "CPU", "WEBMAN")
                ):
                    return host_ip
            except Exception:
                pass
            return None

        with ThreadPoolExecutor(max_workers=45) as ex:
            futures = {ex.submit(_probe, f"{ip_base}.{i}"): i for i in range(2, 255)}
            for fut in as_completed(futures):
                found = fut.result()
                if found:
                    return found
        return None

    def trigger_xmb_screenshot(self, ip_ps3: str) -> tuple[str, str]:
        os.makedirs(SCREENSHOT_DIR, exist_ok=True)
        ts_name = f"PS3_XMB_{time.strftime('%Y%m%d_%H%M%S')}.bmp"
        remote_bmp = f"/dev_hdd0/tmp/{ts_name}"
        local_bmp = os.path.join(SCREENSHOT_DIR, ts_name)
        requests.get(f"http://{ip_ps3}/xmb.ps3$screenshot?{quote(remote_bmp)}", timeout=6)
        time.sleep(1.5)
        return remote_bmp, local_bmp

    def check_latest_webman_release(self) -> dict[str, Any]:
        resp = requests.get(WEBMAN_GITHUB_API, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        assets = data.get("assets", [])

        pkg_asset = None
        for asset in assets:
            name = asset.get("name", "")
            if name.lower().endswith(".pkg") and "webman_mod" in name.lower():
                pkg_asset = asset
                break
        if not pkg_asset:
            for asset in assets:
                if asset.get("name", "").lower().endswith(".pkg"):
                    pkg_asset = asset
                    break

        return {
            "tag": data.get("tag_name", "Desconocido"),
            "name": data.get("name", data.get("tag_name", "Desconocido")),
            "pkg_name": pkg_asset.get("name") if pkg_asset else None,
            "pkg_url": pkg_asset.get("browser_download_url") if pkg_asset else None,
        }
