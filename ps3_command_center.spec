# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for PS3 Command Center PRO."""

import os
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("customtkinter")

# Bundle custom assets (app icon, PNG logo)
if os.path.isdir("assets"):
    datas.append(("assets", "assets"))

hiddenimports += [
    "PIL._tkinter_finder",
    "cloudscraper",
    "bs4",
    "ps3_center",
    "ps3_center.config",
    "ps3_center.models",
    "ps3_center.core.param_sfo",
    "ps3_center.core.state_store",
    "ps3_center.core.ftp_client",
    "ps3_center.core.webman_client",
    "ps3_center.core.downloader",
    "ps3_center.core.queue_engine",
    "ps3_center.core.demo_data",
    "ps3_center.ui.app",
    "ps3_center.ui.theme",
    "ps3_center.ui.widgets.telemetry_hud",
    "ps3_center.ui.widgets.mini_hud",
    "ps3_center.ui.widgets.thermal_chart",
    "ps3_center.ui.views.queue_view",
    "ps3_center.ui.views.pkg_view",
    "ps3_center.ui.views.library_view",
    "ps3_center.ui.views.webman_view",
    "ps3_center.ui.views.telemetry_view",
]

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "scipy", "cv2", "torch"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PS3_Command_Center_PRO",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico" if os.path.exists("assets/icon.ico") else None,
)
