"""Headless MediaFire / Google Drive / Direct link extractor & resilient chunked auto-resume downloader."""

from __future__ import annotations

import base64
import html as html_lib
import os
import re
import time
from typing import Any, Callable, Optional
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ps3_center.config import CLOUDSCRAPER_AVAILABLE, HEADERS_BROWSER

if CLOUDSCRAPER_AVAILABLE:
    import cloudscraper

LogFn = Callable[[str], None]
ProgressFn = Callable[[str, int, int, float], None]

GOOGLE_DRIVE_HOSTS = {
    "drive.google.com",
    "drive.usercontent.google.com",
    "docs.google.com",
}

GENERIC_URL_FILENAMES = {
    "",
    "file",
    "file_premium",
    "download",
    "uc",
    "open",
    "view",
    "edit",
}

SCHEMELESS_URL_PREFIXES = (
    "drive.usercontent.google.com/",
    "drive.google.com/",
    "docs.google.com/",
    "mediafire.com/",
    "www.mediafire.com/",
    "www.",
)


class NonRetryableDownloadError(ValueError):
    """Raised when a remote link has a permanent error (404, private file, folder, quota)."""


def normalize_download_url(raw_line: str) -> Optional[str]:
    """Normalize a user-pasted URL line, adding https:// for known schemeless hosts."""
    cleaned = raw_line.strip().strip("\"'<>")
    if not cleaned:
        return None
    low = cleaned.lower()
    if low.startswith(("http://", "https://")):
        return cleaned
    if any(low.startswith(prefix) for prefix in SCHEMELESS_URL_PREFIXES):
        return f"https://{cleaned}"
    return None


def is_google_drive_url(url: str) -> bool:
    """Return True if the URL points to Google Drive or Google Drive usercontent."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("drive.google.com", "drive.usercontent.google.com"):
        return True
    if host == "docs.google.com":
        path = parsed.path.lower()
        return path.startswith("/uc") or "/file/d/" in path
    return False


def is_google_drive_folder_url(url: str) -> bool:
    """Return True if the URL points to a Google Drive folder instead of a single file."""
    if not is_google_drive_url(url):
        return False
    return "/folders/" in urlparse(url).path.lower()


def extract_google_drive_file_id(url: str) -> Optional[str]:
    """Extract Google Drive file ID from drive.google.com, docs.google.com, or drive.usercontent.google.com URLs."""
    if not is_google_drive_url(url) or is_google_drive_folder_url(url):
        return None

    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=False))
    file_id = query.get("id")
    if file_id and re.match(r"^[a-zA-Z0-9_-]{3,}$", file_id):
        return file_id

    m_path = re.search(r"/(?:file/d|d)/([a-zA-Z0-9_-]{3,})", parsed.path)
    if m_path:
        return m_path.group(1)

    return None


def _build_google_drive_download_url(
    base_url: str,
    file_id: str,
    extra_params: Optional[dict[str, str]] = None,
) -> str:
    params: dict[str, str] = {"id": file_id, "export": "download", "confirm": "t"}
    if extra_params:
        for key, value in extra_params.items():
            if value:
                params[key] = value
    parsed = urlparse(base_url)
    return urlunparse(
        (
            parsed.scheme or "https",
            parsed.netloc,
            parsed.path,
            "",
            urlencode(params),
            "",
        )
    )


def extract_google_drive_html_filename(html_text: str) -> Optional[str]:
    """Extract the file name shown on Google Drive's virus-scan warning HTML page."""
    soup = BeautifulSoup(html_text, "html.parser")
    name_span = soup.find("span", class_="uc-name-size")
    if name_span:
        link = name_span.find("a")
        if link and link.get_text(strip=True):
            return link.get_text(strip=True)
    return None


def find_google_drive_confirm_url(
    html_text: str,
    base_url: str,
    cookies: Optional[dict[str, str]] = None,
) -> Optional[str]:
    """Extract the confirmed direct download URL from a Google Drive HTML interstitial page."""
    soup = BeautifulSoup(html_text, "html.parser")

    # 1. Modern drive.usercontent.google.com confirmation form (<form id="download-form">)
    form = soup.find("form", id="download-form")
    if not form:
        for cand_form in soup.find_all("form"):
            action_attr = (cand_form.get("action") or "").lower()
            if "download" in action_attr or "/uc" in action_attr:
                form = cand_form
                break

    if form:
        action = (form.get("action") or "").strip()
        target_url = urljoin(base_url, action) if action else base_url
        parsed_target = urlparse(target_url)
        params = dict(parse_qsl(parsed_target.query, keep_blank_values=False))
        for inp in form.find_all("input"):
            name = (inp.get("name") or "").strip()
            if not name:
                continue
            inp_type = (inp.get("type") or "").lower()
            if inp_type == "submit":
                continue
            value = inp.get("value")
            if value is not None:
                params[name] = value
        if params.get("id"):
            params.setdefault("export", "download")
            params.setdefault("confirm", "t")
            return urlunparse(
                (
                    parsed_target.scheme or "https",
                    parsed_target.netloc,
                    parsed_target.path,
                    "",
                    urlencode(params),
                    "",
                )
            )

    # 2. Classic confirmation anchor (<a id="uc-download-link" href="...">)
    uc_link = soup.find("a", id="uc-download-link") or soup.select_one('a[href*="confirm="]')
    if uc_link and uc_link.get("href"):
        return urljoin(base_url, html_lib.unescape(uc_link["href"].strip()))

    # 3. Embedded JS / JSON downloadUrl
    m_dl_url = re.search(r'"downloadUrl"\s*:\s*"([^"]+)"', html_text)
    if m_dl_url:
        decoded = (
            m_dl_url.group(1)
            .replace("\\u003d", "=")
            .replace("\\u0026", "&")
            .replace("\\/", "/")
        )
        if decoded.startswith("http"):
            return decoded

    # 4. Raw href="/uc?export=download..." in HTML
    m_uc = re.search(r'href=["\'](/uc\?export=download[^"\']+)["\']', html_text, re.I)
    if m_uc:
        return urljoin(base_url, html_lib.unescape(m_uc.group(1)))

    # 5. Legacy download_warning_* cookie token
    if cookies:
        for key, value in cookies.items():
            if key.startswith("download_warning") and value:
                parsed = urlparse(base_url)
                params = dict(parse_qsl(parsed.query, keep_blank_values=False))
                params["confirm"] = value
                params.setdefault("export", "download")
                return urlunparse(
                    (
                        parsed.scheme or "https",
                        parsed.netloc,
                        parsed.path,
                        "",
                        urlencode(params),
                        "",
                    )
                )

    return None


def detect_google_drive_error(html_text: str, final_url: str = "") -> Optional[str]:
    """Detect user-actionable Google Drive HTML error pages (quota, private, deleted)."""
    host = (urlparse(final_url).hostname or "").lower()
    if "accounts.google.com" in host:
        return "Google Drive: el archivo es privado o requiere iniciar sesión en Google."

    low = html_text.lower()
    if any(
        phrase in low
        for phrase in (
            "too many users have viewed or downloaded",
            "quota exceeded",
            "demasiados usuarios han visto o descargado",
            "no puedes ver ni descargar este archivo en este momento",
            "sorry, you can't view or download this file at this time",
            "download quota exceeded",
        )
    ):
        return "Google Drive: cuota de descarga excedida temporalmente para este archivo."

    if any(
        phrase in low
        for phrase in (
            "you need access",
            "request access",
            "necesitas acceso",
            "solicitar acceso",
        )
    ):
        return "Google Drive: acceso denegado (el archivo no es público)."

    if any(
        phrase in low
        for phrase in (
            "sorry, the file you have requested does not exist",
            "el archivo que has solicitado no existe",
            "file is in owner's trash",
            "está en la papelera",
        )
    ):
        return "Google Drive: el archivo no existe o fue eliminado."

    return None


def extract_filename_from_content_disposition(cd: str) -> Optional[str]:
    """Extract filename from a Content-Disposition header (supports RFC 5987 filename*=)."""
    if not cd:
        return None
    m_ext = re.search(r"filename\*\s*=\s*[A-Za-z0-9_-]+'[A-Za-z0-9_-]*'([^;\r\n]+)", cd, flags=re.IGNORECASE)
    if m_ext:
        raw = m_ext.group(1).strip().strip("\"'")
        if raw:
            return unquote(raw)

    m_quoted = re.search(r'filename\s*=\s*"([^"]+)"', cd, flags=re.IGNORECASE)
    if m_quoted:
        raw = m_quoted.group(1).strip()
        if raw:
            return unquote(raw)

    m_unquoted = re.search(r"filename\s*=\s*([^;\r\n\"']+)", cd, flags=re.IGNORECASE)
    if m_unquoted:
        raw = m_unquoted.group(1).strip()
        if raw:
            return unquote(raw)

    return None


def suggest_temp_filename(url: str) -> str:
    """Return a clean placeholder display name for a queued URL before resolution."""
    if is_google_drive_url(url):
        file_id = extract_google_drive_file_id(url)
        if file_id:
            short_id = file_id if len(file_id) <= 16 else f"{file_id[:16]}..."
            return f"Google Drive ({short_id})"
        return "Google Drive (archivo)"

    parts = [p for p in urlparse(url).path.split("/") if p and p not in ("file", "file_premium")]
    return unquote(parts[-1]) if parts else url[-35:]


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
    """Handles link resolution (MediaFire, Google Drive, direct HTTP) and resumable binary downloads."""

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
        self,
        resp: requests.Response,
        original_url: str,
        item_state: dict[str, Any],
        hint_filename: Optional[str] = None,
        fallback_name: Optional[str] = None,
    ) -> tuple[str, int]:
        try:
            total_size = int(resp.headers.get("content-length") or item_state.get("total_bytes", 0) or 0)
        except (TypeError, ValueError):
            total_size = int(item_state.get("total_bytes", 0) or 0)

        cd = resp.headers.get("content-disposition", "")
        filename = extract_filename_from_content_disposition(cd)

        if not filename:
            url_base = unquote(os.path.basename(urlparse(resp.url).path)).strip()
            if url_base and url_base.lower() not in GENERIC_URL_FILENAMES:
                filename = url_base

        if not filename and hint_filename:
            filename = hint_filename.strip()

        if not filename or filename.lower() in GENERIC_URL_FILENAMES:
            parts = [
                p
                for p in urlparse(original_url).path.split("/")
                if p and p.lower() not in GENERIC_URL_FILENAMES
            ]
            if parts and not is_google_drive_url(original_url):
                filename = unquote(parts[-1])
            else:
                filename = fallback_name or "archivo_ps3.pkg"

        filename = re.sub(r'[<>:"/\\|?*]', "_", filename).strip(" .")
        if not filename:
            filename = fallback_name or "archivo_ps3.pkg"
        return filename, total_size

    def _is_binary_download_response(self, resp: requests.Response) -> bool:
        ctype = resp.headers.get("Content-Type", "").lower()
        cdisp = resp.headers.get("Content-Disposition", "").lower()
        return resp.status_code < 400 and ("text/html" not in ctype or "attachment" in cdisp)

    def _extract_google_drive(self, url: str, item_state: dict[str, Any]) -> tuple[str, str, int]:
        if is_google_drive_folder_url(url):
            raise NonRetryableDownloadError(
                "Google Drive: los enlaces de carpetas no son compatibles. Usa el enlace directo de un archivo."
            )

        file_id = extract_google_drive_file_id(url)
        if not file_id:
            raise NonRetryableDownloadError(
                "Google Drive: no se pudo extraer el ID del archivo desde el enlace proporcionado."
            )

        parsed_orig = urlparse(url)
        orig_query = dict(parse_qsl(parsed_orig.query, keep_blank_values=False))
        preserved_extra: dict[str, str] = {}
        for key in ("resourcekey", "authuser", "uuid", "at", "confirm"):
            if orig_query.get(key):
                preserved_extra[key] = orig_query[key]

        base_extra: dict[str, str] = {}
        if orig_query.get("resourcekey"):
            base_extra["resourcekey"] = orig_query["resourcekey"]

        candidates: list[str] = []
        if preserved_extra:
            candidates.append(
                _build_google_drive_download_url(
                    "https://drive.usercontent.google.com/download", file_id, preserved_extra
                )
            )
        candidates.append(
            _build_google_drive_download_url(
                "https://drive.usercontent.google.com/download", file_id, base_extra
            )
        )
        candidates.append(
            _build_google_drive_download_url("https://drive.google.com/uc", file_id, base_extra)
        )

        # Deduplicate while preserving order
        unique_candidates = list(dict.fromkeys(candidates))
        fallback_name = f"gdrive_{file_id}.pkg"
        last_error: Optional[str] = None

        for cand_url in unique_candidates:
            headers_gd = dict(HEADERS_BROWSER)
            headers_gd["Referer"] = "https://drive.google.com/"

            resp = self.session.get(
                cand_url, headers=headers_gd, stream=True, allow_redirects=True, timeout=25
            )
            resp_url = resp.url
            status = resp.status_code

            if "accounts.google.com" in (urlparse(resp_url).hostname or "").lower():
                resp.close()
                raise NonRetryableDownloadError(
                    "Google Drive: el archivo es privado o requiere iniciar sesión en Google."
                )

            if status == 404:
                resp.close()
                raise NonRetryableDownloadError(
                    "Google Drive: archivo no encontrado o eliminado (HTTP 404)."
                )

            if self._is_binary_download_response(resp):
                filename, total_size = self._extract_filename_and_size(
                    resp, url, item_state, fallback_name=fallback_name
                )
                resp.close()
                self.log(f"⚡ [GOOGLE DRIVE] Stream binario directo obtenido: {filename}")
                return resp_url, filename, total_size

            html_text = resp.text
            resp_cookies = resp.cookies.get_dict() if hasattr(resp, "cookies") else {}
            resp.close()

            if status in (401, 403):
                gd_err = detect_google_drive_error(html_text, resp_url)
                if gd_err:
                    raise NonRetryableDownloadError(gd_err)
                raise NonRetryableDownloadError(
                    f"Google Drive: acceso denegado o límite alcanzado (HTTP {status})."
                )

            if status >= 400:
                last_error = f"Google Drive devolvió HTTP {status}"
                continue

            hint_name = extract_google_drive_html_filename(html_text)
            confirm_url = find_google_drive_confirm_url(html_text, resp_url, cookies=resp_cookies)
            if confirm_url:
                resp2 = self.session.get(
                    confirm_url, headers=headers_gd, stream=True, allow_redirects=True, timeout=25
                )
                resp2_url = resp2.url
                status2 = resp2.status_code

                if "accounts.google.com" in (urlparse(resp2_url).hostname or "").lower():
                    resp2.close()
                    raise NonRetryableDownloadError(
                        "Google Drive: el archivo es privado o requiere iniciar sesión en Google."
                    )

                if self._is_binary_download_response(resp2):
                    filename, total_size = self._extract_filename_and_size(
                        resp2,
                        url,
                        item_state,
                        hint_filename=hint_name,
                        fallback_name=fallback_name,
                    )
                    resp2.close()
                    self.log(f"🔗 [GOOGLE DRIVE] Confirmación de archivo grande superada: {filename}")
                    return resp2_url, filename, total_size

                html2 = resp2.text
                resp2.close()
                gd_err2 = detect_google_drive_error(html2, resp2_url)
                if gd_err2:
                    raise NonRetryableDownloadError(gd_err2)
                last_error = f"Google Drive devolvió HTML tras confirmar (HTTP {status2})"
                continue

            gd_err = detect_google_drive_error(html_text, resp_url)
            if gd_err:
                raise NonRetryableDownloadError(gd_err)
            last_error = "Google Drive devolvió HTML sin formulario de confirmación"

        raise ValueError(last_error or "No se pudo resolver el enlace de Google Drive.")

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
        normalized = normalize_download_url(url) or url
        if is_google_drive_url(normalized):
            return self._extract_google_drive(normalized, item_state)

        resp = self.session.get(normalized, stream=True, allow_redirects=True, timeout=20)
        ctype = resp.headers.get("Content-Type", "").lower()
        cdisp = resp.headers.get("Content-Disposition", "")

        if resp.status_code < 400 and ("text/html" not in ctype or "attachment" in cdisp.lower()):
            direct_url = resp.url
            filename, total_size = self._extract_filename_and_size(resp, normalized, item_state)
            resp.close()
            self.log(f"⚡ [AUTO-DIRECT] Stream binario directo obtenido: {filename}")
            return direct_url, filename, total_size

        html_text = resp.text
        resp.close()

        for cand in find_download_links_in_html(html_text):
            try:
                final_url, filename, total_size = self._probe_direct_url(cand, normalized, item_state)
                self.log(f"🔗 [AUTO-EXTRACTOR] Enlace directo extraído sin navegador: {filename}")
                return final_url, filename, total_size
            except Exception:
                continue

        qk = extract_mediafire_quickkey(normalized)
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
                            if cand_api and cand_api != normalized:
                                try:
                                    final_url, filename, total_size = self._probe_direct_url(
                                        cand_api, normalized, item_state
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
                if variant_url == normalized:
                    continue
                try:
                    r_var = self.session.get(variant_url, stream=True, allow_redirects=True, timeout=18)
                    ct_v = r_var.headers.get("Content-Type", "").lower()
                    cd_v = r_var.headers.get("Content-Disposition", "").lower()
                    if r_var.status_code < 400 and ("text/html" not in ct_v or "attachment" in cd_v):
                        direct_url = r_var.url
                        filename, total_size = self._extract_filename_and_size(r_var, normalized, item_state)
                        r_var.close()
                        return direct_url, filename, total_size
                    html_v = r_var.text
                    r_var.close()
                    for cand_v in find_download_links_in_html(html_v):
                        try:
                            return self._probe_direct_url(cand_v, normalized, item_state)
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
            except NonRetryableDownloadError:
                raise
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
                except NonRetryableDownloadError:
                    raise
                except Exception as exc:
                    self.log(f"⚠️ [ANTI-CORTE] Esperando red para refrescar token: {exc}")
                    time.sleep(3)

            headers = dict(HEADERS_BROWSER)
            headers["Referer"] = "https://drive.google.com/" if is_google_drive_url(original_url) else original_url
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
