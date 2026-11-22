import os
import io
import re
import json
import time
import base64
import struct
import socket
import webbrowser
import threading
import ftplib
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import unquote, urlparse, quote
from tkinter import filedialog, Canvas
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import customtkinter as ctk

# Soporte opcional para saltar protecciones Cloudflare sin abrir navegador
try:
    import cloudscraper
    CLOUDSCRAPER_AVAILABLE = True
except ImportError:
    CLOUDSCRAPER_AVAILABLE = False

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

STATE_FILE = "ps3_live_queue_state.json"
SFO_CACHE_FILE = "ps3_games_sfo_cache.json"
ICON_CACHE_DIR = "_ps3_cache_icons"
SCREENSHOT_DIR = "_ps3_screenshots"

WEBMAN_GITHUB_API = "https://api.github.com/repos/aldostools/webman-mod/releases/latest"
WEBMAN_RELEASES_URL = "https://github.com/aldostools/webman-mod/releases"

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

THEME = {
    "bg_root": "#07090E",
    "bg_main": "#0F131C",
    "bg_card": "#161B26",
    "bg_card_hover": "#1C2331",
    "bg_card_drag": "#1E293B",
    "bg_input": "#0B0E14",
    "border": "#242B3A",
    "accent_blue": "#3B82F6",
    "accent_blue_hover": "#2563EB",
    "accent_cyan": "#06B6D4",
    "accent_green": "#10B981",
    "accent_green_hover": "#059669",
    "accent_purple": "#8B5CF6",
    "accent_purple_hover": "#7C3AED",
    "accent_pink": "#EC4899",
    "accent_amber": "#F59E0B",
    "accent_red": "#EF4444",
    "text_primary": "#F8FAFC",
    "text_muted": "#94A3B8",
}

STAGE_STYLES = {
    "pendiente": ("⏳ En Cola", "#64748B"),
    "analizando": ("🔍 Resolviendo Link", "#F59E0B"),
    "reconectando": ("🔄 Reconectando...", "#38BDF8"),
    "descargando": ("⬇ Descargando", "#3B82F6"),
    "descargado": ("📦 En PC", "#0EA5E9"),
    "subiendo_ftp": ("⬆ Subiendo FTP", "#8B5CF6"),
    "instalando": ("💿 Instalando PS3", "#EC4899"),
    "completado": ("✔ Completado", "#10B981"),
    "pausado_item": ("⏸ Pausado/Saltado", "#F59E0B"),
    "error": ("⚠️ Error (Reintentar)", "#EF4444"),
}

ACTIVE_STAGES = {"analizando", "reconectando", "descargando", "subiendo_ftp", "instalando"}


# =============================================================================
# PARSER BINARIO NATIVO PARA ARCHIVOS SONY PS3 PARAM.SFO
# =============================================================================
def parse_param_sfo_bytes(data: bytes) -> dict:
    if not data or len(data) < 20 or data[:4] != b"\x00PSF":
        return {}
    try:
        _, key_table_start, data_table_start, tables_entries = struct.unpack("<IIII", data[4:20])
        resultado = {}
        for i in range(tables_entries):
            entry_offset = 20 + (i * 16)
            if entry_offset + 16 > len(data):
                break
            key_offset, data_fmt, data_len, data_max_len, data_offset = struct.unpack(
                "<HHIII", data[entry_offset:entry_offset + 16]
            )

            k_start = key_table_start + key_offset
            if k_start >= len(data):
                continue
            k_end = data.find(b"\x00", k_start)
            if k_end == -1:
                continue
            key_name = data[k_start:k_end].decode("utf-8", errors="ignore")

            v_start = data_table_start + data_offset
            v_end = v_start + data_len
            if v_end > len(data):
                continue
            raw_val = data[v_start:v_end]

            if data_fmt in (0x0204, 0x0004):
                val_str = raw_val.rstrip(b"\x00").decode("utf-8", errors="replace").strip()
                resultado[key_name] = re.sub(r"[\r\n]+", " ", val_str)
            elif data_fmt == 0x0404 and data_len == 4:
                resultado[key_name] = struct.unpack("<I", raw_val)[0]
        return resultado
    except Exception:
        return {}


class CustomDebugFTP(ftplib.FTP):
    def __init__(self, log_callback=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.log_callback = log_callback

    def _debug_print(self, msg):
        print(msg)
        if self.log_callback:
            self.log_callback(f"[FTP-RAW] {msg}")

    def putline(self, line):
        if self.debugging:
            self._debug_print(f"--> ENVÍO: {self.sanitize(line)}")
        super().putline(line)

    def getline(self):
        line = super().getline()
        if self.debugging:
            self._debug_print(f"<-- PS3: {self.sanitize(line)}")
        return line


class FloatingMiniWidget(ctk.CTkToplevel):
    def __init__(self, master, restore_callback):
        super().__init__(master)
        self.restore_callback = restore_callback
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.95)
        except Exception:
            pass

        self.compact_w, self.compact_h = 370, 68
        self.expanded_w, self.expanded_h = 400, 185

        screen_w = self.winfo_screenwidth()
        self.pos_x = screen_w - self.expanded_w - 30
        self.pos_y = 60
        self.geometry(f"{self.compact_w}x{self.compact_h}+{self.pos_x}+{self.pos_y}")

        self._drag_x = 0
        self._drag_y = 0
        self._hover_job = None
        self._construir_widget()

    def _construir_widget(self):
        self.main_card = ctk.CTkFrame(
            self, corner_radius=12, border_width=1,
            border_color=THEME["accent_blue"], fg_color=THEME["bg_main"]
        )
        self.main_card.pack(fill="both", expand=True)

        self.top_row = ctk.CTkFrame(self.main_card, fg_color="transparent")
        self.top_row.pack(fill="x", padx=12, pady=(8, 2))

        self.mini_status_lbl = ctk.CTkLabel(
            self.top_row, text="Listo", font=ctk.CTkFont(size=12, weight="bold"), text_color="#60A5FA"
        )
        self.mini_status_lbl.pack(side="left")

        self.mini_temp_lbl = ctk.CTkLabel(
            self.top_row, text="PS3: --°C | HDD: --GB",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=THEME["accent_green"]
        )
        self.mini_temp_lbl.pack(side="left", padx=8)

        self.mini_percent_lbl = ctk.CTkLabel(
            self.top_row, text="0.0%", font=ctk.CTkFont(size=13, weight="bold")
        )
        self.mini_percent_lbl.pack(side="right")

        self.mini_bar = ctk.CTkProgressBar(self.main_card, height=8, corner_radius=4)
        self.mini_bar.pack(fill="x", padx=12, pady=(2, 6))
        self.mini_bar.set(0)

        self.details_frame = ctk.CTkFrame(self.main_card, fg_color="transparent")
        self.mini_file_lbl = ctk.CTkLabel(
            self.details_frame, text="📦 Archivo: Ninguno en proceso",
            font=ctk.CTkFont(size=11, weight="bold"), text_color="#E2E8F0", anchor="w"
        )
        self.mini_file_lbl.pack(fill="x", pady=(2, 1))

        self.mini_metrics_lbl = ctk.CTkLabel(
            self.details_frame, text="0.00 / 0.00 MB  •  0.00 MB/s  •  ETA: --:--",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"], anchor="w"
        )
        self.mini_metrics_lbl.pack(fill="x", pady=(0, 6))

        bottom_bar = ctk.CTkFrame(self.details_frame, fg_color="transparent")
        bottom_bar.pack(fill="x")

        self.mini_queue_lbl = ctk.CTkLabel(
            bottom_bar, text="Cola: 0/0", font=ctk.CTkFont(size=11, weight="bold"), text_color=THEME["accent_amber"]
        )
        self.mini_queue_lbl.pack(side="left")

        restore_btn = ctk.CTkButton(
            bottom_bar, text="↗ Abrir Command Center", height=24, width=155,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=11, weight="bold"), command=self.restore_callback
        )
        self.restore_btn = restore_btn
        restore_btn.pack(side="right")

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

        for w in [
            self.main_card, self.top_row, self.mini_status_lbl,
            self.mini_temp_lbl, self.mini_percent_lbl, self.mini_bar,
            self.mini_file_lbl, self.mini_metrics_lbl
        ]:
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)
            w.bind("<Double-Button-1>", lambda e: self.restore_callback())

    def _start_drag(self, event):
        self._drag_x = event.x_root - self.winfo_x()
        self._drag_y = event.y_root - self.winfo_y()

    def _do_drag(self, event):
        self.pos_x = event.x_root - self._drag_x
        self.pos_y = event.y_root - self._drag_y
        self.geometry(f"{self.winfo_width()}x{self.winfo_height()}+{self.pos_x}+{self.pos_y}")

    def _on_enter(self, event=None):
        if self._hover_job:
            self.after_cancel(self._hover_job)
            self._hover_job = None
        if not self.details_frame.winfo_ismapped():
            self.details_frame.pack(fill="both", expand=True, padx=12, pady=(0, 8))
            self.geometry(f"{self.expanded_w}x{self.expanded_h}+{self.pos_x}+{self.pos_y}")

    def _on_leave(self, event=None):
        if self._hover_job:
            self.after_cancel(self._hover_job)
        self._hover_job = self.after(120, self._verificar_salida_mouse)

    def _verificar_salida_mouse(self):
        if not self.winfo_exists():
            return
        mx, my = self.winfo_pointerxy()
        wx, wy = self.winfo_rootx(), self.winfo_rooty()
        ww, wh = self.winfo_width(), self.winfo_height()
        if not (wx <= mx <= wx + ww and wy <= my <= wy + wh):
            self.details_frame.pack_forget()
            self.geometry(f"{self.compact_w}x{self.compact_h}+{self.pos_x}+{self.pos_y}")

    def actualizar_datos(self, estado_corto, porcentaje, archivo, texto_metricas, texto_cola, color):
        if not self.winfo_exists():
            return
        self.mini_status_lbl.configure(text=estado_corto, text_color=color)
        self.mini_percent_lbl.configure(text=f"{porcentaje * 100:.1f}%")
        self.mini_bar.configure(progress_color=color)
        self.mini_bar.set(porcentaje)
        self.main_card.configure(border_color=color)

        nombre_corto = archivo if len(archivo) <= 40 else archivo[:37] + "..."
        self.mini_file_lbl.configure(text=f"📦 {nombre_corto}")
        self.mini_metrics_lbl.configure(text=texto_metricas)
        self.mini_queue_lbl.configure(text=texto_cola)

    def actualizar_telemetria_mini(self, cpu, rsx, hdd_free, color_temp):
        if not self.winfo_exists():
            return
        if cpu is not None and rsx is not None:
            hdd_txt = f" | 💾{hdd_free:.0f}G" if hdd_free is not None else ""
            self.mini_temp_lbl.configure(text=f"🔥 {cpu}°/{rsx}°C{hdd_txt}", text_color=color_temp)
        else:
            self.mini_temp_lbl.configure(text="PS3: Offline", text_color="#64748B")


class PS3MediaFireDownloader(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("PS3 Command Center PRO v4.5 — webMAN MOD Edition (Virtual Pad, Syscalls, PARAM.SFO & Auto-Resume)")
        self.geometry("1160x910")
        self.minsize(1020, 830)

        os.makedirs(ICON_CACHE_DIR, exist_ok=True)
        os.makedirs(SCREENSHOT_DIR, exist_ok=True)

        self.is_running = False
        self.cancel_requested = False
        self.skip_current_requested = False
        self.current_processing_url = None
        self.archivo_actual = "Esperando..."
        self.mini_widget = None

        self._dragging_url = None
        self.keyboard_pad_enabled = False

        self.monitoring_active = True
        self.ps3_online = False
        self.last_deep_scan_ts = 0
        self.temp_history_cpu = []
        self.temp_history_rsx = []

        self.telemetry_data = {
            "cpu_c": None,
            "rsx_c": None,
            "fan_pct": None,
            "hdd_free_gb": None,
            "hdd_total_gb": 298.0,
            "mem_free_kb": None,
            "games_count": None,
            "pkgs_remote_count": 0,
            "pkgs_remote_gb": 0.0,
            "firmware": "--",
            "webman_ver": "--",
            "uptime": "--",
            "total_on_time": "--",
            "syscalls_state": "Desconocido",
            "current_game": "XMB / Menú Principal"
        }

        self.remote_pkg_items = []
        self.installed_games_list = []
        self.sfo_cache = self._cargar_cache_sfo()
        self.ctk_images_refs = []
        self.screenshot_img_ref = None

        self.queue_lock = threading.Lock()
        self.queue_order = []
        self.items_data = {}
        self.queue_ui_rows = {}

        # Sesión HTTP persistente con reconexión automática
        self.http_session = self._crear_sesion_robusta()

        self._construir_interfaz()
        self._cargar_estado_previo()
        self._configurar_atajos_teclado_pad()

        threading.Thread(target=self._bucle_telemetria_ps3, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)

    def _crear_sesion_robusta(self):
        if CLOUDSCRAPER_AVAILABLE:
            try:
                scraper = cloudscraper.create_scraper(
                    browser={"browser": "chrome", "platform": "windows", "desktop": True}
                )
                scraper.headers.update(HEADERS_BROWSER)
                return scraper
            except Exception:
                pass

        sesion = requests.Session()
        sesion.headers.update(HEADERS_BROWSER)
        retry_strategy = Retry(
            total=5,
            backoff_factor=1.2,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS", "POST"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy, pool_connections=12, pool_maxsize=12)
        sesion.mount("https://", adapter)
        sesion.mount("http://", adapter)
        return sesion

    def _cargar_cache_sfo(self):
        if os.path.exists(SFO_CACHE_FILE):
            try:
                with open(SFO_CACHE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _guardar_cache_sfo(self):
        try:
            with open(SFO_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.sfo_cache, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    # =========================================================================
    # INTERFAZ PRINCIPAL Y HUD DE 6 TARJETAS
    # =========================================================================
    def _construir_interfaz(self):
        self.configure(fg_color=THEME["bg_root"])

        main_frame = ctk.CTkFrame(
            self, corner_radius=14, fg_color=THEME["bg_main"],
            border_width=1, border_color=THEME["border"]
        )
        main_frame.pack(padx=12, pady=12, fill="both", expand=True)

        # 1. HEADER PRINCIPAL
        top_header = ctk.CTkFrame(main_frame, fg_color="transparent")
        top_header.pack(fill="x", padx=18, pady=(12, 6))

        title_box = ctk.CTkFrame(top_header, fg_color="transparent")
        title_box.pack(side="left")

        ctk.CTkLabel(
            title_box, text="🎮 PS3 COMMAND CENTER PRO v4.5 — webMAN MOD EDITION",
            font=ctk.CTkFont(size=19, weight="bold"), text_color=THEME["text_primary"]
        ).pack(anchor="w")

        modo_scraper = "Cloudscraper Activo" if CLOUDSCRAPER_AVAILABLE else "Extractor Nativo Anti-Corte"
        ctk.CTkLabel(
            title_box,
            text=f"Descarga Zero-Browser ({modo_scraper}) • Virtual Pad • PSN Syscalls • Lector PARAM.SFO & Auto-Updater",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        ).pack(anchor="w")

        self.widget_btn = ctk.CTkButton(
            top_header, text="📌 Mini-HUD Flotante", height=32, corner_radius=8,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=12, weight="bold"), command=self.activar_mini_widget
        )
        self.widget_btn.pack(side="right", padx=(6, 0))

        self.web_ui_btn = ctk.CTkButton(
            top_header, text="🌐 Abrir webMAN", height=32, width=120, corner_radius=8,
            fg_color="#1E293B", hover_color="#334155", border_width=1, border_color="#8B5CF6",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#C4B5FD",
            command=self._abrir_webman_navegador
        )
        self.web_ui_btn.pack(side="right", padx=5)

        self.sync_btn = ctk.CTkButton(
            top_header, text="🔄 Sincronizar PS3", height=32, width=135, corner_radius=8,
            fg_color="#1E293B", hover_color="#334155", border_width=1, border_color="#38BDF8",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#38BDF8",
            command=self.sincronizar_ps3_completo_async
        )
        self.sync_btn.pack(side="right", padx=5)

        self.monitor_switch = ctk.CTkSwitch(
            top_header, text="Live Poll", font=ctk.CTkFont(size=12, weight="bold"),
            progress_color=THEME["accent_green"], command=self._toggle_monitoreo
        )
        self.monitor_switch.select()
        self.monitor_switch.pack(side="right", padx=8)

        # 2. BARRA SUPERIOR DE TELEMETRÍA EN VIVO (6 TARJETAS HUD)
        self.hud_frame = ctk.CTkFrame(
            main_frame, corner_radius=10, fg_color=THEME["bg_input"],
            border_width=1, border_color=THEME["border"]
        )
        self.hud_frame.pack(fill="x", padx=18, pady=6)
        self.hud_frame.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1)

        self.card_conn, self.sub_conn = self._crear_hud_card(
            self.hud_frame, 0, "CONSOLA PS3", "⚪ Desconectado", "Esperando IP...", "#94A3B8"
        )
        self.card_cpu, self.sub_cpu = self._crear_hud_card(
            self.hud_frame, 1, "CELL CPU", "-- °C", "Límite ideal < 72°C", "#38BDF8"
        )
        self.card_rsx, self.sub_rsx = self._crear_hud_card(
            self.hud_frame, 2, "RSX GPU", "-- °C", "Límite ideal < 72°C", "#A855F7"
        )
        self.card_fan, self.sub_fan = self._crear_hud_card(
            self.hud_frame, 3, "COOLER & RAM", "-- %", "RAM XMB: -- KB", "#10B981"
        )
        self.card_hdd, self.sub_hdd = self._crear_hud_card(
            self.hud_frame, 4, "ESPACIO HDD0", "-- GB Libres", "Disco Interno PS3", "#F59E0B"
        )
        self.card_games, self.sub_games = self._crear_hud_card(
            self.hud_frame, 5, "BIBLIOTECA & CFW", "-- Juegos", "PARAM.SFO + ISOs", "#EC4899"
        )

        # 3. NAVEGACIÓN POR PESTAÑAS (5 SECCIONES)
        self.tabs = ctk.CTkTabview(
            main_frame, corner_radius=10, fg_color="#0A0D14",
            segmented_button_fg_color=THEME["bg_root"],
            segmented_button_selected_color=THEME["accent_blue"],
            segmented_button_selected_hover_color=THEME["accent_blue_hover"]
        )
        self.tabs.pack(fill="both", expand=True, padx=18, pady=(2, 8))

        self.tab_queue = self.tabs.add("📥 Cola de Descargas & FTP")
        self.tab_pkgs = self.tabs.add("🧹 Visor PKG & Liberador")
        self.tab_games = self.tabs.add("🎮 Biblioteca PS3 (PARAM.SFO)")
        self.tab_webman = self.tabs.add("⚡ Suite webMAN MOD & Virtual Pad")
        self.tab_monitor = self.tabs.add("📊 Telemetría, Curva Térmica & Fan")

        self._construir_tab_cola()
        self._construir_tab_gestor_pkg()
        self._construir_tab_juegos_instalados()
        self._construir_tab_webman_pro()
        self._construir_tab_monitoreo()

        # 4. BARRA GLOBAL DE PROGRESO Y CONSOLA (FOOTER FIJO)
        prog_frame = ctk.CTkFrame(
            main_frame, corner_radius=10, fg_color=THEME["bg_input"],
            border_width=1, border_color=THEME["border"]
        )
        prog_frame.pack(fill="x", padx=18, pady=(2, 6))

        header_prog = ctk.CTkFrame(prog_frame, fg_color="transparent")
        header_prog.pack(fill="x", padx=14, pady=(6, 2))

        self.status_label = ctk.CTkLabel(
            header_prog, text="Estado: Esperando enlaces o comandos remotos...",
            font=ctk.CTkFont(size=13, weight="bold"), text_color="#60A5FA"
        )
        self.status_label.pack(side="left")

        self.percent_label = ctk.CTkLabel(header_prog, text="0.0%", font=ctk.CTkFont(size=14, weight="bold"))
        self.percent_label.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(prog_frame, height=10, corner_radius=5)
        self.progress_bar.pack(fill="x", padx=14, pady=4)
        self.progress_bar.set(0)

        metrics_frame = ctk.CTkFrame(prog_frame, fg_color="transparent")
        metrics_frame.pack(fill="x", padx=14, pady=(0, 6))

        self.size_label = ctk.CTkLabel(
            metrics_frame, text="Transferencia: 0.00 MB / 0.00 MB",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        )
        self.size_label.pack(side="left")

        self.eta_label = ctk.CTkLabel(
            metrics_frame, text="ETA: --:--", font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        )
        self.eta_label.pack(side="right")

        self.speed_label = ctk.CTkLabel(
            metrics_frame, text="Velocidad: 0.00 MB/s", font=ctk.CTkFont(size=11, weight="bold")
        )
        self.speed_label.pack(side="right", padx=20)

        self.log_box = ctk.CTkTextbox(
            main_frame, height=82, corner_radius=8, fg_color="#06080C",
            border_width=1, border_color="#1E2433", font=ctk.CTkFont(family="Consolas", size=11)
        )
        self.log_box.pack(fill="x", padx=18, pady=(2, 12))

    def _crear_hud_card(self, parent, col, titulo, valor_inicial, subtitulo, color_valor):
        card = ctk.CTkFrame(parent, corner_radius=8, fg_color=THEME["bg_card"], border_width=1, border_color="#222836")
        card.grid(row=0, column=col, padx=4, pady=6, sticky="nsew")

        lbl_t = ctk.CTkLabel(card, text=titulo, font=ctk.CTkFont(size=10, weight="bold"), text_color="#64748B")
        lbl_t.pack(anchor="w", padx=10, pady=(6, 0))

        lbl_v = ctk.CTkLabel(card, text=valor_inicial, font=ctk.CTkFont(size=15, weight="bold"), text_color=color_valor)
        lbl_v.pack(anchor="w", padx=10, pady=(1, 0))

        lbl_sub = ctk.CTkLabel(card, text=subtitulo, font=ctk.CTkFont(size=10), text_color="#64748B")
        lbl_sub.pack(anchor="w", padx=10, pady=(0, 6))
        return lbl_v, lbl_sub

    def _abrir_webman_navegador(self):
        ip_ps3 = self.ip_entry.get().strip()
        if ip_ps3:
            webbrowser.open(f"http://{ip_ps3}")

    # =========================================================================
    # PESTAÑA 1: COLA DE DESCARGAS CON DRAG & DROP Y CONFIGURACIÓN FTP
    # =========================================================================
    def _construir_tab_cola(self):
        input_frame = ctk.CTkFrame(self.tab_queue, corner_radius=8, fg_color=THEME["bg_card"])
        input_frame.pack(fill="x", padx=8, pady=(4, 6))

        lbl_in = ctk.CTkFrame(input_frame, fg_color="transparent")
        lbl_in.pack(fill="x", padx=12, pady=(6, 2))

        ctk.CTkLabel(
            lbl_in, text="1. Añadir enlaces MediaFire / Directos o archivos .PKG / .ISO locales de tu PC:",
            font=ctk.CTkFont(size=12, weight="bold")
        ).pack(side="left")

        self.clear_done_btn = ctk.CTkButton(
            lbl_in, text="🧹 Limpiar Completados", height=24, width=140,
            fg_color="#334155", hover_color="#475569",
            font=ctk.CTkFont(size=11), command=self.limpiar_completados
        )
        self.clear_done_btn.pack(side="right", padx=(6, 0))

        self.add_local_pkg_btn = ctk.CTkButton(
            lbl_in, text="📂 Añadir PKG / ISO Local", height=24, width=160,
            fg_color=THEME["accent_purple"], hover_color=THEME["accent_purple_hover"],
            font=ctk.CTkFont(size=11, weight="bold"), command=self.agregar_pkg_local_pc
        )
        self.add_local_pkg_btn.pack(side="right", padx=6)

        self.infinite_retry_chk = ctk.CTkCheckBox(
            lbl_in, text="♾️ Reconexión Automática Sin Cortes (Refrescar Token)",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=THEME["accent_green"]
        )
        self.infinite_retry_chk.select()
        self.infinite_retry_chk.pack(side="right", padx=10)

        in_row = ctk.CTkFrame(input_frame, fg_color="transparent")
        in_row.pack(fill="x", padx=12, pady=(2, 8))

        self.new_urls_box = ctk.CTkTextbox(
            in_row, height=44, font=ctk.CTkFont(family="Consolas", size=11),
            corner_radius=6, fg_color=THEME["bg_input"], border_width=1, border_color=THEME["border"]
        )
        self.new_urls_box.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.add_queue_btn = ctk.CTkButton(
            in_row, text="➕ Añadir a\nla Cola", width=115, height=44,
            fg_color=THEME["accent_green"], hover_color=THEME["accent_green_hover"],
            font=ctk.CTkFont(size=12, weight="bold"), command=self.agregar_links_desde_input
        )
        self.add_queue_btn.pack(side="right")

        queue_container = ctk.CTkFrame(self.tab_queue, corner_radius=8, fg_color=THEME["bg_card"])
        queue_container.pack(fill="both", expand=True, padx=8, pady=4)

        q_header = ctk.CTkFrame(queue_container, fg_color="transparent")
        q_header.pack(fill="x", padx=12, pady=(6, 2))

        ctk.CTkLabel(
            q_header,
            text="2. Cola Interactiva (Arrastra desde '⠿' hacia arriba/abajo o usa ⏫/▲/▼ para cambiar prioridad):",
            font=ctk.CTkFont(size=12, weight="bold")
        ).pack(side="left")

        self.queue_badge = ctk.CTkLabel(
            q_header, text="Total: 0 | Completados: 0",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=THEME["accent_amber"]
        )
        self.queue_badge.pack(side="right")

        self.queue_scroll = ctk.CTkScrollableFrame(
            queue_container, height=115, corner_radius=6, fg_color=THEME["bg_input"]
        )
        self.queue_scroll.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        ftp_frame = ctk.CTkFrame(self.tab_queue, corner_radius=8, fg_color=THEME["bg_card"])
        ftp_frame.pack(fill="x", padx=8, pady=4)
        ftp_frame.grid_columnconfigure(4, weight=1)

        self.ftp_check = ctk.CTkCheckBox(
            ftp_frame, text="Subir automáticamente por FTP a la PS3 (Modo Binario Optimizado TCP_NODELAY)",
            font=ctk.CTkFont(size=12, weight="bold")
        )
        self.ftp_check.select()
        self.ftp_check.grid(row=0, column=0, columnspan=4, padx=12, pady=(8, 6), sticky="w")

        self.test_ftp_btn = ctk.CTkButton(
            ftp_frame, text="🔍 Probar FTP & Analizar PS3", height=26, width=180,
            fg_color=THEME["accent_purple"], hover_color=THEME["accent_purple_hover"],
            font=ctk.CTkFont(size=11, weight="bold"), command=self.probar_conexion_ftp_async
        )
        self.test_ftp_btn.grid(row=0, column=4, padx=12, pady=(8, 6), sticky="e")

        ctk.CTkLabel(ftp_frame, text="IP PS3:", font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, padx=(12, 4), pady=(0, 6), sticky="w"
        )
        self.ip_entry = ctk.CTkEntry(ftp_frame, width=130, height=28)
        self.ip_entry.insert(0, "192.168.0.6")
        self.ip_entry.grid(row=1, column=1, padx=4, pady=(0, 6), sticky="w")

        self.find_ip_btn = ctk.CTkButton(
            ftp_frame, text="📡 Buscar IP", width=95, height=28,
            fg_color="#1E293B", hover_color="#334155", border_width=1, border_color="#38BDF8",
            text_color="#38BDF8", font=ctk.CTkFont(size=11, weight="bold"),
            command=self.escanear_ip_ps3_en_red_async
        )
        self.find_ip_btn.grid(row=1, column=2, padx=(2, 8), pady=(0, 6), sticky="w")

        ctk.CTkLabel(ftp_frame, text="Carpeta Destino:", font=ctk.CTkFont(size=12)).grid(
            row=1, column=3, padx=(4, 5), pady=(0, 6), sticky="w"
        )
        self.path_entry = ctk.CTkEntry(ftp_frame, height=28)
        self.path_entry.insert(0, "/dev_hdd0/packages")
        self.path_entry.grid(row=1, column=4, padx=(5, 12), pady=(0, 6), sticky="ew")

        opts_row = ctk.CTkFrame(ftp_frame, fg_color="transparent")
        opts_row.grid(row=2, column=0, columnspan=5, padx=12, pady=(2, 8), sticky="ew")

        self.auto_install_check = ctk.CTkCheckBox(
            opts_row, text="💿 Auto-Instalar PKG (webMAN /install.ps3)",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=THEME["accent_green"]
        )
        self.auto_install_check.select()
        self.auto_install_check.pack(side="left", padx=(0, 14))

        self.notify_ps3_check = ctk.CTkCheckBox(opts_row, text="🔔 Popup TV", font=ctk.CTkFont(size=11))
        self.notify_ps3_check.select()
        self.notify_ps3_check.pack(side="left", padx=(0, 14))

        self.pasv_check = ctk.CTkCheckBox(opts_row, text="PASV", font=ctk.CTkFont(size=11))
        self.pasv_check.select()
        self.pasv_check.pack(side="left", padx=(0, 14))

        self.debug_ftp_check = ctk.CTkCheckBox(
            opts_row, text="Debug FTP", font=ctk.CTkFont(size=11, weight="bold"), text_color=THEME["accent_amber"]
        )
        self.debug_ftp_check.select()
        self.debug_ftp_check.pack(side="left", padx=(0, 14))

        self.delete_after_ftp = ctk.CTkCheckBox(
            opts_row, text="Borrar PKG local (PC) al subir", font=ctk.CTkFont(size=11)
        )
        self.delete_after_ftp.pack(side="left")

        btn_frame = ctk.CTkFrame(self.tab_queue, fg_color="transparent")
        btn_frame.pack(fill="x", padx=8, pady=(4, 2))

        self.start_btn = ctk.CTkButton(
            btn_frame, text="▶ Iniciar / Continuar Cola Automática", height=34,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=13, weight="bold"), command=self.iniciar_proceso
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.skip_current_btn = ctk.CTkButton(
            btn_frame, text="⏭️ Saltar Ítem Actual", height=34, width=175,
            fg_color="#D97706", hover_color="#B45309", state="disabled",
            font=ctk.CTkFont(size=12, weight="bold"), command=self.saltar_item_en_curso
        )
        self.skip_current_btn.pack(side="left", padx=4)

        self.cancel_btn = ctk.CTkButton(
            btn_frame, text="⏸ Pausar y Guardar Estado", height=34,
            fg_color="#DC2626", hover_color="#B91C1C", state="disabled",
            font=ctk.CTkFont(size=13, weight="bold"), command=self.cancelar_proceso
        )
        self.cancel_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

    # =========================================================================
    # ESCÁNER DE IP PS3 EN RED LOCAL (DESCUBRIMIENTO AUTOMÁTICO)
    # =========================================================================
    def escanear_ip_ps3_en_red_async(self):
        self.find_ip_btn.configure(state="disabled", text="⏳ Buscando...")

        def _scan_lan():
            ip_base = None
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                local_ip = s.getsockname()[0]
                s.close()
                partes = local_ip.split(".")
                if len(partes) == 4:
                    ip_base = ".".join(partes[:3])
            except Exception:
                ip_actual = self.ip_entry.get().strip()
                partes = ip_actual.split(".")
                if len(partes) == 4:
                    ip_base = ".".join(partes[:3])

            if not ip_base:
                ip_base = "192.168.0"

            self.log(f"📡 Escaneando subred {ip_base}.1 - {ip_base}.254 en busca de PS3 (webMAN / FTP)...")

            def _probar_host(host_ip):
                try:
                    r = requests.get(f"http://{host_ip}/cpursx.ps3", timeout=0.65)
                    if r.status_code == 200 and ("RSX" in r.text.upper() or "CPU" in r.text.upper() or "WEBMAN" in r.text.upper()):
                        return host_ip
                except Exception:
                    pass
                return None

            hallada = None
            with ThreadPoolExecutor(max_workers=45) as ex:
                futuros = {ex.submit(_probar_host, f"{ip_base}.{i}"): i for i in range(2, 255)}
                for fut in as_completed(futuros):
                    res = fut.result()
                    if res:
                        hallada = res
                        break

            def _fin():
                self.find_ip_btn.configure(state="normal", text="📡 Buscar IP")
                if hallada:
                    self.ip_entry.delete(0, "end")
                    self.ip_entry.insert(0, hallada)
                    self._guardar_estado()
                    self.log(f"✅ ¡Consola PS3 con webMAN MOD detectada automáticamente en {hallada}!")
                    threading.Thread(target=self._consultar_telemetria_una_vez, kwargs={"forzar_ftp": True}, daemon=True).start()
                else:
                    self.log("⚠️ No se detectó ninguna PS3 con webMAN activo en la subred actual.")

            self.after(0, _fin)

        threading.Thread(target=_scan_lan, daemon=True).start()

    # =========================================================================
    # DRAG & DROP Y REORDENAMIENTO DE PRIORIDAD EN TIEMPO REAL
    # =========================================================================
    def _crear_fila_visual_cola(self, url):
        info = self.items_data.get(url, {})
        stage = info.get("stage", "pendiente")
        texto_badge, color_badge = STAGE_STYLES.get(stage, ("⏳ En Cola", "#64748B"))
        nombre = info.get("filename", url)
        idx_pos = self.queue_order.index(url) + 1 if url in self.queue_order else 1

        row_frame = ctk.CTkFrame(
            self.queue_scroll, corner_radius=6, fg_color=THEME["bg_card"],
            height=36, border_width=1, border_color="#222836"
        )
        row_frame.pack(fill="x", pady=2, padx=2)

        drag_lbl = ctk.CTkLabel(
            row_frame, text=f"⠿ #{idx_pos}", width=48, anchor="w",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color="#94A3B8", cursor="fleur"
        )
        drag_lbl.pack(side="left", padx=(8, 4), pady=4)

        badge_lbl = ctk.CTkLabel(
            row_frame, text=texto_badge, width=148, anchor="w",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=color_badge, cursor="fleur"
        )
        badge_lbl.pack(side="left", padx=(2, 6), pady=4)

        name_lbl = ctk.CTkLabel(
            row_frame, text=nombre, anchor="w",
            font=ctk.CTkFont(family="Consolas", size=11), text_color="#E2E8F0", cursor="fleur"
        )
        name_lbl.pack(side="left", fill="x", expand=True, padx=4)

        for w_drag in (row_frame, drag_lbl, badge_lbl, name_lbl):
            w_drag.bind("<ButtonPress-1>", lambda e, u=url: self._iniciar_drag_fila(e, u))
            w_drag.bind("<B1-Motion>", lambda e, u=url: self._mover_drag_fila(e, u))
            w_drag.bind("<ButtonRelease-1>", lambda e, u=url: self._soltar_drag_fila(e, u))

        del_btn = ctk.CTkButton(
            row_frame, text="✖", width=26, height=22,
            fg_color="#334155", hover_color="#DC2626",
            font=ctk.CTkFont(size=11, weight="bold"), command=lambda u=url: self.eliminar_item_cola(u)
        )
        del_btn.pack(side="right", padx=(2, 6), pady=3)

        retry_btn = ctk.CTkButton(
            row_frame, text="🔄", width=26, height=22,
            fg_color="#1E293B", hover_color=THEME["accent_green"],
            font=ctk.CTkFont(size=11), command=lambda u=url: self.reactivar_item_cola(u)
        )
        retry_btn.pack(side="right", padx=2, pady=3)

        down_btn = ctk.CTkButton(
            row_frame, text="▼", width=24, height=22,
            fg_color="#1E293B", hover_color=THEME["accent_blue"],
            font=ctk.CTkFont(size=10, weight="bold"), command=lambda u=url: self.mover_item_relativo(u, 1)
        )
        down_btn.pack(side="right", padx=1, pady=3)

        up_btn = ctk.CTkButton(
            row_frame, text="▲", width=24, height=22,
            fg_color="#1E293B", hover_color=THEME["accent_blue"],
            font=ctk.CTkFont(size=10, weight="bold"), command=lambda u=url: self.mover_item_relativo(u, -1)
        )
        up_btn.pack(side="right", padx=1, pady=3)

        top_btn = ctk.CTkButton(
            row_frame, text="⏫", width=28, height=22,
            fg_color="#1E293B", hover_color=THEME["accent_amber"],
            font=ctk.CTkFont(size=10, weight="bold"), command=lambda u=url: self.priorizar_item_siguiente(u)
        )
        top_btn.pack(side="right", padx=(4, 2), pady=3)

        self.queue_ui_rows[url] = {
            "frame": row_frame,
            "drag_lbl": drag_lbl,
            "badge": badge_lbl,
            "name": name_lbl,
        }
        self._actualizar_fila_visual(url)

    def _iniciar_drag_fila(self, event, url):
        if url not in self.queue_ui_rows or len(self.queue_order) < 2:
            return
        self._dragging_url = url
        frame = self.queue_ui_rows[url]["frame"]
        frame.configure(border_color=THEME["accent_blue"], border_width=2, fg_color=THEME["bg_card_drag"])

    def _mover_drag_fila(self, event, url):
        if self._dragging_url != url:
            return

        y_cursor = event.y_root
        with self.queue_lock:
            if url not in self.queue_order:
                return
            idx_actual = self.queue_order.index(url)
            nuevo_idx = idx_actual

            for i, otra_url in enumerate(self.queue_order):
                w_info = self.queue_ui_rows.get(otra_url)
                if not w_info or not w_info["frame"].winfo_exists():
                    continue
                f_otro = w_info["frame"]
                centro_y = f_otro.winfo_rooty() + (f_otro.winfo_height() // 2)
                if i < idx_actual and y_cursor < centro_y:
                    nuevo_idx = i
                    break
                elif i > idx_actual and y_cursor > centro_y:
                    nuevo_idx = i

            if nuevo_idx != idx_actual:
                item = self.queue_order.pop(idx_actual)
                self.queue_order.insert(nuevo_idx, item)
                self._reempacar_filas_cola_en_orden()

    def _soltar_drag_fila(self, event, url):
        if self._dragging_url != url:
            return
        self._dragging_url = None
        if url in self.queue_ui_rows and self.queue_ui_rows[url]["frame"].winfo_exists():
            es_activo = (url == self.current_processing_url and self.is_running)
            self.queue_ui_rows[url]["frame"].configure(
                border_color=THEME["accent_blue"] if es_activo else "#222836",
                border_width=2 if es_activo else 1,
                fg_color=THEME["bg_card"]
            )
        self._reempacar_filas_cola_en_orden()
        self._guardar_estado()

        if url in self.queue_order:
            pos = self.queue_order.index(url) + 1
            nombre = self.items_data.get(url, {}).get("filename", url)
            self.log(f"🔀 Prioridad actualizada: '{nombre}' movido a la posición #{pos} de la cola.")

    def _reempacar_filas_cola_en_orden(self):
        for idx, u in enumerate(self.queue_order, 1):
            w = self.queue_ui_rows.get(u)
            if w and w["frame"].winfo_exists():
                w["frame"].pack_forget()
                w["frame"].pack(fill="x", pady=2, padx=2)
                w["drag_lbl"].configure(text=f"⠿ #{idx}")

    def mover_item_relativo(self, url, delta):
        with self.queue_lock:
            if url not in self.queue_order:
                return
            idx = self.queue_order.index(url)
            nuevo_idx = max(0, min(len(self.queue_order) - 1, idx + delta))
            if nuevo_idx == idx:
                return
            self.queue_order.pop(idx)
            self.queue_order.insert(nuevo_idx, url)
            self._reempacar_filas_cola_en_orden()

        self._guardar_estado()
        nombre = self.items_data.get(url, {}).get("filename", url)
        self.log(f"🔀 '{nombre}' movido a la posición #{nuevo_idx + 1}.")

    def priorizar_item_siguiente(self, url):
        with self.queue_lock:
            if url not in self.queue_order:
                return
            idx_actual = self.queue_order.index(url)
            destino = 0
            if self.is_running and self.current_processing_url in self.queue_order:
                idx_en_curso = self.queue_order.index(self.current_processing_url)
                if self.current_processing_url == url:
                    return
                destino = idx_en_curso + 1

            self.queue_order.pop(idx_actual)
            if destino > len(self.queue_order):
                destino = len(self.queue_order)
            self.queue_order.insert(destino, url)
            if self.items_data.get(url, {}).get("stage") in ("error", "pausado_item"):
                self.items_data[url]["stage"] = "pendiente"
            self._reempacar_filas_cola_en_orden()

        self._actualizar_fila_visual(url)
        self._guardar_estado()
        nombre = self.items_data.get(url, {}).get("filename", url)
        self.log(f"⏫ ¡Prioridad máxima! '{nombre}' será el próximo archivo en procesarse (#{destino + 1}).")

    def reactivar_item_cola(self, url):
        with self.queue_lock:
            if url not in self.items_data:
                return
            if self.is_running and url == self.current_processing_url:
                return
            info = self.items_data[url]
            if info.get("is_local_file") and os.path.exists(info.get("local_path", "")):
                info["stage"] = "descargado"
            else:
                info["stage"] = "pendiente"
        self._actualizar_fila_visual(url)
        self._guardar_estado()
        self.log(f"🔄 Ítem '{self.items_data[url].get('filename', url)}' marcado como pendiente para procesar.")

    def saltar_item_en_curso(self):
        if self.is_running and self.current_processing_url:
            self.skip_current_requested = True
            nombre = self.items_data.get(self.current_processing_url, {}).get("filename", "actual")
            self.log(f"⏭️ Saltando '{nombre}' (se conserva el avance local) para pasar al siguiente en la cola...")

    def agregar_pkg_local_pc(self):
        rutas = filedialog.askopenfilenames(
            title="Seleccionar archivo(s) .PKG o .ISO desde tu PC para encolar hacia la PS3",
            filetypes=[("Archivos PS3 (PKG / ISO)", "*.pkg *.PKG *.iso *.ISO"), ("Todos los archivos", "*.*")]
        )
        if not rutas:
            return

        agregados = 0
        with self.queue_lock:
            for r in rutas:
                ruta_abs = os.path.abspath(r)
                key_local = f"local://{ruta_abs}"
                tam = os.path.getsize(ruta_abs) if os.path.exists(ruta_abs) else 0
                nombre = os.path.basename(ruta_abs)

                if key_local not in self.queue_order:
                    self.queue_order.append(key_local)
                    self.items_data[key_local] = {
                        "filename": nombre,
                        "stage": "descargado",
                        "total_bytes": tam,
                        "downloaded_bytes": tam,
                        "ftp_uploaded_bytes": 0,
                        "is_local_file": True,
                        "local_path": ruta_abs,
                    }
                    self._crear_fila_visual_cola(key_local)
                    agregados += 1
                else:
                    self.items_data[key_local]["stage"] = "descargado"
                    self._actualizar_fila_visual(key_local)
                    agregados += 1

        self._actualizar_contador_cola()
        self._guardar_estado()
        if agregados > 0:
            self.log(f"📂 Se añadieron {agregados} archivo(s) locales de tu PC a la cola.")

    # =========================================================================
    # PESTAÑA 2: VISOR DE PKG Y LIBERADOR DE ESPACIO
    # =========================================================================
    def _construir_tab_gestor_pkg(self):
        summary_banner = ctk.CTkFrame(
            self.tab_pkgs, corner_radius=8, fg_color=THEME["bg_card"],
            border_width=1, border_color="#2D3748"
        )
        summary_banner.pack(fill="x", padx=8, pady=(6, 4))

        left_sum = ctk.CTkFrame(summary_banner, fg_color="transparent")
        left_sum.pack(side="left", padx=12, pady=8)

        self.pkg_summary_title = ctk.CTkLabel(
            left_sum, text="📦 Instaladores PKG almacenados en PS3: 0 archivos (0.00 GB)",
            font=ctk.CTkFont(size=13, weight="bold"), text_color="#F8FAFC"
        )
        self.pkg_summary_title.pack(anchor="w")

        self.pkg_summary_sub = ctk.CTkLabel(
            left_sum,
            text="💡 Los archivos .PKG ya instalados pueden eliminarse sin afectar tus juegos para recuperar gigabytes en /dev_hdd0.",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        )
        self.pkg_summary_sub.pack(anchor="w")

        right_sum = ctk.CTkFrame(summary_banner, fg_color="transparent")
        right_sum.pack(side="right", padx=12, pady=8)

        self.pkg_folder_selector = ctk.CTkComboBox(
            right_sum, width=215, height=30,
            values=[
                "Todas las rutas PKG (Auto)",
                "/dev_hdd0/packages",
                "/dev_hdd0/PKG",
                "/dev_hdd0/tmp/downloader"
            ]
        )
        self.pkg_folder_selector.set("Todas las rutas PKG (Auto)")
        self.pkg_folder_selector.pack(side="left", padx=(0, 8))

        self.refresh_pkg_btn = ctk.CTkButton(
            right_sum, text="🔍 Escanear PKGs en PS3", height=30, width=165,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=12, weight="bold"), command=self.escanear_pkgs_remotos_async
        )
        self.refresh_pkg_btn.pack(side="left")

        action_bar = ctk.CTkFrame(self.tab_pkgs, corner_radius=8, fg_color="#141822")
        action_bar.pack(fill="x", padx=8, pady=4)

        self.select_all_pkg_var = ctk.IntVar(value=0)
        self.select_all_chk = ctk.CTkCheckBox(
            action_bar, text="Seleccionar Todos", variable=self.select_all_pkg_var,
            font=ctk.CTkFont(size=11, weight="bold"), command=self._toggle_seleccionar_todos_pkgs
        )
        self.select_all_chk.pack(side="left", padx=12, pady=6)

        self.pkg_search_entry = ctk.CTkEntry(
            action_bar, placeholder_text="🔎 Filtrar PKG por nombre...", width=210, height=26
        )
        self.pkg_search_entry.pack(side="left", padx=6, pady=6)
        self.pkg_search_entry.bind("<KeyRelease>", lambda e: self._renderizar_lista_pkgs_filtrada())

        self.pkg_sort_combo = ctk.CTkComboBox(
            action_bar, width=165, height=26,
            values=["Mayor Tamaño Primero", "Menor Tamaño Primero", "Nombre (A-Z)"],
            command=lambda _: self._renderizar_lista_pkgs_filtrada()
        )
        self.pkg_sort_combo.set("Mayor Tamaño Primero")
        self.pkg_sort_combo.pack(side="left", padx=6, pady=6)

        self.purge_all_btn = ctk.CTkButton(
            action_bar, text="🔥 Purgar TODOS los PKGs", height=28, width=165,
            fg_color="#991B1B", hover_color="#7F1D1D",
            font=ctk.CTkFont(size=11, weight="bold"), command=self.purgar_todos_los_pkgs_async
        )
        self.purge_all_btn.pack(side="right", padx=(6, 12), pady=6)

        self.delete_selected_btn = ctk.CTkButton(
            action_bar, text="🗑️ Borrar Seleccionados (0.0 MB)", height=28, width=205,
            fg_color=THEME["accent_red"], hover_color="#DC2626",
            font=ctk.CTkFont(size=11, weight="bold"), command=self.eliminar_pkgs_seleccionados_async
        )
        self.delete_selected_btn.pack(side="right", padx=4, pady=6)

        self.remote_pkg_scroll = ctk.CTkScrollableFrame(
            self.tab_pkgs, corner_radius=8, fg_color=THEME["bg_input"]
        )
        self.remote_pkg_scroll.pack(fill="both", expand=True, padx=8, pady=(2, 6))

        ctk.CTkLabel(
            self.remote_pkg_scroll,
            text="Haz clic en '🔍 Escanear PKGs en PS3' para auditar el espacio ocupado por paquetes .PKG.",
            text_color="#64748B", font=ctk.CTkFont(size=12)
        ).pack(pady=40)

    def escanear_pkgs_remotos_async(self):
        ip_ps3 = self.ip_entry.get().strip()
        seleccion = self.pkg_folder_selector.get()
        if seleccion == "Todas las rutas PKG (Auto)":
            rutas_a_escanear = ["/dev_hdd0/packages", "/dev_hdd0/PKG", "/dev_hdd0/tmp/downloader"]
            ruta_custom = self.path_entry.get().strip()
            if ruta_custom and ruta_custom not in rutas_a_escanear:
                rutas_a_escanear.insert(0, ruta_custom)
        else:
            rutas_a_escanear = [seleccion]

        self.refresh_pkg_btn.configure(state="disabled", text="⏳ Escaneando...")

        def _scan():
            encontrados = []
            total_bytes_acum = 0

            for ruta in rutas_a_escanear:
                try:
                    ftp = self._crear_conexion_ftp(ip_ps3, ruta, silencioso=True)
                    archivos_dict = self._listar_directorio_ftp_con_tamanos(ftp, ruta)
                    ftp.quit()

                    for nombre, tam_bytes in archivos_dict.items():
                        if nombre in [".", ".."]:
                            continue
                        full_p = ruta.rstrip("/") + "/" + nombre
                        encontrados.append({
                            "name": nombre,
                            "folder": ruta,
                            "full_path": full_p,
                            "size_bytes": tam_bytes,
                            "var_check": ctk.IntVar(value=0)
                        })
                        total_bytes_acum += tam_bytes
                except Exception:
                    pass

            self.remote_pkg_items = encontrados
            self.telemetry_data["pkgs_remote_count"] = len(encontrados)
            self.telemetry_data["pkgs_remote_gb"] = total_bytes_acum / (1024 ** 3)

            self.log(
                f"🧹 [VISOR-PKG] {len(encontrados)} archivo(s) detectados "
                f"({self.telemetry_data['pkgs_remote_gb']:.2f} GB recuperables)."
            )

            def _post_scan():
                self.refresh_pkg_btn.configure(state="normal", text="🔍 Escanear PKGs en PS3")
                self.select_all_pkg_var.set(0)
                self._renderizar_lista_pkgs_filtrada()
                self._refrescar_ui_telemetria()

            self.after(0, _post_scan)

        threading.Thread(target=_scan, daemon=True).start()

    def _renderizar_lista_pkgs_filtrada(self):
        for child in self.remote_pkg_scroll.winfo_children():
            child.destroy()

        filtro = self.pkg_search_entry.get().strip().lower()
        orden = self.pkg_sort_combo.get()

        items = [
            it for it in self.remote_pkg_items
            if not filtro or filtro in it["name"].lower() or filtro in it["folder"].lower()
        ]

        if orden == "Mayor Tamaño Primero":
            items.sort(key=lambda x: x["size_bytes"], reverse=True)
        elif orden == "Menor Tamaño Primero":
            items.sort(key=lambda x: x["size_bytes"])
        else:
            items.sort(key=lambda x: x["name"].lower())

        total_bytes = sum(i["size_bytes"] for i in self.remote_pkg_items)
        total_gb = total_bytes / (1024 ** 3)
        hdd_free = self.telemetry_data.get("hdd_free_gb") or 0.0

        self.pkg_summary_title.configure(
            text=(
                f"📦 Instaladores en PS3: {len(self.remote_pkg_items)} archivo(s)  •  "
                f"Ocupando: {total_gb:.2f} GB  •  "
                f"Espacio tras limpiar todo: ~{hdd_free + total_gb:.1f} GB Libres"
            )
        )

        if not items:
            ctk.CTkLabel(
                self.remote_pkg_scroll,
                text="✨ No se encontraron archivos .PKG en las rutas seleccionadas (o el filtro no coincide).",
                text_color="#94A3B8", font=ctk.CTkFont(size=12)
            ).pack(pady=35)
            self._actualizar_boton_borrado_seleccionados()
            return

        ip_ps3 = self.ip_entry.get().strip()
        max_bytes = max((i["size_bytes"] for i in items), default=1) or 1

        for item in items:
            nombre = item["name"]
            carpeta = item["folder"]
            tam_bytes = item["size_bytes"]
            tam_mb = tam_bytes / (1024 * 1024)
            tam_str = f"{tam_bytes / (1024**3):.2f} GB" if tam_mb >= 1024 else f"{tam_mb:.1f} MB"

            row = ctk.CTkFrame(
                self.remote_pkg_scroll, corner_radius=6, fg_color=THEME["bg_card"],
                border_width=1, border_color="#222836"
            )
            row.pack(fill="x", padx=4, pady=3)

            chk = ctk.CTkCheckBox(
                row, text="", variable=item["var_check"], width=24,
                command=self._actualizar_boton_borrado_seleccionados
            )
            chk.pack(side="left", padx=(10, 4), pady=8)

            info_col = ctk.CTkFrame(row, fg_color="transparent")
            info_col.pack(side="left", fill="x", expand=True, padx=4, pady=4)

            ctk.CTkLabel(
                info_col, text=f"📦 {nombre}",
                font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
                text_color="#F1F5F9", anchor="w"
            ).pack(fill="x")

            sub_row = ctk.CTkFrame(info_col, fg_color="transparent")
            sub_row.pack(fill="x")

            ctk.CTkLabel(
                sub_row, text=f"📂 {carpeta}", font=ctk.CTkFont(size=10), text_color="#64748B"
            ).pack(side="left", padx=(0, 10))

            peso_bar = ctk.CTkProgressBar(sub_row, width=120, height=6, progress_color="#F59E0B")
            peso_bar.pack(side="left", pady=4)
            peso_bar.set(min(max(tam_bytes / max_bytes, 0.05), 1.0))

            ctk.CTkLabel(
                row, text=tam_str, font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#38BDF8", width=90
            ).pack(side="left", padx=8)

            ctk.CTkButton(
                row, text="💿 Instalar", width=86, height=26,
                fg_color=THEME["accent_green"], hover_color=THEME["accent_green_hover"],
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda r=carpeta, fn=nombre: threading.Thread(
                    target=self._instalar_y_monitorear_pkg_ps3, args=(ip_ps3, r, fn), daemon=True
                ).start()
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                row, text="🗑️ Liberar", width=82, height=26,
                fg_color=THEME["accent_red"], hover_color="#DC2626",
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda it=item: self._eliminar_lista_items_pkg([it])
            ).pack(side="left", padx=(3, 10))

        self._actualizar_boton_borrado_seleccionados()

    def _toggle_seleccionar_todos_pkgs(self):
        estado = self.select_all_pkg_var.get()
        for it in self.remote_pkg_items:
            it["var_check"].set(estado)
        self._actualizar_boton_borrado_seleccionados()

    def _actualizar_boton_borrado_seleccionados(self):
        seleccionados = [it for it in self.remote_pkg_items if it["var_check"].get() == 1]
        bytes_sel = sum(it["size_bytes"] for it in seleccionados)
        mb_sel = bytes_sel / (1024 * 1024)
        txt_peso = f"{bytes_sel / (1024**3):.2f} GB" if mb_sel >= 1024 else f"{mb_sel:.1f} MB"
        self.delete_selected_btn.configure(
            text=f"🗑️ Borrar Seleccionados ({len(seleccionados)} • {txt_peso})"
        )

    def eliminar_pkgs_seleccionados_async(self):
        seleccionados = [it for it in self.remote_pkg_items if it["var_check"].get() == 1]
        if not seleccionados:
            self.log("⚠️ Selecciona al menos un archivo .PKG con las casillas para liberar espacio.")
            return
        self._eliminar_lista_items_pkg(seleccionados)

    def purgar_todos_los_pkgs_async(self):
        if not self.remote_pkg_items:
            self.log("⚠️ No hay archivos .PKG listados para purgar.")
            return
        self._eliminar_lista_items_pkg(list(self.remote_pkg_items))

    def _eliminar_lista_items_pkg(self, lista_items):
        ip_ps3 = self.ip_entry.get().strip()
        self.delete_selected_btn.configure(state="disabled")
        self.purge_all_btn.configure(state="disabled")

        def _batch_del():
            liberados_bytes = 0
            borrados_ok = 0
            por_carpeta = {}
            for it in lista_items:
                por_carpeta.setdefault(it["folder"], []).append(it)

            for carpeta, items_carpeta in por_carpeta.items():
                try:
                    ftp = self._crear_conexion_ftp(ip_ps3, carpeta, silencioso=True)
                    for it in items_carpeta:
                        try:
                            ftp.delete(it["name"])
                            liberados_bytes += it["size_bytes"]
                            borrados_ok += 1
                            self.log(f"🗑️ Eliminado: {it['full_path']} ({it['size_bytes']/(1024*1024):.1f} MB)")
                        except Exception as e_del:
                            self.log(f"❌ No se pudo borrar '{it['name']}': {e_del}")
                    ftp.quit()
                except Exception as e_conn:
                    self.log(f"❌ Error conectando a {carpeta}: {e_conn}")

            gb_lib = liberados_bytes / (1024 ** 3)
            mb_lib = liberados_bytes / (1024 * 1024)
            txt_lib = f"{gb_lib:.2f} GB" if mb_lib >= 1024 else f"{mb_lib:.1f} MB"
            self.log(f"🎉 [LIMPIEZA COMPLETA] Se eliminaron {borrados_ok} paquete(s). Espacio liberado: {txt_lib}")

            if self.notify_ps3_check.get() == 1 and borrados_ok > 0:
                try:
                    requests.get(
                        f"http://{ip_ps3}/popup.ps3/{quote(f'Espacio liberado: {txt_lib} ({borrados_ok} PKGs)')}&snd=1",
                        timeout=3
                    )
                except Exception:
                    pass

            self._consultar_telemetria_una_vez()
            self.after(0, lambda: (
                self.delete_selected_btn.configure(state="normal"),
                self.purge_all_btn.configure(state="normal"),
                self.escanear_pkgs_remotos_async()
            ))

        threading.Thread(target=_batch_del, daemon=True).start()

    # =========================================================================
    # PESTAÑA 3: BIBLIOTECA PS3 CON LECTOR BINARIO PARAM.SFO, ICON0 & RAP
    # =========================================================================
    def _construir_tab_juegos_instalados(self):
        top_bar = ctk.CTkFrame(
            self.tab_games, corner_radius=8, fg_color=THEME["bg_card"],
            border_width=1, border_color="#2D3748"
        )
        top_bar.pack(fill="x", padx=8, pady=(6, 4))

        left_box = ctk.CTkFrame(top_bar, fg_color="transparent")
        left_box.pack(side="left", padx=12, pady=8)

        self.games_summary_lbl = ctk.CTkLabel(
            left_box, text="🎮 Biblioteca en PS3: -- Juegos instalados (Lectura PARAM.SFO + ICON0.PNG)",
            font=ctk.CTkFont(size=13, weight="bold"), text_color="#F8FAFC"
        )
        self.games_summary_lbl.pack(anchor="w")

        ctk.CTkLabel(
            left_box,
            text="Extrae TITLE, versión y carátula por FTP. Permite montar ISOs o lanzar juegos directamente con /play.ps3.",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        ).pack(anchor="w")

        right_controls = ctk.CTkFrame(top_bar, fg_color="transparent")
        right_controls.pack(side="right", padx=12, pady=8)

        self.download_icons_chk = ctk.CTkCheckBox(
            right_controls, text="🖼️ Bajar Carátulas (ICON0.PNG)", font=ctk.CTkFont(size=11, weight="bold")
        )
        self.download_icons_chk.select()
        self.download_icons_chk.pack(side="left", padx=(0, 10))

        self.upload_rap_btn = ctk.CTkButton(
            right_controls, text="🔑 Subir Licencias .RAP/.EDAT", height=32, width=175,
            fg_color="#0EA5E9", hover_color="#0284C7",
            font=ctk.CTkFont(size=11, weight="bold"), command=self.subir_licencias_rap_exdata_async
        )
        self.upload_rap_btn.pack(side="left", padx=(0, 8))

        self.scan_games_btn = ctk.CTkButton(
            right_controls, text="🔎 Escanear PARAM.SFO en PS3", height=32, width=195,
            fg_color=THEME["accent_purple"], hover_color=THEME["accent_purple_hover"],
            font=ctk.CTkFont(size=12, weight="bold"), command=self.escanear_juegos_instalados_async
        )
        self.scan_games_btn.pack(side="left")

        filter_bar = ctk.CTkFrame(self.tab_games, corner_radius=8, fg_color="#141822")
        filter_bar.pack(fill="x", padx=8, pady=2)

        self.game_search_entry = ctk.CTkEntry(
            filter_bar, placeholder_text="🔎 Buscar por título real o Title ID (ej: God of War, BLUS, NPUB, ISO)...",
            width=380, height=26
        )
        self.game_search_entry.pack(side="left", padx=10, pady=6)
        self.game_search_entry.bind("<KeyRelease>", lambda e: self._renderizar_juegos_filtrados())

        self.clear_sfo_cache_btn = ctk.CTkButton(
            filter_bar, text="♻️ Limpiar Caché SFO/Iconos", height=26, width=165,
            fg_color="#334155", hover_color="#475569", font=ctk.CTkFont(size=11),
            command=self._limpiar_cache_sfo_ui
        )
        self.clear_sfo_cache_btn.pack(side="right", padx=10, pady=6)

        self.games_scroll = ctk.CTkScrollableFrame(
            self.tab_games, corner_radius=8, fg_color=THEME["bg_input"]
        )
        self.games_scroll.pack(fill="both", expand=True, padx=8, pady=(2, 6))

        ctk.CTkLabel(
            self.games_scroll,
            text="Haz clic en '🔎 Escanear PARAM.SFO en PS3' para decodificar los nombres reales y carátulas de tus juegos.",
            text_color="#64748B", font=ctk.CTkFont(size=12)
        ).pack(pady=40)

    def subir_licencias_rap_exdata_async(self):
        rutas = filedialog.askopenfilenames(
            title="Seleccionar licencia(s) .RAP o .EDAT para /dev_hdd0/exdata",
            filetypes=[("Licencias PS3 (RAP / EDAT)", "*.rap *.RAP *.edat *.EDAT"), ("Todos los archivos", "*.*")]
        )
        if not rutas:
            return
        ip_ps3 = self.ip_entry.get().strip()
        self.upload_rap_btn.configure(state="disabled", text="⏳ Subiendo RAPs...")

        def _up_raps():
            subidos = 0
            try:
                ftp = self._crear_conexion_ftp(ip_ps3, "/dev_hdd0", silencioso=True)
                try:
                    ftp.cwd("/dev_hdd0/exdata")
                except Exception:
                    ftp.mkd("/dev_hdd0/exdata")
                    ftp.cwd("/dev_hdd0/exdata")

                for r in rutas:
                    nombre = os.path.basename(r)
                    with open(r, "rb") as f_rap:
                        ftp.storbinary(f"STOR {nombre}", f_rap)
                    subidos += 1
                    self.log(f"🔑 [EXDATA] Licencia inyectada: /dev_hdd0/exdata/{nombre}")
                ftp.quit()

                if self.notify_ps3_check.get() == 1 and subidos > 0:
                    requests.get(f"http://{ip_ps3}/popup.ps3/{quote(f'{subidos} licencia(s) RAP instaladas en exdata')}&snd=1", timeout=3)
            except Exception as e:
                self.log(f"❌ Error subiendo licencias .RAP a /dev_hdd0/exdata: {e}")
            finally:
                self.after(0, lambda: self.upload_rap_btn.configure(state="normal", text="🔑 Subir Licencias .RAP/.EDAT"))

        threading.Thread(target=_up_raps, daemon=True).start()

    def _limpiar_cache_sfo_ui(self):
        self.sfo_cache = {}
        if os.path.exists(SFO_CACHE_FILE):
            try:
                os.remove(SFO_CACHE_FILE)
            except OSError:
                pass
        self.log("♻️ Caché de PARAM.SFO reiniciado. El próximo escaneo leerá todo directo de la PS3.")

    def escanear_juegos_instalados_async(self):
        ip_ps3 = self.ip_entry.get().strip()
        bajar_iconos = (self.download_icons_chk.get() == 1) and PIL_AVAILABLE
        self.scan_games_btn.configure(state="disabled", text="⏳ Leyendo PARAM.SFO...")

        def _audit():
            juegos_detectados = []
            ids_vistos = set()
            ignore_sys = {"BLES80608", "NPEA00374", "NPXS91337", "WMPROXY01", "PKGLAUNCH", "_INST_"}

            try:
                ftp = self._crear_conexion_ftp(ip_ps3, "/dev_hdd0/game", silencioso=True)
                carpetas = []
                ftp.retrlines("NLST", carpetas.append)

                candidatos = [
                    c.strip() for c in carpetas
                    if re.match(r"^[A-Z]{4}\d{5}$", c.strip().upper()) and c.strip().upper() not in ignore_sys
                ]

                total_c = len(candidatos)
                for idx, tid in enumerate(candidatos, 1):
                    tid_up = tid.upper()
                    full_p = f"/dev_hdd0/game/{tid}"
                    icon_local_path = os.path.join(ICON_CACHE_DIR, f"{tid_up}.png")

                    meta = self.sfo_cache.get(tid_up, {})
                    if not meta.get("title"):
                        self.after(
                            0,
                            lambda i=idx, t=total_c, c=tid_up: self.scan_games_btn.configure(
                                text=f"⏳ SFO ({i}/{t}): {c}"
                            )
                        )
                        buf_sfo = io.BytesIO()
                        try:
                            ftp.retrbinary(f"RETR /dev_hdd0/game/{tid}/PARAM.SFO", buf_sfo.write)
                            parsed = parse_param_sfo_bytes(buf_sfo.getvalue())
                            meta = {
                                "title": parsed.get("TITLE", tid_up),
                                "app_ver": parsed.get("APP_VER") or parsed.get("VERSION") or "1.00",
                                "category": parsed.get("CATEGORY", "HG"),
                                "title_id": parsed.get("TITLE_ID", tid_up),
                            }
                            self.sfo_cache[tid_up] = meta
                        except Exception:
                            meta = {"title": tid_up, "app_ver": "--", "category": "HDD", "title_id": tid_up}

                    if bajar_iconos and not os.path.exists(icon_local_path):
                        buf_ico = io.BytesIO()
                        try:
                            ftp.retrbinary(f"RETR /dev_hdd0/game/{tid}/ICON0.PNG", buf_ico.write)
                            raw_png = buf_ico.getvalue()
                            if len(raw_png) > 64:
                                with open(icon_local_path, "wb") as f_ico:
                                    f_ico.write(raw_png)
                        except Exception:
                            pass

                    cat_map = {
                        "HG": "Juego PSN / HDD0 (HG)",
                        "DG": "Juego de Disco / Update (DG)",
                        "GD": "Game Data / DLC (GD)",
                        "HM": "App / Homebrew (HM)",
                    }
                    cat_desc = cat_map.get(meta.get("category", ""), f"PS3 HDD ({meta.get('category', 'HDD')})")

                    ids_vistos.add(full_p)
                    juegos_detectados.append({
                        "code": tid_up,
                        "title": meta.get("title", tid_up),
                        "version": f"v{meta.get('app_ver', '1.00')}",
                        "type": cat_desc,
                        "path": full_p,
                        "icon_path": icon_local_path if os.path.exists(icon_local_path) else None,
                        "mountable": False
                    })

                rutas_iso = [
                    ("/dev_hdd0/PS3ISO", "PS3ISO", "Imagen PS3 ISO"),
                    ("/dev_hdd0/PS2ISO", "PS2ISO", "Imagen PS2 ISO"),
                    ("/dev_hdd0/PSXISO", "PSXISO", "Imagen PS1 ISO"),
                    ("/dev_hdd0/PSPISO", "PSPISO", "Imagen PSP ISO"),
                ]
                for carpeta_iso, cod_iso, tipo_iso in rutas_iso:
                    try:
                        ftp.cwd(carpeta_iso)
                        archivos_iso = []
                        ftp.retrlines("NLST", archivos_iso.append)
                        for iso_f in archivos_iso:
                            iso_clean = iso_f.strip()
                            if iso_clean in [".", ".."] or not iso_clean.lower().endswith((".iso", ".bin")):
                                continue
                            p_iso = f"{carpeta_iso}/{iso_clean}"
                            if p_iso not in ids_vistos:
                                ids_vistos.add(p_iso)
                                juegos_detectados.append({
                                    "code": cod_iso,
                                    "title": os.path.splitext(iso_clean)[0],
                                    "version": "ISO",
                                    "type": tipo_iso,
                                    "path": p_iso,
                                    "icon_path": None,
                                    "mountable": True
                                })
                    except Exception:
                        pass

                ftp.quit()
                self._guardar_cache_sfo()
            except Exception as e:
                self.log(f"⚠️ Error leyendo juegos por FTP: {e}")

            self.installed_games_list = juegos_detectados
            self.telemetry_data["games_count"] = len(juegos_detectados)
            self.log(
                f"🎮 [PARAM.SFO] Auditoría completa: {len(juegos_detectados)} títulos identificados con nombre real."
            )

            def _finish_ui():
                self.scan_games_btn.configure(state="normal", text="🔎 Escanear PARAM.SFO en PS3")
                self._refrescar_ui_telemetria()
                self._renderizar_juegos_filtrados()

            self.after(0, _finish_ui)

        threading.Thread(target=_audit, daemon=True).start()

    def _renderizar_juegos_filtrados(self):
        for ch in self.games_scroll.winfo_children():
            ch.destroy()
        self.ctk_images_refs.clear()

        filtro = self.game_search_entry.get().strip().lower()
        lista = [
            g for g in self.installed_games_list
            if not filtro or filtro in g["title"].lower() or filtro in g["code"].lower() or filtro in g["type"].lower()
        ]

        self.games_summary_lbl.configure(
            text=f"🎮 Biblioteca detectada en PS3: {len(self.installed_games_list)} Juegos / Títulos instalados"
        )

        if not lista:
            ctk.CTkLabel(
                self.games_scroll,
                text="No hay títulos que coincidan o aún no has presionado '🔎 Escanear PARAM.SFO en PS3'.",
                text_color="#94A3B8"
            ).pack(pady=35)
            return

        for g in lista:
            row = ctk.CTkFrame(
                self.games_scroll, corner_radius=8, fg_color=THEME["bg_card"],
                border_width=1, border_color="#222836"
            )
            row.pack(fill="x", padx=4, pady=3)

            if PIL_AVAILABLE and g.get("icon_path") and os.path.exists(g["icon_path"]):
                try:
                    pil_img = Image.open(g["icon_path"])
                    ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(72, 40))
                    self.ctk_images_refs.append(ctk_img)
                    ico_lbl = ctk.CTkLabel(row, image=ctk_img, text="")
                    ico_lbl.pack(side="left", padx=(10, 6), pady=6)
                except Exception:
                    ctk.CTkLabel(row, text="🎮", font=ctk.CTkFont(size=20), width=72).pack(side="left", padx=(10, 6))
            else:
                ctk.CTkLabel(row, text="💿" if g["mountable"] else "🎮", font=ctk.CTkFont(size=20), width=52).pack(
                    side="left", padx=(10, 6), pady=6
                )

            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True, padx=4, pady=5)

            ctk.CTkLabel(
                text_col, text=g["title"], anchor="w",
                font=ctk.CTkFont(size=13, weight="bold"), text_color="#F8FAFC"
            ).pack(fill="x")

            meta_line = f"🆔 {g['code']}   •   🏷️ {g['version']}   •   📂 {g['path']}"
            ctk.CTkLabel(
                text_col, text=meta_line, anchor="w",
                font=ctk.CTkFont(family="Consolas", size=10), text_color="#94A3B8"
            ).pack(fill="x")

            ctk.CTkLabel(
                row, text=g["type"], width=155, anchor="e",
                font=ctk.CTkFont(size=11, weight="bold"), text_color="#38BDF8"
            ).pack(side="left", padx=8)

            # Botón Play directo (webMAN MOD /play.ps3)
            ctk.CTkButton(
                row, text="▶ Jugar", width=80, height=26,
                fg_color=THEME["accent_green"], hover_color=THEME["accent_green_hover"],
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda p=g["path"], t=g["title"]: self.enviar_comando_webman(
                    f"/play.ps3{quote(p)}", f"Lanzando '{t}' en la PS3..."
                )
            ).pack(side="right", padx=(4, 10), pady=4)

            if g.get("mountable"):
                ctk.CTkButton(
                    row, text="💿 Montar", width=82, height=26,
                    fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
                    font=ctk.CTkFont(size=11, weight="bold"),
                    command=lambda p=g["path"], t=g["title"]: self.enviar_comando_webman(
                        f"/mount.ps3{quote(p)}", f"Montando '{t}' en XMB..."
                    )
                ).pack(side="right", padx=2, pady=4)

    # =========================================================================
    # PESTAÑA 4 (NUEVA): SUITE WEBMAN MOD (ULTIMA VERSION) & VIRTUAL PAD
    # =========================================================================
    def _construir_tab_webman_pro(self):
        container = ctk.CTkFrame(self.tab_webman, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=4, pady=4)
        container.grid_columnconfigure((0, 1, 2), weight=1)
        container.grid_rowconfigure((0, 1), weight=1)

        # --- COLUMNA 1: MANDO VIRTUAL REMOTO (/pad.ps3) ---
        pad_card = ctk.CTkFrame(container, corner_radius=10, fg_color=THEME["bg_card"], border_width=1, border_color="#242B3A")
        pad_card.grid(row=0, column=0, rowspan=2, padx=5, pady=5, sticky="nsew")

        ctk.CTkLabel(
            pad_card, text="🕹️ Virtual DualShock 3 (/pad.ps3)",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#60A5FA"
        ).pack(anchor="w", padx=12, pady=(10, 2))

        self.kb_pad_switch = ctk.CTkSwitch(
            pad_card, text="Usar Teclado PC (Flechas / Enter / Esc)",
            font=ctk.CTkFont(size=11, weight="bold"), progress_color=THEME["accent_green"],
            command=self._toggle_teclado_pad
        )
        self.kb_pad_switch.pack(anchor="w", padx=12, pady=(2, 8))

        # Cruceta + Botones de Acción
        pad_matrix = ctk.CTkFrame(pad_card, fg_color=THEME["bg_input"], corner_radius=8)
        pad_matrix.pack(fill="x", padx=12, pady=4)
        pad_matrix.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6), weight=1)

        # Filas Superiores: L1/L2 y R1/R2
        ctk.CTkButton(pad_matrix, text="L2", width=44, height=26, fg_color="#334155", command=lambda: self._enviar_pad("l2")).grid(row=0, column=0, padx=2, pady=3)
        ctk.CTkButton(pad_matrix, text="L1", width=44, height=26, fg_color="#475569", command=lambda: self._enviar_pad("l1")).grid(row=0, column=1, padx=2, pady=3)
        ctk.CTkButton(pad_matrix, text="PS", width=46, height=26, fg_color=THEME["accent_purple"], font=ctk.CTkFont(size=11, weight="bold"), command=lambda: self._enviar_pad("psbtn")).grid(row=0, column=3, padx=2, pady=3)
        ctk.CTkButton(pad_matrix, text="R1", width=44, height=26, fg_color="#475569", command=lambda: self._enviar_pad("r1")).grid(row=0, column=5, padx=2, pady=3)
        ctk.CTkButton(pad_matrix, text="R2", width=44, height=26, fg_color="#334155", command=lambda: self._enviar_pad("r2")).grid(row=0, column=6, padx=2, pady=3)

        # D-PAD (Izquierda) y Botones (Derecha)
        ctk.CTkButton(pad_matrix, text="▲", width=42, height=32, fg_color="#1E293B", command=lambda: self._enviar_pad("up")).grid(row=1, column=1, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="◀", width=42, height=32, fg_color="#1E293B", command=lambda: self._enviar_pad("left")).grid(row=2, column=0, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="▶", width=42, height=32, fg_color="#1E293B", command=lambda: self._enviar_pad("right")).grid(row=2, column=2, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="▼", width=42, height=32, fg_color="#1E293B", command=lambda: self._enviar_pad("down")).grid(row=3, column=1, padx=2, pady=2)

        ctk.CTkButton(pad_matrix, text="△", width=42, height=32, fg_color="#059669", font=ctk.CTkFont(size=13, weight="bold"), command=lambda: self._enviar_pad("triangle")).grid(row=1, column=5, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="□", width=42, height=32, fg_color="#DB2777", font=ctk.CTkFont(size=13, weight="bold"), command=lambda: self._enviar_pad("square")).grid(row=2, column=4, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="○", width=42, height=32, fg_color="#DC2626", font=ctk.CTkFont(size=13, weight="bold"), command=lambda: self._enviar_pad("circle")).grid(row=2, column=6, padx=2, pady=2)
        ctk.CTkButton(pad_matrix, text="✕", width=42, height=32, fg_color="#2563EB", font=ctk.CTkFont(size=13, weight="bold"), command=lambda: self._enviar_pad("cross")).grid(row=3, column=5, padx=2, pady=2)

        # Fila Select / Start / Combos
        row_sys_pad = ctk.CTkFrame(pad_card, fg_color="transparent")
        row_sys_pad.pack(fill="x", padx=12, pady=6)
        row_sys_pad.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkButton(row_sys_pad, text="SELECT", height=26, fg_color="#334155", font=ctk.CTkFont(size=10, weight="bold"), command=lambda: self._enviar_pad("select")).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(row_sys_pad, text="START", height=26, fg_color="#334155", font=ctk.CTkFont(size=10, weight="bold"), command=lambda: self._enviar_pad("start")).grid(row=0, column=1, padx=2, sticky="ew")
        ctk.CTkButton(row_sys_pad, text="L3+R3", height=26, fg_color="#475569", font=ctk.CTkFont(size=10, weight="bold"), command=lambda: self._enviar_pad("l3+r3")).grid(row=0, column=2, padx=2, sticky="ew")
        ctk.CTkButton(row_sys_pad, text="Salir Juego", height=26, fg_color="#991B1B", font=ctk.CTkFont(size=10, weight="bold"), command=lambda: self.enviar_comando_webman("/xmb.ps3$exit", "Saliendo al menú XMB...")).grid(row=0, column=3, padx=2, sticky="ew")

        # Sub-panel de LEDs y Buzzer en la columna 1
        ctk.CTkLabel(
            pad_card, text="💡 Control de LEDs & Buzzer (/led.ps3 & /buzzer.ps3)",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#FBBF24"
        ).pack(anchor="w", padx=12, pady=(8, 4))

        led_grid = ctk.CTkFrame(pad_card, fg_color="transparent")
        led_grid.pack(fill="x", padx=12, pady=2)
        led_grid.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkButton(led_grid, text="🟢 LED Verde", height=26, fg_color="#059669", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/led.ps3?color=1&mode=1", "LED Verde Fijo")).grid(row=0, column=0, padx=2, pady=2, sticky="ew")
        ctk.CTkButton(led_grid, text="🟡 LED Ámbar", height=26, fg_color="#D97706", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/led.ps3?color=2&mode=1", "LED Ámbar (Rojo+Verde)")).grid(row=0, column=1, padx=2, pady=2, sticky="ew")
        ctk.CTkButton(led_grid, text="🔴 Parpadeo", height=26, fg_color="#DC2626", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/led.ps3?color=0&mode=2", "LED Rojo Parpadeo Rápido")).grid(row=0, column=2, padx=2, pady=2, sticky="ew")

        ctk.CTkButton(led_grid, text="🔊 1 Beep", height=26, fg_color="#475569", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/buzzer.ps3?snd=1", "Buzzer: 1 Beep")).grid(row=1, column=0, padx=2, pady=2, sticky="ew")
        ctk.CTkButton(led_grid, text="🔊 2 Beeps", height=26, fg_color="#475569", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/buzzer.ps3?snd=2", "Buzzer: 2 Beeps")).grid(row=1, column=1, padx=2, pady=2, sticky="ew")
        ctk.CTkButton(led_grid, text="🔊 3 Beeps", height=26, fg_color="#475569", font=ctk.CTkFont(size=11), command=lambda: self.enviar_comando_webman("/buzzer.ps3?snd=3", "Buzzer: Triple Beep")).grid(row=1, column=2, padx=2, pady=2, sticky="ew")

        # --- COLUMNA 2: SEGURIDAD PSN, SYSCALLS, COBRA & AUTO-UPDATER ---
        sec_card = ctk.CTkFrame(container, corner_radius=10, fg_color=THEME["bg_card"], border_width=1, border_color="#242B3A")
        sec_card.grid(row=0, column=1, rowspan=2, padx=5, pady=5, sticky="nsew")

        ctk.CTkLabel(
            sec_card, text="🛡️ Seguridad PSN, Syscalls & CFW/HEN",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#34D399"
        ).pack(anchor="w", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            sec_card, text="Protege tu cuenta antes de iniciar sesión en PlayStation Network:",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        ).pack(anchor="w", padx=12, pady=(0, 6))

        cfw_grid = ctk.CTkFrame(sec_card, fg_color="transparent")
        cfw_grid.pack(fill="x", padx=12, pady=2)
        cfw_grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            cfw_grid, text="🛡️ Desactivar Syscalls + Borrar Historial", height=32,
            fg_color="#059669", hover_color="#047857", font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/xmb.ps3$disable_syscalls", "Syscalls CFW desactivadas e historial borrado (Modo Seguro PSN)")
        ).grid(row=0, column=0, columnspan=2, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            cfw_grid, text="🧹 Borrar Historial (/delete.ps3)", height=28,
            fg_color="#0284C7", hover_color="#0369A1", font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/delete.ps3?history", "Archivos de historial de ejecución eliminados")
        ).grid(row=1, column=0, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            cfw_grid, text="🐍 Toggle Cobra / Mamba", height=28,
            fg_color="#7C3AED", hover_color="#6D28D9", font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/xmb.ps3$toggle_cobra", "Estado de payload Cobra/Mamba conmutado")
        ).grid(row=1, column=1, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            cfw_grid, text="🔒 Bloquear PSN Servers", height=28,
            fg_color="#B45309", hover_color="#92400E", font=ctk.CTkFont(size=11),
            command=lambda: self.enviar_comando_webman("/xmb.ps3$block_servers", "Servidores PSN bloqueados preventivamente")
        ).grid(row=2, column=0, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            cfw_grid, text="🔓 Restaurar PSN Servers", height=28,
            fg_color="#334155", hover_color="#475569", font=ctk.CTkFont(size=11),
            command=lambda: self.enviar_comando_webman("/xmb.ps3$restore_servers", "Acceso a servidores PSN restaurado")
        ).grid(row=2, column=1, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            cfw_grid, text="🛠️ Reconstruir Base de Datos PS3", height=28,
            fg_color="#475569", hover_color="#334155", font=ctk.CTkFont(size=11),
            command=lambda: self.enviar_comando_webman("/rebuild.ps3", "Orden de reconstrucción de Base de Datos enviada")
        ).grid(row=3, column=0, columnspan=2, padx=2, pady=3, sticky="ew")

        # Descargador Nativo en Segundo Plano de la PS3 (/download.ps3)
        ctk.CTkLabel(
            sec_card, text="☁️ Descargador Nativo en PS3 (/download.ps3)",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#38BDF8"
        ).pack(anchor="w", padx=12, pady=(8, 2))

        dl_ps3_row = ctk.CTkFrame(sec_card, fg_color="transparent")
        dl_ps3_row.pack(fill="x", padx=12, pady=2)

        self.ps3_native_dl_entry = ctk.CTkEntry(
            dl_ps3_row, placeholder_text="URL directa http://... para que baje la PS3 sola", height=28
        )
        self.ps3_native_dl_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))

        ctk.CTkButton(
            dl_ps3_row, text="⬇ Bajar en PS3", width=105, height=28,
            fg_color=THEME["accent_blue"], font=ctk.CTkFont(size=11, weight="bold"),
            command=self._enviar_descarga_nativa_ps3
        ).pack(side="right")

        # Auto-Updater oficial desde GitHub (aldostools/webman-mod)
        updater_box = ctk.CTkFrame(sec_card, corner_radius=8, fg_color=THEME["bg_input"], border_width=1, border_color="#2D3748")
        updater_box.pack(fill="x", padx=12, pady=(8, 8))

        self.wm_release_lbl = ctk.CTkLabel(
            updater_box, text="📦 GitHub aldostools/webman-mod: Pulsa 'Verificar'",
            font=ctk.CTkFont(size=11, weight="bold"), text_color="#E2E8F0"
        )
        self.wm_release_lbl.pack(anchor="w", padx=10, pady=(6, 2))

        up_btns = ctk.CTkFrame(updater_box, fg_color="transparent")
        up_btns.pack(fill="x", padx=10, pady=(2, 8))

        self.chk_wm_btn = ctk.CTkButton(
            up_btns, text="🔍 Verificar Última Versión", height=26, width=150,
            fg_color="#334155", hover_color="#475569", font=ctk.CTkFont(size=11, weight="bold"),
            command=self.verificar_ultima_version_webman_async
        )
        self.chk_wm_btn.pack(side="left", padx=(0, 4))

        self.inst_wm_btn = ctk.CTkButton(
            up_btns, text="🚀 Actualizar webMAN en PS3", height=26,
            fg_color=THEME["accent_purple"], hover_color=THEME["accent_purple_hover"],
            font=ctk.CTkFont(size=11, weight="bold"), command=self.actualizar_webman_mod_en_ps3_async
        )
        self.inst_wm_btn.pack(side="right", fill="x", expand=True)

        # --- COLUMNA 3: CAPTURA DE PANTALLA XMB EN VIVO & COMANDOS CUSTOM ---
        shot_card = ctk.CTkFrame(container, corner_radius=10, fg_color=THEME["bg_card"], border_width=1, border_color="#242B3A")
        shot_card.grid(row=0, column=2, rowspan=2, padx=5, pady=5, sticky="nsew")

        ctk.CTkLabel(
            shot_card, text="📸 Captura de Pantalla XMB (/xmb.ps3$screenshot)",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#F472B6"
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.screenshot_preview_box = ctk.CTkLabel(
            shot_card,
            text="Sin captura reciente.\nPulsa '📸 Capturar XMB Ahora'\npara tomar y descargar la imagen de tu PS3.",
            height=155, corner_radius=8, fg_color=THEME["bg_input"],
            text_color="#64748B", font=ctk.CTkFont(size=11)
        )
        self.screenshot_preview_box.pack(fill="x", padx=12, pady=4)

        shot_btns = ctk.CTkFrame(shot_card, fg_color="transparent")
        shot_btns.pack(fill="x", padx=12, pady=4)

        self.take_shot_btn = ctk.CTkButton(
            shot_btns, text="📸 Capturar XMB Ahora", height=30,
            fg_color="#DB2777", hover_color="#BE185D", font=ctk.CTkFont(size=11, weight="bold"),
            command=self.capturar_pantalla_ps3_async
        )
        self.take_shot_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        ctk.CTkButton(
            shot_btns, text="📂 Carpeta", width=85, height=30,
            fg_color="#334155", hover_color="#475569", font=ctk.CTkFont(size=11),
            command=lambda: os.startfile(os.path.abspath(SCREENSHOT_DIR)) if os.name == "nt" else None
        ).pack(side="right")

        # Ejecutor de Comandos HTTP webMAN arbitrarios
        ctk.CTkLabel(
            shot_card, text="⚡ Consola Directa de Comandos webMAN MOD:",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#FBBF24"
        ).pack(anchor="w", padx=12, pady=(10, 2))

        self.custom_wm_combo = ctk.CTkComboBox(
            shot_card, height=28,
            values=[
                "/cpursx.ps3",
                "/refresh.ps3",
                "/mount.ps3/unmount",
                "/xmb.ps3$reloadgame",
                "/xmb.ps3$ingame_screenshot",
                "/klic.ps3?log",
                "/setup.ps3",
                "/temperature.ps3"
            ]
        )
        self.custom_wm_combo.set("/xmb.ps3$ingame_screenshot")
        self.custom_wm_combo.pack(fill="x", padx=12, pady=4)

        ctk.CTkButton(
            shot_card, text="▶ Ejecutar Endpoint en PS3", height=30,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._ejecutar_endpoint_custom
        ).pack(fill="x", padx=12, pady=(2, 8))

    def _configurar_atajos_teclado_pad(self):
        mapa_teclas = {
            "<Up>": "up",
            "<Down>": "down",
            "<Left>": "left",
            "<Right>": "right",
            "<Return>": "cross",
            "<BackSpace>": "circle",
            "<Escape>": "psbtn",
        }
        for tecla, boton_ps3 in mapa_teclas.items():
            self.bind(tecla, lambda event, b=boton_ps3: self._manejar_tecla_pad(event, b))

    def _toggle_teclado_pad(self):
        self.keyboard_pad_enabled = self.kb_pad_switch.get() == 1
        estado = "HABILITADO (Usa flechas, Enter=X, Backspace=O)" if self.keyboard_pad_enabled else "deshabilitado"
        self.log(f"🕹️ Modo Teclado Virtual Pad {estado}.")

    def _manejar_tecla_pad(self, event, boton_ps3):
        if not self.keyboard_pad_enabled:
            return
        # No interceptar teclas si el usuario está escribiendo dentro de un Entry o Textbox
        widget_foco = self.focus_get()
        if widget_foco and any(t in str(type(widget_foco)).lower() for t in ("entry", "text")):
            return
        self._enviar_pad(boton_ps3)

    def _enviar_pad(self, boton):
        self.enviar_comando_webman(f"/pad.ps3?{boton}", f"Virtual Pad -> [{boton.upper()}]")

    def _enviar_descarga_nativa_ps3(self):
        url_dl = self.ps3_native_dl_entry.get().strip()
        if not url_dl.startswith("http"):
            self.log("⚠️ Ingresa una URL directa válida (http://...) para que la PS3 la descargue.")
            return
        ruta_destino = self.path_entry.get().strip() or "/dev_hdd0/packages"
        endpoint = f"/download.ps3?to={quote(ruta_destino)}&url={quote(url_dl)}"
        self.enviar_comando_webman(endpoint, f"PS3 descargando nativamente en segundo plano hacia {ruta_destino}")

    def _ejecutar_endpoint_custom(self):
        ep = self.custom_wm_combo.get().strip()
        if not ep:
            return
        if not ep.startswith("/"):
            ep = "/" + ep
        self.enviar_comando_webman(ep, f"Endpoint personalizado ejecutado: {ep}")

    def verificar_ultima_version_webman_async(self):
        self.chk_wm_btn.configure(state="disabled", text="⏳ Consultando...")

        def _check():
            try:
                r = requests.get(WEBMAN_GITHUB_API, timeout=10)
                if r.status_code == 200:
                    data = r.json()
                    tag = data.get("tag_name", "Desconocido")
                    name = data.get("name", tag)
                    assets = data.get("assets", [])
                    pkg_url = None
                    for a in assets:
                        if a.get("name", "").lower().endswith(".pkg"):
                            pkg_url = a.get("browser_download_url")
                            break
                    self.log(f"🌐 [GITHUB] Última versión oficial de webMAN MOD: {name} ({tag})")
                    self.after(0, lambda: self.wm_release_lbl.configure(
                        text=f"✅ Última versión GitHub: {name} | Instalada: {self.telemetry_data.get('webman_ver', '--')}",
                        text_color="#10B981"
                    ))
                    self._latest_wm_pkg_url = pkg_url
                else:
                    self.log(f"⚠️ GitHub API devolvió HTTP {r.status_code}")
            except Exception as e:
                self.log(f"❌ Error consultando GitHub de aldostools: {e}")
            finally:
                self.after(0, lambda: self.chk_wm_btn.configure(state="normal", text="🔍 Verificar Última Versión"))

        threading.Thread(target=_check, daemon=True).start()

    def actualizar_webman_mod_en_ps3_async(self):
        self.inst_wm_btn.configure(state="disabled", text="⏳ Descargando PKG...")

        def _update_wm():
            try:
                r = requests.get(WEBMAN_GITHUB_API, timeout=12)
                data = r.json()
                assets = data.get("assets", [])
                pkg_asset = None
                for a in assets:
                    n = a.get("name", "")
                    if n.lower().endswith(".pkg") and "webman_mod" in n.lower():
                        pkg_asset = a
                        break
                if not pkg_asset and assets:
                    for a in assets:
                        if a.get("name", "").lower().endswith(".pkg"):
                            pkg_asset = a
                            break

                if not pkg_asset:
                    webbrowser.open(WEBMAN_RELEASES_URL)
                    raise ValueError("No se encontró el asset .PKG directo en el release; se abrió GitHub.")

                dl_url = pkg_asset["browser_download_url"]
                pkg_name = pkg_asset["name"]
                self.log(f"⬇ Descargando instalador oficial '{pkg_name}' desde GitHub...")

                with requests.get(dl_url, stream=True, timeout=30) as resp_pkg:
                    resp_pkg.raise_for_status()
                    with open(pkg_name, "wb") as f_out:
                        for ch in resp_pkg.iter_content(chunk_size=256 * 1024):
                            if ch:
                                f_out.write(ch)

                ip_ps3 = self.ip_entry.get().strip()
                ruta_ps3 = self.path_entry.get().strip() or "/dev_hdd0/packages"
                self.log(f"⬆ Subiendo '{pkg_name}' a la PS3 ({ruta_ps3})...")

                ftp = self._crear_conexion_ftp(ip_ps3, ruta_ps3, silencioso=True)
                with open(pkg_name, "rb") as f_in:
                    ftp.storbinary(f"STOR {pkg_name}", f_in)
                ftp.quit()

                self._instalar_y_monitorear_pkg_ps3(ip_ps3, ruta_ps3, pkg_name)
                self.log(f"🎉 ¡Instalador de {pkg_name} enviado y ejecutado en la PS3!")
            except Exception as e:
                self.log(f"❌ Error actualizando webMAN MOD: {e}")
            finally:
                self.after(0, lambda: self.inst_wm_btn.configure(state="normal", text="🚀 Actualizar webMAN en PS3"))

        threading.Thread(target=_update_wm, daemon=True).start()

    def capturar_pantalla_ps3_async(self):
        ip_ps3 = self.ip_entry.get().strip()
        self.take_shot_btn.configure(state="disabled", text="⏳ Capturando...")

        def _shot():
            try:
                ts_name = f"PS3_XMB_{time.strftime('%Y%m%d_%H%M%S')}.bmp"
                remote_bmp = f"/dev_hdd0/tmp/{ts_name}"
                local_bmp = os.path.join(SCREENSHOT_DIR, ts_name)

                # Ordenar a webMAN MOD guardar captura en /dev_hdd0/tmp/
                requests.get(f"http://{ip_ps3}/xmb.ps3$screenshot?{quote(remote_bmp)}", timeout=6)
                time.sleep(1.5)

                ftp = self._crear_conexion_ftp(ip_ps3, "/dev_hdd0/tmp", silencioso=True)
                buf = io.BytesIO()
                try:
                    ftp.retrbinary(f"RETR {remote_bmp}", buf.write)
                except Exception:
                    # Fallback: buscar el archivo .bmp más reciente en /dev_hdd0/tmp o /dev_hdd0
                    archivos_tmp = self._listar_directorio_ftp_con_tamanos(ftp, "/dev_hdd0/tmp")
                    bmps = [k for k in archivos_tmp.keys() if k.lower().endswith(".bmp")]
                    if bmps:
                        bmps.sort()
                        ftp.retrbinary(f"RETR {bmps[-1]}", buf.write)
                ftp.quit()

                raw_bytes = buf.getvalue()
                if len(raw_bytes) > 512:
                    with open(local_bmp, "wb") as f_bmp:
                        f_bmp.write(raw_bytes)
                    self.log(f"📸 Captura XMB descargada en PC: {local_bmp}")

                    if PIL_AVAILABLE:
                        pil_shot = Image.open(io.BytesIO(raw_bytes))
                        ctk_shot = ctk.CTkImage(light_image=pil_shot, dark_image=pil_shot, size=(275, 152))
                        self.screenshot_img_ref = ctk_shot
                        self.after(0, lambda: self.screenshot_preview_box.configure(image=ctk_shot, text=""))
                else:
                    self.log("📸 Orden de captura enviada a la PS3 (revisa /dev_hdd0/tmp o /dev_hdd0/photo).")
            except Exception as e:
                self.log(f"❌ Error al capturar pantalla XMB: {e}")
            finally:
                self.after(0, lambda: self.take_shot_btn.configure(state="normal", text="📸 Capturar XMB Ahora"))

        threading.Thread(target=_shot, daemon=True).start()

    # =========================================================================
    # PESTAÑA 5: TELEMETRÍA PROFUNDA, CURVA TÉRMICA Y CONTROL DE VENTILADOR
    # =========================================================================
    def _construir_tab_monitoreo(self):
        grid_container = ctk.CTkFrame(self.tab_monitor, fg_color="transparent")
        grid_container.pack(fill="both", expand=True, padx=6, pady=6)
        grid_container.grid_columnconfigure((0, 1), weight=1)
        grid_container.grid_rowconfigure((0, 1), weight=1)

        sens_card = ctk.CTkFrame(grid_container, corner_radius=10, fg_color=THEME["bg_card"])
        sens_card.grid(row=0, column=0, padx=6, pady=6, sticky="nsew")

        ctk.CTkLabel(
            sens_card, text="🌡️ Sensores Térmicos, Curva en Vivo & Disco HDD0",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#60A5FA"
        ).pack(anchor="w", padx=14, pady=(8, 4))

        self.lbl_detail_cpu = ctk.CTkLabel(
            sens_card, text="Procesador CELL: -- °C", font=ctk.CTkFont(size=12, weight="bold")
        )
        self.lbl_detail_cpu.pack(anchor="w", padx=14, pady=(1, 1))
        self.bar_cpu = ctk.CTkProgressBar(sens_card, height=8, corner_radius=5, progress_color="#10B981")
        self.bar_cpu.pack(fill="x", padx=14, pady=(0, 4))
        self.bar_cpu.set(0)

        self.lbl_detail_rsx = ctk.CTkLabel(
            sens_card, text="Chip Gráfico RSX: -- °C", font=ctk.CTkFont(size=12, weight="bold")
        )
        self.lbl_detail_rsx.pack(anchor="w", padx=14, pady=(1, 1))
        self.bar_rsx = ctk.CTkProgressBar(sens_card, height=8, corner_radius=5, progress_color="#A855F7")
        self.bar_rsx.pack(fill="x", padx=14, pady=(0, 4))
        self.bar_rsx.set(0)

        self.lbl_detail_hdd = ctk.CTkLabel(
            sens_card, text="Almacenamiento Interno (/dev_hdd0): -- GB Libres",
            font=ctk.CTkFont(size=12, weight="bold"), text_color="#F59E0B"
        )
        self.lbl_detail_hdd.pack(anchor="w", padx=14, pady=(1, 1))
        self.bar_hdd = ctk.CTkProgressBar(sens_card, height=8, corner_radius=5, progress_color="#F59E0B")
        self.bar_hdd.pack(fill="x", padx=14, pady=(0, 6))
        self.bar_hdd.set(0)

        # Lienzo para Gráfico Histórico de Temperaturas (CPU Azul / RSX Morado)
        self.temp_canvas = Canvas(
            sens_card, height=62, bg="#0B0E14", highlightthickness=1, highlightbackground="#242B3A"
        )
        self.temp_canvas.pack(fill="x", padx=14, pady=(2, 4))

        self.lbl_sys_extra = ctk.CTkLabel(
            sens_card, text="🎮 Actividad: XMB  |  💿 FW: --  |  ⏱️ Uptime: --  |  ⚡ Uso Total: --",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"], justify="left"
        )
        self.lbl_sys_extra.pack(anchor="w", padx=14, pady=(2, 6))

        fan_card = ctk.CTkFrame(grid_container, corner_radius=10, fg_color=THEME["bg_card"])
        fan_card.grid(row=0, column=1, padx=6, pady=6, sticky="nsew")

        ctk.CTkLabel(
            fan_card, text="🌀 Control de Refrigeración (webMAN Fan API)",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#34D399"
        ).pack(anchor="w", padx=14, pady=(10, 4))

        ctk.CTkLabel(
            fan_card, text="Ajusta políticas dinámicas o velocidad manual antes de transferencias largas:",
            font=ctk.CTkFont(size=11), text_color=THEME["text_muted"]
        ).pack(anchor="w", padx=14, pady=(0, 8))

        fan_presets = ctk.CTkFrame(fan_card, fg_color="transparent")
        fan_presets.pack(fill="x", padx=14, pady=4)
        fan_presets.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkButton(
            fan_presets, text="Auto 65°C", height=30, fg_color="#059669", hover_color="#047857",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/cpursx.ps3?mode=a&fan=65", "Auto-Temp fijado en 65°C")
        ).grid(row=0, column=0, padx=2, pady=4, sticky="ew")

        ctk.CTkButton(
            fan_presets, text="Auto 68°C", height=30, fg_color="#0D9488", hover_color="#0F766E",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/cpursx.ps3?mode=a&fan=68", "Auto-Temp fijado en 68°C")
        ).grid(row=0, column=1, padx=2, pady=4, sticky="ew")

        ctk.CTkButton(
            fan_presets, text="Modo SYSCON", height=30, fg_color="#475569", hover_color="#334155",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/cpursx.ps3?mode=s", "Modo SYSCON original activado")
        ).grid(row=0, column=2, padx=2, pady=4, sticky="ew")

        ctk.CTkButton(
            fan_presets, text="Turbo 80%", height=30, fg_color="#D97706", hover_color="#B45309",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: self.enviar_comando_webman("/cpursx.ps3?fan=80", "Ventilador fijado al 80%")
        ).grid(row=0, column=3, padx=2, pady=4, sticky="ew")

        manual_row = ctk.CTkFrame(fan_card, fg_color="transparent")
        manual_row.pack(fill="x", padx=14, pady=(10, 4))

        self.fan_slider_lbl = ctk.CTkLabel(
            manual_row, text="Velocidad Manual: 45%", font=ctk.CTkFont(size=12, weight="bold")
        )
        self.fan_slider_lbl.pack(side="left")

        ctk.CTkButton(
            manual_row, text="Aplicar % Manual", width=125, height=26,
            command=self._aplicar_fan_slider
        ).pack(side="right")

        self.fan_slider = ctk.CTkSlider(
            fan_card, from_=25, to=85, number_of_steps=60,
            command=lambda val: self.fan_slider_lbl.configure(text=f"Velocidad Manual: {int(val)}%")
        )
        self.fan_slider.set(45)
        self.fan_slider.pack(fill="x", padx=14, pady=(4, 10))

        tools_card = ctk.CTkFrame(grid_container, corner_radius=10, fg_color=THEME["bg_card"])
        tools_card.grid(row=1, column=0, columnspan=2, padx=6, pady=6, sticky="nsew")

        ctk.CTkLabel(
            tools_card, text="🛠️ Herramientas Remotas, Notificaciones OSD en TV & Control de Energía",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#FBBF24"
        ).pack(anchor="w", padx=14, pady=(10, 6))

        osd_row = ctk.CTkFrame(tools_card, fg_color="transparent")
        osd_row.pack(fill="x", padx=14, pady=(2, 10))

        self.osd_entry = ctk.CTkEntry(
            osd_row, placeholder_text="Escribe un mensaje para mostrar en la pantalla del televisor (OSD)...", height=32
        )
        self.osd_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            osd_row, text="💬 Enviar a TV + Beep", width=155, height=32,
            fg_color=THEME["accent_blue"], hover_color=THEME["accent_blue_hover"],
            font=ctk.CTkFont(size=12, weight="bold"), command=self._enviar_mensaje_osd
        ).pack(side="right")

        actions_grid = ctk.CTkFrame(tools_card, fg_color="transparent")
        actions_grid.pack(fill="x", padx=14, pady=4)
        actions_grid.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkButton(
            actions_grid, text="🔄 Refrescar Juegos XML", height=32, fg_color="#3B82F6",
            command=lambda: self.enviar_comando_webman("/refresh.ps3", "Refrescando lista de juegos webMAN...")
        ).grid(row=0, column=0, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="⏏️ Desmontar Juego", height=32, fg_color="#6366F1",
            command=lambda: self.enviar_comando_webman("/mount.ps3/unmount", "Juego/Disco virtual desmontado")
        ).grid(row=0, column=1, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="📊 Popup FPS/Info In-Game", height=32, fg_color="#8B5CF6",
            command=lambda: self.enviar_comando_webman("/popup.ps3", "Mostrando overlay de temperaturas y FPS en TV")
        ).grid(row=0, column=2, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="📡 Sincronizar Todo Ahora", height=32, fg_color="#0EA5E9",
            command=self.sincronizar_ps3_completo_async
        ).grid(row=0, column=3, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="♻️ Reinicio Suave (Soft Reboot)", height=32, fg_color="#D97706", hover_color="#B45309",
            command=lambda: self.enviar_comando_webman("/restart.ps3", "Orden de reinicio suave enviada a la PS3")
        ).grid(row=1, column=0, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="⚡ Reinicio Completo (Hard Reboot)", height=32, fg_color="#B45309", hover_color="#92400E",
            command=lambda: self.enviar_comando_webman("/reboot.ps3", "Orden de reinicio completo enviada a la PS3")
        ).grid(row=1, column=1, padx=4, pady=4, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="⏻ Apagar Consola Remotamente", height=32, fg_color="#DC2626", hover_color="#B91C1C",
            command=lambda: self.enviar_comando_webman("/shutdown.ps3", "Orden de apagado enviada a la PS3")
        ).grid(row=1, column=2, columnspan=2, padx=4, pady=4, sticky="ew")

    def _dibujar_curva_termica(self):
        if not hasattr(self, "temp_canvas") or not self.temp_canvas.winfo_exists():
            return
        self.temp_canvas.delete("all")
        w = max(self.temp_canvas.winfo_width(), 280)
        h = max(self.temp_canvas.winfo_height(), 58)

        # Línea guía de 70°C
        y_70 = h - int(((70 - 35) / 50) * (h - 12)) - 6
        self.temp_canvas.create_line(0, y_70, w, y_70, fill="#1E293B", dash=(3, 3))
        self.temp_canvas.create_text(8, 10, text="Azul: CELL CPU  |  Morado: RSX GPU", anchor="w", fill="#64748B", font=("Consolas", 8))

        n = len(self.temp_history_cpu)
        if n < 2:
            return

        max_pts = 30
        cpu_pts = self.temp_history_cpu[-max_pts:]
        rsx_pts = self.temp_history_rsx[-max_pts:]
        step_x = w / max(len(cpu_pts) - 1, 1)

        def _a_coords(lista):
            coords = []
            for idx, val in enumerate(lista):
                v = max(35, min(85, val or 45))
                x = int(idx * step_x)
                y = h - int(((v - 35) / 50.0) * (h - 14)) - 5
                coords.extend([x, y])
            return coords

        c_cpu = _a_coords(cpu_pts)
        c_rsx = _a_coords(rsx_pts)
        if len(c_rsx) >= 4:
            self.temp_canvas.create_line(*c_rsx, fill="#A855F7", width=2, smooth=True)
        if len(c_cpu) >= 4:
            self.temp_canvas.create_line(*c_cpu, fill="#38BDF8", width=2, smooth=True)

    # =========================================================================
    # MOTOR DE TELEMETRÍA PROFUNDA Y AUDITORÍA PS3 (webMAN + FTP)
    # =========================================================================
    def _toggle_monitoreo(self):
        self.monitoring_active = self.monitor_switch.get() == 1
        estado = "activado" if self.monitoring_active else "pausado"
        self.log(f"📡 Monitoreo en vivo de PS3 {estado}.")

    def sincronizar_ps3_completo_async(self):
        self.log("🔄 Sincronizando telemetría, espacio en disco, PARAM.SFO y paquetes PKG con la PS3...")
        threading.Thread(target=self._consultar_telemetria_una_vez, kwargs={"forzar_ftp": True}, daemon=True).start()
        self.escanear_pkgs_remotos_async()
        self.escanear_juegos_instalados_async()

    def _bucle_telemetria_ps3(self):
        while True:
            if self.monitoring_active:
                self._consultar_telemetria_una_vez()
            time.sleep(5)

    def _estimar_capacidad_total_hdd(self, free_gb):
        capacidades_tipicas = [37.0, 55.0, 74.0, 111.0, 149.0, 232.0, 298.0, 465.0, 698.0, 931.0, 1397.0]
        for cap in capacidades_tipicas:
            if free_gb <= cap:
                return cap
        return max(free_gb * 1.25, 931.0)

    def _consultar_telemetria_una_vez(self, forzar_ftp=False):
        try:
            ip_ps3 = self.ip_entry.get().strip()
        except Exception:
            return
        if not ip_ps3:
            return

        try:
            resp = requests.get(f"http://{ip_ps3}/cpursx.ps3", timeout=2.8)
            if resp.status_code != 200:
                raise Exception(f"HTTP {resp.status_code}")

            html_raw = resp.text
            soup = BeautifulSoup(html_raw, "html.parser")
            texto_limpio = soup.get_text(" ", strip=True)

            cpu_c, rsx_c = None, None
            m_cpu = re.search(r"CPU[:\s]*(\d{2,3})\s*°?C", texto_limpio, re.IGNORECASE)
            m_rsx = re.search(r"RSX[:\s]*(\d{2,3})\s*°?C", texto_limpio, re.IGNORECASE)
            if m_cpu:
                cpu_c = int(m_cpu.group(1))
            if m_rsx:
                rsx_c = int(m_rsx.group(1))

            if cpu_c is not None and rsx_c is not None:
                self.temp_history_cpu.append(cpu_c)
                self.temp_history_rsx.append(rsx_c)
                if len(self.temp_history_cpu) > 60:
                    self.temp_history_cpu.pop(0)
                    self.temp_history_rsx.pop(0)

            fan_pct = None
            m_fan = re.search(r"FAN[:\s]*(\d{1,3})\s*%", texto_limpio, re.IGNORECASE)
            if m_fan:
                fan_pct = int(m_fan.group(1))

            # Memoria RAM libre en XMB reportada por webMAN MOD (ej: "MEM: 18432 KB")
            mem_kb = None
            m_mem = re.search(r"MEM[:\s]*([0-9\.,]+)\s*KB", texto_limpio, re.IGNORECASE)
            if m_mem:
                try:
                    mem_kb = int(re.sub(r"[^\d]", "", m_mem.group(1)))
                except ValueError:
                    pass

            hdd_gb = None
            hdd_total = self.telemetry_data.get("hdd_total_gb", 298.0)

            m_hdd_pair = re.search(
                r"(?:HDD0?|Free|Libre)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*(?:GB)?\s*/\s*([0-9]+(?:[\.,][0-9]+)?)\s*GB",
                texto_limpio, re.IGNORECASE
            )
            if m_hdd_pair:
                hdd_gb = float(m_hdd_pair.group(1).replace(",", "."))
                hdd_total = float(m_hdd_pair.group(2).replace(",", "."))
            else:
                m_hdd_gb = re.search(
                    r"(?:HDD0?|dev_hdd0|Free|Libre|Espacio)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*GB",
                    texto_limpio, re.IGNORECASE
                )
                if m_hdd_gb:
                    hdd_gb = float(m_hdd_gb.group(1).replace(",", "."))
                    hdd_total = self._estimar_capacidad_total_hdd(hdd_gb)
                else:
                    m_hdd_mb = re.search(
                        r"(?:HDD0?|dev_hdd0|Free|Libre)[^0-9]*([0-9]+(?:[\.,][0-9]+)?)\s*MB",
                        texto_limpio, re.IGNORECASE
                    )
                    if m_hdd_mb:
                        hdd_gb = float(m_hdd_mb.group(1).replace(",", ".")) / 1024.0
                        hdd_total = self._estimar_capacidad_total_hdd(hdd_gb)

            fw = "--"
            m_fw = re.search(r"(?:Firmware|FW)[:\s]*([0-9\.]+(?:\s*[A-Za-z0-9\.\-]+)?)", texto_limpio, re.IGNORECASE)
            if m_fw:
                fw = m_fw.group(1).strip()[:18]

            wm_ver = self.telemetry_data.get("webman_ver", "--")
            m_wm = re.search(r"webMAN\s*(?:MOD)?\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)", texto_limpio, re.IGNORECASE)
            if m_wm:
                wm_ver = m_wm.group(1)

            uptime = "--"
            tiempos = re.findall(r"(\d+d\s*\d+:\d+:\d+|\d+:\d+:\d+)", texto_limpio)
            if tiempos:
                uptime = tiempos[0]
            total_on = tiempos[1] if len(tiempos) > 1 else self.telemetry_data.get("total_on_time", "--")

            juego = "XMB / Menú Principal"
            m_game = re.search(r"\b(B[LC][A-Z]{2}\d{5}|NP[A-Z]{2}\d{5})\b[\s\-:]*([^\n\r<]{0,35})", texto_limpio)
            if m_game:
                tid_running = m_game.group(1).upper()
                nombre_sfo = self.sfo_cache.get(tid_running, {}).get("title")
                juego = f"{tid_running} • {nombre_sfo}" if nombre_sfo else f"{tid_running} {m_game.group(2).strip()}".strip()

            self.ps3_online = True
            self.telemetry_data.update({
                "cpu_c": cpu_c,
                "rsx_c": rsx_c,
                "fan_pct": fan_pct,
                "mem_free_kb": mem_kb,
                "hdd_free_gb": hdd_gb,
                "hdd_total_gb": hdd_total,
                "firmware": fw,
                "webman_ver": wm_ver,
                "uptime": uptime,
                "total_on_time": total_on,
                "current_game": juego
            })

            ahora = time.time()
            if (self.telemetry_data["games_count"] is None or forzar_ftp or (ahora - self.last_deep_scan_ts > 90)) and not self.is_running:
                self.last_deep_scan_ts = ahora
                self._conteo_rapido_juegos_y_pkgs_bg(ip_ps3)

            self.after(0, self._refrescar_ui_telemetria)

        except Exception:
            self.ps3_online = False
            self.after(0, self._refrescar_ui_telemetria)

    def _conteo_rapido_juegos_y_pkgs_bg(self, ip_ps3):
        try:
            ignore_sys = {"BLES80608", "NPEA00374", "NPXS91337", "WMPROXY01", "PKGLAUNCH", "_INST_"}
            ftp = self._crear_conexion_ftp(ip_ps3, "/dev_hdd0/game", silencioso=True)
            carpetas_game = []
            ftp.retrlines("NLST", carpetas_game.append)

            juegos_hdd = [
                c.strip() for c in carpetas_game
                if re.match(r"^[A-Z]{4}\d{5}$", c.strip().upper()) and c.strip().upper() not in ignore_sys
            ]

            isos = []
            try:
                ftp.cwd("/dev_hdd0/PS3ISO")
                ftp.retrlines("NLST", isos.append)
                isos = [i for i in isos if i.lower().endswith(".iso")]
            except Exception:
                pass

            ruta_pkg = self.path_entry.get().strip() or "/dev_hdd0/packages"
            try:
                ftp.cwd(ruta_pkg)
                dict_pkgs = self._listar_directorio_ftp_con_tamanos(ftp, ruta_pkg)
                self.telemetry_data["pkgs_remote_count"] = len(dict_pkgs)
                self.telemetry_data["pkgs_remote_gb"] = sum(dict_pkgs.values()) / (1024 ** 3)
            except Exception:
                pass

            ftp.quit()
            self.telemetry_data["games_count"] = len(juegos_hdd) + len(isos)
        except Exception:
            pass

    def _color_por_temperatura(self, temp):
        if temp is None:
            return "#64748B"
        if temp < 65:
            return "#10B981"
        if temp < 74:
            return "#F59E0B"
        return "#EF4444"

    def _refrescar_ui_telemetria(self):
        if not self.ps3_online:
            self.card_conn.configure(text="🔴 Offline", text_color="#EF4444")
            self.sub_conn.configure(text="Sin respuesta HTTP")
            self.card_cpu.configure(text="-- °C", text_color="#64748B")
            self.card_rsx.configure(text="-- °C", text_color="#64748B")
            self.card_fan.configure(text="-- %", text_color="#64748B")
            self.card_hdd.configure(text="-- GB", text_color="#64748B")
            self.card_games.configure(text="-- Juegos", text_color="#64748B")
            if self.mini_widget and self.mini_widget.winfo_exists():
                self.mini_widget.actualizar_telemetria_mini(None, None, None, "#64748B")
            return

        cpu = self.telemetry_data["cpu_c"]
        rsx = self.telemetry_data["rsx_c"]
        fan = self.telemetry_data["fan_pct"]
        mem_kb = self.telemetry_data["mem_free_kb"]
        hdd_free = self.telemetry_data["hdd_free_gb"]
        hdd_total = self.telemetry_data["hdd_total_gb"]
        games_cnt = self.telemetry_data["games_count"]
        pkgs_cnt = self.telemetry_data["pkgs_remote_count"]
        pkgs_gb = self.telemetry_data["pkgs_remote_gb"]
        fw = self.telemetry_data["firmware"]
        wm_ver = self.telemetry_data["webman_ver"]
        uptime = self.telemetry_data["uptime"]
        total_on = self.telemetry_data["total_on_time"]
        juego = self.telemetry_data["current_game"]

        c_cpu = self._color_por_temperatura(cpu)
        c_rsx = self._color_por_temperatura(rsx)

        self.card_conn.configure(text="🟢 PS3 Online", text_color="#10B981")
        self.sub_conn.configure(text=f"wMM {wm_ver} • Up: {uptime}")

        self.card_cpu.configure(text=f"{cpu} °C" if cpu else "N/D", text_color=c_cpu)
        self.sub_cpu.configure(text="Óptimo" if (cpu or 0) < 68 else "Caliente")

        self.card_rsx.configure(text=f"{rsx} °C" if rsx else "N/D", text_color=c_rsx)
        self.sub_rsx.configure(text="Óptimo" if (rsx or 0) < 68 else "Caliente")

        self.card_fan.configure(text=f"{fan} %" if fan else "Auto", text_color="#38BDF8")
        mem_txt = f"RAM: {mem_kb} KB" if mem_kb else f"Act: {juego[:15]}"
        self.sub_fan.configure(text=mem_txt)

        if hdd_free is not None:
            color_hdd = "#10B981" if hdd_free > 25 else ("#F59E0B" if hdd_free > 10 else "#EF4444")
            self.card_hdd.configure(text=f"{hdd_free:.1f} GB Libres", text_color=color_hdd)
            usado_pct = max(0.0, min(1.0, (hdd_total - hdd_free) / max(hdd_total, 1.0)))
            self.sub_hdd.configure(text=f"Uso: {usado_pct*100:.0f}% (~{hdd_total:.0f}GB Total)")

            self.lbl_detail_hdd.configure(
                text=f"Disco Interno (/dev_hdd0): {hdd_free:.2f} GB Libres de ~{hdd_total:.0f} GB ({usado_pct*100:.1f}% Ocupado)",
                text_color=color_hdd
            )
            self.bar_hdd.configure(progress_color=color_hdd)
            self.bar_hdd.set(usado_pct)
        else:
            self.card_hdd.configure(text="Conectado", text_color="#F59E0B")
            self.sub_hdd.configure(text="Verificando HDD0...")

        if games_cnt is not None:
            self.card_games.configure(text=f"{games_cnt} Instalados", text_color="#EC4899")
        else:
            self.card_games.configure(text="Escaneando...", text_color="#EC4899")

        self.sub_games.configure(text=f"PKGs: {pkgs_cnt} ({pkgs_gb:.1f} GB)")

        if cpu:
            self.lbl_detail_cpu.configure(text=f"Procesador CELL: {cpu} °C", text_color=c_cpu)
            self.bar_cpu.configure(progress_color=c_cpu)
            self.bar_cpu.set(min(max((cpu - 30) / 60, 0.05), 1.0))
        if rsx:
            self.lbl_detail_rsx.configure(text=f"Chip Gráfico RSX: {rsx} °C", text_color=c_rsx)
            self.bar_rsx.configure(progress_color=c_rsx)
            self.bar_rsx.set(min(max((rsx - 30) / 60, 0.05), 1.0))

        self.lbl_sys_extra.configure(
            text=f"🎮 Activo: {juego[:26]}  |  💿 FW: {fw}  |  ⏱️ Uptime: {uptime}  |  ⚡ Uso Histórico: {total_on}"
        )

        self._dibujar_curva_termica()

        if self.mini_widget and self.mini_widget.winfo_exists():
            peor_color = c_cpu if (cpu or 0) >= (rsx or 0) else c_rsx
            self.mini_widget.actualizar_telemetria_mini(cpu, rsx, hdd_free, peor_color)

    # =========================================================================
    # COMANDOS Y ACCIONES REMOTAS WEBMAN MOD
    # =========================================================================
    def enviar_comando_webman(self, endpoint, msg_log):
        ip_ps3 = self.ip_entry.get().strip()

        def _send():
            try:
                url = f"http://{ip_ps3}{endpoint}"
                requests.get(url, timeout=5)
                self.log(f"⚡ [PS3-CMD] {msg_log}")
                time.sleep(0.6)
                self._consultar_telemetria_una_vez()
            except Exception as e:
                self.log(f"❌ [PS3-CMD] Falló comando ({endpoint}): {e}")

        threading.Thread(target=_send, daemon=True).start()

    def _aplicar_fan_slider(self):
        pct = int(self.fan_slider.get())
        self.enviar_comando_webman(f"/cpursx.ps3?fan={pct}", f"Velocidad de ventilador ajustada manualmente a {pct}%")

    def _enviar_mensaje_osd(self):
        texto = self.osd_entry.get().strip()
        if not texto:
            return
        self.osd_entry.delete(0, "end")
        self.enviar_comando_webman(f"/popup.ps3/{quote(texto)}&snd=1", f"Mensaje OSD enviado a TV: '{texto}'")

    # =========================================================================
    # LÓGICA DE COLA, EXTRACTOR 100% AUTOMÁTICO Y DESCARGA SIN CORTES
    # =========================================================================
    def agregar_links_desde_input(self):
        texto = self.new_urls_box.get("1.0", "end").strip()
        if not texto:
            return
        nuevas_urls = [l.strip() for l in texto.splitlines() if l.strip().startswith("http")]
        if not nuevas_urls:
            return

        agregados = 0
        with self.queue_lock:
            for url in nuevas_urls:
                if url not in self.queue_order:
                    self.queue_order.append(url)
                    partes = [p for p in urlparse(url).path.split('/') if p and p not in ('file', 'file_premium')]
                    nombre_temp = unquote(partes[-1]) if partes else url[-35:]
                    self.items_data[url] = {
                        "filename": nombre_temp, "stage": "pendiente",
                        "total_bytes": 0, "downloaded_bytes": 0, "ftp_uploaded_bytes": 0
                    }
                    self._crear_fila_visual_cola(url)
                    agregados += 1
                elif self.items_data.get(url, {}).get("stage") in ("error", "pausado_item"):
                    self.items_data[url]["stage"] = "pendiente"
                    self._actualizar_fila_visual(url)
                    agregados += 1

        self.new_urls_box.delete("1.0", "end")
        self._actualizar_contador_cola()
        self._guardar_estado()
        if agregados > 0:
            self.log(f"➕ Se añadieron {agregados} enlace(s) a la cola.")

    def _actualizar_fila_visual(self, url):
        def _update():
            if url not in self.queue_ui_rows or url not in self.items_data:
                return
            info = self.items_data[url]
            stage = info.get("stage", "pendiente")
            texto_badge, color_badge = STAGE_STYLES.get(stage, ("⏳ En Cola", "#64748B"))
            nombre = info.get("filename", url)
            tam_mb = info.get("total_bytes", 0) / (1024 * 1024)
            prefijo_local = "[PC] " if info.get("is_local_file") else ""
            texto_nombre = f"{prefijo_local}{nombre} ({tam_mb:.1f} MB)" if tam_mb > 0 else f"{prefijo_local}{nombre}"

            widgets = self.queue_ui_rows[url]
            if not widgets["frame"].winfo_exists():
                return

            idx_pos = self.queue_order.index(url) + 1 if url in self.queue_order else 1
            widgets["drag_lbl"].configure(text=f"⠿ #{idx_pos}")
            widgets["badge"].configure(text=texto_badge, text_color=color_badge)
            widgets["name"].configure(text=texto_nombre)

            if self._dragging_url != url:
                es_activo = (stage in ACTIVE_STAGES)
                widgets["frame"].configure(
                    border_color=THEME["accent_blue"] if es_activo else "#222836",
                    border_width=2 if es_activo else 1
                )

            self._actualizar_contador_cola()
        self.after(0, _update)

    def eliminar_item_cola(self, url):
        with self.queue_lock:
            stage = self.items_data.get(url, {}).get("stage", "")
            if self.is_running and stage in ACTIVE_STAGES:
                self.log("⚠️ No puedes eliminar el archivo en curso. Usa '⏭️ Saltar Ítem Actual' primero.")
                return
            if url in self.queue_order:
                self.queue_order.remove(url)
            self.items_data.pop(url, None)
            widgets = self.queue_ui_rows.pop(url, None)
            if widgets and widgets["frame"].winfo_exists():
                widgets["frame"].destroy()
            self._reempacar_filas_cola_en_orden()
        self._actualizar_contador_cola()
        self._guardar_estado()

    def limpiar_completados(self):
        with self.queue_lock:
            completados = [u for u in self.queue_order if self.items_data.get(u, {}).get("stage") == "completado"]
            for u in completados:
                self.queue_order.remove(u)
                self.items_data.pop(u, None)
                w = self.queue_ui_rows.pop(u, None)
                if w and w["frame"].winfo_exists():
                    w["frame"].destroy()
            self._reempacar_filas_cola_en_orden()
        self._actualizar_contador_cola()
        self._guardar_estado()
        self.log(f"🧹 Se limpiaron {len(completados)} elemento(s) completados.")

    def _actualizar_contador_cola(self):
        total = len(self.queue_order)
        listos = sum(1 for u in self.queue_order if self.items_data.get(u, {}).get("stage") == "completado")
        self.queue_badge.configure(text=f"Total: {total} | Completados: {listos}")

    def _cargar_estado_previo(self):
        if not os.path.exists(STATE_FILE):
            self.new_urls_box.insert(
                "1.0", "https://www.mediafire.com/file_premium/ssjnzyw9h9gkhe8/ZUKO3G_01GM_7H3W4LK1N6D34DS2.pkg/file"
            )
            self.log("Sistema v4.5 listo en modo 100% automático. Suite webMAN MOD & Virtual Pad activos.")
            return

        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            cfg = data.get("config", {})
            if "ip" in cfg:
                self.ip_entry.delete(0, "end")
                self.ip_entry.insert(0, cfg["ip"])
            if "path" in cfg:
                self.path_entry.delete(0, "end")
                self.path_entry.insert(0, cfg["path"])

            self.queue_order = data.get("queue_order", [])
            self.items_data = data.get("items", {})
            for url in self.queue_order:
                if url in self.items_data:
                    st = self.items_data[url].get("stage", "pendiente")
                    if st in ACTIVE_STAGES or st == "esperando_usuario":
                        self.items_data[url]["stage"] = "descargado" if self.items_data[url].get("is_local_file") else "pendiente"
                    self._crear_fila_visual_cola(url)
            self._actualizar_contador_cola()
            self.log(f"[ESTADO] Cola recuperada ({len(self.queue_order)} ítems).")
        except Exception as e:
            self.log(f"[WARN] Error cargando estado: {e}")

    def _guardar_estado(self, url=None, **kwargs):
        with self.queue_lock:
            if url and url in self.items_data:
                self.items_data[url].update(kwargs)
                self.items_data[url]["last_update"] = time.strftime("%Y-%m-%d %H:%M:%S")
            payload = {
                "config": {"ip": self.ip_entry.get().strip(), "path": self.path_entry.get().strip()},
                "queue_order": self.queue_order, "items": self.items_data
            }
            try:
                with open(STATE_FILE, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)
            except Exception:
                pass
        if url:
            self._actualizar_fila_visual(url)

    def _al_cerrar(self):
        self.cancel_requested = True
        self.monitoring_active = False
        self._guardar_estado()
        self.destroy()

    def log(self, mensaje):
        hora = time.strftime("%H:%M:%S")
        linea = f"[{hora}] {mensaje}"
        print(linea)
        self.after(0, lambda: (self.log_box.insert("end", linea + "\n"), self.log_box.see("end")))

    def activar_mini_widget(self):
        if self.mini_widget is None or not self.mini_widget.winfo_exists():
            self.withdraw()
            self.mini_widget = FloatingMiniWidget(self, restore_callback=self.restaurar_ventana_principal)
            self._refrescar_ui_telemetria()

    def restaurar_ventana_principal(self):
        if self.mini_widget and self.mini_widget.winfo_exists():
            self.mini_widget.destroy()
        self.mini_widget = None
        self.deiconify()
        self.lift()

    def actualizar_metricas(self, estado, estado_corto, actual, total, velocidad_bps, color="#3B82F6"):
        porcentaje = (actual / total) if total > 0 else 0
        actual_mb = actual / (1024 * 1024)
        total_mb = total / (1024 * 1024)
        vel_mbps = velocidad_bps / (1024 * 1024)

        if velocidad_bps > 0 and total > actual:
            segundos_restantes = int((total - actual) / velocidad_bps)
            mins, segs = divmod(segundos_restantes, 60)
            horas, mins = divmod(mins, 60)
            eta_str = f"{horas:02d}:{mins:02d}:{segs:02d}" if horas > 0 else f"{mins:02d}:{segs:02d}"
        else:
            eta_str = "--:--"

        total_q = len(self.queue_order)
        listos_q = sum(1 for u in self.queue_order if self.items_data.get(u, {}).get("stage") == "completado")
        texto_cola = f"Cola: {listos_q}/{total_q}"
        texto_metricas_mini = f"{actual_mb:.1f}/{total_mb:.1f} MB • {vel_mbps:.2f} MB/s • ETA {eta_str}"

        def _ui_update():
            self.status_label.configure(text=estado, text_color=color)
            self.percent_label.configure(text=f"{porcentaje * 100:.1f}%")
            self.progress_bar.configure(progress_color=color)
            self.progress_bar.set(porcentaje)
            self.size_label.configure(text=f"Transferencia: {actual_mb:.2f} MB / {total_mb:.2f} MB")
            self.speed_label.configure(text=f"Velocidad: {vel_mbps:.2f} MB/s")
            self.eta_label.configure(text=f"ETA: {eta_str}")
            if self.mini_widget and self.mini_widget.winfo_exists():
                self.mini_widget.actualizar_datos(
                    estado_corto, porcentaje, self.archivo_actual, texto_metricas_mini, texto_cola, color
                )
        self.after(0, _ui_update)

    def iniciar_proceso(self):
        if self.new_urls_box.get("1.0", "end").strip():
            self.agregar_links_desde_input()
        if self.is_running:
            return
        if not self.queue_order:
            self.log("La cola está vacía.")
            return

        with self.queue_lock:
            for u in self.queue_order:
                st = self.items_data.get(u, {}).get("stage")
                if st in ("error", "pausado_item", "esperando_usuario"):
                    self.items_data[u]["stage"] = (
                        "descargado" if self.items_data[u].get("is_local_file") else "pendiente"
                    )
                    self._actualizar_fila_visual(u)

        self.is_running = True
        self.cancel_requested = False
        self.skip_current_requested = False
        self.start_btn.configure(state="disabled")
        self.skip_current_btn.configure(state="normal")
        self.cancel_btn.configure(state="normal")
        threading.Thread(target=self._bucle_cola_en_vivo, daemon=True).start()

    def cancelar_proceso(self):
        if self.is_running:
            self.cancel_requested = True
            self.log("Pausando y guardando estado...")
            self.cancel_btn.configure(state="disabled")
            self.skip_current_btn.configure(state="disabled")

    def _obtener_siguiente_url_pendiente(self):
        with self.queue_lock:
            for url in self.queue_order:
                st = self.items_data.get(url, {}).get("stage", "pendiente")
                if st not in ("completado", "error", "pausado_item"):
                    return url
        return None

    def _bucle_cola_en_vivo(self):
        try:
            while not self.cancel_requested:
                url = self._obtener_siguiente_url_pendiente()
                if not url:
                    break

                self.current_processing_url = url
                self.skip_current_requested = False
                info_actual = self.items_data.get(url, {})

                try:
                    # Caso 1: Archivo .PKG o .ISO local añadido desde la PC
                    if info_actual.get("is_local_file") and os.path.exists(info_actual.get("local_path", "")):
                        archivo = info_actual["local_path"]
                        tamano_total = os.path.getsize(archivo)
                        ya_descargado = True
                        enlace_directo = None
                    else:
                        # Caso 2: Enlace de MediaFire / Directo (100% Automático sin navegador)
                        self._guardar_estado(url, stage="analizando")
                        enlace_directo, archivo, tamano_total, ya_descargado = self._resolver_enlace_automatico_sin_cortes(
                            url, info_actual
                        )

                    self.archivo_actual = os.path.basename(archivo)
                    self._guardar_estado(url, filename=self.archivo_actual, total_bytes=tamano_total)

                    if not ya_descargado:
                        self._guardar_estado(url, stage="descargando")
                        exito_dl = self._descargar_mediafire_sin_cortes(url, enlace_directo, archivo, tamano_total)
                        if self.skip_current_requested:
                            self._guardar_estado(url, stage="pausado_item")
                            continue
                        if not exito_dl or self.cancel_requested:
                            break

                    self._guardar_estado(url, stage="descargado", downloaded_bytes=tamano_total)

                    if self.ftp_check.get() == 1:
                        ip_ps3 = self.ip_entry.get().strip()
                        ruta_ps3 = self.path_entry.get().strip()
                        if self.archivo_actual.lower().endswith(".iso") and ruta_ps3 == "/dev_hdd0/packages":
                            ruta_ps3 = "/dev_hdd0/PS3ISO"

                        hdd_free = self.telemetry_data.get("hdd_free_gb")
                        peso_pkg_gb = tamano_total / (1024 ** 3)
                        if hdd_free is not None and peso_pkg_gb > 0:
                            if hdd_free < peso_pkg_gb:
                                self.log(
                                    f"⚠️ [ALERTA DISCO] El archivo pesa {peso_pkg_gb:.2f} GB pero la PS3 solo reporta "
                                    f"{hdd_free:.2f} GB libres. Usa el Visor PKG para liberar espacio."
                                )
                            elif hdd_free < (peso_pkg_gb * 2.05):
                                self.log(
                                    f"ℹ️ [AVISO DISCO] Tienes {hdd_free:.2f} GB libres y el archivo pesa {peso_pkg_gb:.2f} GB. "
                                    f"Podrías necesitar espacio extra al desempaquetarlo."
                                )

                        self._guardar_estado(url, stage="subiendo_ftp")
                        exito_ftp = self._subir_ftp_ps3(url, archivo, ip_ps3, ruta_ps3)
                        if self.skip_current_requested:
                            self._guardar_estado(url, stage="pausado_item")
                            continue
                        if not exito_ftp or self.cancel_requested:
                            break

                        if self.auto_install_check.get() == 1 and self.archivo_actual.lower().endswith(".pkg"):
                            self._guardar_estado(url, stage="instalando")
                            self._instalar_y_monitorear_pkg_ps3(ip_ps3, ruta_ps3, os.path.basename(archivo))

                        if self.delete_after_ftp.get() == 1 and not info_actual.get("is_local_file"):
                            try:
                                os.remove(archivo)
                                self.log(f"🗑️ Archivo temporal '{archivo}' eliminado de tu PC.")
                            except OSError:
                                pass

                    self._guardar_estado(url, stage="completado")
                    self._consultar_telemetria_una_vez()
                except Exception as item_err:
                    if self.skip_current_requested:
                        self._guardar_estado(url, stage="pausado_item")
                        continue
                    self.log(f"❌ Error con ítem: {item_err}")
                    self._guardar_estado(url, stage="error")
                    time.sleep(1.5)

            if not self.cancel_requested:
                errores = sum(1 for u in self.queue_order if self.items_data.get(u, {}).get("stage") == "error")
                if errores > 0:
                    self.log(f"⚠️ Cola finalizada con {errores} enlace(s) con error.")
                    self.actualizar_metricas(f"Cola finalizada ({errores} pendientes)", "⚠️ Con Errores", 1, 1, 0, "#F59E0B")
                else:
                    self.log("🎉 ¡Cola completada con éxito!")
                    self.actualizar_metricas("¡Cola al día!", "🎉 Listo", 1, 1, 0, "#10B981")
        finally:
            prev_url = self.current_processing_url
            self.current_processing_url = None
            self.is_running = False
            if prev_url:
                self._actualizar_fila_visual(prev_url)
            self.after(
                0,
                lambda: (
                    self.start_btn.configure(state="normal"),
                    self.skip_current_btn.configure(state="disabled"),
                    self.cancel_btn.configure(state="disabled")
                )
            )

    def _instalar_y_monitorear_pkg_ps3(self, ip_ps3, ruta_remota, nombre_pkg):
        ruta_limpia = ruta_remota.rstrip("/") + "/" + nombre_pkg
        self.log(f"[PS3-INSTALL] Ordenando instalación de '{nombre_pkg}'...")
        self.actualizar_metricas(f"Instalando en PS3: {nombre_pkg[:22]}...", "💿 Instalando PS3", 1, 1, 0, "#EC4899")

        if self.notify_ps3_check.get() == 1:
            try:
                requests.get(f"http://{ip_ps3}/popup.ps3/{quote(f'Instalando: {nombre_pkg[:25]}')}&snd=1", timeout=4)
            except Exception:
                pass

        try:
            requests.get(f"http://{ip_ps3}/install.ps3{quote(ruta_limpia)}", timeout=10)
        except Exception as e:
            self.log(f"[PS3-INSTALL] Advertencia HTTP: {e}")

        self.log("[PS3-MONITOR] Monitoreando instalación en la consola...")
        inicio_espera = time.time()
        while time.time() - inicio_espera < 180:
            if self.cancel_requested or self.skip_current_requested:
                break
            try:
                resp = requests.get(f"http://{ip_ps3}/cpursx.ps3", timeout=3)
                if resp.status_code == 200:
                    text_resp = resp.text.lower()
                    if "install" not in text_resp and time.time() - inicio_espera > 15:
                        self.log("✅ [PS3-MONITOR] La consola ha procesado el paquete correctamente.")
                        break
            except Exception:
                pass
            time.sleep(3)

        self._consultar_telemetria_una_vez(forzar_ftp=True)

    # =========================================================================
    # MOTOR DE EXTRACCIÓN HEADLESS MULTICAPA (CERO NAVEGADOR) + ANTI-CORTES
    # =========================================================================
    def _extraer_quickkey_mediafire(self, url: str):
        m = re.search(r"mediafire\.com/(?:file|file_premium|download)/([a-zA-Z0-9]+)", url, re.I)
        if m:
            return m.group(1)
        m_q = re.search(r"[?&]quickkey=([a-zA-Z0-9]+)", url, re.I)
        if m_q:
            return m_q.group(1)
        partes = [p for p in urlparse(url).path.split("/") if p]
        if len(partes) >= 1 and re.match(r"^[a-z0-9]{11,16}$", partes[0], re.I):
            return partes[0]
        return None

    def _extraer_nombre_y_peso_binario(self, resp_or_head, url_original, estado_item):
        tamano_total = int(resp_or_head.headers.get("content-length", estado_item.get("total_bytes", 0)))
        nombre_archivo = None
        cd = resp_or_head.headers.get("content-disposition", "")
        if "filename=" in cd:
            match = re.findall(r'filename\*?=["\']?(?:UTF-\d[\'"]*)?([^"\';\r\n]+)', cd, flags=re.IGNORECASE)
            if match:
                nombre_archivo = unquote(match[0].strip())

        if not nombre_archivo:
            nombre_archivo = unquote(os.path.basename(urlparse(resp_or_head.url).path))
        if not nombre_archivo or nombre_archivo in ("file", "file_premium", ""):
            partes = [p for p in urlparse(url_original).path.split("/") if p and p not in ("file", "file_premium")]
            nombre_archivo = unquote(partes[-1]) if partes else "archivo_ps3.pkg"

        nombre_archivo = re.sub(r'[<>:"/\\|?*]', '_', nombre_archivo)
        return nombre_archivo, tamano_total

    def _sondar_url_directa(self, enlace_directo, url_original, estado_item):
        headers_probe = dict(HEADERS_BROWSER)
        headers_probe["Referer"] = url_original

        get_probe = self.http_session.get(
            enlace_directo, headers=headers_probe, stream=True, allow_redirects=True, timeout=20
        )
        ctype = get_probe.headers.get("Content-Type", "").lower()
        cdisp = get_probe.headers.get("Content-Disposition", "").lower()

        if get_probe.status_code >= 400:
            status = get_probe.status_code
            get_probe.close()
            raise ValueError(f"Servidor de descarga devolvió HTTP {status}")

        if "text/html" in ctype and "attachment" not in cdisp:
            html_inner = get_probe.text
            get_probe.close()
            enlaces_internos = self._buscar_enlaces_en_html(html_inner)
            if enlaces_internos:
                return self._sondar_url_directa(enlaces_internos[0], url_original, estado_item)
            raise ValueError("El enlace devolvió HTML en lugar del binario .PKG")

        nombre_archivo, tamano_total = self._extraer_nombre_y_peso_binario(get_probe, url_original, estado_item)
        enlace_final = get_probe.url
        get_probe.close()
        return enlace_final, nombre_archivo, tamano_total

    def _buscar_enlaces_en_html(self, html_text: str) -> list:
        candidatos = []
        soup = BeautifulSoup(html_text, "html.parser")

        for selector in [
            soup.find("a", id="downloadButton"),
            soup.find("a", class_=re.compile(r"popsok", re.I)),
            soup.select_one("div.download_link a.input"),
            soup.select_one("a[href*='download'][href*='mediafire.com']"),
        ]:
            if selector:
                scrambled = selector.get("data-scrambled-url")
                if scrambled:
                    try:
                        dec = base64.b64decode(scrambled).decode("utf-8", errors="ignore").strip()
                        if dec.startswith("http"):
                            candidatos.append(dec)
                    except Exception:
                        pass
                href = selector.get("href", "").strip()
                if href.startswith("http") and "javascript:" not in href:
                    candidatos.append(href)

        for m_scr in re.finditer(r'data-scrambled-url=["\']([A-Za-z0-9+/=]+)["\']', html_text):
            try:
                dec = base64.b64decode(m_scr.group(1)).decode("utf-8", errors="ignore").strip()
                if dec.startswith("http"):
                    candidatos.append(dec)
            except Exception:
                pass

        for m_atob in re.finditer(r'atob\(\s*["\']([A-Za-z0-9+/=]{20,})["\']\s*\)', html_text):
            try:
                dec = base64.b64decode(m_atob.group(1)).decode("utf-8", errors="ignore").strip()
                if "mediafire.com" in dec and dec.startswith("http"):
                    candidatos.append(dec)
            except Exception:
                pass

        for m_dl in re.finditer(r'(https?://download\d*\.mediafire\.com/[^\s"\'<>\\]+)', html_text, re.I):
            limpio = m_dl.group(1).replace("\\/", "/").rstrip('";\')')
            candidatos.append(limpio)

        for m_js in re.finditer(r'(?:kNO|window\.location\.href)\s*=\s*["\'](https?://[^"\']+)["\']', html_text, re.I):
            candidatos.append(m_js.group(1))

        vistos = set()
        unicos = []
        for c in candidatos:
            if c not in vistos:
                vistos.add(c)
                unicos.append(c)
        return unicos

    def _intentar_extraccion_automatica(self, url, estado_item):
        resp = self.http_session.get(url, stream=True, allow_redirects=True, timeout=20)
        ctype = resp.headers.get("Content-Type", "").lower()
        cdisp = resp.headers.get("Content-Disposition", "")

        if "text/html" not in ctype or "attachment" in cdisp.lower():
            enlace_directo = resp.url
            nombre_archivo, tamano_total = self._extraer_nombre_y_peso_binario(resp, url, estado_item)
            resp.close()
            self.log(f"⚡ [AUTO-DIRECT] Stream binario directo obtenido: {nombre_archivo}")
            return enlace_directo, nombre_archivo, tamano_total

        html_text = resp.text
        resp.close()

        candidatos = self._buscar_enlaces_en_html(html_text)
        for cand in candidatos:
            try:
                enlace_final, nombre_archivo, tamano_total = self._sondar_url_directa(cand, url, estado_item)
                self.log(f"🔗 [AUTO-EXTRACTOR] Enlace directo extraído sin navegador: {nombre_archivo}")
                return enlace_final, nombre_archivo, tamano_total
            except Exception:
                continue

        qk = self._extraer_quickkey_mediafire(url)
        if qk:
            for link_type in ("direct_download", "normal_download"):
                try:
                    api_url = (
                        f"https://www.mediafire.com/api/1.5/file/get_links.php"
                        f"?quick_key={qk}&link_type={link_type}&response_format=json"
                    )
                    r_api = self.http_session.post(api_url, timeout=12)
                    if r_api.status_code == 200:
                        data_json = r_api.json()
                        links_list = data_json.get("response", {}).get("links", [])
                        for l_obj in links_list:
                            cand_api = l_obj.get("direct_download") or l_obj.get("normal_download")
                            if cand_api and cand_api != url:
                                try:
                                    enlace_final, nombre_archivo, tamano_total = self._sondar_url_directa(
                                        cand_api, url, estado_item
                                    )
                                    self.log(f"⚡ [MF-API] Enlace resuelto vía API interna: {nombre_archivo}")
                                    return enlace_final, nombre_archivo, tamano_total
                                except Exception:
                                    pass
                except Exception:
                    pass

            for variante_url in (
                f"https://www.mediafire.com/file/{qk}",
                f"https://www.mediafire.com/?{qk}"
            ):
                if variante_url == url:
                    continue
                try:
                    r_var = self.http_session.get(variante_url, stream=True, allow_redirects=True, timeout=18)
                    ct_v = r_var.headers.get("Content-Type", "").lower()
                    cd_v = r_var.headers.get("Content-Disposition", "").lower()
                    if "text/html" not in ct_v or "attachment" in cd_v:
                        enlace_directo = r_var.url
                        nombre_archivo, tamano_total = self._extraer_nombre_y_peso_binario(r_var, url, estado_item)
                        r_var.close()
                        return enlace_directo, nombre_archivo, tamano_total
                    html_v = r_var.text
                    r_var.close()
                    for cand_v in self._buscar_enlaces_en_html(html_v):
                        try:
                            return self._sondar_url_directa(cand_v, url, estado_item)
                        except Exception:
                            continue
                except Exception:
                    pass

        raise ValueError("No se encontró el enlace directo en esta pasada. Reintentando con nueva sesión...")

    def _resolver_enlace_automatico_sin_cortes(self, url, estado_item):
        intento = 0
        while not self.cancel_requested and not self.skip_current_requested:
            intento += 1
            self.actualizar_metricas(
                f"Resolviendo enlace directo (Intento #{intento})...",
                "🔍 Resolviendo", 0, 1, 0, "#F59E0B"
            )
            try:
                enlace, archivo, tamano = self._intentar_extraccion_automatica(url, estado_item)
                if os.path.exists(archivo) and tamano > 0 and os.path.getsize(archivo) >= tamano:
                    self.log(f"📦 El archivo '{archivo}' ({tamano/(1024*1024):.1f} MB) ya está completo en tu PC.")
                    return enlace, archivo, tamano, True
                return enlace, archivo, tamano, False
            except Exception as e:
                if self.infinite_retry_chk.get() != 1 and intento >= 4:
                    raise e
                espera = min(3 * intento, 12)
                self.log(f"🔄 [AUTO-RESOLVER] Intento #{intento} ({e}). Renovando sesión en {espera}s...")
                self.http_session = self._crear_sesion_robusta()
                for _ in range(espera * 4):
                    if self.cancel_requested or self.skip_current_requested:
                        raise Exception("Cancelado por el usuario.")
                    time.sleep(0.25)

        raise Exception("Operación cancelada.")

    def _descargar_mediafire_sin_cortes(self, url_original, enlace_directo, nombre_archivo, tamano_total):
        fallos_consecutivos = 0
        velocidad_suavizada = 0.0

        while not self.cancel_requested and not self.skip_current_requested:
            tamano_local = os.path.getsize(nombre_archivo) if os.path.exists(nombre_archivo) else 0

            if tamano_total > 0 and tamano_local >= tamano_total:
                return True

            if fallos_consecutivos >= 2 or not enlace_directo:
                try:
                    self._guardar_estado(url_original, stage="reconectando")
                    self.log(f"🔄 [ANTI-CORTE] Regenerando token fresco de MediaFire para reanudar en {tamano_local/(1024*1024):.1f} MB...")
                    self.http_session = self._crear_sesion_robusta()
                    nuevo_link, _, nuevo_total = self._intentar_extraccion_automatica(
                        url_original, self.items_data.get(url_original, {})
                    )
                    if nuevo_link:
                        enlace_directo = nuevo_link
                    if nuevo_total > 0:
                        tamano_total = nuevo_total
                    fallos_consecutivos = 0
                    self._guardar_estado(url_original, stage="descargando")
                except Exception as ref_err:
                    self.log(f"⚠️ [ANTI-CORTE] Esperando red para refrescar token: {ref_err}")
                    time.sleep(3)

            headers = dict(HEADERS_BROWSER)
            headers["Referer"] = url_original
            if tamano_local > 0:
                headers["Range"] = f"bytes={tamano_local}-"

            try:
                with self.http_session.get(
                    enlace_directo, headers=headers, stream=True, allow_redirects=True, timeout=(15, 30)
                ) as response:

                    if response.status_code == 416:
                        if tamano_total > 0 and tamano_local >= tamano_total:
                            return True
                        fallos_consecutivos += 2
                        time.sleep(2)
                        continue

                    if response.status_code not in (200, 206):
                        self.log(f"⚠️ Servidor respondió HTTP {response.status_code}. Reanudando automáticamente...")
                        fallos_consecutivos += 1
                        time.sleep(2)
                        continue

                    ctype = response.headers.get("Content-Type", "").lower()
                    cdisp = response.headers.get("Content-Disposition", "").lower()
                    if "text/html" in ctype and "attachment" not in cdisp:
                        self.log("🛡️ [PROTECCIÓN BINARIA] El enlace temporal expiró (devolvió HTML). Obteniendo nuevo token...")
                        fallos_consecutivos = 2
                        time.sleep(1.5)
                        continue

                    if response.status_code == 200:
                        cl = int(response.headers.get("Content-Length", 0))
                        if cl > 0:
                            tamano_total = cl
                        if tamano_local > 0:
                            self.log("ℹ️ El servidor reinició el stream desde 0 bytes (HTTP 200).")
                            tamano_local = 0
                        modo = "wb"
                    else:
                        if tamano_total == 0:
                            cr = response.headers.get("Content-Range", "")
                            m_cr = re.search(r"/(\d+)$", cr)
                            if m_cr:
                                tamano_total = int(m_cr.group(1))
                        modo = "ab"

                    ultimo_refresco = time.time()
                    bytes_desde_refresco = 0
                    ultimo_guardado_json = time.time()

                    with open(nombre_archivo, modo) as f:
                        for chunk in response.iter_content(chunk_size=1024 * 1024):
                            if self.cancel_requested or self.skip_current_requested:
                                f.flush()
                                self._guardar_estado(url_original, downloaded_bytes=tamano_local)
                                return False

                            if not chunk:
                                continue

                            escrito = f.write(chunk)
                            tamano_local += escrito
                            bytes_desde_refresco += escrito
                            fallos_consecutivos = 0

                            ahora = time.time()
                            dt = ahora - ultimo_refresco
                            if dt >= 0.20:
                                vel_inst = bytes_desde_refresco / max(dt, 0.001)
                                velocidad_suavizada = (
                                    vel_inst if velocidad_suavizada == 0.0
                                    else (velocidad_suavizada * 0.7 + vel_inst * 0.3)
                                )
                                self.actualizar_metricas(
                                    f"Descargando: {os.path.basename(nombre_archivo)[:28]}...",
                                    "⬇ Descargando",
                                    tamano_local, tamano_total, velocidad_suavizada, "#3B82F6"
                                )
                                ultimo_refresco = ahora
                                bytes_desde_refresco = 0

                            if ahora - ultimo_guardado_json >= 5.0:
                                self._guardar_estado(url_original, downloaded_bytes=tamano_local)
                                ultimo_guardado_json = ahora

                        f.flush()

                if tamano_total > 0 and tamano_local >= tamano_total:
                    self.actualizar_metricas(
                        f"Descarga completada: {os.path.basename(nombre_archivo)[:25]}",
                        "📦 Descargado", tamano_total, tamano_total, 0, "#10B981"
                    )
                    return True
                elif tamano_total == 0 and tamano_local > 0:
                    return True
                else:
                    self.log(
                        f"⚡ [AUTO-RESUME] Corte de stream detectado a los {tamano_local/(1024*1024):.1f} MB "
                        f"de {tamano_total/(1024*1024):.1f} MB. Retomando al instante..."
                    )
                    fallos_consecutivos += 1
                    time.sleep(1.0)

            except Exception as dl_err:
                if self.cancel_requested or self.skip_current_requested:
                    return False
                fallos_consecutivos += 1
                self.log(
                    f"⚡ [AUTO-RESUME] Micro-corte de red ({dl_err}). "
                    f"Reanudando desde {tamano_local/(1024*1024):.1f} MB en 2s..."
                )
                time.sleep(2.0)

        return False

    def _crear_conexion_ftp(self, ip_ps3, ruta_remota, silencioso=False):
        usar_pasv = self.pasv_check.get() == 1
        debug_activo = (self.debug_ftp_check.get() == 1) and not silencioso

        sock_test = socket.create_connection((ip_ps3, 21), timeout=6)
        sock_test.close()

        ftp = CustomDebugFTP(log_callback=self.log if debug_activo else None, timeout=20)
        ftp.encoding = "iso-8859-1"
        ftp.connect(host=ip_ps3)
        try:
            ftp.login("anonymous", "anonymous@ps3.local")
        except ftplib.error_perm:
            ftp.login()
        ftp.set_pasv(usar_pasv)
        try:
            ftp.cwd(ruta_remota)
        except ftplib.error_perm:
            ftp.mkd(ruta_remota)
            ftp.cwd(ruta_remota)
        ftp.voidcmd("TYPE I")
        return ftp

    def _listar_directorio_ftp_con_tamanos(self, ftp, ruta):
        resultado = {}
        lineas = []
        try:
            ftp.retrlines("LIST", lineas.append)
            for l in lineas:
                partes = l.split(None, 8)
                if len(partes) >= 9:
                    permisos = partes[0]
                    if permisos.startswith("d"):
                        continue
                    nombre = partes[8].strip()
                    if nombre in [".", ".."]:
                        continue
                    try:
                        tam = int(partes[4])
                    except ValueError:
                        tam = self._obtener_tamano_remoto_ps3(ftp, nombre)
                    resultado[nombre] = tam
        except Exception:
            pass

        if not resultado:
            nombres = []
            ftp.retrlines("NLST", nombres.append)
            for n in nombres:
                n_clean = os.path.basename(n.strip())
                if n_clean in [".", "..", ""]:
                    continue
                resultado[n_clean] = self._obtener_tamano_remoto_ps3(ftp, n_clean)

        return resultado

    def _obtener_tamano_remoto_ps3(self, ftp, nombre_base):
        try:
            tam = ftp.size(nombre_base)
            if tam is not None:
                return int(tam)
        except Exception:
            pass
        return 0

    def probar_conexion_ftp_async(self):
        ip_ps3 = self.ip_entry.get().strip()
        ruta_ps3 = self.path_entry.get().strip()
        self.test_ftp_btn.configure(state="disabled")

        def _test():
            try:
                self.log(f"=== TEST INTEGRAL & AUDITORÍA A {ip_ps3} ===")
                self._consultar_telemetria_una_vez(forzar_ftp=True)
                ftp = self._crear_conexion_ftp(ip_ps3, ruta_ps3)
                archivos = self._listar_directorio_ftp_con_tamanos(ftp, ruta_ps3)
                ftp.quit()
                peso_total_mb = sum(archivos.values()) / (1024 * 1024)
                self.log(
                    f"✅ ¡FTP y Telemetría OK! ({len(archivos)} archivos en {ruta_ps3} ocupando {peso_total_mb:.1f} MB)."
                )
            except Exception as e:
                self.log(f"❌ Falló Test FTP: {e}")
            finally:
                self.after(0, lambda: self.test_ftp_btn.configure(state="normal"))
        threading.Thread(target=_test, daemon=True).start()

    def _subir_ftp_ps3(self, url_original, nombre_archivo, ip_ps3, ruta_remota):
        tamano_total = os.path.getsize(nombre_archivo)
        nombre_base = os.path.basename(nombre_archivo)

        while not self.cancel_requested and not self.skip_current_requested:
            ftp = None
            try:
                self.actualizar_metricas("Conectando FTP a PS3...", "🔌 Conectando PS3", 0, tamano_total, 0, "#8B5CF6")
                ftp = self._crear_conexion_ftp(ip_ps3, ruta_remota)
                tamano_remoto = self._obtener_tamano_remoto_ps3(ftp, nombre_base)

                if tamano_remoto >= tamano_total and tamano_total > 0:
                    ftp.quit()
                    return True

                modo_rest = tamano_remoto if tamano_remoto > 0 else None
                enviados = tamano_remoto
                tiempo_inicio = time.time()
                bytes_sesion = 0
                ultimo_refresco = 0

                with open(nombre_archivo, 'rb') as f:
                    if modo_rest:
                        f.seek(modo_rest)
                    try:
                        conn, _ = ftp.ntransfercmd(f"STOR {nombre_base}", rest=modo_rest)
                    except ftplib.error_perm:
                        f.seek(0)
                        enviados = 0
                        conn, _ = ftp.ntransfercmd(f"STOR {nombre_base}", rest=None)

                    # Optimización de socket TCP para la pila de red de PS3
                    try:
                        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
                    except Exception:
                        pass

                    while not self.cancel_requested and not self.skip_current_requested:
                        bloque = f.read(512 * 1024)
                        if not bloque:
                            break
                        conn.sendall(bloque)
                        leido = len(bloque)
                        enviados += leido
                        bytes_sesion += leido

                        ahora = time.time()
                        if ahora - ultimo_refresco >= 0.15:
                            velocidad = bytes_sesion / max(ahora - tiempo_inicio, 0.001)
                            self.actualizar_metricas(
                                f"Subiendo FTP: {nombre_base[:28]}...", "⬆ Subiendo FTP",
                                enviados, tamano_total, velocidad, "#8B5CF6"
                            )
                            ultimo_refresco = ahora

                    conn.close()
                    if self.cancel_requested or self.skip_current_requested:
                        try:
                            ftp.quit()
                        except Exception:
                            pass
                        return False
                    ftp.voidresp()

                ftp.quit()
                return True
            except Exception as e:
                if ftp:
                    try:
                        ftp.close()
                    except Exception:
                        pass
                if self.cancel_requested or self.skip_current_requested:
                    return False
                self.log(f"❌ Error FTP: {e}. Reintentando desde {enviados/(1024*1024):.1f} MB en 4s...")
                time.sleep(4)
        return False


if __name__ == "__main__":
    app = PS3MediaFireDownloader()
    app.mainloop()