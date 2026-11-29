"""Top 6-card live telemetry HUD strip."""

from __future__ import annotations

import customtkinter as ctk

from ps3_center.models import TelemetryData
from ps3_center.ui.theme import THEME, color_for_temp, font_ui


class TelemetryHUD(ctk.CTkFrame):
    """Compact horizontal bar displaying live PS3 telemetry across 6 metric cards."""

    def __init__(self, master, **kwargs):
        super().__init__(
            master,
            corner_radius=12,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border"],
            **kwargs,
        )
        self.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1, uniform="hud")

        self.val_conn, self.sub_conn, self.dot_conn = self._create_card(
            0, "CONSOLA PS3", "Offline", "Esperando IP...", THEME["text_muted"]
        )
        self.val_cpu, self.sub_cpu, self.dot_cpu = self._create_card(
            1, "CELL CPU", "-- °C", "Objetivo < 70°C", "#38BDF8"
        )
        self.val_rsx, self.sub_rsx, self.dot_rsx = self._create_card(
            2, "RSX GPU", "-- °C", "Objetivo < 70°C", "#A855F7"
        )
        self.val_fan, self.sub_fan, self.dot_fan = self._create_card(
            3, "COOLER & RAM", "-- %", "RAM XMB: -- KB", THEME["accent_green"]
        )
        self.val_hdd, self.sub_hdd, self.dot_hdd = self._create_card(
            4, "ESPACIO HDD0", "-- GB", "Disco Interno", THEME["accent_amber"]
        )
        self.val_games, self.sub_games, self.dot_games = self._create_card(
            5, "BIBLIOTECA", "-- Juegos", "PKGs: 0 (0.0 GB)", THEME["accent_pink"]
        )

    def _create_card(self, col: int, title: str, initial_val: str, subtitle: str, accent: str):
        card = ctk.CTkFrame(
            self,
            corner_radius=9,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        card.grid(row=0, column=col, padx=5, pady=6, sticky="nsew")

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(7, 0))

        dot = ctk.CTkFrame(header, width=7, height=7, corner_radius=4, fg_color=accent)
        dot.pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            header, text=title, font=font_ui(10, "bold"), text_color=THEME["text_muted"]
        ).pack(side="left")

        val_lbl = ctk.CTkLabel(
            card, text=initial_val, font=font_ui(16, "bold"), text_color=accent, anchor="w"
        )
        val_lbl.pack(fill="x", padx=10, pady=(2, 0))

        sub_lbl = ctk.CTkLabel(
            card, text=subtitle, font=font_ui(10), text_color=THEME["text_muted"], anchor="w"
        )
        sub_lbl.pack(fill="x", padx=10, pady=(0, 7))

        return val_lbl, sub_lbl, dot

    def update_telemetry(self, data: TelemetryData) -> None:
        if not data.online:
            self.val_conn.configure(text="Offline", text_color=THEME["accent_red"])
            self.sub_conn.configure(text="Sin respuesta HTTP")
            self.dot_conn.configure(fg_color=THEME["accent_red"])

            for lbl, dot, txt in (
                (self.val_cpu, self.dot_cpu, "-- °C"),
                (self.val_rsx, self.dot_rsx, "-- °C"),
                (self.val_fan, self.dot_fan, "-- %"),
                (self.val_hdd, self.dot_hdd, "-- GB"),
                (self.val_games, self.dot_games, "-- Juegos"),
            ):
                lbl.configure(text=txt, text_color=THEME["text_muted"])
                dot.configure(fg_color=THEME["text_dim"])
            return

        c_cpu = color_for_temp(data.cpu_c)
        c_rsx = color_for_temp(data.rsx_c)

        self.val_conn.configure(text="Online", text_color=THEME["accent_green"])
        self.sub_conn.configure(text=f"wMM {data.webman_ver} • {data.uptime}")
        self.dot_conn.configure(fg_color=THEME["accent_green"])

        self.val_cpu.configure(text=f"{data.cpu_c} °C" if data.cpu_c is not None else "N/D", text_color=c_cpu)
        self.sub_cpu.configure(text="Óptimo" if (data.cpu_c or 0) < 68 else "Temperatura Alta")
        self.dot_cpu.configure(fg_color=c_cpu)

        self.val_rsx.configure(text=f"{data.rsx_c} °C" if data.rsx_c is not None else "N/D", text_color=c_rsx)
        self.sub_rsx.configure(text="Óptimo" if (data.rsx_c or 0) < 68 else "Temperatura Alta")
        self.dot_rsx.configure(fg_color=c_rsx)

        self.val_fan.configure(
            text=f"{data.fan_pct} %" if data.fan_pct is not None else "Auto", text_color="#38BDF8"
        )
        mem_txt = f"RAM: {data.mem_free_kb:,} KB" if data.mem_free_kb else data.current_game[:18]
        self.sub_fan.configure(text=mem_txt)
        self.dot_fan.configure(fg_color="#38BDF8")

        if data.hdd_free_gb is not None:
            c_hdd = (
                THEME["accent_green"]
                if data.hdd_free_gb > 25
                else (THEME["accent_amber"] if data.hdd_free_gb > 10 else THEME["accent_red"])
            )
            used_pct = max(0.0, min(100.0, ((data.hdd_total_gb - data.hdd_free_gb) / max(data.hdd_total_gb, 1.0)) * 100))
            self.val_hdd.configure(text=f"{data.hdd_free_gb:.1f} GB", text_color=c_hdd)
            self.sub_hdd.configure(text=f"Uso {used_pct:.0f}% de ~{data.hdd_total_gb:.0f} GB")
            self.dot_hdd.configure(fg_color=c_hdd)
        else:
            self.val_hdd.configure(text="Conectado", text_color=THEME["accent_amber"])
            self.sub_hdd.configure(text="Leyendo HDD0...")
            self.dot_hdd.configure(fg_color=THEME["accent_amber"])

        if data.games_count is not None:
            self.val_games.configure(text=f"{data.games_count} Títulos", text_color=THEME["accent_pink"])
        else:
            self.val_games.configure(text="Escaneando...", text_color=THEME["accent_pink"])
        self.sub_games.configure(text=f"PKGs: {data.pkgs_remote_count} ({data.pkgs_remote_gb:.1f} GB)")
        self.dot_games.configure(fg_color=THEME["accent_pink"])
