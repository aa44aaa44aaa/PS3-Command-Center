"""View 4: webMAN MOD Suite — Virtual DualShock 3, PSN Syscalls, LEDs/Buzzer, XMB Screenshot & Auto-Updater."""

from __future__ import annotations

import io
import os
import threading
import webbrowser
from typing import TYPE_CHECKING
from urllib.parse import quote

import customtkinter as ctk
import requests

from ps3_center.config import (
    CUSTOM_WEBMAN_ENDPOINTS,
    PIL_AVAILABLE,
    SCREENSHOT_DIR,
    WEBMAN_RELEASES_URL,
)
from ps3_center.ui.theme import THEME, font_mono, font_ui

if PIL_AVAILABLE:
    from PIL import Image

if TYPE_CHECKING:
    from ps3_center.ui.app import PS3CommandCenterApp


class WebMANView(ctk.CTkFrame):
    """Pro control suite for webMAN MOD endpoints, Virtual Pad, PSN safety, screenshots, and updates."""

    def __init__(self, master, app: "PS3CommandCenterApp"):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.screenshot_img_ref = None
        self.grid_columnconfigure((0, 1, 2), weight=1, uniform="wmcol")
        self.grid_rowconfigure(0, weight=1)
        self._build_ui()

    def _build_ui(self) -> None:
        self._build_col1_pad()
        self._build_col2_security()
        self._build_col3_screenshot_console()

    def _build_col1_pad(self) -> None:
        card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        card.grid(row=0, column=0, padx=(0, 6), pady=0, sticky="nsew")

        ctk.CTkLabel(
            card, text="🕹️ Virtual DualShock 3", font=font_ui(14, "bold"), text_color="#60A5FA"
        ).pack(anchor="w", padx=14, pady=(12, 2))

        self.kb_pad_switch = ctk.CTkSwitch(
            card,
            text="Teclado PC (Flechas / Enter / Backspace)",
            font=font_ui(11, "bold"),
            progress_color=THEME["accent_green"],
            command=self._toggle_kb_pad,
        )
        self.kb_pad_switch.pack(anchor="w", padx=14, pady=(4, 10))

        pad_matrix = ctk.CTkFrame(
            card,
            fg_color=THEME["bg_input"],
            corner_radius=10,
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        pad_matrix.pack(fill="x", padx=12, pady=4)
        pad_matrix.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6), weight=1)

        # Shoulders + PS
        self._pad_btn(pad_matrix, "L2", "l2", "#26334A", 0, 0, w=40, h=26)
        self._pad_btn(pad_matrix, "L1", "l1", "#334155", 0, 1, w=40, h=26)
        self._pad_btn(pad_matrix, "PS", "psbtn", THEME["accent_purple"], 0, 3, w=44, h=26, bold=True)
        self._pad_btn(pad_matrix, "R1", "r1", "#334155", 0, 5, w=40, h=26)
        self._pad_btn(pad_matrix, "R2", "r2", "#26334A", 0, 6, w=40, h=26)

        # D-Pad
        self._pad_btn(pad_matrix, "▲", "up", "#1E293B", 1, 1, w=38, h=32)
        self._pad_btn(pad_matrix, "◀", "left", "#1E293B", 2, 0, w=38, h=32)
        self._pad_btn(pad_matrix, "▶", "right", "#1E293B", 2, 2, w=38, h=32)
        self._pad_btn(pad_matrix, "▼", "down", "#1E293B", 3, 1, w=38, h=32)

        # Action Symbols (Authentic PS Colors)
        self._pad_btn(pad_matrix, "△", "triangle", "#059669", 1, 5, w=38, h=32, bold=True, size=14)
        self._pad_btn(pad_matrix, "□", "square", "#DB2777", 2, 4, w=38, h=32, bold=True, size=14)
        self._pad_btn(pad_matrix, "○", "circle", "#DC2626", 2, 6, w=38, h=32, bold=True, size=14)
        self._pad_btn(pad_matrix, "✕", "cross", "#2563EB", 3, 5, w=38, h=32, bold=True, size=14)

        sys_row = ctk.CTkFrame(card, fg_color="transparent")
        sys_row.pack(fill="x", padx=12, pady=(8, 6))
        sys_row.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkButton(
            sys_row, text="SELECT", height=28, corner_radius=7, fg_color="#26334A", hover_color="#334155",
            font=font_ui(10, "bold"), command=lambda: self.send_pad("select")
        ).grid(row=0, column=0, padx=2, sticky="ew")

        ctk.CTkButton(
            sys_row, text="START", height=28, corner_radius=7, fg_color="#26334A", hover_color="#334155",
            font=font_ui(10, "bold"), command=lambda: self.send_pad("start")
        ).grid(row=0, column=1, padx=2, sticky="ew")

        ctk.CTkButton(
            sys_row, text="L3+R3", height=28, corner_radius=7, fg_color="#334155", hover_color="#475569",
            font=font_ui(10, "bold"), command=lambda: self.send_pad("l3+r3")
        ).grid(row=0, column=2, padx=2, sticky="ew")

        ctk.CTkButton(
            sys_row, text="Salir XMB", height=28, corner_radius=7, fg_color="#991B1B", hover_color="#7F1D1D",
            font=font_ui(10, "bold"),
            command=lambda: self.app.send_webman_command("/xmb.ps3$exit", "Saliendo al menú XMB...")
        ).grid(row=0, column=3, padx=2, sticky="ew")

        # Divider
        ctk.CTkFrame(card, height=1, fg_color=THEME["border_subtle"]).pack(fill="x", padx=14, pady=8)

        # LEDs & Buzzer
        ctk.CTkLabel(
            card, text="💡 LEDs & Buzzer de Consola", font=font_ui(12, "bold"), text_color=THEME["accent_amber"]
        ).pack(anchor="w", padx=14, pady=(2, 6))

        led_grid = ctk.CTkFrame(card, fg_color="transparent")
        led_grid.pack(fill="x", padx=12, pady=(0, 12))
        led_grid.grid_columnconfigure((0, 1, 2), weight=1)

        leds = [
            ("🟢 Verde", "#059669", "/led.ps3?color=1&mode=1", "LED Verde Fijo", 0, 0),
            ("🟡 Ámbar", "#D97706", "/led.ps3?color=2&mode=1", "LED Ámbar (Rojo+Verde)", 0, 1),
            ("🔴 Alerta", "#DC2626", "/led.ps3?color=0&mode=2", "LED Rojo Parpadeo", 0, 2),
            ("🔊 1 Beep", "#334155", "/buzzer.ps3?snd=1", "Buzzer: 1 Beep", 1, 0),
            ("🔊 2 Beeps", "#334155", "/buzzer.ps3?snd=2", "Buzzer: 2 Beeps", 1, 1),
            ("🔊 3 Beeps", "#334155", "/buzzer.ps3?snd=3", "Buzzer: 3 Beeps", 1, 2),
        ]
        for label, color, ep, msg, r, c in leds:
            ctk.CTkButton(
                led_grid, text=label, height=28, corner_radius=7, fg_color=color, font=font_ui(11, "bold"),
                command=lambda e=ep, m=msg: self.app.send_webman_command(e, m)
            ).grid(row=r, column=c, padx=2, pady=3, sticky="ew")

    def _pad_btn(self, parent, text, code, color, row, col, w=38, h=30, bold=False, size=11):
        ctk.CTkButton(
            parent,
            text=text,
            width=w,
            height=h,
            corner_radius=7,
            fg_color=color,
            font=font_ui(size, "bold" if bold else "normal"),
            command=lambda b=code: self.send_pad(b),
        ).grid(row=row, column=col, padx=2, pady=3)

    def _build_col2_security(self) -> None:
        card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        card.grid(row=0, column=1, padx=4, pady=0, sticky="nsew")

        ctk.CTkLabel(
            card, text="🛡️ Seguridad PSN & CFW / HEN", font=font_ui(14, "bold"), text_color="#34D399"
        ).pack(anchor="w", padx=14, pady=(12, 2))

        ctk.CTkLabel(
            card,
            text="Protege tu cuenta antes de iniciar sesión en PSN:",
            font=font_ui(11),
            text_color=THEME["text_muted"],
        ).pack(anchor="w", padx=14, pady=(0, 8))

        grid = ctk.CTkFrame(card, fg_color="transparent")
        grid.pack(fill="x", padx=12)
        grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            grid,
            text="🛡️ Desactivar Syscalls + Borrar Historial",
            height=34,
            corner_radius=8,
            fg_color=THEME["accent_green_hover"],
            hover_color="#047857",
            font=font_ui(11, "bold"),
            command=lambda: self.app.send_webman_command(
                "/xmb.ps3$disable_syscalls", "Syscalls CFW desactivadas e historial borrado (Modo Seguro PSN)"
            ),
        ).grid(row=0, column=0, columnspan=2, padx=2, pady=3, sticky="ew")

        actions = [
            ("🧹 Borrar Historial", "#0284C7", "/delete.ps3?history", "Historial eliminado", 1, 0),
            ("🐍 Toggle Cobra", "#7C3AED", "/xmb.ps3$toggle_cobra", "Payload Cobra/Mamba conmutado", 1, 1),
            ("🔒 Bloquear PSN", "#B45309", "/xmb.ps3$block_servers", "Servidores PSN bloqueados", 2, 0),
            ("🔓 Restaurar PSN", "#334155", "/xmb.ps3$restore_servers", "Servidores PSN restaurados", 2, 1),
        ]
        for label, color, ep, msg, r, c in actions:
            ctk.CTkButton(
                grid, text=label, height=30, corner_radius=7, fg_color=color, font=font_ui(11, "bold"),
                command=lambda e=ep, m=msg: self.app.send_webman_command(e, m)
            ).grid(row=r, column=c, padx=2, pady=3, sticky="ew")

        ctk.CTkButton(
            grid,
            text="🛠️ Reconstruir Base de Datos PS3",
            height=28,
            corner_radius=7,
            fg_color="#334155",
            hover_color="#475569",
            font=font_ui(11),
            command=lambda: self.app.send_webman_command("/rebuild.ps3", "Reconstrucción de Base de Datos solicitada"),
        ).grid(row=3, column=0, columnspan=2, padx=2, pady=3, sticky="ew")

        # Native PS3 Downloader
        ctk.CTkFrame(card, height=1, fg_color=THEME["border_subtle"]).pack(fill="x", padx=14, pady=9)

        ctk.CTkLabel(
            card, text="☁️ Descargador Nativo PS3 (/download.ps3)", font=font_ui(12, "bold"), text_color="#38BDF8"
        ).pack(anchor="w", padx=14, pady=(0, 4))

        dl_row = ctk.CTkFrame(card, fg_color="transparent")
        dl_row.pack(fill="x", padx=12, pady=2)

        self.native_dl_entry = ctk.CTkEntry(
            dl_row,
            placeholder_text="URL directa http://...",
            height=30,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
        )
        self.native_dl_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            dl_row,
            text="⬇ Bajar",
            width=80,
            height=30,
            corner_radius=7,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(11, "bold"),
            command=self._send_native_download,
        ).pack(side="right")

        # GitHub Auto-Updater
        updater = ctk.CTkFrame(
            card,
            corner_radius=8,
            fg_color=THEME["bg_input"],
            border_width=1,
            border_color=THEME["border_subtle"],
        )
        updater.pack(fill="x", padx=12, pady=(10, 12))

        self.wm_release_lbl = ctk.CTkLabel(
            updater,
            text="📦 webMAN MOD (GitHub): Pulsa 'Verificar'",
            font=font_ui(11, "bold"),
            text_color=THEME["text_secondary"],
            anchor="w",
        )
        self.wm_release_lbl.pack(fill="x", padx=10, pady=(8, 4))

        up_row = ctk.CTkFrame(updater, fg_color="transparent")
        up_row.pack(fill="x", padx=10, pady=(2, 10))

        self.chk_wm_btn = ctk.CTkButton(
            up_row,
            text="🔍 Verificar",
            height=28,
            width=105,
            corner_radius=7,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            font=font_ui(11, "bold"),
            command=self.check_webman_update_async,
        )
        self.chk_wm_btn.pack(side="left", padx=(0, 6))

        self.inst_wm_btn = ctk.CTkButton(
            up_row,
            text="🚀 Actualizar en PS3",
            height=28,
            corner_radius=7,
            fg_color=THEME["accent_purple"],
            hover_color=THEME["accent_purple_hover"],
            font=font_ui(11, "bold"),
            command=self.update_webman_async,
        )
        self.inst_wm_btn.pack(side="right", fill="x", expand=True)

    def _build_col3_screenshot_console(self) -> None:
        card = ctk.CTkFrame(
            self,
            corner_radius=10,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        card.grid(row=0, column=2, padx=(6, 0), pady=0, sticky="nsew")

        ctk.CTkLabel(
            card, text="📸 Captura XMB en Vivo", font=font_ui(14, "bold"), text_color="#F472B6"
        ).pack(anchor="w", padx=14, pady=(12, 6))

        self.shot_preview = ctk.CTkLabel(
            card,
            text="Sin captura reciente.\nPulsa '📸 Capturar XMB'\npara descargar la pantalla de tu PS3.",
            height=175,
            corner_radius=9,
            fg_color=THEME["bg_input"],
            text_color=THEME["text_muted"],
            font=font_ui(11),
        )
        self.shot_preview.pack(fill="x", padx=12, pady=4)

        shot_btns = ctk.CTkFrame(card, fg_color="transparent")
        shot_btns.pack(fill="x", padx=12, pady=6)

        self.take_shot_btn = ctk.CTkButton(
            shot_btns,
            text="📸 Capturar XMB",
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_pink_hover"],
            hover_color="#BE185D",
            font=font_ui(11, "bold"),
            command=self.capture_screenshot_async,
        )
        self.take_shot_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            shot_btns,
            text="📂 Abrir",
            width=82,
            height=32,
            corner_radius=8,
            fg_color=THEME["btn_neutral"],
            hover_color=THEME["btn_neutral_hover"],
            font=font_ui(11),
            command=lambda: os.startfile(os.path.abspath(SCREENSHOT_DIR)) if os.name == "nt" else None,
        ).pack(side="right")

        ctk.CTkFrame(card, height=1, fg_color=THEME["border_subtle"]).pack(fill="x", padx=14, pady=10)

        ctk.CTkLabel(
            card, text="⚡ Consola Directa webMAN MOD", font=font_ui(12, "bold"), text_color=THEME["accent_amber"]
        ).pack(anchor="w", padx=14, pady=(0, 6))

        self.custom_ep_combo = ctk.CTkComboBox(
            card,
            height=30,
            corner_radius=7,
            fg_color=THEME["bg_input"],
            border_color=THEME["border"],
            font=font_mono(11),
            values=CUSTOM_WEBMAN_ENDPOINTS,
        )
        self.custom_ep_combo.set("/xmb.ps3$ingame_screenshot")
        self.custom_ep_combo.pack(fill="x", padx=12, pady=4)

        ctk.CTkButton(
            card,
            text="▶ Ejecutar Endpoint HTTP",
            height=32,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=font_ui(12, "bold"),
            command=self._run_custom_endpoint,
        ).pack(fill="x", padx=12, pady=(4, 12))

    def _toggle_kb_pad(self) -> None:
        self.app.keyboard_pad_enabled = self.kb_pad_switch.get() == 1
        state = "HABILITADO (Flechas, Enter=X, Backspace=O, Esc=PS)" if self.app.keyboard_pad_enabled else "deshabilitado"
        self.app.log(f"🕹️ Modo Teclado Virtual Pad {state}.")

    def send_pad(self, button: str) -> None:
        self.app.send_webman_command(f"/pad.ps3?{button}", f"Virtual Pad -> [{button.upper()}]")

    def _send_native_download(self) -> None:
        url_dl = self.native_dl_entry.get().strip()
        if not url_dl.startswith("http"):
            self.app.log("⚠️ Ingresa una URL directa válida (http://...) para la PS3.")
            return
        dest = self.app.queue_view.path_entry.get().strip() or "/dev_hdd0/packages"
        self.app.send_webman_command(
            f"/download.ps3?to={quote(dest)}&url={quote(url_dl)}",
            f"PS3 descargando nativamente hacia {dest}",
        )

    def _run_custom_endpoint(self) -> None:
        ep = self.custom_ep_combo.get().strip()
        if not ep:
            return
        if not ep.startswith("/"):
            ep = "/" + ep
        self.app.send_webman_command(ep, f"Endpoint personalizado ejecutado: {ep}")

    def check_webman_update_async(self) -> None:
        self.chk_wm_btn.configure(state="disabled", text="⏳ ...")

        def _worker():
            try:
                rel = self.app.webman_client.check_latest_webman_release()
                self.app.log(f"🌐 [GITHUB] Última versión de webMAN MOD: {rel['name']} ({rel['tag']})")
                self.app.after(
                    0,
                    lambda: self.wm_release_lbl.configure(
                        text=f"✅ GitHub: {rel['tag']}  |  PS3: {self.app.telemetry.webman_ver}",
                        text_color=THEME["accent_green"],
                    ),
                )
            except Exception as exc:
                self.app.log(f"❌ Error consultando GitHub aldostools: {exc}")
            finally:
                self.app.after(0, lambda: self.chk_wm_btn.configure(state="normal", text="🔍 Verificar"))

        threading.Thread(target=_worker, daemon=True).start()

    def update_webman_async(self) -> None:
        self.inst_wm_btn.configure(state="disabled", text="⏳ Actualizando...")
        ip_ps3 = self.app.get_ip()
        dest_dir = self.app.queue_view.path_entry.get().strip() or "/dev_hdd0/packages"
        passive = self.app.queue_view.pasv_check.get() == 1
        notify = self.app.queue_view.notify_ps3_check.get() == 1

        def _worker():
            try:
                rel = self.app.webman_client.check_latest_webman_release()
                if not rel["pkg_url"] or not rel["pkg_name"]:
                    webbrowser.open(WEBMAN_RELEASES_URL)
                    raise ValueError("No se encontró el .PKG directo en GitHub; se abrió la página de releases.")

                pkg_name = rel["pkg_name"]
                self.app.log(f"⬇ Descargando instalador oficial '{pkg_name}'...")
                with requests.get(rel["pkg_url"], stream=True, timeout=30) as resp:
                    resp.raise_for_status()
                    with open(pkg_name, "wb") as f_out:
                        for ch in resp.iter_content(chunk_size=256 * 1024):
                            if ch:
                                f_out.write(ch)

                self.app.log(f"⬆ Subiendo '{pkg_name}' a la PS3 ({dest_dir})...")
                ftp = self.app.ftp_service.connect(ip_ps3, dest_dir, passive=passive, debug=False)
                with open(pkg_name, "rb") as f_in:
                    ftp.storbinary(f"STOR {pkg_name}", f_in)
                ftp.quit()

                self.app.webman_client.install_and_monitor_pkg(ip_ps3, dest_dir, pkg_name, notify_tv=notify)
                self.app.log(f"🎉 ¡Instalador de {pkg_name} enviado y ejecutado en la PS3!")
            except Exception as exc:
                self.app.log(f"❌ Error actualizando webMAN MOD: {exc}")
            finally:
                self.app.after(0, lambda: self.inst_wm_btn.configure(state="normal", text="🚀 Actualizar en PS3"))

        threading.Thread(target=_worker, daemon=True).start()

    def capture_screenshot_async(self) -> None:
        ip_ps3 = self.app.get_ip()
        passive = self.app.queue_view.pasv_check.get() == 1
        self.take_shot_btn.configure(state="disabled", text="⏳ Capturando...")

        def _worker():
            try:
                remote_bmp, local_bmp = self.app.webman_client.trigger_xmb_screenshot(ip_ps3)
                raw = self.app.ftp_service.download_screenshot_bmp(ip_ps3, remote_bmp, passive=passive)
                if len(raw) > 512:
                    with open(local_bmp, "wb") as f_bmp:
                        f_bmp.write(raw)
                    self.app.log(f"📸 Captura XMB guardada en PC: {local_bmp}")
                    if PIL_AVAILABLE:
                        pil_img = Image.open(io.BytesIO(raw))
                        ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(270, 152))
                        self.screenshot_img_ref = ctk_img
                        self.app.after(0, lambda: self.shot_preview.configure(image=ctk_img, text=""))
                else:
                    self.app.log("📸 Captura disparada en PS3 (revisa /dev_hdd0/tmp o /dev_hdd0/photo).")
            except Exception as exc:
                self.app.log(f"❌ Error al capturar pantalla XMB: {exc}")
            finally:
                self.app.after(0, lambda: self.take_shot_btn.configure(state="normal", text="📸 Capturar XMB"))

        threading.Thread(target=_worker, daemon=True).start()
