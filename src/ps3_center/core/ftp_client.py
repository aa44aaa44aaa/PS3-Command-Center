"""PS3 FTP service with TCP_NODELAY optimization, auto-resume uploads, PKG & PARAM.SFO auditing."""

from __future__ import annotations

import ftplib
import io
import os
import re
import socket
import time
from typing import Callable, Optional

from ps3_center.config import ICON_CACHE_DIR, IGNORE_SYSTEM_TITLE_IDS, ISO_DIRECTORIES
from ps3_center.core.param_sfo import describe_category, parse_param_sfo_bytes
from ps3_center.models import InstalledGame, RemotePkgItem

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int, float], None]


class CustomDebugFTP(ftplib.FTP):
    """FTP subclass that forwards raw protocol traffic to the application logger."""

    def __init__(self, log_callback: Optional[LogFn] = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.log_callback = log_callback

    def _debug_print(self, msg: str) -> None:
        if self.log_callback:
            self.log_callback(f"[FTP-RAW] {msg}")

    def putline(self, line: str) -> None:
        if self.debugging:
            self._debug_print(f"--> ENVÍO: {self.sanitize(line)}")
        super().putline(line)

    def getline(self) -> str:
        line = super().getline()
        if self.debugging:
            self._debug_print(f"<-- PS3: {self.sanitize(line)}")
        return line


class PS3FTPService:
    """Encapsulates all FTP interactions with a webMAN MOD / multiMAN PS3 console."""

    def __init__(self, log_fn: LogFn):
        self.log = log_fn

    def connect(
        self,
        ip_ps3: str,
        remote_dir: str,
        passive: bool = True,
        debug: bool = False,
        timeout: int = 20,
    ) -> CustomDebugFTP:
        sock_test = socket.create_connection((ip_ps3, 21), timeout=6)
        sock_test.close()

        ftp = CustomDebugFTP(log_callback=self.log if debug else None, timeout=timeout)
        if debug:
            ftp.set_debuglevel(1)
        ftp.encoding = "iso-8859-1"
        ftp.connect(host=ip_ps3)
        try:
            ftp.login("anonymous", "anonymous@ps3.local")
        except ftplib.error_perm:
            ftp.login()
        ftp.set_pasv(passive)
        try:
            ftp.cwd(remote_dir)
        except ftplib.error_perm:
            ftp.mkd(remote_dir)
            ftp.cwd(remote_dir)
        ftp.voidcmd("TYPE I")
        return ftp

    def get_remote_size(self, ftp: ftplib.FTP, filename: str) -> int:
        try:
            size = ftp.size(filename)
            if size is not None:
                return int(size)
        except Exception:
            pass
        return 0

    def list_dir_with_sizes(self, ftp: ftplib.FTP) -> dict[str, int]:
        result: dict[str, int] = {}
        lines: list[str] = []
        try:
            ftp.retrlines("LIST", lines.append)
            for line in lines:
                parts = line.split(None, 8)
                if len(parts) >= 9:
                    if parts[0].startswith("d"):
                        continue
                    name = parts[8].strip()
                    if name in (".", ".."):
                        continue
                    try:
                        size = int(parts[4])
                    except ValueError:
                        size = self.get_remote_size(ftp, name)
                    result[name] = size
        except Exception:
            pass

        if not result:
            names: list[str] = []
            ftp.retrlines("NLST", names.append)
            for raw_name in names:
                clean = os.path.basename(raw_name.strip())
                if clean in (".", "..", ""):
                    continue
                result[clean] = self.get_remote_size(ftp, clean)

        return result

    def test_connection(
        self, ip_ps3: str, remote_dir: str, passive: bool = True, debug: bool = False
    ) -> tuple[int, float]:
        ftp = self.connect(ip_ps3, remote_dir, passive=passive, debug=debug)
        files = self.list_dir_with_sizes(ftp)
        ftp.quit()
        total_mb = sum(files.values()) / (1024 * 1024)
        return len(files), total_mb

    def upload_file_resumable(
        self,
        local_path: str,
        ip_ps3: str,
        remote_dir: str,
        passive: bool = True,
        debug: bool = False,
        should_stop: Optional[Callable[[], bool]] = None,
        on_progress: Optional[ProgressFn] = None,
        on_connecting: Optional[Callable[[int], None]] = None,
    ) -> bool:
        total_size = os.path.getsize(local_path)
        filename = os.path.basename(local_path)
        sent_bytes = 0

        while not (should_stop and should_stop()):
            ftp: Optional[CustomDebugFTP] = None
            try:
                if on_connecting:
                    on_connecting(total_size)
                ftp = self.connect(ip_ps3, remote_dir, passive=passive, debug=debug)
                remote_size = self.get_remote_size(ftp, filename)

                if remote_size >= total_size and total_size > 0:
                    ftp.quit()
                    return True

                rest_offset = remote_size if remote_size > 0 else None
                sent_bytes = remote_size
                start_ts = time.time()
                session_bytes = 0
                last_refresh = 0.0

                with open(local_path, "rb") as f:
                    if rest_offset:
                        f.seek(rest_offset)
                    try:
                        conn, _ = ftp.ntransfercmd(f"STOR {filename}", rest=rest_offset)
                    except ftplib.error_perm:
                        f.seek(0)
                        sent_bytes = 0
                        conn, _ = ftp.ntransfercmd(f"STOR {filename}", rest=None)

                    try:
                        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        conn.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 512 * 1024)
                    except Exception:
                        pass

                    while not (should_stop and should_stop()):
                        chunk = f.read(512 * 1024)
                        if not chunk:
                            break
                        conn.sendall(chunk)
                        n = len(chunk)
                        sent_bytes += n
                        session_bytes += n

                        now = time.time()
                        if now - last_refresh >= 0.15:
                            speed = session_bytes / max(now - start_ts, 0.001)
                            if on_progress:
                                on_progress(sent_bytes, total_size, speed)
                            last_refresh = now

                    conn.close()
                    if should_stop and should_stop():
                        try:
                            ftp.quit()
                        except Exception:
                            pass
                        return False
                    ftp.voidresp()

                ftp.quit()
                if on_progress:
                    on_progress(total_size, total_size, 0.0)
                return True
            except Exception as exc:
                if ftp:
                    try:
                        ftp.close()
                    except Exception:
                        pass
                if should_stop and should_stop():
                    return False
                self.log(f"❌ Error FTP: {exc}. Reintentando desde {sent_bytes / (1024 * 1024):.1f} MB en 4s...")
                time.sleep(4)

        return False

    def scan_remote_pkgs(
        self, ip_ps3: str, folders: list[str], passive: bool = True
    ) -> list[RemotePkgItem]:
        found: list[RemotePkgItem] = []
        for folder in folders:
            try:
                ftp = self.connect(ip_ps3, folder, passive=passive, debug=False)
                files = self.list_dir_with_sizes(ftp)
                ftp.quit()
                for name, size_bytes in files.items():
                    if name in (".", ".."):
                        continue
                    found.append(
                        RemotePkgItem(
                            name=name,
                            folder=folder,
                            full_path=folder.rstrip("/") + "/" + name,
                            size_bytes=size_bytes,
                        )
                    )
            except Exception:
                pass
        return found

    def delete_remote_pkgs(
        self, ip_ps3: str, items: list[RemotePkgItem], passive: bool = True
    ) -> tuple[int, int]:
        freed_bytes = 0
        deleted_ok = 0
        by_folder: dict[str, list[RemotePkgItem]] = {}
        for item in items:
            by_folder.setdefault(item.folder, []).append(item)

        for folder, folder_items in by_folder.items():
            try:
                ftp = self.connect(ip_ps3, folder, passive=passive, debug=False)
                for item in folder_items:
                    try:
                        ftp.delete(item.name)
                        freed_bytes += item.size_bytes
                        deleted_ok += 1
                        self.log(
                            f"🗑️ Eliminado: {item.full_path} ({item.size_bytes / (1024 * 1024):.1f} MB)"
                        )
                    except Exception as exc:
                        self.log(f"❌ No se pudo borrar '{item.name}': {exc}")
                ftp.quit()
            except Exception as exc:
                self.log(f"❌ Error conectando a {folder}: {exc}")

        return deleted_ok, freed_bytes

    def upload_rap_licenses(
        self, ip_ps3: str, local_files: list[str], passive: bool = True
    ) -> int:
        uploaded = 0
        ftp = self.connect(ip_ps3, "/dev_hdd0", passive=passive, debug=False)
        try:
            try:
                ftp.cwd("/dev_hdd0/exdata")
            except Exception:
                ftp.mkd("/dev_hdd0/exdata")
                ftp.cwd("/dev_hdd0/exdata")

            for path in local_files:
                name = os.path.basename(path)
                with open(path, "rb") as f_rap:
                    ftp.storbinary(f"STOR {name}", f_rap)
                uploaded += 1
                self.log(f"🔑 [EXDATA] Licencia inyectada: /dev_hdd0/exdata/{name}")
        finally:
            try:
                ftp.quit()
            except Exception:
                pass
        return uploaded

    def scan_installed_games(
        self,
        ip_ps3: str,
        sfo_cache: dict,
        download_icons: bool = True,
        passive: bool = True,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
    ) -> list[InstalledGame]:
        games: list[InstalledGame] = []
        seen_paths: set[str] = set()
        os.makedirs(ICON_CACHE_DIR, exist_ok=True)

        ftp = self.connect(ip_ps3, "/dev_hdd0/game", passive=passive, debug=False)
        try:
            folders: list[str] = []
            ftp.retrlines("NLST", folders.append)

            candidates = [
                c.strip()
                for c in folders
                if re.match(r"^[A-Z]{4}\d{5}$", c.strip().upper())
                and c.strip().upper() not in IGNORE_SYSTEM_TITLE_IDS
            ]

            total = len(candidates)
            for idx, tid in enumerate(candidates, 1):
                tid_up = tid.upper()
                full_path = f"/dev_hdd0/game/{tid}"
                icon_local = os.path.join(ICON_CACHE_DIR, f"{tid_up}.png")

                meta = sfo_cache.get(tid_up, {})
                if not meta.get("title"):
                    if on_progress:
                        on_progress(idx, total, tid_up)
                    buf = io.BytesIO()
                    try:
                        ftp.retrbinary(f"RETR /dev_hdd0/game/{tid}/PARAM.SFO", buf.write)
                        parsed = parse_param_sfo_bytes(buf.getvalue())
                        meta = {
                            "title": parsed.get("TITLE", tid_up),
                            "app_ver": parsed.get("APP_VER") or parsed.get("VERSION") or "1.00",
                            "category": parsed.get("CATEGORY", "HG"),
                            "title_id": parsed.get("TITLE_ID", tid_up),
                        }
                        sfo_cache[tid_up] = meta
                    except Exception:
                        meta = {"title": tid_up, "app_ver": "--", "category": "HDD", "title_id": tid_up}

                if download_icons and not os.path.exists(icon_local):
                    buf_ico = io.BytesIO()
                    try:
                        ftp.retrbinary(f"RETR /dev_hdd0/game/{tid}/ICON0.PNG", buf_ico.write)
                        raw_png = buf_ico.getvalue()
                        if len(raw_png) > 64:
                            with open(icon_local, "wb") as f_ico:
                                f_ico.write(raw_png)
                    except Exception:
                        pass

                seen_paths.add(full_path)
                games.append(
                    InstalledGame(
                        code=tid_up,
                        title=meta.get("title", tid_up),
                        version=f"v{meta.get('app_ver', '1.00')}",
                        category_label=describe_category(meta.get("category", "")),
                        path=full_path,
                        icon_path=icon_local if os.path.exists(icon_local) else None,
                        mountable=False,
                    )
                )

            for iso_dir, iso_code, iso_type in ISO_DIRECTORIES:
                try:
                    ftp.cwd(iso_dir)
                    iso_files: list[str] = []
                    ftp.retrlines("NLST", iso_files.append)
                    for iso_f in iso_files:
                        clean = iso_f.strip()
                        if clean in (".", "..") or not clean.lower().endswith((".iso", ".bin")):
                            continue
                        p_iso = f"{iso_dir}/{clean}"
                        if p_iso not in seen_paths:
                            seen_paths.add(p_iso)
                            games.append(
                                InstalledGame(
                                    code=iso_code,
                                    title=os.path.splitext(clean)[0],
                                    version="ISO",
                                    category_label=iso_type,
                                    path=p_iso,
                                    icon_path=None,
                                    mountable=True,
                                )
                            )
                except Exception:
                    pass
        finally:
            try:
                ftp.quit()
            except Exception:
                pass

        return games

    def quick_count_games_and_pkgs(
        self, ip_ps3: str, pkg_dir: str, passive: bool = True
    ) -> tuple[Optional[int], int, float]:
        try:
            ftp = self.connect(ip_ps3, "/dev_hdd0/game", passive=passive, debug=False)
            game_folders: list[str] = []
            ftp.retrlines("NLST", game_folders.append)
            hdd_games = [
                c.strip()
                for c in game_folders
                if re.match(r"^[A-Z]{4}\d{5}$", c.strip().upper())
                and c.strip().upper() not in IGNORE_SYSTEM_TITLE_IDS
            ]

            isos: list[str] = []
            try:
                ftp.cwd("/dev_hdd0/PS3ISO")
                ftp.retrlines("NLST", isos.append)
                isos = [i for i in isos if i.lower().endswith(".iso")]
            except Exception:
                pass

            pkgs_cnt = 0
            pkgs_gb = 0.0
            try:
                ftp.cwd(pkg_dir or "/dev_hdd0/packages")
                pkg_dict = self.list_dir_with_sizes(ftp)
                pkgs_cnt = len(pkg_dict)
                pkgs_gb = sum(pkg_dict.values()) / (1024**3)
            except Exception:
                pass

            ftp.quit()
            return len(hdd_games) + len(isos), pkgs_cnt, pkgs_gb
        except Exception:
            return None, 0, 0.0

    def download_screenshot_bmp(self, ip_ps3: str, remote_bmp: str, passive: bool = True) -> bytes:
        ftp = self.connect(ip_ps3, "/dev_hdd0/tmp", passive=passive, debug=False)
        buf = io.BytesIO()
        try:
            try:
                ftp.retrbinary(f"RETR {remote_bmp}", buf.write)
            except Exception:
                tmp_files = self.list_dir_with_sizes(ftp)
                bmps = sorted(k for k in tmp_files.keys() if k.lower().endswith(".bmp"))
                if bmps:
                    ftp.retrbinary(f"RETR {bmps[-1]}", buf.write)
        finally:
            try:
                ftp.quit()
            except Exception:
                pass
        return buf.getvalue()
