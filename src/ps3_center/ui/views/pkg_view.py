"""View 2: Remote PKG Auditor & Storage Space Cleaner."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import customtkinter as ctk

from ps3_center.config import PKG_SCAN_PRESETS
from ps3_center.models import RemotePkgItem
from ps3_center.ui.theme import THEME, font_mono, font_ui

if TYPE_CHECKING:
    from ps3_center.ui.app import PS3CommandCenterApp


class PkgManagerView(ctk.CTkFrame):
    """Audits remote .PKG installers on /dev_hdd0 and frees gigabytes safely."""

    def __init__(self, master, app: "PS3CommandCenterApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.items: list[RemotePkgItem] = []
        self._check_vars: dict[str, ctk.IntVar] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        # Summary Banner
        banner = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        banner.pack(fill="x", pady=(0, 8))

        right = ctk.CTkFrame(banner, fg_color="transparent")
        right.pack(side="right", padx=14, pady=12)

        self.folder_combo = ctk.CTkComboBox(
            right,
            width=195,
            height=32,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            values=PKG_SCAN_PRESETS,
        )
        self.folder_combo.set(PKG_SCAN_PRESETS[0])
        self.folder_combo.pack(side="left", padx=(0, 8))

        self.scan_btn = ctk.CTkButton(
            right,
            text="🔍 Escanear PKGs",
            height=32,
            width=142,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(12, "bold"),
            command=self.scan_remote_pkgs_async,
        )
        self.scan_btn.pack(side="left")

        left = ctk.CTkFrame(banner, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=14, pady=12)

        self.summary_title = ctk.CTkLabel(
            left,
            text="📦 Instaladores PKG: 0 archivos (0.00 GB)",
            font=font_ui(13, "bold"),
            text_color=THEME["text_primary"],
            anchor="w",
        )
        self.summary_title.pack(fill="x")

        self.summary_sub = ctk.CTkLabel(
            left,
            text="Elimina .PKG ya instalados para recuperar gigabytes en /dev_hdd0 sin afectar tus juegos.",
            font=font_ui(11),
            text_color=THEME["text_muted"],
            anchor="w",
        )
        self.summary_sub.pack(fill="x", pady=(2, 0))

        # Action & Filter Bar
        toolbar = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card_alt"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        toolbar.pack(fill="x", pady=(0, 8))

        self.select_all_var = ctk.IntVar(value=0)
        ctk.CTkCheckBox(
            toolbar,
            text="Seleccionar Todos",
            variable=self.select_all_var,
            font=font_ui(11, "bold"),
            checkbox_height=18,
            checkbox_width=18,
            command=self._toggle_select_all,
        ).pack(side="left", padx=12, pady=8)

        self.search_entry = ctk.CTkEntry(
            toolbar,
            placeholder_text="🔎 Filtrar PKG por nombre o carpeta...",
            width=230,
            height=28,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
        )
        self.search_entry.pack(side="left", padx=6, pady=8)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.render_list())

        self.sort_combo = ctk.CTkComboBox(
            toolbar,
            width=165,
            height=28,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            values=["Mayor Tamaño Primero", "Menor Tamaño Primero", "Nombre (A-Z)"],
            command=lambda _v: self.render_list(),
        )
        self.sort_combo.set("Mayor Tamaño Primero")
        self.sort_combo.pack(side="left", padx=6, pady=8)

        self.purge_btn = ctk.CTkButton(
            toolbar,
            text="🔥 Purgar Todos",
            height=28,
            width=125,
            corner_radius=7,
            fg_color="#991B1B",
            hover_color="#7F1D1D",
            font=font_ui(11, "bold"),
            command=self.purge_all_async,
        )
        self.purge_btn.pack(side="right", padx=(4, 12), pady=8)

        self.delete_sel_btn = ctk.CTkButton(
            toolbar,
            text="🗑️ Borrar Seleccionados (0 • 0.0 MB)",
            height=28,
            width=225,
            corner_radius=7,
            fg_color=THEME["accent_red"],
            hover_color=THEME["accent_red_hover"],
            font=font_ui(11, "bold"),
            command=self.delete_selected_async,
        )
        self.delete_sel_btn.pack(side="right", padx=4, pady=8)

        # Scroll List
        self.scroll = ctk.CTkScrollableFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border"],
        )
        self.scroll.pack(fill="both", expand=True)

        ctk.CTkLabel(
            self.scroll,
            text="Haz clic en '🔍 Escanear PKGs' para auditar el espacio ocupado por paquetes .PKG en tu PS3.",
            text_color=THEME["text_muted"],
            font=font_ui(12),
        ).pack(pady=48)

    def set_items(self, items: list[RemotePkgItem]) -> None:
        self.items = items
        self._check_vars = {it.full_path: ctk.IntVar(value=1 if it.selected else 0) for it in items}
        self.render_list()

    def scan_remote_pkgs_async(self) -> None:
        ip_ps3 = self.app.get_ip()
        selected_folder = self.folder_combo.get()
        if selected_folder == PKG_SCAN_PRESETS[0]:
            folders = ["/dev_hdd0/packages", "/dev_hdd0/PKG", "/dev_hdd0/tmp/downloader"]
            custom_path = self.app.queue_view.path_entry.get().strip()
            if custom_path and custom_path not in folders:
                folders.insert(0, custom_path)
        else:
            folders = [selected_folder]

        self.scan_btn.configure(state="disabled", text="⏳ Escaneando...")
        passive = self.app.queue_view.pasv_check.get() == 1

        def _worker():
            found = self.app.ftp_service.scan_remote_pkgs(ip_ps3, folders, passive=passive)
            total_gb = sum(i.size_bytes for i in found) / (1024**3)
            self.app.telemetry.pkgs_remote_count = len(found)
            self.app.telemetry.pkgs_remote_gb = total_gb
            self.app.log(f"🧹 [GESTOR-PKG] {len(found)} paquete(s) detectados ({total_gb:.2f} GB recuperables).")

            def _done():
                self.scan_btn.configure(state="normal", text="🔍 Escanear PKGs")
                self.select_all_var.set(0)
                self.set_items(found)
                self.app.refresh_telemetry_ui()

            self.app.after(0, _done)

        threading.Thread(target=_worker, daemon=True).start()

    def render_list(self) -> None:
        for ch in self.scroll.winfo_children():
            ch.destroy()

        query = self.search_entry.get().strip().lower()
        order = self.sort_combo.get()

        filtered = [
            it for it in self.items if not query or query in it.name.lower() or query in it.folder.lower()
        ]
        if order == "Mayor Tamaño Primero":
            filtered.sort(key=lambda x: x.size_bytes, reverse=True)
        elif order == "Menor Tamaño Primero":
            filtered.sort(key=lambda x: x.size_bytes)
        else:
            filtered.sort(key=lambda x: x.name.lower())

        total_bytes = sum(i.size_bytes for i in self.items)
        total_gb = total_bytes / (1024**3)
        hdd_free = self.app.telemetry.hdd_free_gb or 0.0

        self.summary_title.configure(
            text=(
                f"📦 {len(self.items)} PKG(s)  •  "
                f"Ocupando: {total_gb:.2f} GB  •  "
                f"Libre tras limpiar: ~{hdd_free + total_gb:.1f} GB"
            )
        )

        if not filtered:
            ctk.CTkLabel(
                self.scroll,
                text="✨ No se encontraron archivos .PKG en las rutas seleccionadas.",
                text_color=THEME["text_muted"],
                font=font_ui(12),
            ).pack(pady=42)
            self._update_selected_button()
            return

        ip_ps3 = self.app.get_ip()
        max_bytes = max((i.size_bytes for i in filtered), default=1) or 1

        for item in filtered:
            var = self._check_vars.setdefault(item.full_path, ctk.IntVar(value=0))
            mb = item.size_bytes / (1024 * 1024)
            size_txt = f"{item.size_bytes / (1024**3):.2f} GB" if mb >= 1024 else f"{mb:.1f} MB"

            row = ctk.CTkFrame(
                self.scroll,
                corner_radius=8,
                fg_color=THEME["bg_card"],
                border_width=1,
                border_color=THEME["border_subtle"],
            )
            row.pack(fill="x", padx=4, pady=3)

            ctk.CTkCheckBox(
                row,
                text="",
                variable=var,
                width=24,
                checkbox_height=18,
                checkbox_width=18,
                command=self._update_selected_button,
            ).pack(side="left", padx=(12, 4), pady=10)

            info_col = ctk.CTkFrame(row, fg_color="transparent")
            info_col.pack(side="left", fill="x", expand=True, padx=4, pady=6)

            ctk.CTkLabel(
                info_col,
                text=f"📦 {item.name}",
                font=font_mono(12, "bold"),
                text_color=THEME["text_primary"],
                anchor="w",
            ).pack(fill="x")

            sub = ctk.CTkFrame(info_col, fg_color="transparent")
            sub.pack(fill="x", pady=(2, 0))

            ctk.CTkLabel(
                sub, text=f"📂 {item.folder}", font=font_ui(10), text_color=THEME["text_muted"]
            ).pack(side="left", padx=(0, 12))

            bar = ctk.CTkProgressBar(
                sub, width=130, height=6, corner_radius=3, progress_color=THEME["accent_amber"], fg_color=THEME["bg_input"]
            )
            bar.pack(side="left", pady=4)
            bar.set(min(max(item.size_bytes / max_bytes, 0.04), 1.0))

            ctk.CTkLabel(
                row, text=size_txt, font=font_ui(12, "bold"), text_color="#38BDF8", width=92
            ).pack(side="left", padx=8)

            ctk.CTkButton(
                row,
                text="💿 Instalar",
                width=88,
                height=28,
                corner_radius=7,
                fg_color=THEME["accent_green"],
                hover_color=THEME["accent_green_hover"],
                font=font_ui(11, "bold"),
                command=lambda r=item.folder, fn=item.name: threading.Thread(
                    target=self.app.webman_client.install_and_monitor_pkg,
                    args=(ip_ps3, r, fn, self.app.queue_view.notify_ps3_check.get() == 1),
                    daemon=True,
                ).start(),
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                row,
                text="🗑️ Liberar",
                width=84,
                height=28,
                corner_radius=7,
                fg_color=THEME["accent_red"],
                hover_color=THEME["accent_red_hover"],
                font=font_ui(11, "bold"),
                command=lambda it=item: self._delete_items([it]),
            ).pack(side="left", padx=(3, 12))

        self._update_selected_button()

    def _toggle_select_all(self) -> None:
        val = self.select_all_var.get()
        for var in self._check_vars.values():
            var.set(val)
        self._update_selected_button()

    def _get_selected_items(self) -> list[RemotePkgItem]:
        return [it for it in self.items if self._check_vars.get(it.full_path, ctk.IntVar(value=0)).get() == 1]

    def _update_selected_button(self) -> None:
        selected = self._get_selected_items()
        total_b = sum(it.size_bytes for it in selected)
        mb = total_b / (1024 * 1024)
        size_txt = f"{total_b / (1024**3):.2f} GB" if mb >= 1024 else f"{mb:.1f} MB"
        self.delete_sel_btn.configure(text=f"🗑️ Borrar Seleccionados ({len(selected)} • {size_txt})")

    def delete_selected_async(self) -> None:
        selected = self._get_selected_items()
        if not selected:
            self.app.log("⚠️ Selecciona al menos un archivo .PKG para liberar espacio.")
            return
        self._delete_items(selected)

    def purge_all_async(self) -> None:
        if not self.items:
            self.app.log("⚠️ No hay archivos .PKG listados para purgar.")
            return
        self._delete_items(list(self.items))

    def _delete_items(self, targets: list[RemotePkgItem]) -> None:
        ip_ps3 = self.app.get_ip()
        passive = self.app.queue_view.pasv_check.get() == 1
        notify = self.app.queue_view.notify_ps3_check.get() == 1
        self.delete_sel_btn.configure(state="disabled")
        self.purge_btn.configure(state="disabled")

        def _worker():
            deleted_ok, freed_bytes = self.app.ftp_service.delete_remote_pkgs(ip_ps3, targets, passive=passive)
            mb = freed_bytes / (1024 * 1024)
            txt_freed = f"{freed_bytes / (1024**3):.2f} GB" if mb >= 1024 else f"{mb:.1f} MB"
            self.app.log(f"🎉 [LIMPIEZA COMPLETA] {deleted_ok} paquete(s) eliminados. Espacio liberado: {txt_freed}")
            if notify and deleted_ok > 0:
                self.app.webman_client.notify_tv(ip_ps3, f"Espacio liberado: {txt_freed} ({deleted_ok} PKGs)")
            self.app.poll_telemetry_once(force_ftp=False)
            self.app.after(
                0,
                lambda: (
                    self.delete_sel_btn.configure(state="normal"),
                    self.purge_btn.configure(state="normal"),
                    self.scan_remote_pkgs_async(),
                ),
            )

        threading.Thread(target=_worker, daemon=True).start()
