"""Unit tests for MediaFire and Google Drive link extraction, parsing, and resolution."""

import base64
import unittest
from unittest.mock import MagicMock

from requests.structures import CaseInsensitiveDict

from ps3_center.core.downloader import (
    NonRetryableDownloadError,
    ResilientDownloader,
    detect_google_drive_error,
    extract_filename_from_content_disposition,
    extract_google_drive_file_id,
    extract_mediafire_quickkey,
    find_download_links_in_html,
    find_google_drive_confirm_url,
    is_google_drive_folder_url,
    is_google_drive_url,
    normalize_download_url,
    suggest_temp_filename,
)


def _fake_response(
    url: str,
    status_code: int = 200,
    headers: dict | None = None,
    text: str = "",
    cookies: dict | None = None,
):
    resp = MagicMock()
    resp.url = url
    resp.status_code = status_code
    resp.headers = CaseInsensitiveDict(headers or {})
    resp.text = text
    cookie_jar = MagicMock()
    cookie_jar.get_dict.return_value = cookies or {}
    resp.cookies = cookie_jar
    return resp


class TestDownloaderHelpers(unittest.TestCase):
    def test_extract_quickkey_variants(self):
        self.assertEqual(
            extract_mediafire_quickkey("https://www.mediafire.com/file/abc123456789xyz/game.pkg/file"),
            "abc123456789xyz",
        )
        self.assertEqual(
            extract_mediafire_quickkey("https://www.mediafire.com/file_premium/qk9988776655/test.pkg"),
            "qk9988776655",
        )
        self.assertEqual(
            extract_mediafire_quickkey("https://www.mediafire.com/download.php?quickkey=zz1122334455"),
            "zz1122334455",
        )

    def test_find_links_in_html_scrambled_and_direct(self):
        direct = "https://download1234.mediafire.com/token999/abc/game.pkg"
        scrambled = base64.b64encode(direct.encode("utf-8")).decode("ascii")
        html = f"""
        <html><body>
            <a id="downloadButton" data-scrambled-url="{scrambled}" href="https://download99.mediafire.com/alt/game.pkg">Download</a>
        </body></html>
        """
        links = find_download_links_in_html(html)
        self.assertGreaterEqual(len(links), 2)
        self.assertEqual(links[0], direct)

    def test_normalize_download_url(self):
        self.assertEqual(
            normalize_download_url("drive.usercontent.google.com/download?id=1AbCdEfGhIjK"),
            "https://drive.usercontent.google.com/download?id=1AbCdEfGhIjK",
        )
        self.assertEqual(
            normalize_download_url("  drive.google.com/file/d/1AbCdEfGhIjK/view?usp=sharing  "),
            "https://drive.google.com/file/d/1AbCdEfGhIjK/view?usp=sharing",
        )
        self.assertEqual(
            normalize_download_url("https://example.com/game.pkg"),
            "https://example.com/game.pkg",
        )
        self.assertIsNone(normalize_download_url("not a url"))
        self.assertIsNone(normalize_download_url("   "))

    def test_google_drive_url_detection_and_id_extraction(self):
        fid = "1AbCdEfGhIjKlMnOpQrStUvWxYz_09"
        variants = [
            f"https://drive.usercontent.google.com/download?id={fid}",
            f"https://drive.usercontent.google.com/download?id={fid}&export=download&authuser=0",
            f"https://drive.google.com/file/d/{fid}/view?usp=sharing",
            f"https://drive.google.com/file/d/{fid}/edit",
            f"https://drive.google.com/open?id={fid}",
            f"https://drive.google.com/uc?export=download&id={fid}",
            f"https://docs.google.com/uc?export=download&id={fid}",
        ]
        for url in variants:
            self.assertTrue(is_google_drive_url(url), msg=url)
            self.assertFalse(is_google_drive_folder_url(url), msg=url)
            self.assertEqual(extract_google_drive_file_id(url), fid, msg=url)

        folder_url = "https://drive.google.com/drive/folders/1FolderId123456789"
        self.assertTrue(is_google_drive_url(folder_url))
        self.assertTrue(is_google_drive_folder_url(folder_url))
        self.assertIsNone(extract_google_drive_file_id(folder_url))

        mf_url = "https://www.mediafire.com/file/abc123456789xyz/game.pkg/file"
        self.assertFalse(is_google_drive_url(mf_url))
        self.assertIsNone(extract_google_drive_file_id(mf_url))

    def test_find_google_drive_confirm_url_modern_form(self):
        html = """
        <html><body>
          <span class="uc-name-size"><a href="/open?id=1MyFileId">God_of_War.pkg</a> (3.8G)</span>
          <form id="download-form" action="https://drive.usercontent.google.com/download" method="get">
            <input type="submit" id="uc-download-link" value="Download anyway">
            <input type="hidden" name="id" value="1MyFileId">
            <input type="hidden" name="export" value="download">
            <input type="hidden" name="confirm" value="t">
            <input type="hidden" name="uuid" value="a1b2c3d4-e5f6-7890-abcd-ef1234567890">
            <input type="hidden" name="at" value="TOKEN_AT_99">
          </form>
        </body></html>
        """
        confirm = find_google_drive_confirm_url(
            html, "https://drive.usercontent.google.com/download?id=1MyFileId"
        )
        self.assertIsNotNone(confirm)
        self.assertIn("drive.usercontent.google.com/download", confirm)
        self.assertIn("id=1MyFileId", confirm)
        self.assertIn("confirm=t", confirm)
        self.assertIn("uuid=a1b2c3d4-e5f6-7890-abcd-ef1234567890", confirm)
        self.assertIn("at=TOKEN_AT_99", confirm)

    def test_find_google_drive_confirm_url_legacy_anchor_and_cookie(self):
        html_anchor = '<a id="uc-download-link" href="/uc?export=download&amp;confirm=9xYz&amp;id=FILE_99">Download</a>'
        url_anchor = find_google_drive_confirm_url(html_anchor, "https://drive.google.com/uc?id=FILE_99")
        self.assertEqual(
            url_anchor,
            "https://drive.google.com/uc?export=download&confirm=9xYz&id=FILE_99",
        )

        url_cookie = find_google_drive_confirm_url(
            "<html><body>Virus scan warning</body></html>",
            "https://drive.google.com/uc?id=FILE_99",
            cookies={"download_warning_12345": "abcd"},
        )
        self.assertIsNotNone(url_cookie)
        self.assertIn("confirm=abcd", url_cookie)
        self.assertIn("id=FILE_99", url_cookie)

    def test_content_disposition_parsing(self):
        cd_rfc5987 = 'attachment;filename="Juego_Espa_ol.pkg";filename*=UTF-8\'\'Juego_Espa%C3%B1ol.pkg'
        self.assertEqual(extract_filename_from_content_disposition(cd_rfc5987), "Juego_Español.pkg")

        cd_quoted = 'attachment; filename="God of War; Part 1.pkg"'
        self.assertEqual(extract_filename_from_content_disposition(cd_quoted), "God of War; Part 1.pkg")

        cd_simple = "attachment; filename=Update_1.22.pkg"
        self.assertEqual(extract_filename_from_content_disposition(cd_simple), "Update_1.22.pkg")

    def test_suggest_temp_filename(self):
        self.assertEqual(
            suggest_temp_filename("https://drive.usercontent.google.com/download?id=1AbCdEfGhIjKlMnOpQrSt"),
            "Google Drive (1AbCdEfGhIjKlMnO...)",
        )
        self.assertEqual(
            suggest_temp_filename("https://www.mediafire.com/file/abc123456789xyz/game.pkg/file"),
            "game.pkg",
        )

    def test_detect_google_drive_errors(self):
        self.assertIn(
            "privado",
            detect_google_drive_error("", "https://accounts.google.com/v3/signin") or "",
        )
        self.assertIn(
            "cuota",
            detect_google_drive_error("Too many users have viewed or downloaded this file recently.") or "",
        )
        self.assertIn(
            "cuota",
            detect_google_drive_error("Lo sentimos, no puedes ver ni descargar este archivo en este momento.") or "",
        )
        self.assertIn(
            "no existe",
            detect_google_drive_error("Sorry, the file you have requested does not exist.") or "",
        )


class TestGoogleDriveResolver(unittest.TestCase):
    def setUp(self):
        self.logs: list[str] = []
        self.dl = ResilientDownloader(log_fn=self.logs.append)
        self.dl.session = MagicMock()

    def test_direct_usercontent_binary_download_and_schemeless(self):
        self.dl.session.get.return_value = _fake_response(
            url="https://drive.usercontent.google.com/download?id=1TestID123&export=download&confirm=t",
            status_code=200,
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Disposition": 'attachment;filename="Persona_5.pkg";filename*=UTF-8\'\'Persona_5.pkg',
                "Content-Length": "4294967296",
            },
        )
        direct_url, filename, total_size = self.dl.attempt_auto_extract(
            "drive.usercontent.google.com/download?id=1TestID123", {}
        )
        self.assertIn("id=1TestID123", direct_url)
        self.assertEqual(filename, "Persona_5.pkg")
        self.assertEqual(total_size, 4294967296)

    def test_large_file_virus_warning_form_bypass(self):
        warning_html = """
        <html><body>
          <span class="uc-name-size"><a href="/open?id=1BigPkg">TLOU_Part1.pkg</a> (4.0G)</span>
          <form id="download-form" action="https://drive.usercontent.google.com/download" method="get">
            <input type="hidden" name="id" value="1BigPkg">
            <input type="hidden" name="export" value="download">
            <input type="hidden" name="confirm" value="t">
            <input type="hidden" name="uuid" value="1111-2222-3333">
          </form>
        </body></html>
        """
        resp_warning = _fake_response(
            url="https://drive.usercontent.google.com/download?id=1BigPkg&export=download&confirm=t",
            status_code=200,
            headers={"Content-Type": "text/html; charset=utf-8"},
            text=warning_html,
        )
        resp_binary = _fake_response(
            url="https://drive.usercontent.google.com/download?id=1BigPkg&export=download&confirm=t&uuid=1111-2222-3333",
            status_code=200,
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Disposition": 'attachment; filename="TLOU_Part1.pkg"',
                "Content-Length": "3800000000",
            },
        )
        self.dl.session.get.side_effect = [resp_warning, resp_binary]

        direct_url, filename, total_size = self.dl.attempt_auto_extract(
            "https://drive.google.com/file/d/1BigPkg/view?usp=sharing", {}
        )
        self.assertIn("uuid=1111-2222-3333", direct_url)
        self.assertEqual(filename, "TLOU_Part1.pkg")
        self.assertEqual(total_size, 3800000000)

    def test_non_retryable_errors_stop_immediately(self):
        attempts = []
        with self.assertRaises(NonRetryableDownloadError):
            self.dl.resolve_link(
                "https://drive.google.com/drive/folders/1FolderXYZ",
                {},
                infinite_retry=True,
                on_attempt=attempts.append,
            )
        self.assertEqual(attempts, [1])

        self.dl.session.get.return_value = _fake_response(
            url="https://drive.usercontent.google.com/download?id=1QuotaID",
            status_code=200,
            headers={"Content-Type": "text/html"},
            text="<html><body>Sorry, you can't view or download this file at this time. Too many users have viewed or downloaded this file recently.</body></html>",
        )
        attempts.clear()
        with self.assertRaises(NonRetryableDownloadError):
            self.dl.resolve_link(
                "https://drive.usercontent.google.com/download?id=1QuotaID",
                {},
                infinite_retry=True,
                on_attempt=attempts.append,
            )
        self.assertEqual(attempts, [1])


if __name__ == "__main__":
    unittest.main()
