"""
Core downloader for YouTube / Instagram / Facebook.
- Auto-detects platform from URL
- Separate folders: downloads/youtube, downloads/instagram, downloads/facebook
- Mode: audio (mp3/m4a) or video (mp4)
- Playlist inspection + batch ZIP packaging
- Used by the web app (app.py), desktop GUI (gui.py), CLI (download.py), and Android APK
"""
import html
import http.cookiejar
import json
import os
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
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

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MEDIA_EXTS = (".mp3", ".mp4", ".m4a", ".webm", ".zip") + IMAGE_EXTS
AUDIO_QUALITIES = ("128", "192", "256", "320")
VIDEO_QUALITIES = ("best", "2160", "1440", "1080", "720", "480")
PHOTO_QUALITIES = ("best",)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ANDROID_DIAGNOSTICS: list[str] = []


def normalize_quality(mode: str, quality: str | None) -> str:
    """Resolve user quality choice cleanly for video, photo, or audio mode."""
    q = str(quality or "").strip().lower()
    m = (mode or "").strip().lower()
    if m == "video":
        return q if q in VIDEO_QUALITIES else "best"
    if m == "photo":
        return "best"
    if q == "best":
        return "320"
    return q if q in AUDIO_QUALITIES else "192"


def _video_format_selector(quality: str, has_ffmpeg: bool) -> str:
    """Return a yt-dlp format selector matching the requested max video height or highest available."""
    q = normalize_quality("video", quality)
    if q == "best":
        return "bv*+ba/b" if has_ffmpeg else "best[ext=mp4]/best"
    if has_ffmpeg:
        return f"bv*[height<={q}]+ba/b[height<={q}]/b"
    return f"best[ext=mp4][height<={q}]/best[height<={q}]/best[ext=mp4]/best"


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
    """Extract zip archive, restoring Unix symlinks (including chained symlinks)."""
    os.makedirs(dest_dir, exist_ok=True)
    symlinks = []
    dest_norm = os.path.normpath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            target_path = os.path.normpath(os.path.join(dest_dir, info.filename))
            if not target_path.startswith(dest_norm):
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

    pending = list(symlinks)
    for _pass in range(4):
        if not pending:
            break
        next_pending = []
        for link_path, link_target in pending:
            os.makedirs(os.path.dirname(link_path), exist_ok=True)
            if os.path.lexists(link_path):
                os.remove(link_path)
            try:
                os.symlink(link_target, link_path)
            except OSError:
                resolved = os.path.normpath(
                    os.path.join(os.path.dirname(link_path), link_target)
                )
                if os.path.exists(resolved):
                    shutil.copy2(resolved, link_path)
                else:
                    next_pending.append((link_path, link_target))
        pending = next_pending


def _test_executable(path: str, args: list[str], accepted_codes=(0,)) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [path, *args],
            capture_output=True,
            text=True,
            timeout=8,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        first = out[0][:120] if out else f"rc={proc.returncode}"
        return proc.returncode in accepted_codes, first
    except Exception as exc:
        return False, str(exc)


def _init_android_runtime() -> dict:
    """Locate and verify Android nativeLibraryDir binaries (libffmpeg.so / libqjs.so)."""
    info = {"ffmpeg": None, "qjs": None}
    if not is_android():
        return info

    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except Exception:
        pass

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
            marker = os.path.join(extract_root, ".ffmpeg_v3")
            st = os.stat(ffmpeg_zip)
            expected_sig = f"{st.st_size}:{st.st_mtime_ns}"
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

        if os.path.exists(ffmpeg_bin):
            ok, _msg = _test_executable(ffmpeg_bin, ["-version"], accepted_codes=(0,))
            if ok:
                info["ffmpeg"] = ffmpeg_bin
                ANDROID_DIAGNOSTICS.append("ffmpeg ready")
            else:
                ANDROID_DIAGNOSTICS.append("ffmpeg unavailable; using progressive fallback")
        else:
            ANDROID_DIAGNOSTICS.append("ffmpeg unavailable; using progressive fallback")

        qjs_bin = os.path.join(native_dir, "libqjs.so")
        if os.path.exists(qjs_bin):
            ok, _msg = _test_executable(qjs_bin, ["--help"], accepted_codes=(0, 1))
            if ok:
                info["qjs"] = qjs_bin
                ANDROID_DIAGNOSTICS.append("quickjs ready")
            else:
                ANDROID_DIAGNOSTICS.append("quickjs unavailable")
    except Exception as exc:
        ANDROID_DIAGNOSTICS.append(f"runtime warning: {exc}")
    return info


_ANDROID_BINS = _init_android_runtime()


def _find_ffmpeg():
    """ffmpeg bundled with the exe/APK, provided by imageio-ffmpeg, or on PATH."""
    if is_android():
        return _ANDROID_BINS.get("ffmpeg")
    env = os.environ.get("IMAGEIO_FFMPEG_EXE")
    bdir = _bundle_dir()
    candidates = [
        env,
        os.path.join(bdir, "ffmpeg.exe") if bdir else None,
        os.path.join(bdir, "ffmpeg") if bdir else None,
        shutil.which("ffmpeg"),
    ]
    for cand in candidates:
        if cand and os.path.exists(cand):
            return cand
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

_HISTORY_LOCK = threading.Lock()
_MAX_HISTORY_ENTRIES = 200
_WAKELOCK_DEPTH = 0
_WAKELOCK_DEPTH_LOCK = threading.Lock()


def _enter_wakelock() -> None:
    """Reference-counted CPU wakelock & foreground notification for active downloads."""
    global _WAKELOCK_DEPTH
    if not is_android():
        return
    with _WAKELOCK_DEPTH_LOCK:
        _WAKELOCK_DEPTH += 1
        if _WAKELOCK_DEPTH == 1:
            try:
                from android_storage import acquire_cpu_wakelock, set_service_notification_visible

                acquire_cpu_wakelock()
                set_service_notification_visible(True, "Downloading...")
            except Exception:
                pass


def _exit_wakelock() -> None:
    global _WAKELOCK_DEPTH
    if not is_android():
        return
    with _WAKELOCK_DEPTH_LOCK:
        if _WAKELOCK_DEPTH > 0:
            _WAKELOCK_DEPTH -= 1
        if _WAKELOCK_DEPTH == 0:
            try:
                from android_storage import release_cpu_wakelock, set_service_notification_visible

                release_cpu_wakelock()
                set_service_notification_visible(False)
            except Exception:
                pass


def _history_file_path() -> str:
    base = os.path.dirname(next(iter(PLATFORM_FOLDERS.values()), BASE_DIR)) if PLATFORM_FOLDERS else BASE_DIR
    return os.path.join(base, "downloads_history.json")


def _read_history() -> list[dict]:
    path = _history_file_path()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_history(entries: list[dict]) -> None:
    path = _history_file_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(entries[-_MAX_HISTORY_ENTRIES:], fh, indent=2)
    os.replace(tmp_path, path)


def record_exported_history(entry: dict) -> None:
    """Record an Android MediaStore-exported file so no duplicate private copy is needed."""
    if not isinstance(entry, dict) or not entry.get("name") or not entry.get("platform"):
        return
    with _HISTORY_LOCK:
        items = _read_history()
        key = (entry["platform"], entry["name"])
        items = [x for x in items if (x.get("platform"), x.get("name")) != key]
        items.append(entry)
        _write_history(items)


def find_history_entry(platform: str, filename: str) -> dict | None:
    with _HISTORY_LOCK:
        for item in reversed(_read_history()):
            if item.get("platform") == platform and item.get("name") == filename:
                return dict(item)
    return None


def remove_download_item(platform: str, filename: str) -> bool:
    removed = False
    folder = PLATFORM_FOLDERS.get(platform)
    if folder:
        folder_real = os.path.realpath(folder)
        target = os.path.realpath(os.path.join(folder_real, filename))
        if target.startswith(folder_real + os.sep) and os.path.isfile(target):
            try:
                os.remove(target)
                removed = True
            except OSError:
                pass
    with _HISTORY_LOCK:
        items = _read_history()
        kept = [x for x in items if not (x.get("platform") == platform and x.get("name") == filename)]
        if len(kept) != len(items):
            _write_history(kept)
            removed = True
    return removed


def export_and_record_android_file(fp: str, platform: str) -> dict:
    """
    Export fp to Download/DinoFetch/<platform>/, store metadata in downloads_history.json,
    and remove the temporary internal copy once verified exported.
    """
    from android_storage import export_to_public_downloads

    try:
        st = os.stat(fp)
        size = st.st_size
        mtime = st.st_mtime
    except OSError:
        size = 0
        mtime = time.time()

    exp = export_to_public_downloads(fp, platform)
    if exp.get("exported"):
        name = os.path.basename(fp)
        record_exported_history({
            "name": name,
            "platform": platform,
            "size": size,
            "size_mb": round(size / 1024 / 1024, 2),
            "uri": exp.get("uri") or "",
            "path": exp.get("path") or "",
            "location": exp.get("location") or f"Download/DinoFetch/{platform}/{name}",
            "mime": exp.get("mime") or "",
            "exported": True,
            "ts": mtime,
        })
        if os.path.isfile(fp):
            try:
                os.remove(fp)
            except OSError:
                pass
    return exp


def _export_android_files(paths: list[str], platform: str, log) -> tuple[list[str], list[str]]:
    exported: list[str] = []
    export_errors: list[str] = []
    try:
        for fp in paths:
            exp = export_and_record_android_file(fp, platform)
            if exp.get("exported"):
                exported.append(exp["location"])
                log(f"Saved to {exp['location']}")
            elif exp.get("error"):
                export_errors.append(exp["error"])
                log(f"[warn] Export failed: {exp['error']}")
    except Exception as exc:
        export_errors.append(str(exc))
        log(f"[warn] Android export error: {exc}")
    return exported, export_errors


# ---------- cookies management ----------

def cookies_file_path() -> str:
    """Persistent path for user-supplied Netscape cookies.txt."""
    return os.path.join(os.path.dirname(BASE_DIR), "cookies.txt")


def get_active_cookies_path() -> str | None:
    path = cookies_file_path()
    try:
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    except OSError:
        pass
    return None


def _normalize_cookies_text(raw_text: str) -> str:
    text = (raw_text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("Cookies text is empty")
    first = text.splitlines()[0].strip()
    if not (first.startswith("# Netscape HTTP Cookie File") or first.startswith("# HTTP Cookie File")):
        text = "# Netscape HTTP Cookie File\n" + text
    return text + "\n"


def _load_cookie_jar_from_text(normalized_text: str) -> http.cookiejar.MozillaCookieJar:
    for line in normalized_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "$")):
            continue
        if len(line.split("\t")) < 7:
            raise ValueError(
                "Invalid cookies.txt format (expected tab-separated Netscape columns). "
                "Export using 'Get cookies.txt LOCALLY'."
            )
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as tf:
            tf.write(normalized_text)
            tmp_path = tf.name
        jar = http.cookiejar.MozillaCookieJar(tmp_path)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except http.cookiejar.LoadError as exc:
            raise ValueError(f"Invalid Netscape cookies.txt: {exc}") from exc
        if len(jar) == 0:
            raise ValueError("No valid Netscape cookies found. Export using 'Get cookies.txt LOCALLY'.")
        return jar
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _summarize_jar(jar: http.cookiejar.MozillaCookieJar) -> dict:
    domains = sorted({c.domain.lstrip(".") for c in jar if getattr(c, "domain", None)})
    yt_count = sum(
        1 for c in jar
        if any(k in (c.domain or "").lower() for k in ("youtube.com", "google.com"))
    )
    return {
        "cookie_count": len(jar),
        "youtube_cookies": yt_count,
        "domains": domains[:8],
    }


def save_cookies_text(raw_text: str) -> dict:
    """Validate Netscape cookies.txt text and store it privately for yt-dlp."""
    normalized = _normalize_cookies_text(raw_text)
    jar = _load_cookie_jar_from_text(normalized)
    dest = cookies_file_path()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp_dest = dest + ".tmp"
    with open(tmp_dest, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(normalized)
    os.replace(tmp_dest, dest)
    summary = _summarize_jar(jar)
    return {"ok": True, "path": dest, **summary}


def get_cookies_status() -> dict:
    """Return metadata about saved cookies.txt without exposing cookie values."""
    path = get_active_cookies_path()
    if not path:
        return {"configured": False, "cookie_count": 0, "youtube_cookies": 0, "domains": []}
    try:
        jar = http.cookiejar.MozillaCookieJar(path)
        jar.load(ignore_discard=True, ignore_expires=True)
        return {"configured": True, **_summarize_jar(jar)}
    except Exception as exc:
        return {"configured": False, "cookie_count": 0, "youtube_cookies": 0, "domains": [], "error": str(exc)}


def clear_cookies() -> dict:
    path = cookies_file_path()
    if os.path.exists(path):
        os.remove(path)
    return {"ok": True, "configured": False}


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


def is_playlist_url(url: str) -> bool:
    u = (url or "").lower()
    return "/playlist" in u or "list=" in u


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
    def __init__(self, quiet: bool = True, log_callback=None):
        self.quiet = quiet
        self.log_callback = log_callback
        self.errors: list[str] = []

    def debug(self, msg):
        pass

    def warning(self, msg):
        cleaned = _clean_error(msg)
        if cleaned and self.log_callback:
            # Surface actionable warnings without overwhelming the log
            if any(k in cleaned.lower() for k in ("ffmpeg", "unavailable", "bot", "sign in", "cookie", "format")):
                self.log_callback(f"[warn] {cleaned}")

    def error(self, msg):
        cleaned = _clean_error(msg)
        if cleaned:
            self.errors.append(cleaned)
            if self.log_callback:
                self.log_callback(f"[error] {cleaned}")
            if not self.quiet:
                print(f"ERROR: {cleaned}")


def make_progress_hook(callback=None, collected=None, log_callback=None, prefix: str = ""):
    state = {"last_bucket": -1, "started_file": ""}

    def hook(d):
        try:
            status = d.get("status")
            fn = d.get("filename")
            bname = os.path.basename(fn or "")
            if status == "finished" and fn and collected is not None:
                collected.add(os.path.abspath(fn))
            if status == "downloading":
                pct = d.get("_percent_str", "").strip()
                try:
                    pct_f = float(_ANSI_RE.sub("", pct).replace("%", "").strip())
                except Exception:
                    pct_f = None
                if log_callback:
                    if bname and bname != state["started_file"]:
                        state["started_file"] = bname
                        state["last_bucket"] = -1
                        log_callback(f"{prefix}Downloading: {bname}")
                    if pct_f is not None:
                        bucket = int(pct_f // 25) * 25
                        if bucket > state["last_bucket"] and bucket in (25, 50, 75):
                            state["last_bucket"] = bucket
                            log_callback(f"{prefix}Progress: {bucket}%")
                if callback:
                    callback({
                        "status": "downloading",
                        "percent": pct_f,
                        "filename": bname,
                    })
            elif status == "finished":
                if log_callback:
                    log_callback(f"{prefix}Downloaded stream; processing...")
                if callback:
                    callback({
                        "status": "processing",
                        "filename": bname,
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


# ---------- helpers ----------

def short_name(title: str, vid_id: str = "", max_len: int = 60) -> str:
    """Windows-safe short filename base (no template fields)."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", title or "").strip()
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = vid_id or "video"
    if len(name) > max_len:
        name = name[:max_len].rstrip()
    return name


_IMAGE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_MAX_IMAGE_BYTES = 50 * 1024 * 1024
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.I)
_ATTR_RE = re.compile(r"""([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile):
            return ssl.create_default_context(cafile=cafile)
    except Exception:
        pass
    return ssl.create_default_context()


def _build_http_opener(cookies: str | None = None) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [
        urllib.request.HTTPSHandler(context=_ssl_context()),
    ]
    if cookies and os.path.isfile(cookies):
        jar = http.cookiejar.MozillaCookieJar(cookies)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
            handlers.append(urllib.request.HTTPCookieProcessor(jar))
        except Exception:
            pass
    return urllib.request.build_opener(*handlers)


def _is_http_url(url: str | None) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(url or "").strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _looks_like_direct_image_url(url: str) -> bool:
    if not _is_http_url(url):
        return False
    path = urllib.parse.urlsplit(url).path.lower()
    return path.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))


def _is_no_video_error(msg: str | None) -> bool:
    low = (msg or "").lower()
    return any(tok in low for tok in (
        "there is no video in this post",
        "no video found",
        "no video formats",
    ))


def _best_thumbnail_url(item: dict | None) -> str | None:
    if not isinstance(item, dict):
        return None
    best_url = None
    best_score = (-1, -1, -1, -1, -1)
    thumbs = item.get("thumbnails")
    if isinstance(thumbs, list):
        for idx, t in enumerate(thumbs):
            if not isinstance(t, dict):
                continue
            cand = str(t.get("url") or "").strip()
            if not _is_http_url(cand):
                continue
            w = int(t.get("width") or 0) if isinstance(t.get("width"), (int, float)) else 0
            h = int(t.get("height") or 0) if isinstance(t.get("height"), (int, float)) else 0
            pref = int(t.get("preference") or 0) if isinstance(t.get("preference"), (int, float)) else 0
            score = (w * h, w, h, pref, idx)
            if score > best_score:
                best_score = score
                best_url = cand
    if best_url:
        return best_url
    direct = str(item.get("thumbnail") or "").strip()
    return direct if _is_http_url(direct) else None


def _collect_info_images(info: dict | None) -> tuple[str | None, list[str], dict]:
    if not isinstance(info, dict):
        return None, [], {}
    title = info.get("title") or info.get("id") or None
    headers = info.get("http_headers") if isinstance(info.get("http_headers"), dict) else {}
    urls: list[str] = []
    seen: set[str] = set()
    if info.get("_type") == "playlist" and isinstance(info.get("entries"), list):
        for entry in info["entries"]:
            u = _best_thumbnail_url(entry)
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
                if not headers and isinstance(entry.get("http_headers"), dict):
                    headers = entry["http_headers"]
    else:
        u = _best_thumbnail_url(info)
        if u:
            urls.append(u)
    return title, urls, headers


def _unescape_json_str(raw: str) -> str:
    try:
        return json.loads('"' + raw + '"')
    except Exception:
        return raw.replace("\\/", "/").replace("\\u0026", "&")


def _is_usable_photo_url(cand: str, platform: str) -> bool:
    if not _is_http_url(cand):
        return False
    low = cand.lower()
    if any(bad in low for bad in (
        "lookaside.fbsbx.com",
        "/rsrc.php",
        "static.cdninstagram.com",
        "static.xx.fbcdn.net",
        "/images/emoji",
        "t51.2885-19",
        "s150x150",
        "s320x320",
    )):
        return False
    if platform == "instagram" and "instagram_static" in low:
        return False
    return True


def _extract_meta_images(page_html: str, platform: str) -> tuple[str | None, list[str]]:
    title = None
    m_title = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.I | re.S)
    if m_title:
        title = re.sub(r"\s+", " ", html.unescape(m_title.group(1))).strip() or None
    images: list[str] = []
    for tag in _META_TAG_RE.findall(page_html):
        attrs = {k.lower(): (v1 or v2) for k, v1, v2 in _ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        content = html.unescape(attrs.get("content") or "").strip()
        if key == "og:title" and content:
            title = content
        elif key in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
            if _is_usable_photo_url(content, platform) and content not in images:
                images.append(content)
    return title, images


def _extract_instagram_images_from_html(page_html: str) -> list[str]:
    """Extract single or ordered carousel photo URLs from Instagram embed/page JSON."""
    urls: list[str] = []
    seen: set[str] = set()

    def add(u: str | None):
        if u and _is_usable_photo_url(u, "instagram") and u not in seen:
            seen.add(u)
            urls.append(u)

    # First check structured carousel_media arrays if embedded in JSON
    for m in re.finditer(r'"carousel_media"\s*:\s*\[', page_html):
        try:
            slides, _ = json.JSONDecoder().raw_decode(page_html[m.end() - 1:])
            if isinstance(slides, list):
                for slide in slides:
                    if not isinstance(slide, dict):
                        continue
                    cands = ((slide.get("image_versions2") or {}).get("candidates") or [])
                    best = _best_thumbnail_url({"thumbnails": cands, "thumbnail": slide.get("display_url")})
                    add(best)
        except Exception:
            pass
    if urls:
        return urls

    # Next check GraphQL edge_sidecar_to_children or display_url tokens in slide order
    sidecar_pos = page_html.find("edge_sidecar_to_children")
    target_html = page_html[sidecar_pos:] if sidecar_pos != -1 else page_html
    for raw in re.findall(r'"display_url"\s*:\s*"((?:[^"\\]|\\.)+)"', target_html):
        add(_unescape_json_str(raw))
    if not urls and sidecar_pos != -1:
        for raw in re.findall(r'"display_url"\s*:\s*"((?:[^"\\]|\\.)+)"', page_html):
            add(_unescape_json_str(raw))
    return urls


def _extract_facebook_images_from_html(page_html: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for pat in (
        r'"(?:photo_image|viewer_image|preferred_thumbnail)"\s*:\s*\{[^{}]*"uri"\s*:\s*"((?:[^"\\]|\\.)+)"',
        r'"image"\s*:\s*\{\s*"uri"\s*:\s*"((?:[^"\\]|\\.)+)"',
    ):
        for raw in re.findall(pat, page_html):
            cand = _unescape_json_str(raw)
            if _is_usable_photo_url(cand, "facebook") and cand not in seen:
                seen.add(cand)
                urls.append(cand)
    return urls


def _extract_images_from_webpage(
    url: str, platform: str, cookies: str | None = None
) -> tuple[str | None, list[str]]:
    if _looks_like_direct_image_url(url):
        return None, [url]
    if not _is_http_url(url):
        return None, []

    opener = _build_http_opener(cookies)
    candidates = [url]
    if platform == "instagram":
        m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|tv)/([A-Za-z0-9_-]+)", url, re.I)
        if m:
            embed_url = f"https://www.instagram.com/p/{m.group(1)}/embed/captioned/"
            candidates = [embed_url, url]

    best_title = None
    for cand_url in candidates:
        try:
            req = urllib.request.Request(
                cand_url,
                headers={
                    "User-Agent": _IMAGE_UA,
                    "Accept": "text/html,application/xhtml+xml,image/*;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            with opener.open(req, timeout=20) as resp:
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype.startswith("image/"):
                    return None, [resp.geturl() or cand_url]
                raw = resp.read(3 * 1024 * 1024)
            page_html = raw.decode("utf-8", errors="replace")
        except Exception:
            continue

        meta_title, meta_imgs = _extract_meta_images(page_html, platform)
        if meta_title and not best_title:
            best_title = meta_title

        if platform == "instagram":
            ig_imgs = _extract_instagram_images_from_html(page_html)
            if ig_imgs:
                return best_title, ig_imgs
        elif platform == "facebook":
            fb_imgs = _extract_facebook_images_from_html(page_html)
            if fb_imgs:
                return best_title, fb_imgs

        if meta_imgs:
            return best_title, meta_imgs

    return best_title, []


def _is_valid_image_head(head: bytes, content_type: str) -> bool:
    ct = (content_type or "").lower()
    if "text/html" in ct or head.lstrip().lower().startswith((b"<!doctype", b"<html", b"<script")):
        return False
    if head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a")):
        return True
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis", b"heic", b"mif1"):
        return True
    return ct.startswith("image/")


def _detect_image_ext(head: bytes, content_type: str, img_url: str) -> str:
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    ct = (content_type or "").lower()
    if "png" in ct:
        return ".png"
    if "webp" in ct:
        return ".webp"
    if "jpeg" in ct or "jpg" in ct:
        return ".jpg"
    ext = os.path.splitext(urllib.parse.urlsplit(img_url).path)[1].lower()
    return ".jpg" if ext in (".jpg", ".jpeg") else (ext if ext in IMAGE_EXTS else ".jpg")


def _download_image_items(
    image_urls: list[str],
    title: str,
    folder: str,
    platform: str,
    cookies: str | None,
    http_headers: dict | None,
    progress_callback,
    log,
    reported_files: set[str],
) -> list[str]:
    if not image_urls:
        return []
    opener = _build_http_opener(cookies)
    base = short_name(title, "photo", max_len=55)
    total = len(image_urls)
    saved: list[str] = []
    req_headers = {"User-Agent": _IMAGE_UA, "Accept": "image/*,*/*;q=0.8"}
    if isinstance(http_headers, dict):
        if http_headers.get("Referer"):
            req_headers["Referer"] = str(http_headers["Referer"])
    elif platform == "instagram":
        req_headers["Referer"] = "https://www.instagram.com/"

    for idx, img_url in enumerate(image_urls, 1):
        if not _is_http_url(img_url):
            continue
        req = urllib.request.Request(img_url, headers=req_headers)
        tmp_path = None
        try:
            with opener.open(req, timeout=25) as resp:
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                first_chunk = resp.read(65536)
                if not first_chunk or not _is_valid_image_head(first_chunk[:32], ctype):
                    log(f"[warn] Skipped non-image response for slide {idx}")
                    continue
                ext = _detect_image_ext(first_chunk[:32], ctype, img_url)
                stem = base if total == 1 else f"{base} ({idx:02d})"
                dest_path = os.path.abspath(os.path.join(folder, stem + ext))
                fd, tmp_path = tempfile.mkstemp(prefix=".dl_img_", suffix=ext, dir=folder)
                written = 0
                try:
                    os.write(fd, first_chunk)
                    written += len(first_chunk)
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > _MAX_IMAGE_BYTES:
                            raise RuntimeError("Image exceeds 50 MB limit")
                        os.write(fd, chunk)
                finally:
                    os.close(fd)
                os.replace(tmp_path, dest_path)
                tmp_path = None
                reported_files.add(dest_path)
                saved.append(dest_path)
                fname = os.path.basename(dest_path)
                log(f"Downloaded photo ({idx}/{total}): {fname}")
                if progress_callback:
                    progress_callback({
                        "status": "downloading",
                        "percent": round(idx * 100.0 / total, 1),
                        "filename": fname,
                    })
        except Exception as exc:
            log(f"[warn] Photo {idx}/{total} failed: {exc}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    return saved


def _format_duration(seconds) -> str:
    if seconds is None:
        return ""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _build_js_runtimes() -> dict:
    runtimes = {"node": {}, "deno": {}, "bun": {}, "quickjs": {}}
    if _ANDROID_BINS.get("qjs"):
        runtimes["quickjs"] = {"path": _ANDROID_BINS["qjs"]}
    return runtimes


def _resolve_entry_url(entry: dict, fallback_platform: str) -> str:
    raw_url = (entry.get("webpage_url") or entry.get("url") or "").strip()
    vid_id = (entry.get("id") or "").strip()
    if raw_url.startswith(("http://", "https://")):
        return raw_url
    if vid_id and fallback_platform == "youtube":
        return f"https://www.youtube.com/watch?v={vid_id}"
    return raw_url


def _inspect_playlist_once(
    url: str,
    platform: str,
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
) -> dict:
    logger = _CaptureLogger(quiet=True)
    opts = {
        "extract_flat": "in_playlist",
        "noplaylist": False,
        "ignoreerrors": True,
        "ignore_no_formats_error": True,
        "quiet": True,
        "no_warnings": True,
        "logger": logger,
        "js_runtimes": _build_js_runtimes(),
    }
    if cookies:
        opts["cookiefile"] = cookies
    if cookies_from_browser:
        opts["cookiesfrombrowser"] = (cookies_from_browser, None, None, None)

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            err = logger.errors[-1] if logger.errors else "Could not inspect link. Private or invalid?"
            return {"success": False, "error": err}

        raw_entries = info.get("entries")
        if raw_entries is None:
            single_url = _resolve_entry_url(info, platform) or url
            return {
                "success": True,
                "is_playlist": False,
                "platform": platform,
                "title": info.get("title") or "Single media",
                "entries": [{
                    "index": 1,
                    "title": info.get("title") or single_url,
                    "url": single_url,
                    "duration": _format_duration(info.get("duration")),
                }],
            }

        entries = []
        for idx, entry in enumerate(raw_entries, 1):
            if not isinstance(entry, dict):
                continue
            entry_url = _resolve_entry_url(entry, platform) or _best_thumbnail_url(entry) or ""
            if not entry_url:
                continue
            entries.append({
                "index": len(entries) + 1,
                "title": entry.get("title") or f"Video {idx}",
                "url": entry_url,
                "duration": _format_duration(entry.get("duration")),
            })

        if not entries:
            err = logger.errors[-1] if logger.errors else "Playlist has no accessible videos."
            return {"success": False, "error": err}

        return {
            "success": True,
            "is_playlist": True,
            "platform": platform,
            "title": info.get("title") or "Playlist",
            "entries": entries,
        }
    except Exception as exc:
        return {"success": False, "error": _clean_error(exc) or str(exc)}


def inspect_playlist(
    url: str,
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
) -> dict:
    """
    Quickly list all videos and URLs inside a playlist using yt-dlp extract_flat.
    Tries without cookies first and falls back to cookies only if required.
    """
    url = (url or "").strip()
    if not url:
        return {"success": False, "error": "Empty URL"}

    platform = detect_platform(url)
    if platform == "unknown":
        platform = "youtube"

    if cookies is not None:
        cookies = cookies.strip().strip("\"'")
        if cookies and not os.path.exists(cookies):
            return {"success": False, "error": f"Cookies file not found: {cookies}"}
    elif not cookies_from_browser:
        cookies = get_active_cookies_path()

    res = _inspect_playlist_once(url, platform, cookies=None, cookies_from_browser=None)
    if res.get("success"):
        return res
    if cookies or cookies_from_browser:
        return _inspect_playlist_once(url, platform, cookies=cookies, cookies_from_browser=cookies_from_browser)
    return res


# ---------- main download ----------

def _finalize_download_result(
    folder: str,
    before_stats: dict,
    reported_files: set[str],
    platform: str,
    mode: str,
    title: str,
    cookies: str | None,
    cookies_from_browser: str | None,
    export_android: bool,
    logger: _CaptureLogger,
    log,
    quiet: bool,
    extra: dict | None = None,
) -> dict:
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

    log(f"Saved {len(new_files)} file(s): {', '.join(os.path.basename(f) for f in new_files)}")

    result = {
        "success": True,
        "platform": platform,
        "mode": mode,
        "folder": folder,
        "files": new_files,
        "title": title,
        "used_cookies": bool(cookies or cookies_from_browser),
    }
    if extra:
        result.update(extra)

    if export_android and is_android():
        exported, export_errors = _export_android_files(new_files, platform, log)
        if exported:
            result["exported"] = exported
            result["public_folder"] = f"Download/DinoFetch/{platform}"
        if export_errors:
            result["export_warning"] = "; ".join(export_errors)

    if not quiet:
        print("Done")
    return result


def _run_photo_download(
    url: str,
    platform: str,
    folder: str,
    cookies: str | None,
    cookies_from_browser: str | None,
    progress_callback,
    log_callback,
    quiet: bool,
    export_android: bool,
    log_prefix: str,
    effective_mode: str = "photo",
) -> dict:
    def log(msg: str) -> None:
        if log_callback:
            log_callback(f"{log_prefix}{msg}")

    os.makedirs(folder, exist_ok=True)
    before_stats = _snapshot_media(folder)
    reported_files: set[str] = set()
    logger = _CaptureLogger(quiet=quiet, log_callback=log_callback)

    auth_desc = f"browser:{cookies_from_browser}" if cookies_from_browser else ("cookies.txt" if cookies else "none")
    log(f"Target={platform} | Mode={effective_mode} | Quality=original | Auth={auth_desc}")

    title = None
    image_urls: list[str] = []
    http_headers: dict = {}

    if _looks_like_direct_image_url(url):
        base_name = os.path.splitext(os.path.basename(urllib.parse.urlsplit(url).path))[0] or "photo"
        title = urllib.parse.unquote(base_name)
        image_urls = [url]
    else:
        photo_opts = {
            "ignoreerrors": True,
            "noplaylist": False,
            "ignore_no_formats_error": True,
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "logger": logger,
            "js_runtimes": _build_js_runtimes(),
        }
        if cookies:
            photo_opts["cookiefile"] = cookies
        if cookies_from_browser:
            photo_opts["cookiesfrombrowser"] = (cookies_from_browser, None, None, None)

        log("Extracting photo / carousel metadata...")
        try:
            with yt_dlp.YoutubeDL(photo_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            if info:
                title, image_urls, http_headers = _collect_info_images(info)
        except Exception as exc:
            logger.errors.append(_clean_error(exc) or str(exc))

        if not image_urls:
            log("Trying direct/embed photo parser...")
            meta_title, fallback_imgs = _extract_images_from_webpage(url, platform, cookies=cookies)
            if fallback_imgs:
                image_urls = fallback_imgs
                if not title:
                    title = meta_title

    if not image_urls:
        err_msg = logger.errors[-1] if logger.errors else "No photo or carousel images found."
        log(f"[error] {err_msg}")
        if not quiet:
            print(f"Failed: {err_msg}")
        return {"success": False, "error": err_msg,
                "platform": platform, "mode": effective_mode, "folder": folder}

    title = title or short_name(url, "photo")
    log(f"Found {len(image_urls)} image(s): {title}")
    if not quiet:
        print(title)

    saved = _download_image_items(
        image_urls,
        title=title,
        folder=folder,
        platform=platform,
        cookies=cookies,
        http_headers=http_headers,
        progress_callback=progress_callback,
        log=log,
        reported_files=reported_files,
    )
    if not saved:
        err_msg = logger.errors[-1] if logger.errors else "Could not download image(s)."
        log(f"[error] {err_msg}")
        return {"success": False, "error": err_msg,
                "platform": platform, "mode": effective_mode, "folder": folder}

    return _finalize_download_result(
        folder, before_stats, reported_files, platform, effective_mode, title,
        cookies, cookies_from_browser, export_android, logger, log, quiet,
        extra={"photo_count": len(saved)},
    )


def _run_ytdlp_download(
    url: str,
    platform: str,
    mode: str,
    quality: str,
    folder: str,
    start: int | None,
    end: int | None,
    cookies: str | None,
    cookies_from_browser: str | None,
    progress_callback,
    log_callback,
    quiet: bool,
    export_android: bool,
    log_prefix: str,
) -> dict:
    if mode == "photo":
        return _run_photo_download(
            url, platform, folder, cookies, cookies_from_browser,
            progress_callback, log_callback, quiet, export_android, log_prefix,
            effective_mode="photo",
        )

    def log(msg: str) -> None:
        if log_callback:
            log_callback(f"{log_prefix}{msg}")

    os.makedirs(folder, exist_ok=True)
    before_stats = _snapshot_media(folder)
    reported_files: set[str] = set()
    logger = _CaptureLogger(quiet=quiet, log_callback=log_callback)

    norm_quality = normalize_quality(mode, quality)
    q_label = (
        "max"
        if (mode == "video" and norm_quality == "best")
        else (f"{norm_quality}p" if mode == "video" else f"{norm_quality}kbps")
    )
    auth_desc = f"browser:{cookies_from_browser}" if cookies_from_browser else ("cookies.txt" if cookies else "none")
    log(
        f"Target={platform} | Mode={mode} | Quality={q_label} | "
        f"FFmpeg={'yes' if FFMPEG_EXE else 'no (fallback)'} | Auth={auth_desc}"
    )

    if mode == "audio":
        outtmpl = os.path.join(folder, "%(playlist_index)03d - %(title)s.%(ext)s")
        if FFMPEG_EXE:
            postprocessors = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                 "preferredquality": norm_quality},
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
        else:
            postprocessors = []
        ydl_format = _video_format_selector(norm_quality, bool(FFMPEG_EXE))
        post_args = {}
        write_thumb = False

    is_playlist_req = (
        start is not None
        or end is not None
        or "/playlist" in url.lower()
    )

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
        "js_runtimes": _build_js_runtimes(),
        "postprocessor_args": post_args,
        "progress_hooks": [make_progress_hook(
            progress_callback, reported_files, log_callback=log_callback, prefix=log_prefix
        )],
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

    photo_count = 0
    try:
        log("Extracting stream metadata...")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if info is None:
                err_msg = logger.errors[-1] if logger.errors else "Could not fetch info. Private or login-required?"
                if mode == "video" and (_is_no_video_error(err_msg) or _looks_like_direct_image_url(url)):
                    return _run_photo_download(
                        url, platform, folder, cookies, cookies_from_browser,
                        progress_callback, log_callback, quiet, export_android, log_prefix,
                        effective_mode="photo",
                    )
                if not quiet:
                    print(f"Failed: {err_msg}")
                return {"success": False, "error": err_msg,
                        "platform": platform, "mode": mode, "folder": folder}
            title = info.get("title", url) or url
            log(f"Found: {title}")
            if not quiet:
                print(title)
            if info.get("_type") == "playlist":
                raw_entries = info.get("entries")
                if mode == "video" and isinstance(raw_entries, list) and raw_entries:
                    photo_urls = []
                    video_entries = []
                    for entry in raw_entries:
                        if not isinstance(entry, dict):
                            continue
                        is_photo_slide = (
                            not entry.get("formats")
                            and not entry.get("url")
                            and not entry.get("_type")
                            and _best_thumbnail_url(entry)
                        )
                        if is_photo_slide:
                            photo_urls.append(_best_thumbnail_url(entry))
                        else:
                            video_entries.append(entry)
                    if photo_urls:
                        saved_imgs = _download_image_items(
                            photo_urls,
                            title=title,
                            folder=folder,
                            platform=platform,
                            cookies=cookies,
                            http_headers=info.get("http_headers"),
                            progress_callback=progress_callback,
                            log=log,
                            reported_files=reported_files,
                        )
                        photo_count = len(saved_imgs)
                    if video_entries:
                        info["entries"] = video_entries
                        ydl.process_ie_result(info, download=True)
                else:
                    ydl.process_ie_result(info, download=True)
            else:
                base = short_name(title, info.get("id", ""))
                safe_base = base.replace("%", "%%")
                ydl.params["outtmpl"] = {"default": os.path.join(folder, safe_base + ".%(ext)s")}
                ydl.process_ie_result(info, download=True)

        extra = {"photo_count": photo_count} if photo_count else None
        return _finalize_download_result(
            folder, before_stats, reported_files, platform, mode, title,
            cookies, cookies_from_browser, export_android, logger, log, quiet, extra=extra,
        )
    except Exception as e:
        msg = _clean_error(e) or (logger.errors[-1] if logger.errors else str(e))
        if mode == "video" and (_is_no_video_error(msg) or _looks_like_direct_image_url(url)):
            log("No video stream detected — downloading photos/carousel instead...")
            return _run_photo_download(
                url, platform, folder, cookies, cookies_from_browser,
                progress_callback, log_callback, quiet, export_android, log_prefix,
                effective_mode="photo",
            )
        log(f"[error] {msg}")
        if not quiet:
            print(f"Failed: {msg}")
        return {"success": False, "error": msg, "platform": platform,
                "mode": mode, "folder": folder}


def download(url: str, platform: str | None = None, mode: str = "audio",
             quality: str | None = None, output_base: str | None = None,
             start: int | None = None, end: int | None = None,
             cookies: str | None = None, cookies_from_browser: str | None = None,
             progress_callback=None, log_callback=None,
             quiet: bool = False, export_android: bool = True,
             log_prefix: str = "", try_cookieless_first: bool = True) -> dict:
    """
    Download url as audio(mp3/m4a), video(mp4), or photo(jpg/png/webp carousel/single).
    By default tries without cookies first and only uses cookies as fallback on failure
    to minimize account ban risk.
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
    if mode not in ("audio", "video", "photo"):
        mode = "audio"

    folder = get_output_folder(platform, output_base)

    cookies_disabled = False
    if cookies is not None:
        cookies = cookies.strip().strip("\"'")
        if cookies == "":
            cookies_disabled = True
            cookies = None
        elif not os.path.exists(cookies):
            return {
                "success": False,
                "error": f"Cookies file not found: {cookies}",
                "platform": platform,
                "mode": mode,
                "folder": folder,
            }

    quality = normalize_quality(mode, quality)

    fallback_cookie = None if cookies_disabled else (cookies or get_active_cookies_path())
    fallback_browser = None if cookies_disabled else cookies_from_browser

    _enter_wakelock()
    try:
        if try_cookieless_first:
            res = _run_ytdlp_download(
                url, platform, mode, quality, folder, start, end,
                None, None,
                progress_callback, log_callback, quiet, export_android, log_prefix,
            )
            if res.get("success") or not (fallback_cookie or fallback_browser):
                return res
            if log_callback:
                auth_kind = f"browser:{fallback_browser}" if fallback_browser else "cookies.txt"
                log_callback(f"{log_prefix}[retry] Cookieless failed; retrying with {auth_kind}...")

        return _run_ytdlp_download(
            url, platform, mode, quality, folder, start, end,
            fallback_cookie, fallback_browser,
            progress_callback, log_callback, quiet, export_android, log_prefix,
        )
    finally:
        _exit_wakelock()


def download_batch_zip(
    items: list[dict],
    playlist_title: str = "playlist",
    platform: str = "auto",
    mode: str = "video",
    quality: str | None = None,
    output_base: str | None = None,
    cookies: str | None = None,
    cookies_from_browser: str | None = None,
    delay_range: tuple[float, float] = (5.0, 8.0),
    progress_callback=None,
    log_callback=None,
) -> dict:
    """
    Two-pass playlist downloader -> ZIP:
      Pass 1: Download all items WITHOUT cookies.
      Pass 2: Only for items skipped/failed in Pass 1, retry at the end WITH cookies.
    """
    if not items:
        return {"success": False, "error": "No playlist videos selected"}

    first_url = str(items[0].get("url") or "").strip()
    plat = (platform or "auto").lower()
    if plat == "auto":
        plat = detect_platform(first_url)
        if plat == "unknown":
            plat = "youtube"

    folder = get_output_folder(plat, output_base)
    batch_dir = os.path.join(folder, f".batch_{uuid.uuid4().hex[:8]}")
    os.makedirs(batch_dir, exist_ok=True)

    cookies_disabled = False
    if cookies is not None:
        cookies = cookies.strip().strip("\"'")
        if cookies == "":
            cookies_disabled = True
            cookies = None
        elif not os.path.exists(cookies):
            return {"success": False, "error": f"Cookies file not found: {cookies}",
                    "platform": plat, "mode": mode, "folder": folder}

    auth_cookie = None if cookies_disabled else (cookies or get_active_cookies_path())
    auth_browser = None if cookies_disabled else cookies_from_browser

    def log(msg: str) -> None:
        if log_callback:
            log_callback(msg)

    def _sleep_polite(prefix: str) -> None:
        if delay_range and delay_range[1] > 0:
            lo = max(0.0, float(delay_range[0]))
            hi = max(lo, float(delay_range[1]))
            wait_s = random.uniform(lo, hi)
            if wait_s > 0:
                log(f"{prefix}Waiting {wait_s:.1f}s before next video to avoid bot checks...")
                time.sleep(wait_s)

    total = len(items)
    collected_entries: list[tuple[int, str, str]] = []
    skipped_items: list[tuple[int, str, str, str]] = []
    failed_items: list[str] = []
    cookie_recovered = 0
    _enter_wakelock()

    try:
        log(f"Pass 1/2: Downloading {total} item(s) without cookies...")
        for idx, item in enumerate(items, 1):
            item_url = str(item.get("url") or "").strip()
            item_title = str(item.get("title") or item_url).strip()
            if not item_url:
                continue

            prefix = f"[{idx}/{total}] "
            if idx > 1:
                _sleep_polite(prefix)

            log(f"{prefix}Preparing: {item_title}")

            def item_cb(ev, idx=idx, item_title=item_title):
                if not progress_callback:
                    return
                sub_pct = ev.get("percent")
                if sub_pct is None:
                    sub_pct = 100.0 if ev.get("status") == "processing" else 0.0
                overall = ((idx - 1) + max(0.0, min(100.0, float(sub_pct))) / 100.0) / total * 100.0
                progress_callback({
                    "status": ev.get("status", "downloading"),
                    "percent": round(overall, 1),
                    "filename": f"[{idx}/{total}] {ev.get('filename') or item_title}",
                })

            item_stage = os.path.join(batch_dir, f"item_{idx:03d}")
            res = download(
                item_url,
                platform=plat,
                mode=mode,
                quality=quality,
                output_base=item_stage,
                cookies="",
                cookies_from_browser=None,
                progress_callback=item_cb,
                log_callback=log_callback,
                quiet=True,
                export_android=False,
                log_prefix=prefix,
                try_cookieless_first=True,
            )
            if res.get("success") and res.get("files"):
                for fp in res["files"]:
                    arc_name = f"{idx:03d} - {os.path.basename(fp)}"
                    collected_entries.append((idx, fp, arc_name))
            else:
                err = res.get("error") or "download failed"
                skipped_items.append((idx, item_url, item_title, err))
                log(f"{prefix}[skipped] {err}")

        if skipped_items:
            if auth_cookie or auth_browser:
                retry_total = len(skipped_items)
                auth_kind = f"browser:{auth_browser}" if auth_browser else "cookies.txt"
                log(f"Pass 2/2: Retrying {retry_total} skipped video(s) using {auth_kind}...")
                for r_idx, (orig_idx, item_url, item_title, _prev_err) in enumerate(skipped_items, 1):
                    r_prefix = f"[retry {r_idx}/{retry_total} #{orig_idx}] "
                    _sleep_polite(r_prefix)
                    log(f"{r_prefix}Retrying with cookies: {item_title}")

                    def retry_cb(ev, r_idx=r_idx, retry_total=retry_total, item_title=item_title):
                        if not progress_callback:
                            return
                        sub_pct = ev.get("percent")
                        if sub_pct is None:
                            sub_pct = 100.0 if ev.get("status") == "processing" else 0.0
                        overall = ((r_idx - 1) + max(0.0, min(100.0, float(sub_pct))) / 100.0) / retry_total * 100.0
                        progress_callback({
                            "status": ev.get("status", "downloading"),
                            "percent": round(overall, 1),
                            "filename": f"[cookie {r_idx}/{retry_total}] {ev.get('filename') or item_title}",
                        })

                    retry_stage = os.path.join(batch_dir, f"retry_{orig_idx:03d}")
                    res = download(
                        item_url,
                        platform=plat,
                        mode=mode,
                        quality=quality,
                        output_base=retry_stage,
                        cookies=auth_cookie,
                        cookies_from_browser=auth_browser,
                        progress_callback=retry_cb,
                        log_callback=log_callback,
                        quiet=True,
                        export_android=False,
                        log_prefix=r_prefix,
                        try_cookieless_first=False,
                    )
                    if res.get("success") and res.get("files"):
                        cookie_recovered += 1
                        for fp in res["files"]:
                            arc_name = f"{orig_idx:03d} - {os.path.basename(fp)}"
                            collected_entries.append((orig_idx, fp, arc_name))
                    else:
                        err = res.get("error") or "retry failed"
                        failed_items.append(f"{item_title}: {err}")
                        log(f"{r_prefix}[fail] {err}")
            else:
                for _orig_idx, _u, item_title, err in skipped_items:
                    failed_items.append(f"{item_title}: {err}")
                log(
                    f"[warn] {len(skipped_items)} video(s) skipped — add cookies.txt in "
                    "[1C] AUTH / COOKIES to retry skipped items at the end."
                )

        if not collected_entries:
            err_msg = failed_items[0] if failed_items else "No playlist files could be downloaded."
            return {"success": False, "error": err_msg, "platform": plat, "mode": mode, "folder": folder}

        collected_entries.sort(key=lambda row: row[0])
        zip_base = short_name(playlist_title, "playlist", max_len=50)
        zip_name = f"{zip_base}.zip"
        zip_path = os.path.join(folder, zip_name)
        if os.path.exists(zip_path):
            zip_path = os.path.join(folder, f"{zip_base}_{uuid.uuid4().hex[:4]}.zip")

        log(f"Creating ZIP archive ({len(collected_entries)} file(s)): {os.path.basename(zip_path)}")
        if progress_callback:
            progress_callback({"status": "processing", "percent": 99, "filename": os.path.basename(zip_path)})

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for _orig_idx, src_fp, arc_name in collected_entries:
                zf.write(src_fp, arcname=arc_name)

        result = {
            "success": True,
            "platform": plat,
            "mode": mode,
            "folder": folder,
            "files": [zip_path],
            "zip_file": zip_path,
            "title": playlist_title,
            "downloaded_count": len(collected_entries),
            "cookie_recovered_count": cookie_recovered,
            "failed_items": failed_items,
        }

        if is_android():
            exported, export_errors = _export_android_files([zip_path], plat, log)
            if exported:
                result["exported"] = exported
                result["public_folder"] = f"Download/DinoFetch/{plat}"
            if export_errors:
                result["export_warning"] = "; ".join(export_errors)

        log(f"ZIP ready: {os.path.basename(zip_path)} (cookie retries succeeded: {cookie_recovered})")
        return result
    finally:
        shutil.rmtree(batch_dir, ignore_errors=True)
        _exit_wakelock()


def list_downloads():
    """Return {platform: [files]} sorted oldest->newest for web/desktop/Android."""
    history_by_plat: dict[str, dict[str, dict]] = {p: {} for p in PLATFORM_FOLDERS}
    for entry in _read_history():
        plat = entry.get("platform")
        name = entry.get("name")
        if plat in history_by_plat and name:
            history_by_plat[plat][name] = {
                "name": name,
                "size": int(entry.get("size") or 0),
                "size_mb": float(entry.get("size_mb") or 0.0),
                "exported": bool(entry.get("exported", True)),
                "location": entry.get("location") or f"Download/DinoFetch/{plat}/{name}",
                "uri": entry.get("uri") or "",
                "path": entry.get("path") or "",
                "mime": entry.get("mime") or "",
                "_ts": float(entry.get("ts") or 0.0),
            }

    android_now = is_android()
    result = {}
    for plat, folder in PLATFORM_FOLDERS.items():
        merged: dict[str, tuple[float, dict]] = {}
        for name, h_item in history_by_plat.get(plat, {}).items():
            ts = h_item.pop("_ts", 0.0)
            merged[name] = (ts, h_item)

        if os.path.exists(folder):
            for f in os.listdir(folder):
                fp = os.path.join(folder, f)
                if os.path.isfile(fp) and f.lower().endswith(MEDIA_EXTS):
                    st = os.stat(fp)
                    existing = merged.get(f)
                    item = {
                        "name": f,
                        "size": st.st_size,
                        "size_mb": round(st.st_size / 1024 / 1024, 2),
                        "exported": bool(existing[1].get("exported")) if existing else (not android_now),
                    }
                    if existing:
                        for k in ("location", "uri", "path", "mime"):
                            if existing[1].get(k):
                                item[k] = existing[1][k]
                    merged[f] = (st.st_mtime, item)

        ordered = sorted(merged.values(), key=lambda row: (row[0], row[1]["name"]))
        result[plat] = [row[1] for row in ordered]
    return result
