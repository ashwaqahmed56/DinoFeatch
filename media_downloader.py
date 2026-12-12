"""
Core downloader for YouTube / Instagram / Facebook.
- Auto-detects platform from URL
- Separate folders: downloads/youtube, downloads/instagram, downloads/facebook
- Mode: audio (mp3) or video (mp4)
- Used by the web app (app.py), desktop GUI (gui.py), CLI (download.py), and Android APK
"""
import os
import re
import shutil
import sys
import zipfile

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    import yt_dlp
except ImportError:
    print("ERROR: yt-dlp not installed. Run: pip install -r requirements.txt")
    raise

MEDIA_EXTS = (".mp3", ".mp4", ".m4a", ".webm")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def is_android() -> bool:
    """Return True when running inside python-for-android."""
    return bool(
        os.environ.get("ANDROID_ARGUMENT")
        or os.environ.get("ANDROID_PRIVATE")
        or os.environ.get("ANDROID_APP_PATH")
    )


def _bundle_dir() -> str:
    """Temp unpack dir of a PyInstaller one-file build."""
    return getattr(sys, "_MEIPASS", "") or ""


def _app_dir() -> str:
    """
    Folder that owns the user's data. Never the bundle temp dir: a one-file
    build unpacks to a temp folder that is wiped on exit, and it may be read-only.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".dinofetch_write_test")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def _resolve_base_dir() -> str:
    """downloads/ next to the app; falls back to the user profile if not writable."""
    if is_android():
        priv = os.environ.get("ANDROID_PRIVATE") or os.environ.get("ANDROID_ARGUMENT")
        if priv:
            android_base = os.path.join(priv, "downloads")
            if _writable(android_base):
                return android_base
    base = os.path.join(_app_dir(), "downloads")
    if _writable(base):
        return base
    home = os.environ.get("HOME") or os.path.expanduser("~")
    fallback = os.path.join(home, "DinoFetch", "downloads")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def _extract_zip_with_symlinks(zip_path: str, dest_dir: str) -> None:
    """Extract zip archive, restoring Unix symlinks (used by Android ffmpeg bundle)."""
    os.makedirs(dest_dir, exist_ok=True)
    symlinks = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            target_path = os.path.normpath(os.path.join(dest_dir, info.filename))
            if not target_path.startswith(os.path.normpath(dest_dir)):
                continue
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                link_target = zf.read(info).decode("utf-8", errors="replace").strip()
                symlinks.append((target_path, link_target))
            elif info.is_dir():
                os.makedirs(target_path, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)

    for link_path, link_target in symlinks:
        os.makedirs(os.path.dirname(link_path), exist_ok=True)
        if os.path.lexists(link_path):
            os.remove(link_path)
        try:
            os.symlink(link_target, link_path)
        except OSError:
            resolved = os.path.normpath(os.path.join(os.path.dirname(link_path), link_target))
            if os.path.exists(resolved):
                shutil.copy2(resolved, link_path)


def _init_android_runtime() -> dict:
    """Locate Android nativeLibraryDir binaries (libffmpeg.so / libqjs.so) if packaged."""
    info = {"ffmpeg": None, "qjs": None}
    if not is_android():
        return info
    try:
        from android_storage import get_files_dir, get_native_lib_dir

        native_dir = get_native_lib_dir()
        files_dir = get_files_dir() or os.environ.get("ANDROID_PRIVATE")
        if not native_dir:
            return info

        ffmpeg_zip = os.path.join(native_dir, "libffmpeg.zip.so")
        ffmpeg_bin = os.path.join(native_dir, "libffmpeg.so")
        if os.path.exists(ffmpeg_zip) and files_dir:
            extract_root = os.path.join(files_dir, "dinofetch_ffmpeg")
            marker = os.path.join(extract_root, ".size")
            expected_sig = str(os.path.getsize(ffmpeg_zip))
            current_sig = ""
            if os.path.exists(marker):
                with open(marker, "r", encoding="utf-8") as fh:
                    current_sig = fh.read().strip()
            if current_sig != expected_sig:
                if os.path.exists(extract_root):
                    shutil.rmtree(extract_root, ignore_errors=True)
                _extract_zip_with_symlinks(ffmpeg_zip, extract_root)
                with open(marker, "w", encoding="utf-8") as fh:
                    fh.write(expected_sig)
            lib_dir = os.path.join(extract_root, "usr", "lib")
            if os.path.isdir(lib_dir):
                cur_ld = os.environ.get("LD_LIBRARY_PATH", "")
                parts = [p for p in cur_ld.split(os.pathsep) if p]
                if lib_dir not in parts:
                    os.environ["LD_LIBRARY_PATH"] = os.pathsep.join([lib_dir] + parts)

        if os.path.exists(ffmpeg_bin) and os.access(ffmpeg_bin, os.X_OK):
            info["ffmpeg"] = ffmpeg_bin

        qjs_bin = os.path.join(native_dir, "libqjs.so")
        if os.path.exists(qjs_bin) and os.access(qjs_bin, os.X_OK):
            info["qjs"] = qjs_bin
    except Exception:
        pass
    return info


_ANDROID_BINS = _init_android_runtime()


def _find_ffmpeg():
    """ffmpeg bundled with the exe/APK, provided by imageio-ffmpeg, or on PATH."""
    env = os.environ.get("IMAGEIO_FFMPEG_EXE")
    bdir = _bundle_dir()
    candidates = [
        env,
        os.path.join(bdir, "ffmpeg.exe") if bdir else None,
        os.path.join(bdir, "ffmpeg") if bdir else None,
        _ANDROID_BINS.get("ffmpeg"),
        shutil.which("ffmpeg"),
    ]
    for cand in candidates:
        if cand and os.path.exists(cand):
            return cand
    if is_android():
        return None
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


FFMPEG_EXE = _find_ffmpeg()
if FFMPEG_EXE:
    ffmpeg_dir = os.path.dirname(os.path.abspath(FFMPEG_EXE))
    if ffmpeg_dir and ffmpeg_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

BASE_DIR = _resolve_base_dir()

PLATFORM_FOLDERS = {
    "youtube": os.path.join(BASE_DIR, "youtube"),
    "instagram": os.path.join(BASE_DIR, "instagram"),
    "facebook": os.path.join(BASE_DIR, "facebook"),
}


# ---------- platform detection ----------

def detect_platform(url: str) -> str:
    u = url.lower()
    if "instagram.com" in u:
        return "instagram"
    if "facebook.com" in u or "fb.watch" in u or "fb.com" in u:
        return "facebook"
    if "youtube.com" in u or "youtu.be" in u or "music.youtube.com" in u:
        return "youtube"
    return "unknown"


def get_output_folder(platform: str, base: str | None = None) -> str:
    if base:
        folder = os.path.join(os.path.abspath(base), platform)
    else:
        folder = PLATFORM_FOLDERS.get(platform, os.path.join(BASE_DIR, platform))
    os.makedirs(folder, exist_ok=True)
    return folder


# ---------- progress & logging ----------

def _clean_error(msg: str) -> str:
    text = _ANSI_RE.sub("", str(msg or "")).strip()
    for prefix in ("ERROR:", "error:"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    return text


class _CaptureLogger:
    def __init__(self, quiet: bool = True):
        self.quiet = quiet
        self.errors: list[str] = []

    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        cleaned = _clean_error(msg)
        if cleaned:
            self.errors.append(cleaned)
            if not self.quiet:
                print(f"ERROR: {cleaned}")


def make_progress_hook(callback=None, collected=None):
    def hook(d):
        try:
            status = d.get("status")
            fn = d.get("filename")
            if status == "finished" and fn and collected is not None:
                collected.add(os.path.abspath(fn))
            if callback:
                if status == "downloading":
                    pct = d.get("_percent_str", "").strip()
                    try:
                        pct_f = float(_ANSI_RE.sub("", pct).replace("%", "").strip())
                    except Exception:
                        pct_f = None
                    callback({
                        "status": "downloading",
                        "percent": pct_f,
                        "filename": os.path.basename(fn or ""),
                    })
                elif status == "finished":
                    callback({
                        "status": "processing",
                        "filename": os.path.basename(fn or ""),
                    })
        except Exception:
            pass
    return hook


def _make_postprocessor_hook(collected: set[str]):
    def hook(d):
        try:
            if d.get("status") == "finished":
                info_dict = d.get("info_dict") or {}
                fp = info_dict.get("filepath") or d.get("filepath")
                if fp:
                    collected.add(os.path.abspath(fp))
        except Exception:
            pass
    return hook


def _snapshot_media(folder: str) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    if not os.path.isdir(folder):
        return snap
    for name in os.listdir(folder):
        if not name.lower().endswith(MEDIA_EXTS):
            continue
        fp = os.path.join(folder, name)
        try:
            st = os.stat(fp)
            if os.path.isfile(fp):
                snap[name] = (st.st_size, st.st_mtime_ns)
        except OSError:
            pass
    return snap


# ---------- main download ----------

def short_name(title: str, vid_id: str = "", max_len: int = 60) -> str:
    """Windows-safe short filename base (no template fields)."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", title or "").strip()
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = vid_id or "video"
    if len(name) > max_len:
        name = name[:max_len].rstrip()
    return name


def download(url: str, platform: str | None = None, mode: str = "audio",
             quality: str = "192", output_base: str | None = None,
             start: int | None = None, end: int | None = None,
             cookies: str | None = None, cookies_from_browser: str | None = None,
             progress_callback=None,
             quiet: bool = False) -> dict:
    """
    Download url as audio(mp3/m4a) or video(mp4).
    Returns dict: {success, platform, mode, folder, files, ...}
    """
    url = (url or "").strip()
    if not url:
        return {"success": False, "error": "Empty URL"}

    platform = (platform or "auto").lower()
    if platform == "auto":
        platform = detect_platform(url)
        if platform == "unknown":
            platform = "youtube"

    mode = (mode or "audio").lower()
    if mode not in ("audio", "video"):
        mode = "audio"

    folder = get_output_folder(platform, output_base)

    if cookies is not None:
        cookies = cookies.strip().strip("\"'")
        if cookies and not os.path.exists(cookies):
            return {
                "success": False,
                "error": f"Cookies file not found: {cookies}",
                "platform": platform,
                "mode": mode,
                "folder": folder,
            }

    if str(quality).lower() == "best":
        quality = "320"

    os.makedirs(folder, exist_ok=True)
    before_stats = _snapshot_media(folder)
    reported_files: set[str] = set()
    logger = _CaptureLogger(quiet=quiet)

    if mode == "audio":
        outtmpl = os.path.join(folder, "%(playlist_index)03d - %(title)s.%(ext)s")
        if FFMPEG_EXE:
            postprocessors = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                 "preferredquality": str(quality)},
                {"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True},
                {"key": "FFmpegThumbnailsConvertor", "format": "jpg"},
                {"key": "EmbedThumbnail"},
            ]
            ydl_format = "bestaudio/best"
            post_args = {"FFmpegExtractAudio": ["-ar", "44100", "-ac", "2"]}
        else:
            postprocessors = []
            ydl_format = "bestaudio[ext=m4a]/bestaudio/best"
            post_args = {}
        write_thumb = bool(FFMPEG_EXE)
    else:
        outtmpl = os.path.join(folder, "%(playlist_index)03d - %(title)s.%(ext)s")
        if FFMPEG_EXE:
            postprocessors = [
                {"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True},
            ]
            ydl_format = "bv*[height<=1080]+ba/b[height<=1080]/b"
        else:
            postprocessors = []
            ydl_format = "best[ext=mp4][height<=1080]/best[ext=mp4]/best"
        post_args = {}
        write_thumb = False

    is_playlist_req = (
        start is not None
        or end is not None
        or "/playlist" in url.lower()
    )

    js_runtimes = {"node": {}, "deno": {}, "bun": {}, "quickjs": {}}
    if _ANDROID_BINS.get("qjs"):
        js_runtimes["quickjs"] = {"path": _ANDROID_BINS["qjs"]}

    ydl_opts = {
        "format": ydl_format,
        "outtmpl": outtmpl,
        "ignoreerrors": is_playlist_req,
        "noplaylist": not is_playlist_req,
        "continuedl": True,
        "nooverwrites": False,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "writethumbnail": write_thumb,
        "postprocessors": postprocessors,
        "ffmpeg_location": os.path.abspath(FFMPEG_EXE) if FFMPEG_EXE else None,
        "js_runtimes": js_runtimes,
        "postprocessor_args": post_args,
        "progress_hooks": [make_progress_hook(progress_callback, reported_files)],
        "postprocessor_hooks": [_make_postprocessor_hook(reported_files)],
        "playliststart": start,
        "playlistend": end,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "verbose": False,
        "logger": logger,
        "outtmpl_na_placeholder": "",
        "trim_file_name": 120,
        "merge_output_format": "mp4" if mode == "video" else None,
    }
    if cookies:
        ydl_opts["cookiefile"] = cookies
    if cookies_from_browser:
        ydl_opts["cookiesfrombrowser"] = (cookies_from_browser, None, None, None)
    ydl_opts = {k: v for k, v in ydl_opts.items() if v is not None}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                err_msg = logger.errors[-1] if logger.errors else "Could not fetch info. Private or login-required?"
                if not quiet:
                    print(f"Failed: {err_msg}")
                return {"success": False, "error": err_msg,
                        "platform": platform, "mode": mode, "folder": folder}
            title = info.get("title", url) or url
            if not quiet:
                print(title)
            if info.get("_type") == "playlist":
                ydl.process_ie_result(info, download=True)
            else:
                base = short_name(title, info.get("id", ""))
                safe_base = base.replace("%", "%%")
                ydl.params["outtmpl"] = {"default": os.path.join(folder, safe_base + ".%(ext)s")}
                ydl.process_ie_result(info, download=True)

        after_stats = _snapshot_media(folder)
        folder_abs = os.path.abspath(folder)
        changed = {
            os.path.abspath(os.path.join(folder, name))
            for name, stat_val in after_stats.items()
            if name not in before_stats or before_stats[name] != stat_val
        }
        for fp in reported_files:
            if (
                os.path.isfile(fp)
                and fp.lower().endswith(MEDIA_EXTS)
                and os.path.normcase(os.path.dirname(fp)) == os.path.normcase(folder_abs)
            ):
                changed.add(fp)

        new_files = sorted(changed, key=lambda p: os.path.getmtime(p))

        if not new_files:
            err_msg = logger.errors[-1] if logger.errors else "No file saved. Private or bot-checked? Try again later."
            if not quiet:
                print(f"Failed: {err_msg}")
            return {"success": False, "error": err_msg,
                    "platform": platform, "mode": mode, "folder": folder}

        result = {
            "success": True,
            "platform": platform,
            "mode": mode,
            "folder": folder,
            "files": new_files,
            "title": title,
        }

        if is_android():
            try:
                from android_storage import export_to_public_downloads

                exported = []
                export_errors = []
                for fp in new_files:
                    exp = export_to_public_downloads(fp, platform)
                    if exp.get("exported"):
                        exported.append(exp["location"])
                    elif exp.get("error"):
                        export_errors.append(exp["error"])
                if exported:
                    result["exported"] = exported
                    result["public_folder"] = f"Download/DinoFetch/{platform}"
                if export_errors:
                    result["export_warning"] = "; ".join(export_errors)
            except Exception as exc:
                result["export_warning"] = str(exc)

        if not quiet:
            print("Done")

        return result
    except Exception as e:
        msg = _clean_error(e) or (logger.errors[-1] if logger.errors else str(e))
        if not quiet:
            print(f"Failed: {msg}")
        return {"success": False, "error": msg, "platform": platform,
                "mode": mode, "folder": folder}


def list_downloads():
    """Return {platform: [files]} sorted oldest->newest for the web/desktop apps."""
    result = {}
    for plat, folder in PLATFORM_FOLDERS.items():
        items = []
        if os.path.exists(folder):
            for f in os.listdir(folder):
                fp = os.path.join(folder, f)
                if os.path.isfile(fp) and f.lower().endswith(MEDIA_EXTS):
                    st = os.stat(fp)
                    items.append((
                        st.st_mtime,
                        f,
                        {
                            "name": f,
                            "size": st.st_size,
                            "size_mb": round(st.st_size / 1024 / 1024, 2),
                        },
                    ))
        items.sort(key=lambda row: (row[0], row[1]))
        result[plat] = [row[2] for row in items]
    return result
