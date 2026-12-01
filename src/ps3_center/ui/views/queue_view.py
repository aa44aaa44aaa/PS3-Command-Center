"""View 1: Downloads, Drag & Drop Interactive Queue, FTP & Auto-Install Pipeline."""

from __future__ import annotations

from tkinter import filedialog
from typing import TYPE_CHECKING, Optional

import customtkinter as ctk

from ps3_center.config import ACTIVE_STAGES, DEFAULT_REMOTE_PATH, STAGE_STYLES
from ps3_center.core.downloader import normalize_download_url
from ps3_center.ui.theme import THEME, font_mono, font_ui

if TYPE_CHECKING:
    from ps3_center.ui.app import PS3CommandCenterApp


class QueueView(ctk.CTkFrame):
    """Queue management view with URL/local composer, drag-and-drop rows, and FTP settings."""

    def __init__(self, master, app: "PS3CommandCenterApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._dragging_url: Optional[str] = None
        self.queue_ui_rows: dict[str, dict] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        # 1. URL / Local Composer Card
        composer = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        composer.pack(fill="x", pady=(0, 8))

        comp_hdr = ctk.CTkFrame(composer, fg_color="transparent")
        comp_hdr.pack(fill="x", padx=14, pady=(10, 4))

        ctk.CTkLabel(
            comp_hdr,
            text="Añadir Enlaces MediaFire / Google Drive / Directos o Archivos Locales (.PKG / .ISO)",
            font=font_ui(13, "bold"),
            text_color=THEME["text_primary"],
        ).pack(side="left")

        self.clear_done_btn = ctk.CTkButton(
            comp_hdr,
            text="Limpiar Completados",
            height=26,
            width=138,
            corner_radius=7,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            font=font_ui(11),
            command=self.clear_completed,
        )
        self.clear_done_btn.pack(side="right", padx=(6, 0))

        self.add_local_btn = ctk.CTkButton(
            comp_hdr,
            text="📂 Añadir PKG / ISO Local",
            height=26,
            width=165,
            corner_radius=7,
            fg_color=THEME["accent_purple"],
            hover_color=THEME["accent_purple_hover"],
            font=font_ui(11, "bold"),
            command=self.add_local_files,
        )
        self.add_local_btn.pack(side="right", padx=6)

        self.infinite_retry_chk = ctk.CTkCheckBox(
            comp_hdr,
            text="Reconexión Sin Cortes",
            font=font_ui(11, "bold"),
            text_color=THEME["accent_green"],
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("infinite_retry"),
        )
        self.infinite_retry_chk.select()
        self.infinite_retry_chk.pack(side="right", padx=10)

        input_row = ctk.CTkFrame(composer, fg_color="transparent")
        input_row.pack(fill="x", padx=14, pady=(2, 10))

        self.urls_box = ctk.CTkTextbox(
            input_row,
            height=38,
            font=font_mono(11),
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border"],
        )
        self.urls_box.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.add_queue_btn = ctk.CTkButton(
            input_row,
            text="➕ Encolar",
            width=116,
            height=38,
            corner_radius=8,
            fg_color=THEME["accent_green"],
            hover_color=THEME["accent_green_hover"],
            font=font_ui(12, "bold"),
            command=self.add_links_from_input,
        )
        self.add_queue_btn.pack(side="right")

        # 4. Primary Action Controls (packed from bottom FIRST so they NEVER clip)
        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.pack(side="bottom", fill="x", pady=(6, 0))

        self.start_btn = ctk.CTkButton(
            controls,
            text="▶  Iniciar / Continuar Cola Automática",
            height=36,
            corner_radius=9,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(13, "bold"),
            command=self.app.start_queue,
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.skip_btn = ctk.CTkButton(
            controls,
            text="⏭️ Saltar Actual",
            height=36,
            width=145,
            corner_radius=9,
            fg_color=THEME["accent_amber_hover"],
            hover_color="#B45309",
            state="disabled",
            font=font_ui(12, "bold"),
            command=self.app.skip_current_item,
        )
        self.skip_btn.pack(side="left", padx=4)

        self.cancel_btn = ctk.CTkButton(
            controls,
            text="⏸  Pausar y Guardar",
            height=36,
            width=175,
            corner_radius=9,
            fg_color=THEME["accent_red_hover"],
            hover_color="#B91C1C",
            state="disabled",
            font=font_ui(12, "bold"),
            command=self.app.stop_queue,
        )
        self.cancel_btn.pack(side="right", padx=(6, 0))

        # 3. FTP & Auto-Install Settings Card (packed from bottom before queue scroll)
        ftp_card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        ftp_card.pack(side="bottom", fill="x", pady=(6, 0))

        ftp_top = ctk.CTkFrame(ftp_card, fg_color="transparent")
        ftp_top.pack(fill="x", padx=14, pady=(7, 3))

        self.ftp_check = ctk.CTkCheckBox(
            ftp_top,
            text="Subir automáticamente por FTP a PS3 (Binario + TCP_NODELAY)",
            font=font_ui(12, "bold"),
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("auto_ftp"),
        )
        self.ftp_check.select()
        self.ftp_check.pack(side="left")

        self.test_ftp_btn = ctk.CTkButton(
            ftp_top,
            text="🔍 Probar FTP & Auditar",
            height=26,
            width=165,
            corner_radius=7,
            fg_color=THEME["accent_purple"],
            hover_color=THEME["accent_purple_hover"],
            font=font_ui(11, "bold"),
            command=self.app.test_ftp_async,
        )
        self.test_ftp_btn.pack(side="right")

        path_row = ctk.CTkFrame(ftp_card, fg_color="transparent")
        path_row.pack(fill="x", padx=14, pady=2)

        ctk.CTkLabel(
            path_row, text="Carpeta Destino PS3:", font=font_ui(11, "bold"), text_color=THEME["text_secondary"]
        ).pack(side="left", padx=(0, 8))

        self.path_entry = ctk.CTkEntry(
            path_row,
            height=26,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            font=font_mono(11),
        )
        self.path_entry.insert(0, DEFAULT_REMOTE_PATH)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.path_entry.bind("<KeyRelease>", lambda _e: self.app.sync_live_config())
        self.path_entry.bind("<FocusOut>", lambda _e: self.app.sync_live_config())

        for preset_label, preset_path in (("PKG", "/dev_hdd0/packages"), ("PS3ISO", "/dev_hdd0/PS3ISO")):
            ctk.CTkButton(
                path_row,
                text=preset_label,
                width=58,
                height=26,
                corner_radius=6,
                fg_color=THEME["btn_neutral"],
                hover_color=THEME["btn_neutral_hover"],
                font=font_ui(10, "bold"),
                command=lambda p=preset_path: self._set_remote_path(p),
            ).pack(side="left", padx=2)

        opts_row = ctk.CTkFrame(ftp_card, fg_color="transparent")
        opts_row.pack(fill="x", padx=14, pady=(4, 8))

        self.auto_install_check = ctk.CTkCheckBox(
            opts_row,
            text="💿 Auto-Instalar PKG (/install.ps3)",
            font=font_ui(11, "bold"),
            text_color=THEME["accent_green"],
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("auto_install"),
        )
        self.auto_install_check.select()
        self.auto_install_check.pack(side="left", padx=(0, 14))

        self.notify_ps3_check = ctk.CTkCheckBox(
            opts_row,
            text="🔔 Popup TV",
            font=font_ui(11),
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("notify_ps3"),
        )
        self.notify_ps3_check.select()
        self.notify_ps3_check.pack(side="left", padx=(0, 14))

        self.pasv_check = ctk.CTkCheckBox(
            opts_row,
            text="PASV",
            font=font_ui(11),
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("passive_ftp"),
        )
        self.pasv_check.select()
        self.pasv_check.pack(side="left", padx=(0, 14))

        self.debug_ftp_check = ctk.CTkCheckBox(
            opts_row,
            text="Debug FTP",
            font=font_ui(11),
            text_color=THEME["accent_amber"],
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("debug_ftp"),
        )
        self.debug_ftp_check.pack(side="left", padx=(0, 14))

        self.delete_after_ftp = ctk.CTkCheckBox(
            opts_row,
            text="Borrar PKG temporal PC al subir",
            font=font_ui(11),
            checkbox_height=18,
            checkbox_width=18,
            command=lambda: self.app.sync_live_config("delete_after_ftp"),
        )
        self.delete_after_ftp.pack(side="left")

        # 2. Interactive Drag & Drop Queue Card (fills remaining middle space cleanly)
        queue_card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        queue_card.pack(fill="both", expand=True)

        q_hdr = ctk.CTkFrame(queue_card, fg_color="transparent")
        q_hdr.pack(fill="x", padx=14, pady=(8, 3))

        ctk.CTkLabel(
            q_hdr,
            text="Cola Interactiva  •  Arrastra desde '⠿' o usa ⏫ ▲ ▼ para priorizar",
            font=font_ui(12, "bold"),
            text_color=THEME["text_primary"],
        ).pack(side="left")

        self.queue_badge = ctk.CTkLabel(
            q_hdr,
            text="Total: 0  |  Completados: 0",
            font=font_ui(11, "bold"),
            text_color=THEME["accent_amber"],
        )
        self.queue_badge.pack(side="right")

        self.queue_scroll = ctk.CTkScrollableFrame(
            queue_card,
            height=90,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        self.queue_scroll.pack(fill="both", expand=True, padx=12, pady=(2, 8))

        self.empty_label = ctk.CTkLabel(
            self.queue_scroll,
            text="La cola está vacía. Pega enlaces MediaFire / Google Drive / HTTP arriba o añade archivos .PKG/.ISO desde tu PC.",
            font=font_ui(12),
            text_color=THEME["text_muted"],
        )
        self.empty_label.pack(pady=28)

    def _set_remote_path(self, path: str) -> None:
        self.path_entry.delete(0, "end")
        self.path_entry.insert(0, path)
        self.app.sync_live_config()
        self.app.persist_state()

    def set_running_state(self, running: bool) -> None:
        self.start_btn.configure(state="disabled" if running else "normal")
        self.skip_btn.configure(state="normal" if running else "disabled")
        self.cancel_btn.configure(state="normal" if running else "disabled")

    def add_links_from_input(self) -> None:
        raw = self.urls_box.get("1.0", "end").strip()
        if not raw:
            return
        urls = [u for line in raw.splitlines() if (u := normalize_download_url(line))]
        if not urls:
            self.app.log("⚠️ No se detectaron URLs válidas (MediaFire, Google Drive o HTTP/HTTPS) en el cuadro de entrada.")
            return
        added_new = self.app.queue_engine.add_urls(urls)
        for u in added_new:
            self.create_row(u)
        for u in urls:
            if u not in added_new:
                self.update_row(u)
        self.urls_box.delete("1.0", "end")
        self.update_counter()
        self.app.persist_state()
        self.app.log(f"➕ Se procesaron {len(urls)} enlace(s) hacia la cola.")

    def add_local_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Seleccionar archivo(s) .PKG o .ISO desde tu PC",
            filetypes=[("Archivos PS3 (PKG / ISO)", "*.pkg *.PKG *.iso *.ISO"), ("Todos los archivos", "*.*")],
        )
        if not paths:
            return
        added_new = self.app.queue_engine.add_local_files(list(paths))
        for k in added_new:
            self.create_row(k)
        self.update_counter()
        self.app.persist_state()
        self.app.log(f"📂 Se añadieron {len(paths)} archivo(s) locales de tu PC a la cola.")

    def rebuild_all_rows(self) -> None:
        for child in self.queue_scroll.winfo_children():
            child.destroy()
        self.queue_ui_rows.clear()
        if not self.app.queue_engine.queue_order:
            self.empty_label = ctk.CTkLabel(
                self.queue_scroll,
                text="La cola está vacía. Pega enlaces MediaFire / Google Drive / HTTP arriba o añade archivos .PKG/.ISO desde tu PC.",
                font=font_ui(12),
                text_color=THEME["text_muted"],
            )
            self.empty_label.pack(pady=34)
        else:
            for url in self.app.queue_engine.queue_order:
                self.create_row(url)
        self.update_counter()

    def create_row(self, url: str) -> None:
        if hasattr(self, "empty_label") and self.empty_label.winfo_exists():
            self.empty_label.destroy()

        engine = self.app.queue_engine
        info = engine.items_data.get(url, {})
        stage = info.get("stage", "pendiente")
        badge_txt, badge_fg, badge_bg = STAGE_STYLES.get(stage, ("En Cola", "#94A3B8", "#1E293B"))
        idx_pos = engine.queue_order.index(url) + 1 if url in engine.queue_order else 1

        row_frame = ctk.CTkFrame(
            self.queue_scroll,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            height=40,
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        row_frame.pack(fill="x", pady=3, padx=3)

        drag_lbl = ctk.CTkLabel(
            row_frame,
            text=f"⠿ #{idx_pos}",
            width=50,
            anchor="w",
            font=font_mono(11, "bold"),
            text_color=THEME["text_muted"],
            cursor="fleur",
        )
        drag_lbl.pack(side="left", padx=(10, 6), pady=6)

        badge_pill = ctk.CTkFrame(row_frame, corner_radius=6, fg_color=badge_bg)
        badge_pill.pack(side="left", padx=(0, 8), pady=5)

        badge_lbl = ctk.CTkLabel(
            badge_pill,
            text=badge_txt,
            width=102,
            font=font_ui(10, "bold"),
            text_color=badge_fg,
            cursor="fleur",
        )
        badge_lbl.pack(padx=6, pady=2)

        name_lbl = ctk.CTkLabel(
            row_frame,
            text=info.get("filename", url),
            anchor="w",
            font=font_mono(11),
            text_color=THEME["text_primary"],
            cursor="fleur",
        )
        name_lbl.pack(side="left", fill="x", expand=True, padx=4)

        for w_drag in (row_frame, drag_lbl, badge_pill, badge_lbl, name_lbl):
            w_drag.bind("<ButtonPress-1>", lambda e, u=url: self._start_drag(e, u))
            w_drag.bind("<B1-Motion>", lambda e, u=url: self._move_drag(e, u))
            w_drag.bind("<ButtonRelease-1>", lambda e, u=url: self._drop_drag(e, u))

        ctk.CTkButton(
            row_frame,
            text="✖",
            width=26,
            height=24,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_red_hover"],
            font=font_ui(10, "bold"),
            command=lambda u=url: self.remove_item(u),
        ).pack(side="right", padx=(2, 8), pady=4)

        ctk.CTkButton(
            row_frame,
            text="🔄",
            width=26,
            height=24,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_green"],
            font=font_ui(10),
            command=lambda u=url: self.reactivate_item(u),
        ).pack(side="right", padx=2, pady=4)

        ctk.CTkButton(
            row_frame,
            text="▼",
            width=24,
            height=24,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_blue"],
            font=font_ui(9, "bold"),
            command=lambda u=url: self.move_relative(u, 1),
        ).pack(side="right", padx=1, pady=4)

        ctk.CTkButton(
            row_frame,
            text="▲",
            width=24,
            height=24,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_blue"],
            font=font_ui(9, "bold"),
            command=lambda u=url: self.move_relative(u, -1),
        ).pack(side="right", padx=1, pady=4)

        ctk.CTkButton(
            row_frame,
            text="⏫",
            width=28,
            height=24,
            corner_radius=6,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["accent_amber"],
            font=font_ui(10),
            command=lambda u=url: self.prioritize_next(u),
        ).pack(side="right", padx=(6, 2), pady=4)

        self.queue_ui_rows[url] = {
            "frame": row_frame,
            "drag_lbl": drag_lbl,
            "badge_pill": badge_pill,
            "badge": badge_lbl,
            "name": name_lbl,
        }
        self.update_row(url)

    def update_row(self, url: str) -> None:
        engine = self.app.queue_engine
        if url not in self.queue_ui_rows or url not in engine.items_data:
            return
        widgets = self.queue_ui_rows[url]
        if not widgets["frame"].winfo_exists():
            return

        info = engine.items_data[url]
        stage = info.get("stage", "pendiente")
        badge_txt, badge_fg, badge_bg = STAGE_STYLES.get(stage, ("En Cola", "#94A3B8", "#1E293B"))
        name = info.get("filename", url)
        total_bytes = info.get("total_bytes", 0)
        size_str = ""
        if total_bytes >= 1024**3:
            size_str = f"  ({total_bytes / (1024**3):.2f} GB)"
        elif total_bytes > 0:
            size_str = f"  ({total_bytes / (1024**2):.1f} MB)"
        prefix = "[PC] " if info.get("is_local_file") else ""

        idx_pos = engine.queue_order.index(url) + 1 if url in engine.queue_order else 1
        widgets["drag_lbl"].configure(text=f"⠿ #{idx_pos}")
        widgets["badge_pill"].configure(fg_color=badge_bg)
        widgets["badge"].configure(text=badge_txt, text_color=badge_fg)
        widgets["name"].configure(text=f"{prefix}{name}{size_str}")

        if self._dragging_url != url:
            is_active = stage in ACTIVE_STAGES
            widgets["frame"].configure(
                border_color=THEME["accent_blue"] if is_active else THEME["border_subtle"],
                border_width=2 if is_active else 1,
            )
        self.update_counter()

    def _repack_rows(self) -> None:
        for idx, u in enumerate(self.app.queue_engine.queue_order, 1):
            w = self.queue_ui_rows.get(u)
            if w and w["frame"].winfo_exists():
                w["frame"].pack_forget()
                w["frame"].pack(fill="x", pady=3, padx=3)
                w["drag_lbl"].configure(text=f"⠿ #{idx}")

    def _start_drag(self, _event, url: str) -> None:
        if url not in self.queue_ui_rows or len(self.app.queue_engine.queue_order) < 2:
            return
        self._dragging_url = url
        self.queue_ui_rows[url]["frame"].configure(
            border_color=THEME["accent_blue"], border_width=2, fg_color=THEME["bg_card_drag"]
        )

    def _move_drag(self, event, url: str) -> None:
        if self._dragging_url != url:
            return
        y_cursor = event.y_root
        engine = self.app.queue_engine
        with engine.lock:
            if url not in engine.queue_order:
                return
            curr_idx = engine.queue_order.index(url)
            new_idx = curr_idx
            for i, other_url in enumerate(engine.queue_order):
                w = self.queue_ui_rows.get(other_url)
                if not w or not w["frame"].winfo_exists():
                    continue
                center_y = w["frame"].winfo_rooty() + (w["frame"].winfo_height() // 2)
                if i < curr_idx and y_cursor < center_y:
                    new_idx = i
                    break
                if i > curr_idx and y_cursor > center_y:
                    new_idx = i
            if new_idx != curr_idx:
                item = engine.queue_order.pop(curr_idx)
                engine.queue_order.insert(new_idx, item)
                self._repack_rows()

    def _drop_drag(self, _event, url: str) -> None:
        if self._dragging_url != url:
            return
        self._dragging_url = None
        if url in self.queue_ui_rows and self.queue_ui_rows[url]["frame"].winfo_exists():
            is_active = url == self.app.queue_engine.current_url and self.app.queue_engine.is_running
            self.queue_ui_rows[url]["frame"].configure(
                border_color=THEME["accent_blue"] if is_active else THEME["border_subtle"],
                border_width=2 if is_active else 1,
                fg_color=THEME["bg_card"],
            )
        self._repack_rows()
        self.app.persist_state()
        if url in self.app.queue_engine.queue_order:
            pos = self.app.queue_engine.queue_order.index(url) + 1
            name = self.app.queue_engine.items_data.get(url, {}).get("filename", url)
            self.app.log(f"🔀 Prioridad actualizada: '{name}' movido a posición #{pos}.")

    def move_relative(self, url: str, delta: int) -> None:
        engine = self.app.queue_engine
        with engine.lock:
            if url not in engine.queue_order:
                return
            idx = engine.queue_order.index(url)
            new_idx = max(0, min(len(engine.queue_order) - 1, idx + delta))
            if new_idx == idx:
                return
            engine.queue_order.pop(idx)
            engine.queue_order.insert(new_idx, url)
            self._repack_rows()
        self.app.persist_state()

    def prioritize_next(self, url: str) -> None:
        engine = self.app.queue_engine
        with engine.lock:
            if url not in engine.queue_order:
                return
            curr_idx = engine.queue_order.index(url)
            dest = 0
            if engine.is_running and engine.current_url in engine.queue_order:
                if engine.current_url == url:
                    return
                dest = engine.queue_order.index(engine.current_url) + 1
            engine.queue_order.pop(curr_idx)
            dest = min(dest, len(engine.queue_order))
            engine.queue_order.insert(dest, url)
            if engine.items_data.get(url, {}).get("stage") in ("error", "pausado_item"):
                engine.items_data[url]["stage"] = "pendiente"
            self._repack_rows()
        self.update_row(url)
        self.app.persist_state()
        name = engine.items_data.get(url, {}).get("filename", url)
        self.app.log(f"⏫ Prioridad máxima: '{name}' será el próximo en procesarse (#{dest + 1}).")

    def reactivate_item(self, url: str) -> None:
        engine = self.app.queue_engine
        with engine.lock:
            if url not in engine.items_data:
                return
            if engine.is_running and url == engine.current_url:
                return
            info = engine.items_data[url]
            info["stage"] = "descargado" if info.get("is_local_file") else "pendiente"
        self.update_row(url)
        self.app.persist_state()

    def remove_item(self, url: str) -> None:
        engine = self.app.queue_engine
        with engine.lock:
            stage = engine.items_data.get(url, {}).get("stage", "")
            if engine.is_running and stage in ACTIVE_STAGES:
                self.app.log("⚠️ No puedes eliminar el archivo en curso. Usa 'Saltar Actual' primero.")
                return
            if url in engine.queue_order:
                engine.queue_order.remove(url)
            engine.items_data.pop(url, None)
            w = self.queue_ui_rows.pop(url, None)
            if w and w["frame"].winfo_exists():
                w["frame"].destroy()
            self._repack_rows()
        if not engine.queue_order:
            self.rebuild_all_rows()
        else:
            self.update_counter()
        self.app.persist_state()

    def clear_completed(self) -> None:
        engine = self.app.queue_engine
        with engine.lock:
            done = [u for u in engine.queue_order if engine.items_data.get(u, {}).get("stage") == "completado"]
            for u in done:
                engine.queue_order.remove(u)
                engine.items_data.pop(u, None)
                w = self.queue_ui_rows.pop(u, None)
                if w and w["frame"].winfo_exists():
                    w["frame"].destroy()
            self._repack_rows()
        if not engine.queue_order:
            self.rebuild_all_rows()
        else:
            self.update_counter()
        self.app.persist_state()
        self.app.log(f"🧹 Se limpiaron {len(done)} elemento(s) completados.")

    def update_counter(self) -> None:
        engine = self.app.queue_engine
        total = len(engine.queue_order)
        done = sum(1 for u in engine.queue_order if engine.items_data.get(u, {}).get("stage") == "completado")
        self.queue_badge.configure(text=f"Total: {total}  |  Completados: {done}")
