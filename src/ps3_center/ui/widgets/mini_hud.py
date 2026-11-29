"""Always-on-top draggable Floating Mini-HUD widget."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from ps3_center.ui.theme import THEME, font_ui


class FloatingMiniWidget(ctk.CTkToplevel):
    """Compact floating overlay showing live transfer progress and PS3 thermal telemetry."""

    def __init__(self, master, restore_callback: Callable[[], None]):
        super().__init__(master)
        self.restore_callback = restore_callback
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.96)
        except Exception:
            pass

        self.compact_w, self.compact_h = 390, 72
        self.expanded_w, self.expanded_h = 420, 188

        screen_w = self.winfo_screenwidth()
        self.pos_x = screen_w - self.expanded_w - 28
        self.pos_y = 56
        self.geometry(f"{self.compact_w}x{self.compact_h}+{self.pos_x}+{self.pos_y}")

        self._drag_x = 0
        self._drag_y = 0
        self._hover_job: Optional[str] = None
        self._build_ui()

    def _build_ui(self) -> None:
        self.main_card = ctk.CTkFrame(
            self,
            corner_radius=12,
            border_width=1,
            border_color=THEME["accent_blue"],
            fg_color=THEME["bg_main"],
        )
        self.main_card.pack(fill="both", expand=True)

        self.top_row = ctk.CTkFrame(self.main_card, fg_color="transparent")
        self.top_row.pack(fill="x", padx=12, pady=(9, 3))

        self.mini_status_lbl = ctk.CTkLabel(
            self.top_row, text="Listo", font=font_ui(12, "bold"), text_color="#60A5FA"
        )
        self.mini_status_lbl.pack(side="left")

        self.mini_temp_lbl = ctk.CTkLabel(
            self.top_row,
            text="PS3: --°C | HDD: --GB",
            font=font_ui(11, "bold"),
            text_color=THEME["accent_green"],
        )
        self.mini_temp_lbl.pack(side="left", padx=10)

        self.mini_percent_lbl = ctk.CTkLabel(
            self.top_row, text="0.0%", font=font_ui(13, "bold"), text_color=THEME["text_primary"]
        )
        self.mini_percent_lbl.pack(side="right")

        self.mini_bar = ctk.CTkProgressBar(
            self.main_card, height=8, corner_radius=4, fg_color=THEME["bg_input"]
        )
        self.mini_bar.pack(fill="x", padx=12, pady=(2, 8))
        self.mini_bar.set(0)

        self.details_frame = ctk.CTkFrame(self.main_card, fg_color="transparent")
        self.mini_file_lbl = ctk.CTkLabel(
            self.details_frame,
            text="📦 Archivo: Ninguno en proceso",
            font=font_ui(11, "bold"),
            text_color=THEME["text_secondary"],
            anchor="w",
        )
        self.mini_file_lbl.pack(fill="x", pady=(2, 2))

        self.mini_metrics_lbl = ctk.CTkLabel(
            self.details_frame,
            text="0.0 / 0.0 MB  •  0.00 MB/s  •  ETA: --:--",
            font=font_ui(11),
            text_color=THEME["text_muted"],
            anchor="w",
        )
        self.mini_metrics_lbl.pack(fill="x", pady=(0, 8))

        bottom_bar = ctk.CTkFrame(self.details_frame, fg_color="transparent")
        bottom_bar.pack(fill="x")

        self.mini_queue_lbl = ctk.CTkLabel(
            bottom_bar, text="Cola: 0/0", font=font_ui(11, "bold"), text_color=THEME["accent_amber"]
        )
        self.mini_queue_lbl.pack(side="left")

        self.restore_btn = ctk.CTkButton(
            bottom_bar,
            text="↗ Abrir Command Center",
            height=26,
            width=165,
            corner_radius=7,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(11, "bold"),
            command=self.restore_callback,
        )
        self.restore_btn.pack(side="right")

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

        for widget in (
            self.main_card,
            self.top_row,
            self.mini_status_lbl,
            self.mini_temp_lbl,
            self.mini_percent_lbl,
            self.mini_bar,
            self.mini_file_lbl,
            self.mini_metrics_lbl,
        ):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._do_drag)
            widget.bind("<Double-Button-1>", lambda _e: self.restore_callback())

    def _start_drag(self, event) -> None:
        self._drag_x = event.x_root - self.winfo_x()
        self._drag_y = event.y_root - self.winfo_y()

    def _do_drag(self, event) -> None:
        self.pos_x = event.x_root - self._drag_x
        self.pos_y = event.y_root - self._drag_y
        self.geometry(f"{self.winfo_width()}x{self.winfo_height()}+{self.pos_x}+{self.pos_y}")

    def expand_view(self) -> None:
        if not self.details_frame.winfo_ismapped():
            self.details_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))
            self.geometry(f"{self.expanded_w}x{self.expanded_h}+{self.pos_x}+{self.pos_y}")

    def _on_enter(self, _event=None) -> None:
        if self._hover_job:
            self.after_cancel(self._hover_job)
            self._hover_job = None
        self.expand_view()

    def _on_leave(self, _event=None) -> None:
        if self._hover_job:
            self.after_cancel(self._hover_job)
        self._hover_job = self.after(140, self._check_pointer_left)

    def _check_pointer_left(self) -> None:
        if not self.winfo_exists():
            return
        mx, my = self.winfo_pointerxy()
        wx, wy = self.winfo_rootx(), self.winfo_rooty()
        ww, wh = self.winfo_width(), self.winfo_height()
        if not (wx <= mx <= wx + ww and wy <= my <= wy + wh):
            self.details_frame.pack_forget()
            self.geometry(f"{self.compact_w}x{self.compact_h}+{self.pos_x}+{self.pos_y}")

    def update_transfer(
        self, short_status: str, pct: float, filename: str, metrics_text: str, queue_text: str, color: str
    ) -> None:
        if not self.winfo_exists():
            return
        self.mini_status_lbl.configure(text=short_status, text_color=color)
        self.mini_percent_lbl.configure(text=f"{pct * 100:.1f}%")
        self.mini_bar.configure(progress_color=color)
        self.mini_bar.set(pct)
        self.main_card.configure(border_color=color)

        short_name = filename if len(filename) <= 42 else filename[:39] + "..."
        self.mini_file_lbl.configure(text=f"📦 {short_name}")
        self.mini_metrics_lbl.configure(text=metrics_text)
        self.mini_queue_lbl.configure(text=queue_text)

    def update_telemetry(
        self, cpu: Optional[int], rsx: Optional[int], hdd_free: Optional[float], temp_color: str
    ) -> None:
        if not self.winfo_exists():
            return
        if cpu is not None and rsx is not None:
            hdd_txt = f" | 💾 {hdd_free:.0f}G" if hdd_free is not None else ""
            self.mini_temp_lbl.configure(text=f"🔥 {cpu}°/{rsx}°C{hdd_txt}", text_color=temp_color)
        else:
            self.mini_temp_lbl.configure(text="PS3: Offline", text_color=THEME["text_muted"])
