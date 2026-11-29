"""Obsidian PlayStation Dark visual theme tokens and typography helpers."""

from __future__ import annotations

import customtkinter as ctk

THEME = {
    "bg_root": "#080B11",
    "bg_sidebar": "#0C1019",
    "bg_main": "#0E131F",
    "bg_card": "#141B2A",
    "bg_card_alt": "#182133",
    "bg_card_hover": "#1D283E",
    "bg_card_drag": "#1E2D4A",
    "bg_input": "#0A0E16",
    "bg_console": "#06080D",
    "border": "#222D42",
    "border_subtle": "#1A2334",
    "nav_active": "#1A2947",
    "nav_hover": "#151F33",
    "accent_blue": "#3B82F6",
    "accent_blue_hover": "#2563EB",
    "accent_cyan": "#06B6D4",
    "accent_cyan_hover": "#0891B2",
    "accent_green": "#10B981",
    "accent_green_hover": "#059669",
    "accent_purple": "#8B5CF6",
    "accent_purple_hover": "#7C3AED",
    "accent_pink": "#EC4899",
    "accent_pink_hover": "#DB2777",
    "accent_amber": "#F59E0B",
    "accent_amber_hover": "#D97706",
    "accent_red": "#EF4444",
    "accent_red_hover": "#DC2626",
    "btn_neutral": "#1E293B",
    "btn_neutral_hover": "#334155",
    "text_primary": "#F8FAFC",
    "text_secondary": "#CBD5E1",
    "text_muted": "#7F8EA3",
    "text_dim": "#58677C",
}


def color_for_temp(temp: int | None) -> str:
    if temp is None:
        return THEME["text_muted"]
    if temp < 65:
        return THEME["accent_green"]
    if temp < 74:
        return THEME["accent_amber"]
    return THEME["accent_red"]


def font_ui(size: int = 12, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


def font_mono(size: int = 11, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family="Consolas", size=size, weight=weight)
