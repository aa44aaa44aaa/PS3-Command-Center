"""Unit tests for QueueEngine live configuration toggles during active execution."""

import os
import tempfile
import unittest
from unittest.mock import MagicMock

from ps3_center.core.queue_engine import QueueEngine


class TestQueueEngineLiveConfig(unittest.TestCase):
    def _make_engine(self, live_cfg: dict):
        downloader = MagicMock()
        ftp = MagicMock()
        webman = MagicMock()
        logs: list[str] = []

        engine = QueueEngine(
            downloader=downloader,
            ftp_service=ftp,
            webman_client=webman,
            log_fn=logs.append,
            on_state_persist=lambda: None,
            on_item_updated=lambda _u: None,
            on_metrics=lambda *_a: None,
            on_telemetry_refresh=lambda _f: None,
            on_run_state_changed=lambda _r: None,
            get_config=lambda: dict(live_cfg),
            get_hdd_free_gb=lambda: 100.0,
        )
        return engine, downloader, ftp, webman, logs

    def test_disabling_auto_install_mid_ftp_upload_skips_install(self):
        live_cfg = {
            "ip": "192.168.0.6",
            "remote_path": "/dev_hdd0/packages",
            "auto_ftp": True,
            "auto_install": True,
            "notify_ps3": True,
            "passive_ftp": True,
            "debug_ftp": False,
            "delete_after_ftp": False,
            "infinite_retry": True,
        }
        engine, _, ftp, webman, logs = self._make_engine(live_cfg)

        with tempfile.TemporaryDirectory() as tmp:
            pkg_path = os.path.join(tmp, "Game_Test.pkg")
            with open(pkg_path, "wb") as f:
                f.write(b"PKGDATA")

            engine.add_local_files([pkg_path])

            def _upload_side_effect(**_kwargs):
                # User unchecks Auto-Install at 50% of FTP upload
                live_cfg["auto_install"] = False
                return True

            ftp.upload_file_resumable.side_effect = _upload_side_effect

            engine.is_running = True
            engine._run_loop()

        ftp.upload_file_resumable.assert_called_once()
        webman.install_and_monitor_pkg.assert_not_called()
        self.assertTrue(any("AUTO-INSTALL" in m and "Desactivado" in m for m in logs))

    def test_enabling_auto_install_and_delete_mid_ftp_upload_applies_live(self):
        live_cfg = {
            "ip": "192.168.0.6",
            "remote_path": "/dev_hdd0/packages",
            "auto_ftp": True,
            "auto_install": False,
            "notify_ps3": False,
            "passive_ftp": True,
            "debug_ftp": False,
            "delete_after_ftp": False,
            "infinite_retry": True,
        }
        engine, downloader, ftp, webman, _ = self._make_engine(live_cfg)

        with tempfile.TemporaryDirectory() as tmp:
            pkg_path = os.path.join(tmp, "Remote_Game.pkg")
            with open(pkg_path, "wb") as f:
                f.write(b"PKGDATA")

            url = "https://drive.usercontent.google.com/download?id=1TestLiveCfg"
            engine.add_urls([url])
            downloader.resolve_link.return_value = (url, pkg_path, 7, True)

            def _upload_side_effect(**_kwargs):
                # User enables auto_install, notify_ps3, and delete_after_ftp while uploading
                live_cfg["auto_install"] = True
                live_cfg["notify_ps3"] = True
                live_cfg["delete_after_ftp"] = True
                return True

            ftp.upload_file_resumable.side_effect = _upload_side_effect

            engine.is_running = True
            engine._run_loop()

            self.assertFalse(os.path.exists(pkg_path))

        webman.install_and_monitor_pkg.assert_called_once()
        call_kwargs = webman.install_and_monitor_pkg.call_args.kwargs
        self.assertTrue(call_kwargs["notify_tv"])

    def test_disabling_auto_ftp_during_download_skips_ftp(self):
        live_cfg = {
            "ip": "192.168.0.6",
            "remote_path": "/dev_hdd0/packages",
            "auto_ftp": True,
            "auto_install": True,
            "notify_ps3": True,
            "passive_ftp": True,
            "debug_ftp": False,
            "delete_after_ftp": False,
            "infinite_retry": True,
        }
        engine, downloader, ftp, webman, _ = self._make_engine(live_cfg)

        with tempfile.TemporaryDirectory() as tmp:
            pkg_path = os.path.join(tmp, "Only_Download.pkg")
            url = "https://example.com/Only_Download.pkg"
            engine.add_urls([url])
            downloader.resolve_link.return_value = (url, pkg_path, 7, False)

            def _dl_side_effect(**_kwargs):
                # User unchecks Auto-FTP while downloading
                live_cfg["auto_ftp"] = False
                return True

            downloader.download_resumable.side_effect = _dl_side_effect

            engine.is_running = True
            engine._run_loop()

        ftp.upload_file_resumable.assert_not_called()
        webman.install_and_monitor_pkg.assert_not_called()


if __name__ == "__main__":
    unittest.main()
