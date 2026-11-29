"""Native binary parser for Sony PlayStation 3 PARAM.SFO metadata files."""

from __future__ import annotations

import re
import struct
from typing import Any

CATEGORY_DESCRIPTIONS = {
    "HG": "Juego PSN / HDD0 (HG)",
    "DG": "Juego de Disco / Update (DG)",
    "GD": "Game Data / DLC (GD)",
    "HM": "App / Homebrew (HM)",
    "2G": "Clásico PS2 (2G)",
    "1P": "Clásico PS1 (1P)",
    "PP": "Clásico PSP (PP)",
}


def parse_param_sfo_bytes(data: bytes) -> dict[str, Any]:
    """Decode a Sony PSF/PARAM.SFO binary buffer into a key-value dictionary."""
    if not data or len(data) < 20 or data[:4] != b"\x00PSF":
        return {}

    try:
        _, key_table_start, data_table_start, tables_entries = struct.unpack("<IIII", data[4:20])
        result: dict[str, Any] = {}

        for i in range(tables_entries):
            entry_offset = 20 + (i * 16)
            if entry_offset + 16 > len(data):
                break

            key_offset, data_fmt, data_len, _data_max_len, data_offset = struct.unpack(
                "<HHIII", data[entry_offset : entry_offset + 16]
            )

            k_start = key_table_start + key_offset
            if k_start >= len(data):
                continue
            k_end = data.find(b"\x00", k_start)
            if k_end == -1:
                continue
            key_name = data[k_start:k_end].decode("utf-8", errors="ignore")

            v_start = data_table_start + data_offset
            v_end = v_start + data_len
            if v_end > len(data):
                continue
            raw_val = data[v_start:v_end]

            if data_fmt in (0x0204, 0x0004):
                val_str = raw_val.rstrip(b"\x00").decode("utf-8", errors="replace").strip()
                result[key_name] = re.sub(r"[\r\n]+", " ", val_str)
            elif data_fmt == 0x0404 and data_len == 4:
                result[key_name] = struct.unpack("<I", raw_val)[0]

        return result
    except Exception:
        return {}


def describe_category(category_code: str) -> str:
    """Return a human-readable Spanish description for a PARAM.SFO CATEGORY code."""
    return CATEGORY_DESCRIPTIONS.get(category_code, f"PS3 HDD ({category_code or 'HDD'})")
