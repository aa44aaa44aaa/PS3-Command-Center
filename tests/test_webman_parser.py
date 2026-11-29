"""Unit tests for webMAN MOD `/cpursx.ps3` HTML telemetry parser."""

import unittest

from ps3_center.core.webman_client import estimate_hdd_capacity_gb, parse_cpursx_html


SAMPLE_CPURSX_HTML = """
<html><body>
<h1>webMAN MOD 1.47.46</h1>
<p>CPU: 59°C | RSX: 62°C | FAN: 40% | MEM: 21,504 KB</p>
<p>HDD0: 148.5 GB / 465.0 GB | Firmware: 4.91 Evilnat</p>
<p>Uptime: 01:23:45 | Total: 120d 04:15:00</p>
<p>BCUS98111 God of War III</p>
</body></html>
"""


class TestWebMANParser(unittest.TestCase):
    def test_parse_full_telemetry(self):
        t = parse_cpursx_html(
            SAMPLE_CPURSX_HTML,
            sfo_cache={"BCUS98111": {"title": "God of War III"}},
        )
        self.assertTrue(t.online)
        self.assertEqual(t.cpu_c, 59)
        self.assertEqual(t.rsx_c, 62)
        self.assertEqual(t.fan_pct, 40)
        self.assertEqual(t.mem_free_kb, 21504)
        self.assertAlmostEqual(t.hdd_free_gb, 148.5)
        self.assertAlmostEqual(t.hdd_total_gb, 465.0)
        self.assertEqual(t.webman_ver, "1.47.46")
        self.assertEqual(t.uptime, "01:23:45")
        self.assertEqual(t.total_on_time, "120d 04:15:00")
        self.assertIn("God of War III", t.current_game)

    def test_estimate_hdd_capacity(self):
        self.assertEqual(estimate_hdd_capacity_gb(120.0), 149.0)
        self.assertEqual(estimate_hdd_capacity_gb(350.0), 465.0)
        self.assertEqual(estimate_hdd_capacity_gb(800.0), 931.0)


if __name__ == "__main__":
    unittest.main()
