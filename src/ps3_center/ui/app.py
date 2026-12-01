"""Main application shell: Sidebar navigation, Telemetry HUD, modular View Router & Status Console."""

from __future__ import annotations

import os
import threading
import time
import webbrowser
from typing import Any, Optional

import customtkinter as ctk

from ps3_center.config import (
    ACTIVE_STAGES,
    APP_SUBTITLE,
    APP_TITLE,
    APP_VERSION,
    CLOUDSCRAPER_AVAILABLE,
    DEFAULT_PS3_IP,
    ICON_CACHE_DIR,
    PIL_AVAILABLE,
    SCREENSHOT_DIR,
    get_resource_path,
)
from ps3_center.core.demo_data import (
    get_demo_games,
    get_demo_queue,
    get_demo_remote_pkgs,
    get_demo_telemetry,
    get_demo_temp_history,
)
from ps3_center.core.downloader import ResilientDownloader
from ps3_center.core.ftp_client import PS3FTPService
from ps3_center.core.queue_engine import QueueEngine
from ps3_center.core.state_store import StateStore
from ps3_center.core.webman_client import WebMANClient
from ps3_center.models import TelemetryData
from ps3_center.ui.theme import THEME, color_for_temp, font_mono, font_ui
from ps3_center.ui.views.library_view import LibraryView
from ps3_center.ui.views.pkg_view import PkgManagerView
from ps3_center.ui.views.queue_view import QueueView
from ps3_center.ui.views.telemetry_view import TelemetryView
from ps3_center.ui.views.webman_view import WebMANView
from ps3_center.ui.widgets.mini_hud import FloatingMiniWidget
from ps3_center.ui.widgets.telemetry_hud import TelemetryHUD

if PIL_AVAILABLE:
    from PIL import Image


class PS3CommandCenterApp(ctk.CTk):
    """Modular desktop application shell for PS3 Command Center PRO."""

    NAV_ITEMS = [
        ("queue", "📥  Cola & FTP"),
        ("pkgs", "🧹  Gestor PKG"),
        ("library", "🎮  Biblioteca SFO"),
        ("webman", "⚡  webMAN & Pad"),
        ("telemetry", "📊  Telemetría & Fan"),
    ]

    def __init__(self, demo_mode: bool = False):
        super().__init__()
        self.demo_mode = demo_mode

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title(f"{APP_TITLE} v{APP_VERSION} — {APP_SUBTITLE}")
        self.geometry("1260x820")
        self.minsize(1040, 720)
        self.configure(fg_color=THEME["bg_root"])
        self._apply_window_icon()

        os.makedirs(ICON_CACHE_DIR, exist_ok=True)
        os.makedirs(SCREENSHOT_DIR, exist_ok=True)

        # Runtime state
        self.monitoring_active = not demo_mode
        self.keyboard_pad_enabled = False
        self.console_expanded = True
        self.last_deep_scan_ts = 0.0
        self.telemetry = TelemetryData()
        self.temp_history_cpu: list[int] = []
        self.temp_history_rsx: list[int] = []
        self.mini_widget: Optional[FloatingMiniWidget] = None
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        self.views: dict[str, ctk.CTkFrame] = {}
        self.active_view_key = "queue"
        self._config_lock = threading.Lock()
        self._live_config: dict[str, Any] = {}

        # Core Services
        self.state_store = StateStore()
        self.sfo_cache = self.state_store.load_sfo_cache()
        self.ftp_service = PS3FTPService(log_fn=self.log)
        self.webman_client = WebMANClient(log_fn=self.log)
        self.downloader = ResilientDownloader(log_fn=self.log)
        self.queue_engine = QueueEngine(
            downloader=self.downloader,
            ftp_service=self.ftp_service,
            webman_client=self.webman_client,
            log_fn=self.log,
            on_state_persist=self.persist_state,
            on_item_updated=lambda url: self.after(0, lambda u=url: self.queue_view.update_row(u)),
            on_metrics=self.update_transfer_metrics,
            on_telemetry_refresh=lambda force: threading.Thread(
                target=self.poll_telemetry_once, kwargs={"force_ftp": force}, daemon=True
            ).start(),
            on_run_state_changed=lambda r: self.after(0, lambda: self.queue_view.set_running_state(r)),
            get_config=self.get_pipeline_config,
            get_hdd_free_gb=lambda: self.telemetry.hdd_free_gb,
        )

        self._build_shell()
        self.sync_live_config()
        self._bind_keyboard_pad()

        if self.demo_mode:
            self._load_demo_dataset()
        else:
            self._restore_persisted_state()
            threading.Thread(target=self._telemetry_loop, daemon=True).start()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_window_icon(self) -> None:
        ico_path = get_resource_path(os.path.join("assets", "icon.ico"))
        if os.path.exists(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

    # =========================================================================
    # SHELL LAYOUT (SIDEBAR + WORKSPACE + HUD + FOOTER CONSOLE)
    # =========================================================================
    def _build_shell(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- LEFT SIDEBAR ---
        self.sidebar = ctk.CTkFrame(
            self,
            width=232,
            corner_radius=0,
            fg_color=THEME["bg_sidebar"],
            border_width=0,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        # Brand Header
        brand_box = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_box.pack(fill="x", padx=16, pady=(16, 12))

        logo_row = ctk.CTkFrame(brand_box, fg_color="transparent")
        logo_row.pack(fill="x")

        icon_png = get_resource_path(os.path.join("assets", "icon.png"))
        if PIL_AVAILABLE and os.path.exists(icon_png):
            try:
                pil_logo = Image.open(icon_png)
                self._logo_img = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(34, 34))
                ctk.CTkLabel(logo_row, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
            except Exception:
                pass

        title_col = ctk.CTkFrame(logo_row, fg_color="transparent")
        title_col.pack(side="left", fill="x")

        ctk.CTkLabel(
            title_col, text="PS3 COMMAND", font=font_ui(15, "bold"), text_color=THEME["text_primary"]
        ).pack(anchor="w")

        badge_row = ctk.CTkFrame(title_col, fg_color="transparent")
        badge_row.pack(anchor="w")
        ctk.CTkLabel(
            badge_row, text=f"CENTER PRO  •  v{APP_VERSION}", font=font_ui(10, "bold"), text_color=THEME["accent_blue"]
        ).pack(side="left")

        # Connection Quick Card
        conn_card = ctk.CTkFrame(
            self.sidebar,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        conn_card.pack(fill="x", padx=12, pady=(0, 12))

        conn_hdr = ctk.CTkFrame(conn_card, fg_color="transparent")
        conn_hdr.pack(fill="x", padx=10, pady=(8, 4))

        ctk.CTkLabel(
            conn_hdr, text="CONSOLA PS3 (IP LAN)", font=font_ui(9, "bold"), text_color=THEME["text_muted"]
        ).pack(side="left")

        self.sidebar_status_dot = ctk.CTkFrame(
            conn_hdr, width=8, height=8, corner_radius=4, fg_color=THEME["text_dim"]
        )
        self.sidebar_status_dot.pack(side="right", pady=2)

        ip_row = ctk.CTkFrame(conn_card, fg_color="transparent")
        ip_row.pack(fill="x", padx=10, pady=(0, 8))

        self.ip_entry = ctk.CTkEntry(
            ip_row,
            height=28,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            font=font_mono(11),
        )
        self.ip_entry.insert(0, DEFAULT_PS3_IP)
        self.ip_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.ip_entry.bind("<KeyRelease>", lambda _e: self.sync_live_config())
        self.ip_entry.bind("<FocusOut>", lambda _e: self.sync_live_config())

        self.find_ip_btn = ctk.CTkButton(
            ip_row,
            text="📡",
            width=32,
            height=28,
            corner_radius=7,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_blue"],
            font=font_ui(12),
            command=self.scan_lan_ip_async,
        )
        self.find_ip_btn.pack(side="right")

        # Navigation Section
        ctk.CTkLabel(
            self.sidebar, text="MÓDULOS", font=font_ui(9, "bold"), text_color=THEME["text_dim"]
        ).pack(anchor="w", padx=16, pady=(2, 4))

        for key, label in self.NAV_ITEMS:
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                height=38,
                corner_radius=9,
                anchor="w",
                fg_color="transparent",
                hover_color=THEME["nav_hover"],
                text_color=THEME["text_secondary"],
                font=font_ui(12, "bold"),
                command=lambda k=key: self.show_view(k),
            )
            btn.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = btn

        # Spacer
        ctk.CTkFrame(self.sidebar, fg_color="transparent").pack(fill="both", expand=True)

        # Bottom Utilities in Sidebar
        ctk.CTkFrame(self.sidebar, height=1, fg_color=THEME["border_subtle"]).pack(fill="x", padx=14, pady=(4, 10))

        poll_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        poll_row.pack(fill="x", padx=14, pady=(0, 8))

        self.monitor_switch = ctk.CTkSwitch(
            poll_row,
            text="Live Telemetry Poll",
            font=font_ui(11, "bold"),
            text_color=THEME["text_secondary"],
            progress_color=THEME["accent_green"],
            command=self._toggle_monitoring,
        )
        self.monitor_switch.select()
        self.monitor_switch.pack(anchor="w")

        self.sync_btn = ctk.CTkButton(
            self.sidebar,
            text="🔄  Sincronizar PS3",
            height=32,
            corner_radius=8,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            border_width=1,
            border_color="#38BDF8",
            text_color="#38BDF8",
            font=font_ui(11, "bold"),
            command=self.sync_all_async,
        )
        self.sync_btn.pack(fill="x", padx=12, pady=3)

        self.web_ui_btn = ctk.CTkButton(
            self.sidebar,
            text="🌐  Abrir webMAN Web",
            height=32,
            corner_radius=8,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            border_width=1,
            border_color=THEME["accent_purple"],
            text_color="#C4B5FD",
            font=font_ui(11, "bold"),
            command=self._open_webman_browser,
        )
        self.web_ui_btn.pack(fill="x", padx=12, pady=3)

        self.widget_btn = ctk.CTkButton(
            self.sidebar,
            text="📌  Mini-HUD Flotante",
            height=34,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(12, "bold"),
            command=self.activate_mini_widget,
        )
        self.widget_btn.pack(fill="x", padx=12, pady=(4, 14))

        # --- RIGHT MAIN WORKSPACE ---
        self.workspace = ctk.CTkFrame(
            self,
            corner_radius=0,
            fg_color=THEME["bg_main"],
        )
        self.workspace.grid(row=0, column=1, sticky="nsew")
        self.workspace.grid_columnconfigure(0, weight=1)
        self.workspace.grid_rowconfigure(1, weight=1)

        # 1. Top Telemetry HUD
        self.hud = TelemetryHUD(self.workspace)
        self.hud.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 8))

        # 2. Active View Container
        self.view_container = ctk.CTkFrame(self.workspace, fg_color="transparent")
        self.view_container.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.view_container.grid_columnconfigure(0, weight=1)
        self.view_container.grid_rowconfigure(0, weight=1)

        self.queue_view = QueueView(self.view_container, self)
        self.pkg_view = PkgManagerView(self.view_container, self)
        self.library_view = LibraryView(self.view_container, self)
        self.webman_view = WebMANView(self.view_container, self)
        self.telemetry_view = TelemetryView(self.view_container, self)

        self.views = {
            "queue": self.queue_view,
            "pkgs": self.pkg_view,
            "library": self.library_view,
            "webman": self.webman_view,
            "telemetry": self.telemetry_view,
        }

        # 3. Transfer Progress & Collapsible Console Footer
        self.footer = ctk.CTkFrame(
            self.workspace,
            corner_radius=11,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border"],
        )
        self.footer.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))

        prog_hdr = ctk.CTkFrame(self.footer, fg_color="transparent")
        prog_hdr.pack(fill="x", padx=12, pady=(8, 3))

        self.status_label = ctk.CTkLabel(
            prog_hdr,
            text="Estado: Esperando enlaces o comandos remotos...",
            font=font_ui(12, "bold"),
            text_color="#60A5FA",
        )
        self.status_label.pack(side="left")

        self.toggle_log_btn = ctk.CTkButton(
            prog_hdr,
            text="▼ Consola",
            width=82,
            height=22,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            font=font_ui(10, "bold"),
            command=self._toggle_console,
        )
        self.toggle_log_btn.pack(side="right", padx=(8, 0))

        self.percent_label = ctk.CTkLabel(
            prog_hdr, text="0.0%", font=font_ui(13, "bold"), text_color=THEME["text_primary"]
        )
        self.percent_label.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(
            self.footer, height=8, corner_radius=4, fg_color=THEME["bg_card"]
        )
        self.progress_bar.pack(fill="x", padx=12, pady=3)
        self.progress_bar.set(0)

        metrics_row = ctk.CTkFrame(self.footer, fg_color="transparent")
        metrics_row.pack(fill="x", padx=12, pady=(1, 6))

        self.size_label = ctk.CTkLabel(
            metrics_row,
            text="Transferencia: 0.00 MB / 0.00 MB",
            font=font_ui(10),
            text_color=THEME["text_muted"],
        )
        self.size_label.pack(side="left")

        self.eta_label = ctk.CTkLabel(
            metrics_row, text="ETA: --:--", font=font_ui(10), text_color=THEME["text_muted"]
        )
        self.eta_label.pack(side="right")

        self.speed_label = ctk.CTkLabel(
            metrics_row, text="Velocidad: 0.00 MB/s", font=font_ui(10, "bold"), text_color=THEME["text_secondary"]
        )
        self.speed_label.pack(side="right", padx=18)

        self.log_box = ctk.CTkTextbox(
            self.footer,
            height=62,
            corner_radius=7,
            fg_color=THEME["bg_console"],
            border_width=1,
            border_color=THEME["border_subtle"],
            font=font_mono(10),
            text_color=THEME["text_secondary"],
        )
        self.log_box.pack(fill="x", padx=12, pady=(0, 10))

        self.show_view("queue")

    def show_view(self, key: str) -> None:
        if key not in self.views:
            return
        for k, view in self.views.items():
            if k == key:
                view.grid(row=0, column=0, sticky="nsew")
            else:
                view.grid_forget()

        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(
                    fg_color=THEME["nav_active"],
                    text_color=THEME["text_primary"],
                    border_width=1,
                    border_color=THEME["accent_blue"],
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    text_color=THEME["text_secondary"],
                    border_width=0,
                )
        self.active_view_key = key

    def _toggle_console(self) -> None:
        self.console_expanded = not self.console_expanded
        if self.console_expanded:
            self.log_box.pack(fill="x", padx=12, pady=(0, 10))
            self.toggle_log_btn.configure(text="▼ Consola")
        else:
            self.log_box.pack_forget()
            self.toggle_log_btn.configure(text="▲ Consola")

    # =========================================================================
    # PUBLIC CONTROLLERS & HELPERS
    # =========================================================================
    def get_ip(self) -> str:
        if threading.current_thread() is threading.main_thread() and hasattr(self, "ip_entry"):
            return self.ip_entry.get().strip()
        with self._config_lock:
            return str(self._live_config.get("ip", DEFAULT_PS3_IP))

    def sync_live_config(self, changed_option: Optional[str] = None) -> dict[str, Any]:
        """Snapshot all pipeline UI controls on the main thread for thread-safe live reads."""
        snapshot = {
            "ip": self.ip_entry.get().strip(),
            "remote_path": self.queue_view.path_entry.get().strip() or "/dev_hdd0/packages",
            "auto_ftp": self.queue_view.ftp_check.get() == 1,
            "auto_install": self.queue_view.auto_install_check.get() == 1,
            "notify_ps3": self.queue_view.notify_ps3_check.get() == 1,
            "passive_ftp": self.queue_view.pasv_check.get() == 1,
            "debug_ftp": self.queue_view.debug_ftp_check.get() == 1,
            "delete_after_ftp": self.queue_view.delete_after_ftp.get() == 1,
            "infinite_retry": self.queue_view.infinite_retry_chk.get() == 1,
        }
        with self._config_lock:
            self._live_config = snapshot

        if changed_option and self.queue_engine.is_running:
            labels = {
                "auto_ftp": "Subida automática FTP",
                "auto_install": "Auto-Instalar PKG",
                "notify_ps3": "Popup TV",
                "passive_ftp": "Modo FTP PASV",
                "debug_ftp": "Debug FTP",
                "delete_after_ftp": "Borrar PKG temporal PC al subir",
                "infinite_retry": "Reconexión Sin Cortes",
            }
            if changed_option in labels and changed_option in snapshot:
                state_txt = "activado" if snapshot[changed_option] else "desactivado"
                self.log(f"⚙️ [EN VIVO] {labels[changed_option]} {state_txt}.")
        return dict(snapshot)

    def get_pipeline_config(self) -> dict[str, Any]:
        with self._config_lock:
            if self._live_config:
                return dict(self._live_config)
        return self.sync_live_config()

    def log(self, message: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {message}"
        print(line)
        self.after(0, lambda: self._append_log_ui(line))

    def _append_log_ui(self, line: str) -> None:
        if hasattr(self, "log_box") and self.log_box.winfo_exists():
            self.log_box.insert("end", line + "\n")
            self.log_box.see("end")

    def persist_state(self) -> None:
        if self.demo_mode:
            return
        live_cfg = self.get_pipeline_config()
        with self.queue_engine.lock:
            payload = {
                "config": {
                    "ip": live_cfg.get("ip", DEFAULT_PS3_IP),
                    "path": live_cfg.get("remote_path", "/dev_hdd0/packages"),
                },
                "queue_order": list(self.queue_engine.queue_order),
                "items": dict(self.queue_engine.items_data),
            }
        self.state_store.save_state(payload)

    def _restore_persisted_state(self) -> None:
        data = self.state_store.load_state()
        scraper_mode = "Cloudscraper activo" if CLOUDSCRAPER_AVAILABLE else "Extractor nativo"
        if not data:
            self.log(f"🚀 {APP_TITLE} v{APP_VERSION} listo ({scraper_mode}). Arquitectura modular activa.")
            return

        cfg = data.get("config", {})
        if cfg.get("ip"):
            self.ip_entry.delete(0, "end")
            self.ip_entry.insert(0, cfg["ip"])
        if cfg.get("path"):
            self.queue_view.path_entry.delete(0, "end")
            self.queue_view.path_entry.insert(0, cfg["path"])
        self.sync_live_config()

        self.queue_engine.queue_order = list(data.get("queue_order", []))
        self.queue_engine.items_data = dict(data.get("items", {}))
        for url in self.queue_engine.queue_order:
            if url in self.queue_engine.items_data:
                st = self.queue_engine.items_data[url].get("stage", "pendiente")
                if st in ACTIVE_STAGES or st == "esperando_usuario":
                    self.queue_engine.items_data[url]["stage"] = (
                        "descargado" if self.queue_engine.items_data[url].get("is_local_file") else "pendiente"
                    )
        self.queue_view.rebuild_all_rows()
        self.log(f"♻️ Estado restaurado ({len(self.queue_engine.queue_order)} ítem(s) en cola). {scraper_mode}.")

    def _load_demo_dataset(self) -> None:
        self.telemetry = get_demo_telemetry()
        self.temp_history_cpu, self.temp_history_rsx = get_demo_temp_history()
        order, items = get_demo_queue()
        self.queue_engine.queue_order = order
        self.queue_engine.items_data = items
        self.queue_engine.current_url = order[0]
        self.queue_engine.current_filename = items[order[0]]["filename"]
        self.queue_view.rebuild_all_rows()
        self.pkg_view.set_items(get_demo_remote_pkgs())
        self.library_view.set_games(get_demo_games())
        self.refresh_telemetry_ui()
        self.update_transfer_metrics(
            "Subiendo FTP: The_Last_of_Us_BCUS98174_Part1.pkg",
            "⬆ Subiendo FTP",
            2_920_577_761,
            4_294_967_296,
            19_450_000.0,
            THEME["accent_purple"],
        )
        self.webman_view.wm_release_lbl.configure(
            text="✅ GitHub: v1.47.46  |  PS3: 1.47.46 (Actualizado)",
            text_color=THEME["accent_green"],
        )
        self.log(f"🚀 PS3 Command Center PRO v{APP_VERSION} iniciado en modo demostración.")
        self.log("✅ Consola PS3 detectada en 192.168.0.6 • Firmware 4.91.2 Evilnat PEX • webMAN MOD 1.47.46.")
        self.log("⬆ [FTP-TCP_NODELAY] Transfiriendo The_Last_of_Us_BCUS98174_Part1.pkg a 18.55 MB/s...")

    # =========================================================================
    # QUEUE & FTP ACTIONS
    # =========================================================================
    def start_queue(self) -> None:
        if self.queue_view.urls_box.get("1.0", "end").strip():
            self.queue_view.add_links_from_input()
        self.sync_live_config()
        self.queue_engine.start()

    def stop_queue(self) -> None:
        self.queue_engine.stop()

    def skip_current_item(self) -> None:
        self.queue_engine.skip_current()

    def test_ftp_async(self) -> None:
        ip_ps3 = self.get_ip()
        remote_dir = self.queue_view.path_entry.get().strip() or "/dev_hdd0/packages"
        passive = self.queue_view.pasv_check.get() == 1
        debug = self.queue_view.debug_ftp_check.get() == 1
        self.queue_view.test_ftp_btn.configure(state="disabled")

        def _worker():
            try:
                self.log(f"=== TEST INTEGRAL & AUDITORÍA A {ip_ps3} ===")
                self.poll_telemetry_once(force_ftp=True)
                count, mb = self.ftp_service.test_connection(ip_ps3, remote_dir, passive=passive, debug=debug)
                self.log(f"✅ ¡FTP y Telemetría OK! ({count} archivos en {remote_dir} ocupando {mb:.1f} MB).")
            except Exception as exc:
                self.log(f"❌ Falló Test FTP: {exc}")
            finally:
                self.after(0, lambda: self.queue_view.test_ftp_btn.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def scan_lan_ip_async(self) -> None:
        self.find_ip_btn.configure(state="disabled", text="⏳")
        fallback = self.get_ip()

        def _worker():
            found = self.webman_client.scan_lan_for_ps3(fallback_ip=fallback)

            def _done():
                self.find_ip_btn.configure(state="normal", text="📡")
                if found:
                    self.ip_entry.delete(0, "end")
                    self.ip_entry.insert(0, found)
                    self.sync_live_config()
                    self.persist_state()
                    self.log(f"✅ Consola PS3 con webMAN MOD detectada automáticamente en {found}!")
                    threading.Thread(
                        target=self.poll_telemetry_once, kwargs={"force_ftp": True}, daemon=True
                    ).start()
                else:
                    self.log("⚠️ No se detectó ninguna PS3 con webMAN activo en la subred local.")

            self.after(0, _done)

        threading.Thread(target=_worker, daemon=True).start()

    def sync_all_async(self) -> None:
        self.log("🔄 Sincronizando telemetría, HDD0, PARAM.SFO y paquetes PKG con la PS3...")
        threading.Thread(target=self.poll_telemetry_once, kwargs={"force_ftp": True}, daemon=True).start()
        self.pkg_view.scan_remote_pkgs_async()
        self.library_view.scan_games_async()

    def send_webman_command(self, endpoint: str, log_msg: str) -> None:
        ip_ps3 = self.get_ip()

        def _worker():
            try:
                self.webman_client.send_command(ip_ps3, endpoint)
                self.log(f"⚡ [PS3-CMD] {log_msg}")
                time.sleep(0.5)
                if not self.demo_mode:
                    self.poll_telemetry_once()
            except Exception as exc:
                self.log(f"❌ [PS3-CMD] Error ({endpoint}): {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    # =========================================================================
    # TELEMETRY POLLING & UI SYNC
    # =========================================================================
    def _toggle_monitoring(self) -> None:
        self.monitoring_active = self.monitor_switch.get() == 1
        self.log(f"📡 Monitoreo en vivo {'activado' if self.monitoring_active else 'pausado'}.")

    def _telemetry_loop(self) -> None:
        while True:
            if self.monitoring_active:
                self.poll_telemetry_once()
            time.sleep(5)

    def poll_telemetry_once(self, force_ftp: bool = False) -> None:
        ip_ps3 = self.get_ip()
        if not ip_ps3:
            return
        try:
            data = self.webman_client.fetch_telemetry(
                ip_ps3, sfo_cache=self.sfo_cache, previous=self.telemetry
            )
            if data.cpu_c is not None and data.rsx_c is not None:
                self.temp_history_cpu.append(data.cpu_c)
                self.temp_history_rsx.append(data.rsx_c)
                if len(self.temp_history_cpu) > 60:
                    self.temp_history_cpu.pop(0)
                    self.temp_history_rsx.pop(0)

            self.telemetry = data
            now = time.time()
            if (
                data.games_count is None or force_ftp or (now - self.last_deep_scan_ts > 90)
            ) and not self.queue_engine.is_running:
                self.last_deep_scan_ts = now
                live_cfg = self.get_pipeline_config()
                g_cnt, p_cnt, p_gb = self.ftp_service.quick_count_games_and_pkgs(
                    ip_ps3,
                    live_cfg.get("remote_path", "/dev_hdd0/packages"),
                    passive=live_cfg.get("passive_ftp", True),
                )
                if g_cnt is not None:
                    self.telemetry.games_count = g_cnt
                    self.telemetry.pkgs_remote_count = p_cnt
                    self.telemetry.pkgs_remote_gb = p_gb

            self.after(0, self.refresh_telemetry_ui)
        except Exception:
            self.telemetry.online = False
            self.after(0, self.refresh_telemetry_ui)

    def refresh_telemetry_ui(self) -> None:
        self.hud.update_telemetry(self.telemetry)
        self.telemetry_view.update_telemetry(self.telemetry, self.temp_history_cpu, self.temp_history_rsx)
        self.sidebar_status_dot.configure(
            fg_color=THEME["accent_green"] if self.telemetry.online else THEME["accent_red"]
        )
        if self.mini_widget and self.mini_widget.winfo_exists():
            if self.telemetry.online:
                worst = color_for_temp(max(self.telemetry.cpu_c or 0, self.telemetry.rsx_c or 0))
                self.mini_widget.update_telemetry(
                    self.telemetry.cpu_c, self.telemetry.rsx_c, self.telemetry.hdd_free_gb, worst
                )
            else:
                self.mini_widget.update_telemetry(None, None, None, THEME["text_muted"])

    def update_transfer_metrics(
        self, status: str, short_status: str, current: int, total: int, speed_bps: float, color: str = "#3B82F6"
    ) -> None:
        pct = (current / total) if total > 0 else 0.0
        cur_mb = current / (1024 * 1024)
        tot_mb = total / (1024 * 1024)
        speed_mb = speed_bps / (1024 * 1024)

        if speed_bps > 0 and total > current:
            rem_s = int((total - current) / speed_bps)
            mins, secs = divmod(rem_s, 60)
            hrs, mins = divmod(mins, 60)
            eta = f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins:02d}:{secs:02d}"
        else:
            eta = "--:--"

        total_q = len(self.queue_engine.queue_order)
        done_q = sum(
            1 for u in self.queue_engine.queue_order if self.queue_engine.items_data.get(u, {}).get("stage") == "completado"
        )
        queue_txt = f"Cola: {done_q}/{total_q}"
        mini_metrics = f"{cur_mb:.1f} / {tot_mb:.1f} MB  •  {speed_mb:.2f} MB/s  •  ETA {eta}"

        def _ui():
            self.status_label.configure(text=status, text_color=color)
            self.percent_label.configure(text=f"{pct * 100:.1f}%")
            self.progress_bar.configure(progress_color=color)
            self.progress_bar.set(pct)
            self.size_label.configure(text=f"Transferencia: {cur_mb:.2f} MB / {tot_mb:.2f} MB")
            self.speed_label.configure(text=f"Velocidad: {speed_mb:.2f} MB/s")
            self.eta_label.configure(text=f"ETA: {eta}")
            if self.mini_widget and self.mini_widget.winfo_exists():
                self.mini_widget.update_transfer(
                    short_status, pct, self.queue_engine.current_filename, mini_metrics, queue_txt, color
                )

        self.after(0, _ui)

    # =========================================================================
    # MINI-HUD, BROWSER & KEYBOARD PAD
    # =========================================================================
    def activate_mini_widget(self) -> None:
        if self.mini_widget is None or not self.mini_widget.winfo_exists():
            self.withdraw()
            self.mini_widget = FloatingMiniWidget(self, restore_callback=self.restore_main_window)
            self.refresh_telemetry_ui()

    def restore_main_window(self) -> None:
        if self.mini_widget and self.mini_widget.winfo_exists():
            self.mini_widget.destroy()
        self.mini_widget = None
        self.deiconify()
        self.lift()

    def _open_webman_browser(self) -> None:
        ip_ps3 = self.get_ip()
        if ip_ps3:
            webbrowser.open(f"http://{ip_ps3}")

    def _bind_keyboard_pad(self) -> None:
        keymap = {
            "<Up>": "up",
            "<Down>": "down",
            "<Left>": "left",
            "<Right>": "right",
            "<Return>": "cross",
            "<BackSpace>": "circle",
            "<Escape>": "psbtn",
        }
        for key, btn in keymap.items():
            self.bind(key, lambda e, b=btn: self._handle_kb_pad(e, b))

    def _handle_kb_pad(self, _event, button: str) -> None:
        if not self.keyboard_pad_enabled:
            return
        focused = self.focus_get()
        if focused and any(t in str(type(focused)).lower() for t in ("entry", "text")):
            return
        self.webman_view.send_pad(button)

    def _on_close(self) -> None:
        self.queue_engine.cancel_requested = True
        self.monitoring_active = False
        self.persist_state()
        self.destroy()
