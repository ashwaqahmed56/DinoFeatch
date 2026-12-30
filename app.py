"""
DinoFetch — Flask web server for phone browser (WiFi LAN) and Android WebView APK.

Run from source : python app.py
"""
import json
import os
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser

from flask import Flask, abort, jsonify, render_template, request, send_from_directory

from media_downloader import (
    ANDROID_DIAGNOSTICS,
    BASE_DIR,
    FFMPEG_EXE,
    PLATFORM_FOLDERS,
    clear_cookies,
    detect_platform,
    download,
    download_batch_zip,
    export_and_record_android_file,
    find_history_entry,
    get_cookies_status,
    inspect_playlist,
    is_android,
    list_downloads,
    normalize_quality,
    remove_download_item,
    save_cookies_text,
)

APP_NAME = "DinoFetch"
VERSION = "2.0.1"
PREFERRED_PORT = 5000
MAX_FINISHED_JOBS = 100
MAX_JOB_LOGS = 300
ALLOWED_DESKTOP_BROWSERS = ("firefox", "edge", "chrome", "brave", "opera", "vivaldi")
ALLOWED_THEMES = ("tanjiro", "zenitsu", "nezuko", "inosuke")
GITHUB_RELEASE_URL = "https://github.com/ashwaqahmed56/DinoFeatch/releases/latest"
GITHUB_VERSION_JSON_URL = "https://github.com/ashwaqahmed56/DinoFeatch/releases/latest/download/apk-version.json"
GITHUB_APK_FALLBACK_URL = "https://github.com/ashwaqahmed56/DinoFeatch/releases/latest/download/DinoFetch-Android-arm64.apk"
GITHUB_RELEASE_API = "https://api.github.com/repos/ashwaqahmed56/DinoFeatch/releases/latest"


def _find_web_root() -> str:
    """
    Folder holding templates/ + static/. PyInstaller unpacks them to a temp dir,
    an Android build runs from the app's private dir — check the known roots
    instead of assuming one layout.
    """
    candidates = [
        getattr(sys, "_MEIPASS", None),
        os.environ.get("ANDROID_ARGUMENT"),
        os.path.dirname(os.path.abspath(__file__)),
        os.getcwd(),
    ]
    fallback = os.path.dirname(os.path.abspath(__file__))
    for base in candidates:
        if base and os.path.isfile(os.path.join(base, "templates", "index.html")):
            return base
    return fallback


WEB_ROOT = _find_web_root()


def _load_build_info() -> dict:
    path = os.path.join(WEB_ROOT, "build_info.json")
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"version": VERSION, "version_code": 0}


BUILD_INFO = _load_build_info()

app = Flask(
    __name__,
    template_folder=os.path.join(WEB_ROOT, "templates"),
    static_folder=os.path.join(WEB_ROOT, "static"),
)

jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()


def _prune_jobs_locked() -> None:
    finished = [jid for jid, j in jobs.items() if j.get("status") in ("done", "error")]
    excess = len(finished) - MAX_FINISHED_JOBS
    if excess > 0:
        for jid in finished[:excess]:
            jobs.pop(jid, None)


def _append_log(job_id: str, message: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    line = f"[{stamp}] {message}"
    with jobs_lock:
        j = jobs.get(job_id)
        if not j:
            return
        logs = j.setdefault("logs", [])
        logs.append(line)
        if len(logs) > MAX_JOB_LOGS:
            del logs[: len(logs) - MAX_JOB_LOGS]


def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def pick_port(start: int = PREFERRED_PORT) -> int:
    """First free TCP port at or after `start`."""
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return start


FALLBACK_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>dinofetch://v2.0.1</title>
<style>:root{--bg:#04060c;--panel:#0a0f1a;--line:#1b2740;--grn:#00ff88;--cyn:#00e5ff;
--txt:#c9d6e8;--dim:#5b6b87;--red:#ff3355}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--txt);font-family:Consolas,Menlo,monospace;padding:16px;
min-height:100vh;font-size:14px}
.sec{border:1px solid var(--line);background:rgba(10,15,26,.92);border-radius:10px;padding:14px}
.lbl{display:block;font-size:12px;color:var(--dim);margin:12px 0 6px}
.lbl::before{content:'> ';color:var(--grn)}
.in{background:#02040a;border:1px solid var(--line);color:#fff;border-radius:8px;width:100%;
padding:13px 12px;font-family:inherit;font-size:13px;outline:none}
.in:focus{border-color:var(--grn)}
.seg{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
.seg button{font-family:inherit;background:#02040a;color:var(--dim);border:1px solid var(--line);
border-radius:8px;padding:11px;font-weight:bold;cursor:pointer}
.seg button.on{color:#04120a;background:var(--grn);border-color:var(--grn)}
.exec{margin-top:14px;width:100%;font-family:inherit;font-size:15px;font-weight:bold;cursor:pointer;
color:#04120a;background:linear-gradient(90deg,var(--grn),var(--cyn));border:0;border-radius:8px;
padding:14px}
.exec:disabled{opacity:.5;cursor:wait}
.pok{color:var(--grn);font-weight:bold}.perr{color:var(--red);font-weight:bold}
</style></head><body><div class="sec">
<div><span style="color:var(--grn)">root@dinofetch:~$</span> <b>./dinofetch</b></div>
<form id="f">
<label class="lbl">paste_url</label><input id="url" class="in" placeholder="https://...">
<label class="lbl">mode</label>
<div class="seg"><button id="bV" class="on" type="button">--mode=video</button>
<button id="bA" type="button">--mode=audio</button></div>
<button class="exec" id="go">$ execute --download</button>
</form>
<p id="out" style="margin-top:12px;font-size:12px"></p>
</div>
<script>
let mode='video',bV=document.getElementById('bV'),bA=document.getElementById('bA'),
    go=document.getElementById('go'),out=document.getElementById('out');
bV.onclick=()=>{mode='video';bV.classList.add('on');bA.classList.remove('on')};
bA.onclick=()=>{mode='audio';bA.classList.add('on');bV.classList.remove('on')};
function setOut(cls,text){out.textContent='';const s=document.createElement('span');
  if(cls)s.className=cls;s.textContent=text;out.appendChild(s);}
document.getElementById('f').onsubmit=async e=>{
  e.preventDefault();
  const url=document.getElementById('url').value.trim();
  if(!url){setOut('perr','ERR: empty_url');return}
  go.disabled=true;setOut('','> fetching...');
  try{
    const r=await fetch('/api/download',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({url,mode,platform:'auto'})});
    const d=await r.json();
    if(!r.ok||d.error){setOut('perr','ERR: '+(d.error||r.status));go.disabled=false;return}
    const t=setInterval(async()=>{
      try{
        const sr=await fetch('/api/status/'+d.job_id);
        const s=await sr.json();
        if(!sr.ok){clearInterval(t);go.disabled=false;setOut('perr','[FAIL] '+(s.error||sr.status));return}
        setOut('', '> '+s.status+' '+(s.filename||''));
        if(s.status==='done'){clearInterval(t);go.disabled=false;setOut('pok','[OK] done')}
        if(s.status==='error'){clearInterval(t);go.disabled=false;
          setOut('perr','[FAIL] '+((s.result&&s.result.error)||'error'))}
      }catch(err){clearInterval(t);go.disabled=false;setOut('perr','[FAIL] '+err.message)}
    },1500);
  }catch(err){go.disabled=false;setOut('perr','ERR: '+err.message)}
};
</script></body></html>"""


@app.route("/")
def index():
    try:
        return render_template("index.html")
    except Exception:
        return FALLBACK_PAGE


@app.route("/sw.js")
def service_worker():
    resp = send_from_directory(app.static_folder, "sw.js")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/api/health")
def api_health():
    return jsonify({"ok": True, "version": VERSION})


def _ssl_context() -> ssl.SSLContext:
    """Build an SSL context backed by certifi so HTTPS succeeds on Android."""
    try:
        import certifi

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile):
            return ssl.create_default_context(cafile=cafile)
    except Exception:
        pass
    return ssl.create_default_context()


def _parse_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _version_tuple(raw) -> tuple[int, ...]:
    parts = []
    for chunk in str(raw or "").lstrip("v").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts) or (0,)


def _is_trusted_github_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(url or "").strip())
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host == "github.com" or host.endswith(".github.com") or host.endswith(".githubusercontent.com")
    )


def _fetch_remote_release_info() -> dict:
    ctx = _ssl_context()
    headers = {"Accept": "application/json", "Cache-Control": "no-cache", "User-Agent": "DinoFetch/2.0.1"}
    try:
        req = urllib.request.Request(GITHUB_VERSION_JSON_URL, headers=headers)
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        size_bytes = _parse_int(meta.get("size"), 0)
        return {
            "tag": f"v{meta.get('version') or VERSION}",
            "version": str(meta.get("version") or VERSION),
            "remote_code": _parse_int(meta.get("version_code"), 0),
            "name": meta.get("apk_name") or "DinoFetch-Android-arm64.apk",
            "size_mb": round(size_bytes / 1024 / 1024, 2) if size_bytes else 0.0,
            "updated_at": meta.get("updated_at") or "",
            "sha": meta.get("sha") or "",
            "download_url": meta.get("download_url") or GITHUB_APK_FALLBACK_URL,
            "release_url": GITHUB_RELEASE_URL,
        }
    except Exception:
        pass

    api_headers = {"Accept": "application/vnd.github+json", "User-Agent": "DinoFetch/2.0.1"}
    req = urllib.request.Request(GITHUB_RELEASE_API, headers=api_headers)
    with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    assets = data.get("assets") or []
    apk_asset = next((a for a in assets if str(a.get("name", "")).endswith(".apk")), None)
    if not apk_asset:
        raise RuntimeError("No APK asset found in latest release")
    return {
        "tag": data.get("tag_name", "v2.0.1"),
        "version": str(data.get("tag_name", "v2.0.1")).lstrip("v") or VERSION,
        "remote_code": 0,
        "name": apk_asset.get("name"),
        "size_mb": round((apk_asset.get("size") or 0) / 1024 / 1024, 2),
        "updated_at": apk_asset.get("updated_at") or "",
        "sha": "",
        "download_url": apk_asset.get("browser_download_url"),
        "release_url": data.get("html_url") or GITHUB_RELEASE_URL,
    }


def _theme_file_path() -> str:
    return os.path.join(BASE_DIR, ".dinofetch_theme")


def _get_saved_theme() -> str:
    if is_android():
        try:
            import android_storage

            val = android_storage.load_theme_pref("")
            if val in ALLOWED_THEMES:
                return val
        except Exception:
            pass
    try:
        with open(_theme_file_path(), "r", encoding="utf-8") as fh:
            val = fh.read().strip().lower()
            if val in ALLOWED_THEMES:
                return val
    except Exception:
        pass
    return "tanjiro"


def _save_theme(theme: str) -> str:
    clean = (theme or "").strip().lower()
    if clean not in ALLOWED_THEMES:
        clean = "tanjiro"
    try:
        os.makedirs(BASE_DIR, exist_ok=True)
        with open(_theme_file_path(), "w", encoding="utf-8") as fh:
            fh.write(clean)
    except Exception:
        pass
    if is_android():
        try:
            import android_storage

            android_storage.save_theme_pref(clean)
        except Exception:
            pass
    return clean


@app.route("/api/info")
def api_info():
    android = is_android()
    return jsonify({
        "app": APP_NAME,
        "version": VERSION,
        "version_code": _parse_int(BUILD_INFO.get("version_code"), 0),
        "android": android,
        "ffmpeg": bool(FFMPEG_EXE),
        "save_location": "Download/DinoFetch" if android else BASE_DIR,
        "diagnostics": list(ANDROID_DIAGNOSTICS),
        "theme": _get_saved_theme(),
    })


@app.route("/api/theme", methods=["GET", "POST"])
def api_theme():
    if request.method == "GET":
        return jsonify({"ok": True, "theme": _get_saved_theme()})
    data = request.get_json(silent=True) or {}
    raw = str(data.get("theme") or "").strip().lower()
    if raw not in ALLOWED_THEMES:
        return jsonify({"ok": False, "error": "Invalid theme"}), 400
    saved = _save_theme(raw)
    return jsonify({"ok": True, "theme": saved})


@app.route("/api/check-update")
def api_check_update():
    try:
        info = _fetch_remote_release_info()
        local_ver = str(BUILD_INFO.get("version") or VERSION)
        remote_ver = str(info.get("version") or VERSION)
        local_code = _parse_int(BUILD_INFO.get("version_code"), 0)
        remote_code = _parse_int(info.get("remote_code"), 0)
        if local_code > 0 and remote_code > 0:
            update_available = (remote_code > local_code) or (_version_tuple(remote_ver) > _version_tuple(local_ver))
        elif is_android() and local_code == 0 and remote_code > 0:
            update_available = True
        else:
            update_available = _version_tuple(remote_ver) > _version_tuple(local_ver)
        msg = (
            f"Update available: v{remote_ver}"
            if update_available
            else f"Latest version — up to date (v{local_ver})"
        )
        return jsonify({
            "ok": True,
            **info,
            "local_version": local_ver,
            "local_code": local_code,
            "update_available": update_available,
            "message": msg,
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502


@app.route("/api/update/download", methods=["POST"])
def api_update_download():
    data = request.get_json(force=True, silent=True) or {}
    requested_url = str(data.get("download_url") or "").strip() if isinstance(data, dict) else ""
    if requested_url and not _is_trusted_github_url(requested_url):
        return jsonify({"ok": False, "error": "Untrusted update download URL"}), 400

    job_id = uuid.uuid4().hex[:8]
    with jobs_lock:
        _prune_jobs_locked()
        jobs[job_id] = {
            "status": "starting",
            "progress": 0,
            "platform": "update",
            "mode": "apk",
            "filename": "DinoFetch-Android-arm64.apk",
            "logs": [],
            "result": None,
        }

    def worker():
        tmp_apk = None
        try:
            download_url = requested_url
            apk_name = "DinoFetch-Android-arm64.apk"
            if not download_url:
                info = _fetch_remote_release_info()
                download_url = str(info.get("download_url") or "")
                apk_name = str(info.get("name") or apk_name)

            if not _is_trusted_github_url(download_url):
                raise RuntimeError("Invalid GitHub APK URL")

            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["status"] = "downloading"
                    jobs[job_id]["filename"] = apk_name
            _append_log(job_id, f"Downloading update: {apk_name}")

            req = urllib.request.Request(
                download_url,
                headers={"User-Agent": "DinoFetch/2.0.1", "Accept-Encoding": "identity"},
            )
            ctx = _ssl_context()
            with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
                total = _parse_int(resp.headers.get("Content-Length"), 0)
                if is_android():
                    fd, tmp_apk = tempfile.mkstemp(prefix="dinofetch_update_", suffix=".apk")
                    os.close(fd)
                    dest_path = tmp_apk
                else:
                    os.makedirs(BASE_DIR, exist_ok=True)
                    dest_path = os.path.join(BASE_DIR, os.path.basename(apk_name))

                downloaded = 0
                t_start = time.monotonic()
                last_ui_update = 0.0
                last_bucket = -1
                with open(dest_path, "wb") as out_fh:
                    while True:
                        chunk = resp.read(524288)
                        if not chunk:
                            break
                        out_fh.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        if (now - last_ui_update) >= 0.2 or (total > 0 and downloaded >= total):
                            last_ui_update = now
                            elapsed = max(0.05, now - t_start)
                            speed_mbps = (downloaded / 1048576) / elapsed
                            dl_mb = downloaded / 1048576
                            if total > 0:
                                tot_mb = total / 1048576
                                pct = round(min(99.0, downloaded * 100.0 / total), 1)
                                detail = f"{dl_mb:.1f} / {tot_mb:.1f} MB · {speed_mbps:.1f} MB/s"
                                bucket = int(pct // 25) * 25
                                if bucket > last_bucket and bucket in (25, 50, 75):
                                    last_bucket = bucket
                                    _append_log(job_id, f"Update progress: {bucket}% ({detail})")
                            else:
                                pct = 0
                                detail = f"{dl_mb:.1f} MB · {speed_mbps:.1f} MB/s"
                            with jobs_lock:
                                if job_id in jobs:
                                    jobs[job_id]["progress"] = pct
                                    jobs[job_id]["filename"] = detail

            result = {
                "success": True,
                "name": os.path.basename(dest_path),
                "size": downloaded,
                "size_mb": round(downloaded / 1024 / 1024, 2),
            }
            if is_android():
                from android_storage import export_to_public_downloads, launch_apk_installer

                with jobs_lock:
                    if job_id in jobs:
                        jobs[job_id]["status"] = "processing"
                        jobs[job_id]["progress"] = 99.0
                        jobs[job_id]["filename"] = "Saving APK to Downloads..."
                _append_log(job_id, "Saving APK to Downloads...")
                exp = export_to_public_downloads(dest_path, subdir="")
                if not exp.get("exported"):
                    raise RuntimeError(exp.get("error") or "Failed to save APK to Downloads")
                result["exported"] = True
                result["location"] = exp.get("location")
                result["install_uri"] = exp.get("uri") or ""
                _append_log(job_id, f"Saved update to {exp.get('location')}")
                launch_res = launch_apk_installer(exp.get("uri"))
                result["launch"] = launch_res
                if launch_res.get("launched"):
                    _append_log(job_id, "Opened Android package installer")
                elif launch_res.get("needs_permission"):
                    _append_log(job_id, "Enable 'Install unknown apps' for DinoFetch, then tap Install")
            else:
                result["file"] = dest_path
                _append_log(job_id, f"Downloaded update to {dest_path}")

            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["progress"] = 100
                    jobs[job_id]["status"] = "done"
                    jobs[job_id]["result"] = result
        except Exception as exc:
            _append_log(job_id, f"[error] Update failed: {exc}")
            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["status"] = "error"
                    jobs[job_id]["result"] = {"success": False, "error": str(exc)}
        finally:
            if tmp_apk and os.path.isfile(tmp_apk):
                try:
                    os.remove(tmp_apk)
                except OSError:
                    pass

    threading.Thread(target=worker, daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/update/install", methods=["POST"])
def api_update_install():
    if not is_android():
        return jsonify({"launched": False, "error": "APK installer is Android-only"}), 400
    data = request.get_json(force=True, silent=True) or {}
    uri_str = str(data.get("uri") or "").strip() if isinstance(data, dict) else ""
    try:
        from android_storage import launch_apk_installer

        res = launch_apk_installer(uri_str or None)
        return jsonify(res), (200 if (res.get("launched") or res.get("needs_permission")) else 400)
    except Exception as exc:
        return jsonify({"launched": False, "error": str(exc)}), 500


def _resolve_desktop_browser(raw_browser) -> str | None:
    if is_android():
        return None
    b = str(raw_browser or "").strip().lower()
    return b if b in ALLOWED_DESKTOP_BROWSERS else None


@app.route("/api/cookies", methods=["GET", "POST", "DELETE"])
def api_cookies():
    if request.method == "GET":
        st = get_cookies_status()
        st["desktop_browsers"] = [] if is_android() else list(ALLOWED_DESKTOP_BROWSERS)
        return jsonify(st)
    if request.method == "DELETE":
        return jsonify(clear_cookies())

    raw_text = None
    if "file" in request.files:
        f = request.files["file"]
        raw_text = f.read(2 * 1024 * 1024 + 1).decode("utf-8", errors="replace")
        if len(raw_text) > 2 * 1024 * 1024:
            return jsonify({"ok": False, "error": "cookies.txt exceeds 2 MB limit"}), 400
    else:
        data = request.get_json(force=True, silent=True)
        if isinstance(data, dict):
            raw_text = str(data.get("content") or "")

    if raw_text is None:
        return jsonify({"ok": False, "error": "Provide a cookies.txt file or paste cookies text"}), 400

    try:
        saved = save_cookies_text(raw_text)
        return jsonify({"ok": True, "configured": True, **saved})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/cookies/pick", methods=["POST"])
def api_cookies_pick():
    if not is_android():
        return jsonify({"ok": False, "error": "Native document picker is Android-only"}), 400
    try:
        from android_storage import pick_cookies_file_via_picker

        picked = pick_cookies_file_via_picker()
        if not picked.get("picked") and picked.get("error") == "Android activity not ready":
            req = urllib.request.Request("http://127.0.0.1:5001/pick-cookies", data=b"", method="POST")
            with urllib.request.urlopen(req, timeout=130) as resp:
                picked = json.loads(resp.read().decode("utf-8"))

        if not picked.get("picked"):
            return jsonify({"ok": False, "error": picked.get("error") or "No file picked"}), 400
        saved = save_cookies_text(picked["content"])
        return jsonify({"ok": True, "configured": True, **saved})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/playlist", methods=["POST"])
def api_playlist():
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body"}), 400
    url = str(data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Paste a link first"}), 400
    browser = _resolve_desktop_browser(data.get("browser"))
    res = inspect_playlist(url, cookies_from_browser=browser)
    return jsonify(res), (200 if res.get("success") else 400)


@app.route("/api/download", methods=["POST"])
def api_download():
    data = request.get_json(force=True, silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON request body"}), 400

    items = data.get("items")
    url = str(data.get("url") or "").strip()
    platform = str(data.get("platform") or "auto").strip().lower()
    mode = str(data.get("mode") or "video").strip().lower()
    if mode not in ("audio", "video", "photo"):
        mode = "video"
    quality = normalize_quality(mode, data.get("quality"))
    playlist_title = str(data.get("playlist_title") or "playlist").strip()
    browser = _resolve_desktop_browser(data.get("browser"))

    is_batch = isinstance(items, list) and len(items) > 0
    if not is_batch and not url:
        return jsonify({"error": "Paste a link first"}), 400

    sample_url = str(items[0].get("url") or "") if is_batch and isinstance(items[0], dict) else url
    if platform == "auto" or platform not in PLATFORM_FOLDERS:
        platform = detect_platform(sample_url)
        if platform == "unknown":
            platform = "youtube"

    start = end = None
    for key in ("start", "end"):
        raw = data.get(key)
        if raw not in (None, ""):
            try:
                val = int(raw)
                if val < 1:
                    raise ValueError
                if key == "start":
                    start = val
                else:
                    end = val
            except (TypeError, ValueError):
                return jsonify({"error": f"Invalid {key} index"}), 400

    job_id = uuid.uuid4().hex[:8]
    with jobs_lock:
        _prune_jobs_locked()
        jobs[job_id] = {
            "status": "starting",
            "progress": 0,
            "url": sample_url,
            "platform": platform,
            "mode": mode,
            "filename": "",
            "logs": [],
            "result": None,
        }

    def log_cb(msg: str):
        _append_log(job_id, msg)

    def progress_cb(ev):
        with jobs_lock:
            j = jobs.get(job_id)
            if not j:
                return
            if ev.get("status") == "downloading":
                j["status"] = "downloading"
                if ev.get("percent") is not None:
                    j["progress"] = ev["percent"]
                if ev.get("filename"):
                    j["filename"] = ev["filename"]
            elif ev.get("status") == "processing":
                j["status"] = "processing"
                j["progress"] = ev.get("percent") if ev.get("percent") is not None else 100
                if ev.get("filename"):
                    j["filename"] = ev["filename"]

    def worker():
        try:
            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["status"] = "downloading"
            if is_batch:
                res = download_batch_zip(
                    items,
                    playlist_title=playlist_title,
                    platform=platform,
                    mode=mode,
                    quality=quality,
                    cookies_from_browser=browser,
                    progress_callback=progress_cb,
                    log_callback=log_cb,
                )
            else:
                res = download(
                    url,
                    platform=platform,
                    mode=mode,
                    quality=quality,
                    start=start,
                    end=end,
                    cookies_from_browser=browser,
                    progress_callback=progress_cb,
                    log_callback=log_cb,
                    quiet=True,
                )
            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["result"] = res
                    jobs[job_id]["status"] = "done" if res.get("success") else "error"
                    jobs[job_id]["progress"] = 100
        except Exception as e:
            _append_log(job_id, f"[error] {e}")
            with jobs_lock:
                if job_id in jobs:
                    jobs[job_id]["status"] = "error"
                    jobs[job_id]["result"] = {"success": False, "error": str(e)}

    threading.Thread(target=worker, daemon=True).start()
    return jsonify({"job_id": job_id, "platform": platform, "mode": mode, "batch": is_batch})


@app.route("/api/status/<job_id>")
def api_status(job_id):
    since_raw = request.args.get("since", "0")
    try:
        since = max(0, int(since_raw))
    except ValueError:
        since = 0

    with jobs_lock:
        j = jobs.get(job_id)
        if not j:
            return jsonify({"error": "unknown job"}), 404
        all_logs = j.get("logs", [])
        out = {
            "status": j["status"],
            "progress": j.get("progress", 0),
            "platform": j.get("platform"),
            "mode": j.get("mode"),
            "filename": j.get("filename", ""),
            "logs": all_logs[since:],
            "log_count": len(all_logs),
        }
        if j["status"] in ("done", "error"):
            out["result"] = j.get("result")
    return jsonify(out)


@app.route("/api/library")
def api_library():
    return jsonify(list_downloads())


@app.route("/api/export/<platform>/<path:filename>", methods=["POST"])
def api_export(platform, filename):
    folder = PLATFORM_FOLDERS.get(platform)
    if not folder:
        return jsonify({"error": "unknown platform"}), 404
    folder_real = os.path.realpath(folder)
    target = os.path.realpath(os.path.join(folder_real, filename))
    if not (target.startswith(folder_real + os.sep) and os.path.isfile(target)):
        return jsonify({"error": "file not found"}), 404
    if not is_android():
        return jsonify({"exported": False, "url": f"/files/{platform}/{filename}?dl=1"})
    try:
        res = export_and_record_android_file(target, platform)
        status_code = 200 if res.get("exported") else 500
        return jsonify(res), status_code
    except Exception as exc:
        return jsonify({"exported": False, "error": str(exc)}), 500


@app.route("/api/open/<platform>/<path:filename>", methods=["POST"])
def api_open_file(platform, filename):
    if platform not in PLATFORM_FOLDERS:
        return jsonify({"opened": False, "error": "unknown platform"}), 404
    if not is_android():
        return jsonify({"opened": False, "url": f"/files/{platform}/{filename}"})
    entry = find_history_entry(platform, filename)
    folder_real = os.path.realpath(PLATFORM_FOLDERS[platform])
    fallback_path = os.path.realpath(os.path.join(folder_real, filename))
    if not fallback_path.startswith(folder_real + os.sep) or not os.path.isfile(fallback_path):
        fallback_path = None
    uri_str = entry.get("uri") if entry else None
    mime_type = entry.get("mime") if entry else None
    path_str = (entry.get("path") if entry else None) or fallback_path
    try:
        from android_storage import open_exported_file

        res = open_exported_file(uri_str=uri_str, mime_type=mime_type, path=path_str)
        return jsonify(res), (200 if res.get("opened") else 400)
    except Exception as exc:
        return jsonify({"opened": False, "error": str(exc)}), 500


@app.route("/api/library/<platform>/<path:filename>", methods=["DELETE"])
def api_delete_library_item(platform, filename):
    if platform not in PLATFORM_FOLDERS:
        return jsonify({"deleted": False, "error": "unknown platform"}), 404
    return jsonify({"deleted": remove_download_item(platform, filename)})


@app.route("/files/<platform>/<path:filename>")
def serve_file(platform, filename):
    folder = PLATFORM_FOLDERS.get(platform)
    if not folder:
        abort(404)
    as_dl = request.args.get("dl") == "1"
    return send_from_directory(folder, filename, as_attachment=as_dl)


def main(open_browser: bool = True):
    for folder in PLATFORM_FOLDERS.values():
        os.makedirs(folder, exist_ok=True)
    port = pick_port()
    local = f"http://127.0.0.1:{port}"
    if open_browser and os.environ.get("DINOFETCH_NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(local)).start()
    print("=" * 60)
    print(f"  {APP_NAME} v{VERSION}")
    print("=" * 60)
    print(f"  On this PC          : {local}")
    print(f"  On phone (same WiFi): http://{get_lan_ip()}:{port}")
    print("  Saving to           : " + os.path.dirname(next(iter(PLATFORM_FOLDERS.values()))))
    print("=" * 60)
    print("  Close this window or press Ctrl+C to stop.")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
