"""Thread-safe queue manager & background pipeline orchestrator (Download -> FTP -> Install)."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable, Optional

from ps3_center.config import ACTIVE_STAGES
from ps3_center.core.downloader import (
    ResilientDownloader,
    normalize_download_url,
    suggest_temp_filename,
)
from ps3_center.core.ftp_client import PS3FTPService
from ps3_center.core.webman_client import WebMANClient


class QueueEngine:
    """Manages ordered queue state and executes the download -> FTP -> auto-install pipeline."""

    def __init__(
        self,
        downloader: ResilientDownloader,
        ftp_service: PS3FTPService,
        webman_client: WebMANClient,
        log_fn: Callable[[str], None],
        on_state_persist: Callable[[], None],
        on_item_updated: Callable[[str], None],
        on_metrics: Callable[[str, str, int, int, float, str], None],
        on_telemetry_refresh: Callable[[bool], None],
        on_run_state_changed: Callable[[bool], None],
        get_config: Callable[[], dict[str, Any]],
        get_hdd_free_gb: Callable[[], Optional[float]],
    ):
        self.downloader = downloader
        self.ftp = ftp_service
        self.webman = webman_client
        self.log = log_fn
        self.on_state_persist = on_state_persist
        self.on_item_updated = on_item_updated
        self.on_metrics = on_metrics
        self.on_telemetry_refresh = on_telemetry_refresh
        self.on_run_state_changed = on_run_state_changed
        self.get_config = get_config
        self.get_hdd_free_gb = get_hdd_free_gb

        self.lock = threading.Lock()
        self.queue_order: list[str] = []
        self.items_data: dict[str, dict[str, Any]] = {}

        self.is_running = False
        self.cancel_requested = False
        self.skip_current_requested = False
        self.current_url: Optional[str] = None
        self.current_filename: str = "Esperando..."

    def add_urls(self, urls: list[str]) -> list[str]:
        added_new: list[str] = []
        with self.lock:
            for raw_url in urls:
                url = normalize_download_url(raw_url) or raw_url.strip()
                if not url:
                    continue
                if url not in self.queue_order:
                    self.queue_order.append(url)
                    temp_name = suggest_temp_filename(url)
                    self.items_data[url] = {
                        "filename": temp_name,
                        "stage": "pendiente",
                        "total_bytes": 0,
                        "downloaded_bytes": 0,
                        "ftp_uploaded_bytes": 0,
                    }
                    added_new.append(url)
                elif self.items_data.get(url, {}).get("stage") in ("error", "pausado_item"):
                    self.items_data[url]["stage"] = "pendiente"
        return added_new

    def add_local_files(self, paths: list[str]) -> list[str]:
        added_new: list[str] = []
        with self.lock:
            for p in paths:
                abs_path = os.path.abspath(p)
                key = f"local://{abs_path}"
                size = os.path.getsize(abs_path) if os.path.exists(abs_path) else 0
                name = os.path.basename(abs_path)
                if key not in self.queue_order:
                    self.queue_order.append(key)
                    self.items_data[key] = {
                        "filename": name,
                        "stage": "descargado",
                        "total_bytes": size,
                        "downloaded_bytes": size,
                        "ftp_uploaded_bytes": 0,
                        "is_local_file": True,
                        "local_path": abs_path,
                    }
                    added_new.append(key)
                else:
                    self.items_data[key]["stage"] = "descargado"
        return added_new

    def update_item(self, url: str, **kwargs: Any) -> None:
        with self.lock:
            if url in self.items_data:
                self.items_data[url].update(kwargs)
                self.items_data[url]["last_update"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self.on_state_persist()
        self.on_item_updated(url)

    def start(self) -> bool:
        if self.is_running:
            return False
        if not self.queue_order:
            self.log("⚠️ La cola está vacía. Añade enlaces o archivos locales primero.")
            return False

        with self.lock:
            for u in self.queue_order:
                st = self.items_data.get(u, {}).get("stage")
                if st in ("error", "pausado_item", "esperando_usuario"):
                    self.items_data[u]["stage"] = (
                        "descargado" if self.items_data[u].get("is_local_file") else "pendiente"
                    )
                    self.on_item_updated(u)

        self.is_running = True
        self.cancel_requested = False
        self.skip_current_requested = False
        self.on_run_state_changed(True)
        threading.Thread(target=self._run_loop, daemon=True).start()
        return True

    def stop(self) -> None:
        if self.is_running:
            self.cancel_requested = True
            self.log("⏸ Pausando cola y guardando estado...")

    def skip_current(self) -> None:
        if self.is_running and self.current_url:
            self.skip_current_requested = True
            name = self.items_data.get(self.current_url, {}).get("filename", "actual")
            self.log(f"⏭️ Saltando '{name}' (se conserva el avance local)...")

    def _next_pending_url(self) -> Optional[str]:
        with self.lock:
            for url in self.queue_order:
                st = self.items_data.get(url, {}).get("stage", "pendiente")
                if st not in ("completado", "error", "pausado_item"):
                    return url
        return None

    def _should_abort_item(self) -> bool:
        return self.cancel_requested or self.skip_current_requested

    def _run_loop(self) -> None:
        try:
            while not self.cancel_requested:
                url = self._next_pending_url()
                if not url:
                    break

                self.current_url = url
                self.skip_current_requested = False
                info = dict(self.items_data.get(url, {}))
                cfg = self.get_config()

                try:
                    if info.get("is_local_file") and os.path.exists(info.get("local_path", "")):
                        local_file = info["local_path"]
                        total_size = os.path.getsize(local_file)
                        already_downloaded = True
                        direct_url = ""
                    else:
                        self.update_item(url, stage="analizando")
                        direct_url, local_file, total_size, already_downloaded = self.downloader.resolve_link(
                            url=url,
                            item_state=info,
                            infinite_retry=cfg.get("infinite_retry", True),
                            should_stop=self._should_abort_item,
                            on_attempt=lambda att: self.on_metrics(
                                f"Resolviendo enlace directo (Intento #{att})...",
                                "🔍 Resolviendo",
                                0,
                                1,
                                0.0,
                                "#F59E0B",
                            ),
                        )

                    self.current_filename = os.path.basename(local_file)
                    self.update_item(url, filename=self.current_filename, total_bytes=total_size)

                    if not already_downloaded:
                        self.update_item(url, stage="descargando")
                        ok_dl = self.downloader.download_resumable(
                            original_url=url,
                            direct_url=direct_url,
                            local_filename=local_file,
                            total_size=total_size,
                            item_state=self.items_data.get(url, {}),
                            should_stop=self._should_abort_item,
                            on_progress=lambda fn, cur, tot, spd: self.on_metrics(
                                f"Descargando: {os.path.basename(fn)[:30]}",
                                "⬇ Descargando",
                                cur,
                                tot,
                                spd,
                                "#3B82F6",
                            ),
                            on_stage_change=lambda st: self.update_item(url, stage=st),
                            on_checkpoint=lambda b: self.update_item(url, downloaded_bytes=b),
                        )
                        if self.skip_current_requested:
                            self.update_item(url, stage="pausado_item")
                            continue
                        if not ok_dl or self.cancel_requested:
                            break
                        self.on_metrics(
                            f"Descarga completada: {self.current_filename[:28]}",
                            "📦 Descargado",
                            total_size,
                            total_size,
                            0.0,
                            "#10B981",
                        )

                    self.update_item(url, stage="descargado", downloaded_bytes=total_size)

                    cfg = self.get_config()
                    if cfg.get("auto_ftp", True):
                        ip_ps3 = cfg.get("ip", "")
                        remote_dir = cfg.get("remote_path", "/dev_hdd0/packages")
                        if self.current_filename.lower().endswith(".iso") and remote_dir == "/dev_hdd0/packages":
                            remote_dir = "/dev_hdd0/PS3ISO"

                        hdd_free = self.get_hdd_free_gb()
                        pkg_gb = total_size / (1024**3)
                        if hdd_free is not None and pkg_gb > 0:
                            if hdd_free < pkg_gb:
                                self.log(
                                    f"⚠️ [ALERTA DISCO] El archivo pesa {pkg_gb:.2f} GB pero la PS3 solo reporta "
                                    f"{hdd_free:.2f} GB libres. Usa el Gestor PKG para liberar espacio."
                                )
                            elif hdd_free < (pkg_gb * 2.05):
                                self.log(
                                    f"ℹ️ [AVISO DISCO] Tienes {hdd_free:.2f} GB libres y el archivo pesa {pkg_gb:.2f} GB. "
                                    f"Podrías necesitar espacio extra al desempaquetarlo."
                                )

                        self.update_item(url, stage="subiendo_ftp")
                        ok_ftp = self.ftp.upload_file_resumable(
                            local_path=local_file,
                            ip_ps3=ip_ps3,
                            remote_dir=remote_dir,
                            passive=cfg.get("passive_ftp", True),
                            debug=cfg.get("debug_ftp", False),
                            should_stop=self._should_abort_item,
                            on_connecting=lambda tot: self.on_metrics(
                                "Conectando FTP a PS3...", "🔌 Conectando", 0, tot, 0.0, "#8B5CF6"
                            ),
                            on_progress=lambda sent, tot, spd: self.on_metrics(
                                f"Subiendo FTP: {self.current_filename[:28]}",
                                "⬆ Subiendo FTP",
                                sent,
                                tot,
                                spd,
                                "#8B5CF6",
                            ),
                        )
                        if self.skip_current_requested:
                            self.update_item(url, stage="pausado_item")
                            continue
                        if not ok_ftp or self.cancel_requested:
                            break

                        cfg = self.get_config()
                        if cfg.get("auto_install", True) and self.current_filename.lower().endswith(".pkg"):
                            self.update_item(url, stage="instalando")
                            self.on_metrics(
                                f"Instalando en PS3: {self.current_filename[:24]}",
                                "💿 Instalando",
                                1,
                                1,
                                0.0,
                                "#EC4899",
                            )
                            self.webman.install_and_monitor_pkg(
                                ip_ps3=ip_ps3,
                                remote_dir=remote_dir,
                                pkg_name=self.current_filename,
                                notify_tv=cfg.get("notify_ps3", True),
                                should_stop=self._should_abort_item,
                            )
                        elif self.current_filename.lower().endswith(".pkg"):
                            self.log(
                                f"ℹ️ [AUTO-INSTALL] Desactivado: se omite la instalación automática de '{self.current_filename}'."
                            )

                        cfg = self.get_config()
                        if cfg.get("delete_after_ftp", False) and not info.get("is_local_file"):
                            try:
                                os.remove(local_file)
                                self.log(f"🗑️ Archivo temporal '{local_file}' eliminado de tu PC.")
                            except OSError:
                                pass

                    self.update_item(url, stage="completado")
                    self.on_telemetry_refresh(False)
                except Exception as exc:
                    if self.skip_current_requested:
                        self.update_item(url, stage="pausado_item")
                        continue
                    self.log(f"❌ Error con ítem: {exc}")
                    self.update_item(url, stage="error")
                    time.sleep(1.5)

            if not self.cancel_requested:
                errors = sum(
                    1 for u in self.queue_order if self.items_data.get(u, {}).get("stage") == "error"
                )
                if errors > 0:
                    self.log(f"⚠️ Cola finalizada con {errors} enlace(s) con error.")
                    self.on_metrics(f"Cola finalizada ({errors} con error)", "⚠️ Errores", 1, 1, 0.0, "#F59E0B")
                else:
                    self.log("🎉 ¡Cola completada con éxito!")
                    self.on_metrics("¡Cola completada al 100%!", "🎉 Listo", 1, 1, 0.0, "#10B981")
        finally:
            prev = self.current_url
            self.current_url = None
            self.is_running = False
            if prev:
                self.on_item_updated(prev)
            self.on_run_state_changed(False)
