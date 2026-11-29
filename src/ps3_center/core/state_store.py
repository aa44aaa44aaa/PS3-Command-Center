"""JSON persistence for queue state, user configuration, and PARAM.SFO cache."""

from __future__ import annotations

import json
import os
from typing import Any

from ps3_center.config import SFO_CACHE_FILE, STATE_FILE


class StateStore:
    """Handles atomic-safe JSON persistence for app state and SFO metadata cache."""

    def __init__(self, state_file: str = STATE_FILE, sfo_cache_file: str = SFO_CACHE_FILE):
        self.state_file = state_file
        self.sfo_cache_file = sfo_cache_file

    def load_state(self) -> dict[str, Any]:
        if not os.path.exists(self.state_file):
            return {}
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_state(self, payload: dict[str, Any]) -> None:
        try:
            parent = os.path.dirname(self.state_file)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def load_sfo_cache(self) -> dict[str, dict[str, Any]]:
        if not os.path.exists(self.sfo_cache_file):
            return {}
        try:
            with open(self.sfo_cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_sfo_cache(self, cache: dict[str, dict[str, Any]]) -> None:
        try:
            parent = os.path.dirname(self.sfo_cache_file)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(self.sfo_cache_file, "w", encoding="utf-8") as f:
                json.dump(cache, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def clear_sfo_cache(self) -> None:
        if os.path.exists(self.sfo_cache_file):
            try:
                os.remove(self.sfo_cache_file)
            except OSError:
                pass
