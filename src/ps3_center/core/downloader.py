"""Headless MediaFire / Direct link extractor & resilient chunked auto-resume downloader."""

from __future__ import annotations

import base64
import os
import re
import time
from typing import Any, Callable, Optional
from urllib.parse import unquote, urlparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ps3_center.config import CLOUDSCRAPER_AVAILABLE, HEADERS_BROWSER

if CLOUDSCRAPER_AVAILABLE:
    import cloudscraper

LogFn = Callable[[str], None]
ProgressFn = Callable[[str, int, int, float], None]


def extract_mediafire_quickkey(url: str) -> Optional[str]:
    """Extract MediaFire quickkey from standard, premium, or query URLs."""
    m = re.search(r"mediafire\.com/(?:file|file_premium|download)/([a-zA-Z0-9]+)", url, re.I)
    if m:
        return m.group(1)
    m_q = re.search(r"[?&]quickkey=([a-zA-Z0-9]+)", url, re.I)
    if m_q:
        return m_q.group(1)
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) >= 1 and re.match(r"^[a-z0-9]{11,16}$", parts[0], re.I):
        return parts[0]
    return None


def find_download_links_in_html(html_text: str) -> list[str]:
    """Extract candidate direct download URLs from a MediaFire HTML page."""
    candidates: list[str] = []
    soup = BeautifulSoup(html_text, "html.parser")

    for selector in (
        soup.find("a", id="downloadButton"),
        soup.find("a", class_=re.compile(r"popsok", re.I)),
        soup.select_one("div.download_link a.input"),
        soup.select_one("a[href*='download'][href*='mediafire.com']"),
    ):
        if not selector:
            continue
        scrambled = selector.get("data-scrambled-url")
        if scrambled:
            try:
                dec = base64.b64decode(scrambled).decode("utf-8", errors="ignore").strip()
                if dec.startswith("http"):
                    candidates.append(dec)
            except Exception:
                pass
        href = (selector.get("href") or "").strip()
        if href.startswith("http") and "javascript:" not in href:
            candidates.append(href)

    for m_scr in re.finditer(r'data-scrambled-url=["\']([A-Za-z0-9+/=]+)["\']', html_text):
        try:
            dec = base64.b64decode(m_scr.group(1)).decode("utf-8", errors="ignore").strip()
            if dec.startswith("http"):
                candidates.append(dec)
        except Exception:
            pass

    for m_atob in re.finditer(r'atob\(\s*["\']([A-Za-z0-9+/=]{20,})["\']\s*\)', html_text):
        try:
            dec = base64.b64decode(m_atob.group(1)).decode("utf-8", errors="ignore").strip()
            if "mediafire.com" in dec and dec.startswith("http"):
                candidates.append(dec)
        except Exception:
            pass

    for m_dl in re.finditer(r'(https?://download\d*\.mediafire\.com/[^\s"\'<>\\]+)', html_text, re.I):
        clean = m_dl.group(1).replace("\\/", "/").rstrip('";\')')
        candidates.append(clean)

    for m_js in re.finditer(
        r'(?:kNO|window\.location\.href)\s*=\s*["\'](https?://[^"\']+)["\']', html_text, re.I
    ):
        candidates.append(m_js.group(1))

    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


class ResilientDownloader:
    """Handles link resolution (MediaFire + direct HTTP) and resumable binary downloads."""

    def __init__(self, log_fn: LogFn):
        self.log = log_fn
        self.session = self._create_session()

    def _create_session(self):
        if CLOUDSCRAPER_AVAILABLE:
            try:
                scraper = cloudscraper.create_scraper(
                    browser={"browser": "chrome", "platform": "windows", "desktop": True}
                )
                scraper.headers.update(HEADERS_BROWSER)
                return scraper
            except Exception:
                pass

        session = requests.Session()
        session.headers.update(HEADERS_BROWSER)
        retry_strategy = Retry(
            total=5,
            backoff_factor=1.2,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS", "POST"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy, pool_connections=12, pool_maxsize=12)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def reset_session(self) -> None:
        self.session = self._create_session()

    def _extract_filename_and_size(
        self, resp: requests.Response, original_url: str, item_state: dict[str, Any]
    ) -> tuple[str, int]:
        total_size = int(resp.headers.get("content-length", item_state.get("total_bytes", 0)))
        filename = None
        cd = resp.headers.get("content-disposition", "")
        if "filename=" in cd:
            match = re.findall(r'filename\*?=["\']?(?:UTF-\d[\'"]*)?([^"\';\r\n]+)', cd, flags=re.IGNORECASE)
            if match:
                filename = unquote(match[0].strip())

        if not filename:
            filename = unquote(os.path.basename(urlparse(resp.url).path))
        if not filename or filename in ("file", "file_premium", ""):
            parts = [p for p in urlparse(original_url).path.split("/") if p and p not in ("file", "file_premium")]
            filename = unquote(parts[-1]) if parts else "archivo_ps3.pkg"

        filename = re.sub(r'[<>:"/\\|?*]', "_", filename)
        return filename, total_size

    def _probe_direct_url(
        self, direct_url: str, original_url: str, item_state: dict[str, Any]
    ) -> tuple[str, str, int]:
        headers_probe = dict(HEADERS_BROWSER)
        headers_probe["Referer"] = original_url

        probe = self.session.get(
            direct_url, headers=headers_probe, stream=True, allow_redirects=True, timeout=20
        )
        ctype = probe.headers.get("Content-Type", "").lower()
        cdisp = probe.headers.get("Content-Disposition", "").lower()

        if probe.status_code >= 400:
            status = probe.status_code
            probe.close()
            raise ValueError(f"Servidor de descarga devolvió HTTP {status}")

        if "text/html" in ctype and "attachment" not in cdisp:
            html_inner = probe.text
            probe.close()
            inner_links = find_download_links_in_html(html_inner)
            if inner_links:
                return self._probe_direct_url(inner_links[0], original_url, item_state)
            raise ValueError("El enlace devolvió HTML en lugar del binario .PKG")

        filename, total_size = self._extract_filename_and_size(probe, original_url, item_state)
        final_url = probe.url
        probe.close()
        return final_url, filename, total_size

    def attempt_auto_extract(self, url: str, item_state: dict[str, Any]) -> tuple[str, str, int]:
        resp = self.session.get(url, stream=True, allow_redirects=True, timeout=20)
        ctype = resp.headers.get("Content-Type", "").lower()
        cdisp = resp.headers.get("Content-Disposition", "")

        if "text/html" not in ctype or "attachment" in cdisp.lower():
            direct_url = resp.url
            filename, total_size = self._extract_filename_and_size(resp, url, item_state)
            resp.close()
            self.log(f"⚡ [AUTO-DIRECT] Stream binario directo obtenido: {filename}")
            return direct_url, filename, total_size

        html_text = resp.text
        resp.close()

        for cand in find_download_links_in_html(html_text):
            try:
                final_url, filename, total_size = self._probe_direct_url(cand, url, item_state)
                self.log(f"🔗 [AUTO-EXTRACTOR] Enlace directo extraído sin navegador: {filename}")
                return final_url, filename, total_size
            except Exception:
                continue

        qk = extract_mediafire_quickkey(url)
        if qk:
            for link_type in ("direct_download", "normal_download"):
                try:
                    api_url = (
                        f"https://www.mediafire.com/api/1.5/file/get_links.php"
                        f"?quick_key={qk}&link_type={link_type}&response_format=json"
                    )
                    r_api = self.session.post(api_url, timeout=12)
                    if r_api.status_code == 200:
                        links_list = r_api.json().get("response", {}).get("links", [])
                        for l_obj in links_list:
                            cand_api = l_obj.get("direct_download") or l_obj.get("normal_download")
                            if cand_api and cand_api != url:
                                try:
                                    final_url, filename, total_size = self._probe_direct_url(
                                        cand_api, url, item_state
                                    )
                                    self.log(f"⚡ [MF-API] Enlace resuelto vía API interna: {filename}")
                                    return final_url, filename, total_size
                                except Exception:
                                    pass
                except Exception:
                    pass

            for variant_url in (
                f"https://www.mediafire.com/file/{qk}",
                f"https://www.mediafire.com/?{qk}",
            ):
                if variant_url == url:
                    continue
                try:
                    r_var = self.session.get(variant_url, stream=True, allow_redirects=True, timeout=18)
                    ct_v = r_var.headers.get("Content-Type", "").lower()
                    cd_v = r_var.headers.get("Content-Disposition", "").lower()
                    if "text/html" not in ct_v or "attachment" in cd_v:
                        direct_url = r_var.url
                        filename, total_size = self._extract_filename_and_size(r_var, url, item_state)
                        r_var.close()
                        return direct_url, filename, total_size
                    html_v = r_var.text
                    r_var.close()
                    for cand_v in find_download_links_in_html(html_v):
                        try:
                            return self._probe_direct_url(cand_v, url, item_state)
                        except Exception:
                            continue
                except Exception:
                    pass

        raise ValueError("No se encontró el enlace directo en esta pasada. Reintentando con nueva sesión...")

    def resolve_link(
        self,
        url: str,
        item_state: dict[str, Any],
        infinite_retry: bool = True,
        should_stop: Optional[Callable[[], bool]] = None,
        on_attempt: Optional[Callable[[int], None]] = None,
    ) -> tuple[str, str, int, bool]:
        attempt = 0
        while not (should_stop and should_stop()):
            attempt += 1
            if on_attempt:
                on_attempt(attempt)
            try:
                direct_url, filename, total_size = self.attempt_auto_extract(url, item_state)
                if os.path.exists(filename) and total_size > 0 and os.path.getsize(filename) >= total_size:
                    self.log(
                        f"📦 El archivo '{filename}' ({total_size / (1024 * 1024):.1f} MB) ya está completo en tu PC."
                    )
                    return direct_url, filename, total_size, True
                return direct_url, filename, total_size, False
            except Exception as exc:
                if not infinite_retry and attempt >= 4:
                    raise exc
                wait_s = min(3 * attempt, 12)
                self.log(f"🔄 [AUTO-RESOLVER] Intento #{attempt} ({exc}). Renovando sesión en {wait_s}s...")
                self.reset_session()
                for _ in range(wait_s * 4):
                    if should_stop and should_stop():
                        raise RuntimeError("Cancelado por el usuario.")
                    time.sleep(0.25)

        raise RuntimeError("Operación cancelada.")

    def download_resumable(
        self,
        original_url: str,
        direct_url: str,
        local_filename: str,
        total_size: int,
        item_state: dict[str, Any],
        should_stop: Optional[Callable[[], bool]] = None,
        on_progress: Optional[ProgressFn] = None,
        on_stage_change: Optional[Callable[[str], None]] = None,
        on_checkpoint: Optional[Callable[[int], None]] = None,
    ) -> bool:
        consecutive_failures = 0
        smoothed_speed = 0.0

        while not (should_stop and should_stop()):
            local_size = os.path.getsize(local_filename) if os.path.exists(local_filename) else 0
            if total_size > 0 and local_size >= total_size:
                return True

            if consecutive_failures >= 2 or not direct_url:
                try:
                    if on_stage_change:
                        on_stage_change("reconectando")
                    self.log(
                        f"🔄 [ANTI-CORTE] Regenerando token fresco para reanudar en {local_size / (1024 * 1024):.1f} MB..."
                    )
                    self.reset_session()
                    new_link, _, new_total = self.attempt_auto_extract(original_url, item_state)
                    if new_link:
                        direct_url = new_link
                    if new_total > 0:
                        total_size = new_total
                    consecutive_failures = 0
                    if on_stage_change:
                        on_stage_change("descargando")
                except Exception as exc:
                    self.log(f"⚠️ [ANTI-CORTE] Esperando red para refrescar token: {exc}")
                    time.sleep(3)

            headers = dict(HEADERS_BROWSER)
            headers["Referer"] = original_url
            if local_size > 0:
                headers["Range"] = f"bytes={local_size}-"

            try:
                with self.session.get(
                    direct_url, headers=headers, stream=True, allow_redirects=True, timeout=(15, 30)
                ) as resp:
                    if resp.status_code == 416:
                        if total_size > 0 and local_size >= total_size:
                            return True
                        consecutive_failures += 2
                        time.sleep(2)
                        continue

                    if resp.status_code not in (200, 206):
                        self.log(f"⚠️ Servidor respondió HTTP {resp.status_code}. Reanudando automáticamente...")
                        consecutive_failures += 1
                        time.sleep(2)
                        continue

                    ctype = resp.headers.get("Content-Type", "").lower()
                    cdisp = resp.headers.get("Content-Disposition", "").lower()
                    if "text/html" in ctype and "attachment" not in cdisp:
                        self.log("🛡️ [PROTECCIÓN BINARIA] Enlace temporal expirado (HTML). Obteniendo nuevo token...")
                        consecutive_failures = 2
                        time.sleep(1.5)
                        continue

                    if resp.status_code == 200:
                        cl = int(resp.headers.get("Content-Length", 0))
                        if cl > 0:
                            total_size = cl
                        if local_size > 0:
                            self.log("ℹ️ El servidor reinició el stream desde 0 bytes (HTTP 200).")
                            local_size = 0
                        mode = "wb"
                    else:
                        if total_size == 0:
                            cr = resp.headers.get("Content-Range", "")
                            m_cr = re.search(r"/(\d+)$", cr)
                            if m_cr:
                                total_size = int(m_cr.group(1))
                        mode = "ab"

                    last_refresh = time.time()
                    bytes_since_refresh = 0
                    last_checkpoint = time.time()

                    with open(local_filename, mode) as f:
                        for chunk in resp.iter_content(chunk_size=1024 * 1024):
                            if should_stop and should_stop():
                                f.flush()
                                if on_checkpoint:
                                    on_checkpoint(local_size)
                                return False

                            if not chunk:
                                continue

                            written = f.write(chunk)
                            local_size += written
                            bytes_since_refresh += written
                            consecutive_failures = 0

                            now = time.time()
                            dt = now - last_refresh
                            if dt >= 0.20:
                                inst_speed = bytes_since_refresh / max(dt, 0.001)
                                smoothed_speed = (
                                    inst_speed
                                    if smoothed_speed == 0.0
                                    else (smoothed_speed * 0.7 + inst_speed * 0.3)
                                )
                                if on_progress:
                                    on_progress(local_filename, local_size, total_size, smoothed_speed)
                                last_refresh = now
                                bytes_since_refresh = 0

                            if now - last_checkpoint >= 5.0:
                                if on_checkpoint:
                                    on_checkpoint(local_size)
                                last_checkpoint = now

                        f.flush()

                if total_size > 0 and local_size >= total_size:
                    return True
                if total_size == 0 and local_size > 0:
                    return True

                self.log(
                    f"⚡ [AUTO-RESUME] Corte de stream a los {local_size / (1024 * 1024):.1f} MB "
                    f"de {total_size / (1024 * 1024):.1f} MB. Retomando al instante..."
                )
                consecutive_failures += 1
                time.sleep(1.0)
            except Exception as exc:
                if should_stop and should_stop():
                    return False
                consecutive_failures += 1
                self.log(
                    f"⚡ [AUTO-RESUME] Micro-corte de red ({exc}). "
                    f"Reanudando desde {local_size / (1024 * 1024):.1f} MB en 2s..."
                )
                time.sleep(2.0)

        return False
