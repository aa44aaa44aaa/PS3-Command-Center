"""High-clarity real-time dual-line CELL/RSX thermal chart widget."""

from __future__ import annotations

from tkinter import Canvas

import customtkinter as ctk

from ps3_center.ui.theme import THEME


class ThermalChart(ctk.CTkFrame):
    """Canvas-based live temperature chart with reference grid, 70°C warning threshold, and legend."""

    def __init__(self, master, height: int = 128, **kwargs):
        super().__init__(
            master,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border"],
            **kwargs,
        )
        self.canvas = Canvas(
            self,
            height=height,
            bg=THEME["bg_input"],
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True, padx=6, pady=6)
        self._last_cpu: list[int] = []
        self._last_rsx: list[int] = []
        self.canvas.bind("<Configure>", lambda _e: self.redraw(self._last_cpu, self._last_rsx))

    def redraw(self, cpu_history: list[int], rsx_history: list[int]) -> None:
        self._last_cpu = list(cpu_history)
        self._last_rsx = list(rsx_history)
        if not self.canvas.winfo_exists():
            return

        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 320)
        h = max(c.winfo_height(), 100)

        pad_left = 36
        pad_right = 12
        pad_top = 20
        pad_bottom = 12
        plot_w = max(w - pad_left - pad_right, 60)
        plot_h = max(h - pad_top - pad_bottom, 40)

        min_t, max_t = 35.0, 85.0

        def temp_to_y(val: float) -> int:
            clamped = max(min_t, min(max_t, val))
            ratio = (clamped - min_t) / (max_t - min_t)
            return int(pad_top + plot_h * (1.0 - ratio))

        # Horizontal reference grid
        for ref_t in (40, 55, 70, 80):
            y = temp_to_y(ref_t)
            is_warn = ref_t == 70
            line_col = "#7C2D12" if is_warn else "#192234"
            dash = (4, 3) if is_warn else (2, 4)
            c.create_line(pad_left, y, w - pad_right, y, fill=line_col, dash=dash)
            c.create_text(
                pad_left - 6,
                y,
                text=f"{ref_t}°",
                anchor="e",
                fill="#F59E0B" if is_warn else "#58677C",
                font=("Consolas", 8),
            )

        # Top Legend
        c.create_oval(pad_left, 6, pad_left + 7, 13, fill="#38BDF8", outline="")
        c.create_text(pad_left + 12, 9, text="CELL CPU", anchor="w", fill="#CBD5E1", font=("Segoe UI", 8, "bold"))
        c.create_oval(pad_left + 84, 6, pad_left + 91, 13, fill="#A855F7", outline="")
        c.create_text(pad_left + 96, 9, text="RSX GPU", anchor="w", fill="#CBD5E1", font=("Segoe UI", 8, "bold"))
        c.create_text(
            w - pad_right, 9, text="Límite Ideal 70°C", anchor="e", fill="#F59E0B", font=("Segoe UI", 8)
        )

        if len(cpu_history) < 2:
            c.create_text(
                pad_left + plot_w // 2,
                pad_top + plot_h // 2,
                text="Recopilando historial térmico en vivo...",
                fill="#58677C",
                font=("Segoe UI", 9),
            )
            return

        max_pts = 30
        cpu_pts = cpu_history[-max_pts:]
        rsx_pts = rsx_history[-max_pts:]
        step_x = plot_w / max(len(cpu_pts) - 1, 1)

        def to_coords(vals: list[int]) -> list[int]:
            coords: list[int] = []
            for idx, v in enumerate(vals):
                x = int(pad_left + idx * step_x)
                y = temp_to_y(float(v if v is not None else 45))
                coords.extend([x, y])
            return coords

        c_rsx = to_coords(rsx_pts)
        c_cpu = to_coords(cpu_pts)

        if len(c_rsx) >= 4:
            c.create_line(*c_rsx, fill="#A855F7", width=2.2, smooth=True)
            c.create_oval(c_rsx[-2] - 3, c_rsx[-1] - 3, c_rsx[-2] + 3, c_rsx[-1] + 3, fill="#A855F7", outline="#F8FAFC")
        if len(c_cpu) >= 4:
            c.create_line(*c_cpu, fill="#38BDF8", width=2.2, smooth=True)
            c.create_oval(c_cpu[-2] - 3, c_cpu[-1] - 3, c_cpu[-2] + 3, c_cpu[-1] + 3, fill="#38BDF8", outline="#F8FAFC")
