"""Unit tests for MediaFire link extraction and quickkey parsing."""

import base64
import unittest

from ps3_center.core.downloader import extract_mediafire_quickkey, find_download_links_in_html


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


if __name__ == "__main__":
    unittest.main()
