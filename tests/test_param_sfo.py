"""Unit tests for the native Sony PS3 PARAM.SFO binary parser."""

import struct
import unittest

from ps3_center.core.param_sfo import describe_category, parse_param_sfo_bytes


def build_synthetic_sfo(entries: dict[str, str | int]) -> bytes:
    """Build a valid Sony PSF/PARAM.SFO binary buffer for testing."""
    keys_blob = bytearray()
    data_blob = bytearray()
    index_table = bytearray()

    for key, value in entries.items():
        key_offset = len(keys_blob)
        keys_blob.extend(key.encode("utf-8") + b"\x00")

        data_offset = len(data_blob)
        if isinstance(value, int):
            raw = struct.pack("<I", value)
            fmt = 0x0404
            data_len = 4
            data_max = 4
        else:
            raw = value.encode("utf-8") + b"\x00"
            fmt = 0x0204
            data_len = len(raw)
            data_max = len(raw)

        data_blob.extend(raw)
        index_table.extend(struct.pack("<HHIII", key_offset, fmt, data_len, data_max, data_offset))

    key_table_start = 20 + len(index_table)
    data_table_start = key_table_start + len(keys_blob)
    header = b"\x00PSF" + struct.pack("<IIII", 0x00000101, key_table_start, data_table_start, len(entries))
    return bytes(header + index_table + keys_blob + data_blob)


class TestParamSFO(unittest.TestCase):
    def test_parse_valid_sfo(self):
        raw = build_synthetic_sfo(
            {
                "TITLE": "God of War III\nRemastered",
                "TITLE_ID": "BCUS98111",
                "APP_VER": "01.03",
                "CATEGORY": "HG",
                "ATTRIBUTE": 32,
            }
        )
        parsed = parse_param_sfo_bytes(raw)
        self.assertEqual(parsed["TITLE"], "God of War III Remastered")
        self.assertEqual(parsed["TITLE_ID"], "BCUS98111")
        self.assertEqual(parsed["APP_VER"], "01.03")
        self.assertEqual(parsed["CATEGORY"], "HG")
        self.assertEqual(parsed["ATTRIBUTE"], 32)

    def test_invalid_magic_returns_empty(self):
        self.assertEqual(parse_param_sfo_bytes(b"NOT_A_PSF_BUFFER_1234567890"), {})
        self.assertEqual(parse_param_sfo_bytes(b""), {})

    def test_category_descriptions(self):
        self.assertIn("PSN", describe_category("HG"))
        self.assertIn("Homebrew", describe_category("HM"))
        self.assertEqual(describe_category("XX"), "PS3 HDD (XX)")


if __name__ == "__main__":
    unittest.main()
