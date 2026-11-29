"""View 5: Deep Telemetry, Live Thermal Curve, Fan API Controls, OSD Messaging & Power Actions."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import quote

import customtkinter as ctk

from ps3_center.models import TelemetryData
from ps3_center.ui.theme import THEME, color_for_temp, font_ui
from ps3_center.ui.widgets.thermal_chart import ThermalChart

if TYPE_CHECKING:
    from ps3_center.ui.app import PS3CommandCenterApp


class TelemetryView(ctk.CTkFrame):
    """Real-time thermal curve, fan policy controls, TV OSD messaging, and power management."""

    def __init__(self, master, app: "PS3CommandCenterApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1), weight=1, uniform="telcol")
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        self._build_ui()

    def _build_ui(self) -> None:
        # Card 1: Thermal Sensors + Dual Curve
        sens_card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        sens_card.grid(row=0, column=0, padx=(0, 6), pady=(0, 8), sticky="nsew")

        ctk.CTkLabel(
            sens_card,
            text="🌡️ Sensores Térmicos, Curva en Vivo & HDD0",
            font=font_ui(13, "bold"),
            text_color="#60A5FA",
        ).pack(anchor="w", padx=14, pady=(8, 4))

        self.lbl_cpu = ctk.CTkLabel(sens_card, text="Procesador CELL: -- °C", font=font_ui(11, "bold"))
        self.lbl_cpu.pack(anchor="w", padx=14)
        self.bar_cpu = ctk.CTkProgressBar(
            sens_card, height=7, corner_radius=4, progress_color=THEME["accent_green"], fg_color=THEME["bg_input"]
        )
        self.bar_cpu.pack(fill="x", padx=14, pady=(1, 4))
        self.bar_cpu.set(0)

        self.lbl_rsx = ctk.CTkLabel(sens_card, text="Chip Gráfico RSX: -- °C", font=font_ui(11, "bold"))
        self.lbl_rsx.pack(anchor="w", padx=14)
        self.bar_rsx = ctk.CTkProgressBar(
            sens_card, height=7, corner_radius=4, progress_color=THEME["accent_purple"], fg_color=THEME["bg_input"]
        )
        self.bar_rsx.pack(fill="x", padx=14, pady=(1, 4))
        self.bar_rsx.set(0)

        self.lbl_hdd = ctk.CTkLabel(
            sens_card, text="Disco Interno (/dev_hdd0): -- GB Libres", font=font_ui(11, "bold"), text_color=THEME["accent_amber"]
        )
        self.lbl_hdd.pack(anchor="w", padx=14)
        self.bar_hdd = ctk.CTkProgressBar(
            sens_card, height=7, corner_radius=4, progress_color=THEME["accent_amber"], fg_color=THEME["bg_input"]
        )
        self.bar_hdd.pack(fill="x", padx=14, pady=(1, 6))
        self.bar_hdd.set(0)

        self.chart = ThermalChart(sens_card, height=84)
        self.chart.pack(fill="both", expand=True, padx=14, pady=(0, 4))

        self.lbl_sys_extra = ctk.CTkLabel(
            sens_card,
            text="🎮 Activo: XMB  |  💿 FW: --  |  ⏱️ Uptime: --  |  ⚡ Uso Total: --",
            font=font_ui(10),
            text_color=THEME["text_muted"],
            anchor="w",
        )
        self.lbl_sys_extra.pack(fill="x", padx=14, pady=(0, 8))

        # Card 2: Fan Policy Controls
        fan_card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        fan_card.grid(row=0, column=1, padx=(6, 0), pady=(0, 8), sticky="nsew")

        ctk.CTkLabel(
            fan_card,
            text="🌀 Control de Refrigeración (webMAN Fan API)",
            font=font_ui(14, "bold"),
            text_color="#34D399",
        ).pack(anchor="w", padx=14, pady=(10, 4))

        ctk.CTkLabel(
            fan_card,
            text="Configura políticas dinámicas o velocidad manual antes de sesiones largas o transferencias FTP:",
            font=font_ui(11),
            text_color=THEME["text_muted"],
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 12))

        presets = ctk.CTkFrame(fan_card, fg_color="transparent")
        presets.pack(fill="x", padx=14, pady=4)
        presets.grid_columnconfigure((0, 1), weight=1)

        fan_btns = [
            ("❄️ Auto 65°C (Frío)", "#059669", "#047857", "/cpursx.ps3?mode=a&fan=65", "Auto-Temp fijado en 65°C", 0, 0),
            ("🌡️ Auto 68°C (Balance)", "#0D9488", "#0F766E", "/cpursx.ps3?mode=a&fan=68", "Auto-Temp fijado en 68°C", 0, 1),
            ("⚙️ Modo SYSCON", "#475569", "#334155", "/cpursx.ps3?mode=s", "Modo SYSCON original activado", 1, 0),
            ("🚀 Turbo 80% (Máx)", "#D97706", "#B45309", "/cpursx.ps3?fan=80", "Ventilador fijado al 80%", 1, 1),
        ]
        for label, col_fg, col_hov, ep, msg, r, c in fan_btns:
            ctk.CTkButton(
                presets,
                text=label,
                height=36,
                corner_radius=8,
                fg_color=col_fg,
                hover_color=col_hov,
                font=font_ui(12, "bold"),
                command=lambda e=ep, m=msg: self.app.send_webman_command(e, m),
            ).grid(row=r, column=c, padx=4, pady=4, sticky="ew")

        manual_box = ctk.CTkFrame(
            fan_card,
            corner_radius=9,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        manual_box.pack(fill="x", padx=14, pady=(14, 12))

        manual_hdr = ctk.CTkFrame(manual_box, fg_color="transparent")
        manual_hdr.pack(fill="x", padx=12, pady=(10, 4))

        self.fan_slider_lbl = ctk.CTkLabel(
            manual_hdr, text="Velocidad Manual: 45%", font=font_ui(12, "bold"), text_color=THEME["text_primary"]
        )
        self.fan_slider_lbl.pack(side="left")

        ctk.CTkButton(
            manual_hdr,
            text="Aplicar % Manual",
            width=130,
            height=28,
            corner_radius=7,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(11, "bold"),
            command=self._apply_manual_fan,
        ).pack(side="right")

        self.fan_slider = ctk.CTkSlider(
            manual_box,
            from_=25,
            to=85,
            number_of_steps=60,
            progress_color=THEME["accent_cyan"],
            command=lambda val: self.fan_slider_lbl.configure(text=f"Velocidad Manual: {int(val)}%"),
        )
        self.fan_slider.set(45)
        self.fan_slider.pack(fill="x", padx=12, pady=(6, 12))

        # Card 3: OSD Messaging & System/Power Actions
        tools_card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        tools_card.grid(row=1, column=0, columnspan=2, padx=0, pady=0, sticky="nsew")

        hdr_tools = ctk.CTkFrame(tools_card, fg_color="transparent")
        hdr_tools.pack(fill="x", padx=14, pady=(10, 6))

        ctk.CTkLabel(
            hdr_tools,
            text="🛠️ Notificaciones OSD en TV & Control de Energía",
            font=font_ui(14, "bold"),
            text_color=THEME["accent_amber"],
        ).pack(side="left")

        self.unlock_power_switch = ctk.CTkSwitch(
            hdr_tools,
            text="Desbloquear botones de energía",
            font=font_ui(11),
            progress_color=THEME["accent_red"],
            command=self._toggle_power_lock,
        )
        self.unlock_power_switch.pack(side="right")

        osd_row = ctk.CTkFrame(tools_card, fg_color="transparent")
        osd_row.pack(fill="x", padx=14, pady=(0, 6))

        self.osd_entry = ctk.CTkEntry(
            osd_row,
            placeholder_text="Escribe un mensaje para mostrar en el televisor (OSD Popup)...",
            height=30,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
        )
        self.osd_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            osd_row,
            text="💬 Enviar a TV + Beep",
            width=165,
            height=30,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(11, "bold"),
            command=self._send_osd,
        ).pack(side="right")

        actions_grid = ctk.CTkFrame(tools_card, fg_color="transparent")
        actions_grid.pack(fill="x", padx=14, pady=(0, 10))
        actions_grid.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkButton(
            actions_grid, text="🔄 Refrescar XML", height=30, corner_radius=8, fg_color=THEME["accent_blue"],
            font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/refresh.ps3", "Refrescando lista de juegos webMAN...")
        ).grid(row=0, column=0, padx=4, pady=3, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="⏏️ Desmontar Disco", height=30, corner_radius=8, fg_color="#6366F1",
            font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/mount.ps3/unmount", "Juego/Disco virtual desmontado")
        ).grid(row=0, column=1, padx=4, pady=3, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="📊 Popup FPS In-Game", height=30, corner_radius=8, fg_color=THEME["accent_purple"],
            font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/popup.ps3", "Mostrando overlay de temperaturas y FPS en TV")
        ).grid(row=0, column=2, padx=4, pady=3, sticky="ew")

        ctk.CTkButton(
            actions_grid, text="📡 Sincronizar Todo", height=30, corner_radius=8, fg_color=THEME["accent_cyan_hover"],
            font=font_ui(11, "bold"),
            command=self.app.sync_all_async
        ).grid(row=0, column=3, padx=4, pady=3, sticky="ew")

        self.soft_reboot_btn = ctk.CTkButton(
            actions_grid, text="♻️ Reinicio Suave", height=30, corner_radius=8,
            fg_color="#D97706", hover_color="#B45309", state="disabled", font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/restart.ps3", "Reinicio suave enviado a PS3")
        )
        self.soft_reboot_btn.grid(row=1, column=0, padx=4, pady=3, sticky="ew")

        self.hard_reboot_btn = ctk.CTkButton(
            actions_grid, text="⚡ Reinicio Completo", height=30, corner_radius=8,
            fg_color="#B45309", hover_color="#92400E", state="disabled", font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/reboot.ps3", "Reinicio completo enviado a PS3")
        )
        self.hard_reboot_btn.grid(row=1, column=1, padx=4, pady=3, sticky="ew")

        self.shutdown_btn = ctk.CTkButton(
            actions_grid, text="⏻ Apagar Consola PS3 Remotamente", height=30, corner_radius=8,
            fg_color=THEME["accent_red_hover"], hover_color="#B91C1C", state="disabled", font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command("/shutdown.ps3", "Orden de apagado enviada a PS3")
        )
        self.shutdown_btn.grid(row=1, column=2, columnspan=2, padx=4, pady=3, sticky="ew")

    def _toggle_power_lock(self) -> None:
        state = "normal" if self.unlock_power_switch.get() == 1 else "disabled"
        self.soft_reboot_btn.configure(state=state)
        self.hard_reboot_btn.configure(state=state)
        self.shutdown_btn.configure(state=state)

    def _apply_manual_fan(self) -> None:
        pct = int(self.fan_slider.get())
        self.app.send_webman_command(f"/cpursx.ps3?fan={pct}", f"Velocidad de ventilador ajustada a {pct}%")

    def _send_osd(self) -> None:
        text = self.osd_entry.get().strip()
        if not text:
            return
        self.osd_entry.delete(0, "end")
        self.app.send_webman_command(f"/popup.ps3/{quote(text)}&snd=1", f"Mensaje OSD enviado a TV: '{text}'")

    def update_telemetry(self, data: TelemetryData, cpu_hist: list[int], rsx_hist: list[int]) -> None:
        if data.cpu_c is not None:
            c_cpu = color_for_temp(data.cpu_c)
            self.lbl_cpu.configure(text=f"Procesador CELL: {data.cpu_c} °C", text_color=c_cpu)
            self.bar_cpu.configure(progress_color=c_cpu)
            self.bar_cpu.set(min(max((data.cpu_c - 30) / 60, 0.05), 1.0))

        if data.rsx_c is not None:
            c_rsx = color_for_temp(data.rsx_c)
            self.lbl_rsx.configure(text=f"Chip Gráfico RSX: {data.rsx_c} °C", text_color=c_rsx)
            self.bar_rsx.configure(progress_color=c_rsx)
            self.bar_rsx.set(min(max((data.rsx_c - 30) / 60, 0.05), 1.0))

        if data.hdd_free_gb is not None:
            c_hdd = (
                THEME["accent_green"]
                if data.hdd_free_gb > 25
                else (THEME["accent_amber"] if data.hdd_free_gb > 10 else THEME["accent_red"])
            )
            used_pct = max(0.0, min(1.0, (data.hdd_total_gb - data.hdd_free_gb) / max(data.hdd_total_gb, 1.0)))
            self.lbl_hdd.configure(
                text=f"Disco Interno (/dev_hdd0): {data.hdd_free_gb:.2f} GB Libres de ~{data.hdd_total_gb:.0f} GB ({used_pct * 100:.1f}% Ocupado)",
                text_color=c_hdd,
            )
            self.bar_hdd.configure(progress_color=c_hdd)
            self.bar_hdd.set(used_pct)

        self.lbl_sys_extra.configure(
            text=f"🎮 Activo: {data.current_game[:28]}  |  💿 FW: {data.firmware}  |  ⏱️ Uptime: {data.uptime}  |  ⚡ Total: {data.total_on_time}"
        )
        self.chart.redraw(cpu_hist, rsx_hist)
