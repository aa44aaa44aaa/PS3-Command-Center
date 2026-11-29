"""View 3: PS3 Game Library with native PARAM.SFO reader, ICON0 covers, ISOs & RAP/EDAT injector."""

from __future__ import annotations

import os
import threading
from tkinter import filedialog
from typing import TYPE_CHECKING
from urllib.parse import quote

import customtkinter as ctk

from ps3_center.config import PIL_AVAILABLE
from ps3_center.models import InstalledGame
from ps3_center.ui.theme import THEME, font_mono, font_ui

if PIL_AVAILABLE:
    from PIL import Image

if TYPE_CHECKING:
    from ps3_center.ui.app import PS3CommandCenterApp


class LibraryView(ctk.CTkFrame):
    """Displays installed PS3 games & ISOs with cover art, search, Play/Mount and RAP uploader."""

    def __init__(self, master, app: "PS3CommandCenterApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.games: list[InstalledGame] = []
        self._img_refs: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        header = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        header.pack(fill="x", pady=(0, 8))

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=14, pady=12)

        self.icons_chk = ctk.CTkCheckBox(
            right, text="Carátulas ICON0", font=font_ui(11, "bold"), checkbox_height=18, checkbox_width=18
        )
        self.icons_chk.select()
        self.icons_chk.pack(side="left", padx=(0, 10))

        self.rap_btn = ctk.CTkButton(
            right,
            text="🔑 Subir .RAP / .EDAT",
            height=32,
            width=150,
            corner_radius=8,
            fg_color=THEME["accent_cyan"],
            hover_color=THEME["accent_cyan_hover"],
            font=font_ui(11, "bold"),
            command=self.upload_raps_async,
        )
        self.rap_btn.pack(side="left", padx=(0, 8))

        self.scan_btn = ctk.CTkButton(
            right,
            text="🔎 Escanear SFO",
            height=32,
            width=142,
            corner_radius=8,
            fg_color=THEME["accent_purple"],
            hover_color=THEME["accent_purple_hover"],
            font=font_ui(12, "bold"),
            command=self.scan_games_async,
        )
        self.scan_btn.pack(side="left")

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=14, pady=12)

        self.summary_lbl = ctk.CTkLabel(
            left,
            text="🎮 Biblioteca PS3: -- Títulos instalados",
            font=font_ui(14, "bold"),
            text_color=THEME["text_primary"],
            anchor="w",
        )
        self.summary_lbl.pack(fill="x")

        ctk.CTkLabel(
            left,
            text="Lector PARAM.SFO + ICON0.PNG por FTP, licencias .RAP/.EDAT y lanzamiento directo /play.ps3.",
            font=font_ui(11),
            text_color=THEME["text_muted"],
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # Filter bar
        filter_bar = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card_alt"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        filter_bar.pack(fill="x", pady=(0, 8))

        self.search_entry = ctk.CTkEntry(
            filter_bar,
            placeholder_text="🔎 Buscar por título, Title ID o formato (God of War, BCUS, NPUB, PS3ISO)...",
            width=420,
            height=28,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
        )
        self.search_entry.pack(side="left", padx=12, pady=8)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.render_games())

        self.type_filter = ctk.CTkComboBox(
            filter_bar,
            width=150,
            height=28,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            values=["Todos", "PSN / HDD0", "Solo ISOs"],
            command=lambda _v: self.render_games(),
        )
        self.type_filter.set("Todos")
        self.type_filter.pack(side="left", padx=6, pady=8)

        ctk.CTkButton(
            filter_bar,
            text="♻️ Limpiar Caché SFO",
            height=28,
            width=150,
            corner_radius=7,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            font=font_ui(11),
            command=self._clear_cache,
        ).pack(side="right", padx=12, pady=8)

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
            text="Pulsa '🔎 Escanear PARAM.SFO' para leer nombres reales, versiones y carátulas directamente de tu PS3.",
            text_color=THEME["text_muted"],
            font=font_ui(12),
        ).pack(pady=48)

    def set_games(self, games: list[InstalledGame]) -> None:
        self.games = games
        self.render_games()

    def _clear_cache(self) -> None:
        self.app.sfo_cache.clear()
        self.app.state_store.clear_sfo_cache()
        self.app.log("♻️ Caché de PARAM.SFO limpiado. El próximo escaneo leerá todo directo de la PS3.")

    def upload_raps_async(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Seleccionar licencia(s) .RAP o .EDAT para /dev_hdd0/exdata",
            filetypes=[("Licencias PS3 (RAP / EDAT)", "*.rap *.RAP *.edat *.EDAT"), ("Todos los archivos", "*.*")],
        )
        if not paths:
            return
        ip_ps3 = self.app.get_ip()
        passive = self.app.queue_view.pasv_check.get() == 1
        notify = self.app.queue_view.notify_ps3_check.get() == 1
        self.rap_btn.configure(state="disabled", text="⏳ Subiendo...")

        def _worker():
            try:
                count = self.app.ftp_service.upload_rap_licenses(ip_ps3, list(paths), passive=passive)
                if notify and count > 0:
                    self.app.webman_client.notify_tv(ip_ps3, f"{count} licencia(s) RAP instaladas en exdata")
            except Exception as exc:
                self.app.log(f"❌ Error subiendo licencias .RAP a /dev_hdd0/exdata: {exc}")
            finally:
                self.app.after(0, lambda: self.rap_btn.configure(state="normal", text="🔑 Subir .RAP / .EDAT"))

        threading.Thread(target=_worker, daemon=True).start()

    def scan_games_async(self) -> None:
        ip_ps3 = self.app.get_ip()
        passive = self.app.queue_view.pasv_check.get() == 1
        dl_icons = (self.icons_chk.get() == 1) and PIL_AVAILABLE
        self.scan_btn.configure(state="disabled", text="⏳ Leyendo SFO...")

        def _worker():
            try:
                games = self.app.ftp_service.scan_installed_games(
                    ip_ps3=ip_ps3,
                    sfo_cache=self.app.sfo_cache,
                    download_icons=dl_icons,
                    passive=passive,
                    on_progress=lambda i, t, cid: self.app.after(
                        0, lambda: self.scan_btn.configure(text=f"⏳ SFO ({i}/{t}) {cid}")
                    ),
                )
                self.app.state_store.save_sfo_cache(self.app.sfo_cache)
                self.app.telemetry.games_count = len(games)
                self.app.log(f"🎮 [PARAM.SFO] Auditoría completa: {len(games)} título(s) identificados.")

                def _done():
                    self.scan_btn.configure(state="normal", text="🔎 Escanear PARAM.SFO")
                    self.set_games(games)
                    self.app.refresh_telemetry_ui()

                self.app.after(0, _done)
            except Exception as exc:
                self.app.log(f"⚠️ Error leyendo juegos por FTP: {exc}")
                self.app.after(0, lambda: self.scan_btn.configure(state="normal", text="🔎 Escanear PARAM.SFO"))

        threading.Thread(target=_worker, daemon=True).start()

    def render_games(self) -> None:
        for ch in self.scroll.winfo_children():
            ch.destroy()
        self._img_refs.clear()

        query = self.search_entry.get().strip().lower()
        t_filter = self.type_filter.get()

        filtered = []
        for g in self.games:
            if t_filter == "Solo ISOs" and not g.mountable:
                continue
            if t_filter == "PSN / HDD0" and g.mountable:
                continue
            if query and not (
                query in g.title.lower() or query in g.code.lower() or query in g.category_label.lower()
            ):
                continue
            filtered.append(g)

        self.summary_lbl.configure(text=f"🎮 Biblioteca PS3: {len(self.games)} Títulos detectados ({len(filtered)} visibles)")

        if not filtered:
            ctk.CTkLabel(
                self.scroll,
                text="No hay títulos que coincidan o aún no has escaneado la consola.",
                text_color=THEME["text_muted"],
                font=font_ui(12),
            ).pack(pady=42)
            return

        for g in filtered:
            card = ctk.CTkFrame(
                self.scroll,
                corner_radius=9,
                fg_color=THEME["bg_card"],
                border_width=1,
                border_color=THEME["border_subtle"],
            )
            card.pack(fill="x", padx=4, pady=3)

            # Thumbnail or icon tile
            if PIL_AVAILABLE and g.icon_path and os.path.exists(g.icon_path):
                try:
                    pil_img = Image.open(g.icon_path)
                    ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(76, 42))
                    self._img_refs.append(ctk_img)
                    ctk.CTkLabel(card, image=ctk_img, text="").pack(side="left", padx=(10, 8), pady=8)
                except Exception:
                    self._build_icon_badge(card, g)
            else:
                self._build_icon_badge(card, g)

            text_col = ctk.CTkFrame(card, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True, padx=4, pady=7)

            ctk.CTkLabel(
                text_col, text=g.title, anchor="w", font=font_ui(13, "bold"), text_color=THEME["text_primary"]
            ).pack(fill="x")

            meta = f"{g.code}  •  {g.version}  •  {g.path}"
            ctk.CTkLabel(
                text_col, text=meta, anchor="w", font=font_mono(10), text_color=THEME["text_muted"]
            ).pack(fill="x", pady=(1, 0))

            cat_pill = ctk.CTkFrame(
                card,
                corner_radius=6,
                fg_color="#10253A" if not g.mountable else "#251A3E",
            )
            cat_pill.pack(side="left", padx=8)
            ctk.CTkLabel(
                cat_pill,
                text=g.category_label,
                font=font_ui(10, "bold"),
                text_color="#38BDF8" if not g.mountable else "#C4B5FD",
            ).pack(padx=8, pady=3)

            ctk.CTkButton(
                card,
                text="▶ Jugar",
                width=82,
                height=28,
                corner_radius=7,
                fg_color=THEME["accent_green"],
                hover_color=THEME["accent_green_hover"],
                font=font_ui(11, "bold"),
                command=lambda p=g.path, t=g.title: self.app.send_webman_command(
                    f"/play.ps3{quote(p)}", f"Lanzando '{t}' en la PS3..."
                ),
            ).pack(side="right", padx=(4, 12), pady=6)

            if g.mountable:
                ctk.CTkButton(
                    card,
                    text="💿 Montar",
                    width=84,
                    height=28,
                    corner_radius=7,
                    fg_color=THEME["accent_blue"],
                    hover_color=THEME["accent_blue_hover"],
                    font=font_ui(11, "bold"),
                    command=lambda p=g.path, t=g.title: self.app.send_webman_command(
                        f"/mount.ps3{quote(p)}", f"Montando '{t}' en XMB..."
                    ),
                ).pack(side="right", padx=2, pady=6)

    def _build_icon_badge(self, parent, game: InstalledGame) -> None:
        tile = ctk.CTkFrame(
            parent,
            width=54,
            height=40,
            corner_radius=7,
            fg_color="#1A2438" if not game.mountable else "#231B38",
        )
        tile.pack_propagate(False)
        tile.pack(side="left", padx=(10, 8), pady=8)
        ctk.CTkLabel(
            tile, text="💿" if game.mountable else "🎮", font=font_ui(18)
        ).pack(expand=True)
