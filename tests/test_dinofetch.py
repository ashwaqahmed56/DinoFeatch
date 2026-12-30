import io
import json
import os
import re
import subprocess
import sys
import time
import types
from unittest import mock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
ANDROID_DIR = os.path.join(ROOT, "android")
if ANDROID_DIR not in sys.path:
    sys.path.insert(0, ANDROID_DIR)

import android_storage
import app as flask_module
import media_downloader


def test_detect_platform_and_short_name():
    assert media_downloader.detect_platform("https://youtu.be/abc") == "youtube"
    assert media_downloader.detect_platform("https://music.youtube.com/watch?v=1") == "youtube"
    assert media_downloader.detect_platform("https://www.instagram.com/reel/xyz/") == "instagram"
    assert media_downloader.detect_platform("https://fb.watch/xyz/") == "facebook"
    assert media_downloader.detect_platform("https://example.com/v.mp4") == "unknown"

    cleaned = media_downloader.short_name('  100% Real: <Video>? "Test"  ', "id1")
    assert cleaned == "100% Real Video Test"
    assert media_downloader.short_name("///", "fallback_id") == "fallback_id"


def test_download_empty_and_missing_cookies(tmp_path):
    res_empty = media_downloader.download("   ", output_base=str(tmp_path), quiet=True)
    assert res_empty["success"] is False

    res_cookie = media_downloader.download(
        "https://youtu.be/abc",
        output_base=str(tmp_path),
        cookies=f'"{tmp_path / "missing_cookies.txt"}"',
        quiet=True,
    )
    assert res_cookie["success"] is False
    assert "Cookies file not found" in res_cookie["error"]


def test_failed_download_does_not_return_existing_files(tmp_path):
    """Regression: existing files in folder must never make a failed download report success."""
    yt_dir = tmp_path / "youtube"
    yt_dir.mkdir(parents=True)
    old_file = yt_dir / "old_video.mp4"
    old_file.write_bytes(b"old-bytes")

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            self.opts["logger"].error("ERROR: Sign in to confirm you're not a bot")
            return None

    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeYDL):
        res = media_downloader.download(
            "https://youtu.be/fail123",
            mode="video",
            output_base=str(tmp_path),
            quiet=True,
        )

    assert res["success"] is False
    assert "Sign in to confirm you're not a bot" in res["error"]
    assert "files" not in res


def test_single_video_escapes_percent_and_tracks_overwrite(tmp_path):
    yt_dir = tmp_path / "youtube"
    yt_dir.mkdir(parents=True)
    existing = yt_dir / "100% Real Title.mp4"
    existing.write_bytes(b"old")
    old_mtime = time.time() - 60
    os.utime(existing, (old_mtime, old_mtime))

    captured_opts = {}

    class FakeYDL:
        def __init__(self, opts):
            captured_opts.update(opts)
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            return {"id": "vid1", "title": "100% Real Title"}

        def process_ie_result(self, info, download=True):
            captured_opts["mutated_outtmpl"] = self.params["outtmpl"]["default"]
            existing.write_bytes(b"new-overwritten-video")
            for hook in self.params["progress_hooks"]:
                hook({"status": "finished", "filename": str(existing)})

    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeYDL):
        res = media_downloader.download(
            "https://youtu.be/vid1",
            mode="video",
            output_base=str(tmp_path),
            quiet=True,
        )

    assert res["success"] is True
    assert res["files"] == [os.path.abspath(str(existing))]
    assert "100%% Real Title.%(ext)s" in captured_opts["mutated_outtmpl"]
    assert captured_opts["noplaylist"] is True
    assert captured_opts["ignoreerrors"] is False


def test_playlist_options_and_single_extract(tmp_path):
    yt_dir = tmp_path / "youtube"
    yt_dir.mkdir(parents=True)
    captured = {"extract_calls": 0, "download_calls": 0, "process_calls": 0}

    class FakeYDL:
        def __init__(self, opts):
            captured["opts"] = opts
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            captured["extract_calls"] += 1
            return {"_type": "playlist", "title": "My Playlist", "entries": []}

        def process_ie_result(self, info, download=True):
            captured["process_calls"] += 1
            out = yt_dir / "001 - Track.mp3"
            out.write_bytes(b"mp3")

        def download(self, urls):
            captured["download_calls"] += 1

    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeYDL):
        res = media_downloader.download(
            "https://www.youtube.com/watch?v=abc&list=PL123",
            mode="audio",
            start=1,
            end=3,
            output_base=str(tmp_path),
            quiet=True,
        )

    assert res["success"] is True
    assert captured["opts"]["noplaylist"] is False
    assert captured["opts"]["ignoreerrors"] is True
    assert captured["extract_calls"] == 1
    assert captured["process_calls"] == 1
    assert captured["download_calls"] == 0


def test_list_downloads_includes_webm_and_sorts_by_mtime(tmp_path):
    yt_dir = tmp_path / "youtube"
    ig_dir = tmp_path / "instagram"
    fb_dir = tmp_path / "facebook"
    for d in (yt_dir, ig_dir, fb_dir):
        d.mkdir(parents=True)

    f1 = yt_dir / "z_older.webm"
    f2 = yt_dir / "a_newer.mp4"
    f1.write_bytes(b"1234")
    f2.write_bytes(b"123456")
    t_now = time.time()
    os.utime(f1, (t_now - 100, t_now - 100))
    os.utime(f2, (t_now, t_now))

    with mock.patch.dict(
        media_downloader.PLATFORM_FOLDERS,
        {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
        clear=True,
    ):
        libs = media_downloader.list_downloads()

    names = [x["name"] for x in libs["youtube"]]
    assert names == ["z_older.webm", "a_newer.mp4"]


def test_web_app_routes_and_safety(tmp_path):
    yt_dir = tmp_path / "youtube"
    ig_dir = tmp_path / "instagram"
    fb_dir = tmp_path / "facebook"
    for d in (yt_dir, ig_dir, fb_dir):
        d.mkdir(parents=True)
    sample = yt_dir / "hello.mp4"
    sample.write_bytes(b"video-data")

    with mock.patch.dict(
        media_downloader.PLATFORM_FOLDERS,
        {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
        clear=True,
    ), mock.patch.dict(
        flask_module.PLATFORM_FOLDERS,
        {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
        clear=True,
    ):
        client = flask_module.app.test_client()

        home = client.get("/")
        assert home.status_code == 200
        html = home.get_data(as_text=True)
        for bad in ("Â·", "â†’", "â–ˆ", "â–‘"):
            assert bad not in html

        sw = client.get("/sw.js")
        assert sw.status_code == 200
        assert sw.headers.get("Service-Worker-Allowed") == "/"

        info = client.get("/api/info")
        assert info.status_code == 200
        assert info.get_json()["version"] == "2.0.1"

        bad_json = client.post("/api/download", data="not-json", content_type="application/json")
        assert bad_json.status_code == 400

        bad_list = client.post("/api/download", json=[1, 2, 3])
        assert bad_list.status_code == 400

        empty_url = client.post("/api/download", json={"url": ""})
        assert empty_url.status_code == 400

        unknown_job = client.get("/api/status/deadbeef")
        assert unknown_job.status_code == 404

        traversal = client.post("/api/export/youtube/../secret")
        assert traversal.status_code == 404

        dl_file = client.get("/files/youtube/hello.mp4?dl=1")
        assert dl_file.status_code == 200
        assert "attachment" in dl_file.headers.get("Content-Disposition", "")


def test_web_ui_js_syntax():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    m = re.search(r"<script>(.*?)</script>", html, re.S)
    assert m is not None
    p = subprocess.run(
        ["node", "--input-type=commonjs", "-c"],
        input=m.group(1),
        text=True,
        capture_output=True,
    )
    assert p.returncode == 0, p.stderr
    sw_p = subprocess.run(
        ["node", "--check", os.path.join(ROOT, "static", "sw.js")],
        text=True,
        capture_output=True,
    )
    assert sw_p.returncode == 0, sw_p.stderr
    manifest = json.load(open(os.path.join(ROOT, "static", "manifest.webmanifest"), encoding="utf-8"))
    assert manifest["short_name"] == "DinoFetch"


def test_android_mediastore_export_api29_and_legacy(tmp_path):
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"0123456789" * 100)

    # Mock pyjnius for API 29+ (MediaStore.Downloads)
    written = bytearray()

    class FakeOutStream:
        def write(self, b):
            written.extend(b)

        def flush(self):
            pass

        def close(self):
            pass

    class FakeUri:
        def toString(self):
            return "content://media/external/downloads/42"

    class FakeResolver:
        def __init__(self):
            self.updates = []

        def insert(self, uri, values):
            return FakeUri()

        def openOutputStream(self, uri):
            return FakeOutStream()

        def update(self, uri, values, where, args):
            self.updates.append(dict(values.items))

        def delete(self, uri, where, args):
            pass

    class FakeContentValues:
        def __init__(self):
            self.items = {}

        def put(self, k, v):
            self.items[k] = v

    resolver = FakeResolver()

    class FakeContext:
        def getContentResolver(self):
            return resolver

    class FakeActivity:
        def getApplicationContext(self):
            return FakeContext()

    fake_jnius = types.SimpleNamespace()

    def autoclass(name):
        if name == "org.kivy.android.PythonActivity":
            return types.SimpleNamespace(mActivity=FakeActivity())
        if name == "android.os.Build$VERSION":
            return types.SimpleNamespace(SDK_INT=34)
        if name == "android.os.Build$VERSION_CODES":
            return types.SimpleNamespace(Q=29)
        if name == "android.os.Environment":
            return types.SimpleNamespace(
                DIRECTORY_DOWNLOADS="Download",
                getExternalStoragePublicDirectory=lambda _d: types.SimpleNamespace(
                    getAbsolutePath=lambda: str(tmp_path / "legacy_dl")
                ),
            )
        if name == "java.lang.Integer":
            return lambda v: int(v)
        if name == "android.content.ContentValues":
            return FakeContentValues
        if name == "android.provider.MediaStore$Downloads":
            return types.SimpleNamespace(EXTERNAL_CONTENT_URI="content://downloads")
        if name == "android.provider.MediaStore$MediaColumns":
            return types.SimpleNamespace(
                DISPLAY_NAME="_display_name",
                MIME_TYPE="mime_type",
                RELATIVE_PATH="relative_path",
                IS_PENDING="is_pending",
            )
        if name == "android.media.MediaScannerConnection":
            return types.SimpleNamespace(scanFile=lambda *a: None)
        raise KeyError(name)

    fake_jnius.autoclass = autoclass
    fake_jnius.cast = lambda _t, obj: obj

    with mock.patch.dict(os.environ, {"ANDROID_ARGUMENT": str(tmp_path)}), \
         mock.patch.dict(sys.modules, {"jnius": fake_jnius}):
        res = android_storage.export_to_public_downloads(str(src), "instagram")

    assert res["exported"] is True
    assert res["location"] == "Download/DinoFetch/instagram/clip.mp4"
    assert bytes(written) == src.read_bytes()
    assert resolver.updates[-1]["is_pending"] == 0

    # Verify fast native FileUtils.copy path on Android 10+ (avoids pyjnius byte-array churn)
    native_copied = {"called": False, "closed": False}

    class FakeFIS:
        def __init__(self, path):
            self.path = path

        def close(self):
            native_copied["closed"] = True

    class FakeFileUtils:
        @staticmethod
        def copy(in_s, out_s):
            native_copied["called"] = True
            with open(in_s.path, "rb") as fh:
                out_s.write(fh.read())

    def autoclass_native(name):
        if name == "java.io.FileInputStream":
            return FakeFIS
        if name == "android.os.FileUtils":
            return FakeFileUtils
        return autoclass(name)

    written.clear()
    fake_jnius_native = types.SimpleNamespace(autoclass=autoclass_native, cast=lambda _t, obj: obj)
    with mock.patch.dict(os.environ, {"ANDROID_ARGUMENT": str(tmp_path)}), \
         mock.patch.dict(sys.modules, {"jnius": fake_jnius_native}):
        res_native = android_storage.export_to_public_downloads(str(src), "youtube")
    assert res_native["exported"] is True
    assert native_copied["called"] is True
    assert native_copied["closed"] is True
    assert bytes(written) == src.read_bytes()

    # Also verify legacy Android 7-9 (API < 29) export
    def autoclass_legacy(name):
        if name == "android.os.Build$VERSION":
            return types.SimpleNamespace(SDK_INT=27)
        return autoclass(name)

    fake_jnius_legacy = types.SimpleNamespace(
        autoclass=autoclass_legacy,
        cast=lambda _t, obj: obj,
    )
    with mock.patch.dict(os.environ, {"ANDROID_ARGUMENT": str(tmp_path)}), \
         mock.patch.dict(sys.modules, {"jnius": fake_jnius_legacy}), \
         mock.patch("android_storage.ensure_runtime_permissions", return_value=True):
        res_legacy = android_storage.export_to_public_downloads(str(src), "facebook")

    assert res_legacy["exported"] is True
    legacy_out = tmp_path / "legacy_dl" / "DinoFetch" / "facebook" / "clip.mp4"
    assert legacy_out.is_file()
    assert legacy_out.read_bytes() == src.read_bytes()


def test_extract_zip_with_symlinks(tmp_path):
    import zipfile

    zpath = tmp_path / "libs.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("usr/lib/libfoo.so.1.0", b"real-elf")
        zi = zipfile.ZipInfo("usr/lib/libfoo.so")
        zi.create_system = 3
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "libfoo.so.1.0")

    dest = tmp_path / "out"
    media_downloader._extract_zip_with_symlinks(str(zpath), str(dest))
    target = dest / "usr" / "lib" / "libfoo.so.1.0"
    link = dest / "usr" / "lib" / "libfoo.so"
    assert target.read_bytes() == b"real-elf"
    assert link.exists()
    assert link.read_bytes() == b"real-elf"


def test_patch_buildozer_filters_prereleases(tmp_path):
    import patch_buildozer

    fake = tmp_path / "android.py"
    fake.write_text(
        "        for line in lines:\n"
        "            version = package_name.split(';')[1]\n"
        "\n"
        "            build_tools_versions.append(parse(version))\n",
        encoding="utf-8",
    )
    assert patch_buildozer.patch_android_target(fake) is True
    assert patch_buildozer.patch_android_target(fake) is False
    patched = fake.read_text(encoding="utf-8")
    assert "if not _bt_ver.is_prerelease:" in patched

    from packaging.version import parse

    ns = {"parse": parse, "build_tools_versions": []}
    for ver in ("35.0.0", "36.0.0", "38.0.0-rc1"):
        exec(
            "_bt_ver = parse(version)\nif not _bt_ver.is_prerelease:\n    build_tools_versions.append(_bt_ver)",
            {**ns, "version": ver},
        )
    assert [str(v) for v in ns["build_tools_versions"]] == ["35.0.0", "36.0.0"]


def test_prepare_android_staging(tmp_path):
    import prepare_android

    staged = prepare_android.stage(str(tmp_path / "stage"), with_ffmpeg=False, with_qjs=False)
    assert "main.py" in os.listdir(staged)
    for rel in (
        "main.py",
        "app.py",
        "media_downloader.py",
        "android_storage.py",
        "p4a_hook.py",
        "buildozer.spec",
        "build_info.json",
        os.path.join("templates", "index.html"),
        os.path.join("static", "icons", "icon-512.png"),
        os.path.join("static", "icons", "presplash.png"),
    ):
        assert os.path.exists(os.path.join(staged, rel))


def test_inspect_playlist_and_batch_zip(tmp_path):
    class FakePlaylistYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            assert self.opts["extract_flat"] == "in_playlist"
            return {
                "_type": "playlist",
                "title": "Road Trip Mix",
                "entries": [
                    {"id": "vid00000001", "title": "Song One", "duration": 185},
                    {"url": "https://www.youtube.com/watch?v=vid00000002", "title": "Song Two", "duration": 240},
                ],
            }

    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakePlaylistYDL):
        pl = media_downloader.inspect_playlist("https://www.youtube.com/playlist?list=PLTEST")

    assert pl["success"] is True
    assert pl["is_playlist"] is True
    assert pl["title"] == "Road Trip Mix"
    assert len(pl["entries"]) == 2
    assert pl["entries"][0]["url"] == "https://www.youtube.com/watch?v=vid00000001"
    assert pl["entries"][0]["duration"] == "3:05"

    logs = []
    progress_events = []

    def fake_download(url, output_base=None, **kwargs):
        os.makedirs(os.path.join(output_base, "youtube"), exist_ok=True)
        fn = os.path.join(output_base, "youtube", media_downloader.short_name(url) + ".mp4")
        with open(fn, "wb") as fh:
            fh.write(b"media-bytes")
        cb = kwargs.get("progress_callback")
        if cb:
            cb({"status": "downloading", "percent": 50, "filename": os.path.basename(fn)})
            cb({"status": "finished", "filename": os.path.basename(fn)})
        return {"success": True, "files": [fn]}

    with mock.patch("media_downloader.download", side_effect=fake_download):
        zres = media_downloader.download_batch_zip(
            pl["entries"],
            playlist_title="Road Trip Mix",
            platform="youtube",
            mode="video",
            output_base=str(tmp_path),
            delay_range=(0.0, 0.0),
            progress_callback=progress_events.append,
            log_callback=logs.append,
        )

    assert zres["success"] is True
    assert zres["downloaded_count"] == 2
    assert zres["zip_file"].endswith("Road Trip Mix.zip")
    assert os.path.isfile(zres["zip_file"])
    import zipfile

    with zipfile.ZipFile(zres["zip_file"], "r") as zf:
        assert len(zf.namelist()) == 2
    assert any("ZIP ready" in line for line in logs)
    assert any(ev.get("percent", 0) > 0 for ev in progress_events)


def test_web_playlist_and_live_logs(tmp_path):
    with mock.patch("app.inspect_playlist", return_value={
        "success": True,
        "is_playlist": True,
        "title": "Test PL",
        "platform": "youtube",
        "entries": [{"index": 1, "title": "One", "url": "https://youtu.be/one", "duration": "1:00"}],
    }):
        client = flask_module.app.test_client()
        r = client.post("/api/playlist", json={"url": "https://www.youtube.com/playlist?list=123"})
        assert r.status_code == 200
        assert r.get_json()["entries"][0]["title"] == "One"

        r_upd = client.get("/api/info")
        assert r_upd.status_code == 200
        assert "diagnostics" in r_upd.get_json()

    def fake_dl(url, **kwargs):
        if kwargs.get("log_callback"):
            kwargs["log_callback"]("step 1")
            kwargs["log_callback"]("step 2")
        return {"success": True, "files": [str(tmp_path / "one.mp4")]}

    with mock.patch("app.download", side_effect=fake_dl):
        r_dl = client.post("/api/download", json={"url": "https://youtu.be/one", "mode": "video"})
        assert r_dl.status_code == 200
        jid = r_dl.get_json()["job_id"]
        for _ in range(30):
            st = client.get(f"/api/status/{jid}?since=0").get_json()
            if st["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        assert st["status"] == "done"
        assert st["log_count"] >= 2
        assert any("step 1" in line for line in st["logs"])
        st_tail = client.get(f"/api/status/{jid}?since={st['log_count']}").get_json()
        assert st_tail["logs"] == []


def test_p4a_hook_writes_custom_loader(tmp_path):
    import p4a_hook

    dist_dir = tmp_path / "dist"
    (dist_dir / "webview_includes").mkdir(parents=True)
    (dist_dir / "src" / "main" / "assets").mkdir(parents=True)
    values_dir = dist_dir / "src" / "main" / "res" / "values"
    values_dir.mkdir(parents=True)
    strings_file = values_dir / "strings.xml"
    raw_strings = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <style name="KivySupportCutout" parent="@android:style/Theme">\n'
        '        <item name="android:windowTranslucentStatus">true</item>\n'
        '        <item name="android:windowTranslucentNavigation">true</item>\n'
        '        <item name="android:windowFullscreen">true</item>\n'
        '    </style>\n'
        '</resources>\n'
    )
    strings_file.write_text(raw_strings, encoding="utf-8")
    java_dir = dist_dir / "src" / "main" / "java" / "org" / "kivy" / "android"
    java_dir.mkdir(parents=True)
    java_file = java_dir / "PythonActivity.java"
    java_file.write_text(
        "class PythonActivity {\n"
        "    void onCreate() {\n"
        "        this.showLoadingScreen();\n"
        "    }\n"
        "    void post() {\n"
        "            mWebView = new WebView(PythonActivity.mActivity);\n"
        "            mWebView.setWebViewClient(\n"
        "                    new WebViewClient() {\n"
        "                        @Override\n"
        "                        public void onPageFinished(WebView view, String url) {\n"
        "                            CookieManager.getInstance().flush();\n"
        "                        }\n"
        "                    });\n"
        "            mLayout = new AbsoluteLayout(PythonActivity.mActivity);\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);\n"
        "            mWebView.loadUrl(\"file:///android_asset/_load.html\");\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    priv = tmp_path / "private"
    (priv / "static" / "icons").mkdir(parents=True)
    (priv / "static" / "icons" / "icon-512.png").write_bytes(b"png")

    fake_tc = types.SimpleNamespace(args=types.SimpleNamespace(private=str(priv)))
    old_cwd = os.getcwd()
    try:
        os.chdir(dist_dir)
        p4a_hook.before_apk_build(fake_tc)
        # Simulate p4a's build.py re-rendering strings.xml between before_apk_build and after_apk_build
        strings_file.write_text(raw_strings, encoding="utf-8")
        p4a_hook.after_apk_build(fake_tc)
        p4a_hook.before_apk_build(fake_tc)
        p4a_hook.after_apk_build(fake_tc)
    finally:
        os.chdir(old_cwd)

    html = (dist_dir / "webview_includes" / "_load.html").read_text(encoding="utf-8")
    css = (dist_dir / "src" / "main" / "assets" / "_loading_style.css").read_text(encoding="utf-8")
    patched_java = java_file.read_text(encoding="utf-8")
    patched_strings = strings_file.read_text(encoding="utf-8")
    assert "DINOFETCH" in html
    assert 'data-char="tanjiro"' in html
    assert 'data-char="zenitsu"' in html
    assert 'data-char="nezuko"' in html
    assert 'data-char="inosuke"' in html
    assert "Beast Breathing" in html
    assert "DINOFETCH_THEME_SPLASH_V1" in patched_java
    assert 'getSharedPreferences("dinofetch_prefs", 0)' in patched_java
    assert ' + "#" + dfTheme' in patched_java
    assert "#0b0e0d" in css
    assert "#18b88a" in css
    assert "#f0b429" in css
    assert "#38bdf8" in css
    assert patched_strings.count('name="dinofetch_bg"') == 1
    assert "#0b0e0d" in patched_strings
    assert 'windowTranslucentNavigation">false<' in patched_strings
    assert 'windowTranslucentStatus">false<' in patched_strings
    assert 'windowFullscreen">false<' in patched_strings
    assert patched_java.count("DINOFETCH_SYSTEM_BARS_V4") == 1
    # Must call showLoadingScreen() (which sets content view) BEFORE touching getInsetsController()
    assert patched_java.index("this.showLoadingScreen();") < patched_java.index("getInsetsController()")
    assert "setFitsSystemWindows(true)" not in patched_java
    assert "WindowInsets.CONSUMED" in patched_java
    assert "android.widget.FrameLayout(PythonActivity.mActivity)" in patched_java
    assert "setNavigationBarColor(0xFF0B0E0D)" in patched_java
    assert "setNavigationBarContrastEnforced(false)" in patched_java
    assert "OnApplyWindowInsetsListener" in patched_java
    assert "mWebView.setBackgroundColor(0xFF0B0E0D)" in patched_java
    assert "removeLoadingScreen()" in patched_java
    assert (dist_dir / "webview_includes" / "dinofetch-logo.png").is_file()


def test_p4a_hook_upgrades_cached_no_white_flash(tmp_path):
    import p4a_hook

    dist_dir = tmp_path / "dist_cached"
    (dist_dir / "webview_includes").mkdir(parents=True)
    (dist_dir / "src" / "main" / "assets").mkdir(parents=True)
    values_dir = dist_dir / "src" / "main" / "res" / "values"
    values_dir.mkdir(parents=True)
    (values_dir / "strings.xml").write_text(
        '<resources><style name="KivySupportCutout" parent="@android:style/Theme">'
        '<item name="android:windowFullscreen">true</item></style></resources>\n',
        encoding="utf-8",
    )
    java_dir = dist_dir / "src" / "main" / "java" / "org" / "kivy" / "android"
    java_dir.mkdir(parents=True)
    java_file = java_dir / "PythonActivity.java"
    java_file.write_text(
        "class PythonActivity {\n"
        "    void onCreate() {\n"
        "        /* DINOFETCH_NO_WHITE_FLASH DINOFETCH_SYSTEM_BARS_V2 */\n"
        "        android.view.Window dfWin = getWindow();\n"
        "        dfWin.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0xFF161618));\n"
        "        dfWin.addFlags(android.view.WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);\n"
        "        dfWin.clearFlags(\n"
        "            android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS\n"
        "            | android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION\n"
        "            | android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN\n"
        "        );\n"
        "        dfWin.setStatusBarColor(0xFF161618);\n"
        "        dfWin.setNavigationBarColor(0xFF161618);\n"
        "        if (android.os.Build.VERSION.SDK_INT >= 29) {\n"
        "            dfWin.setNavigationBarContrastEnforced(false);\n"
        "        }\n"
        "        if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "            dfWin.setDecorFitsSystemWindows(true);\n"
        "            android.view.WindowInsetsController dfWc = dfWin.getInsetsController();\n"
        "            if (dfWc != null) {\n"
        "                dfWc.setSystemBarsAppearance(0,\n"
        "                    android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS\n"
        "                    | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);\n"
        "            }\n"
        "        } else {\n"
        "            dfWin.getDecorView().setSystemUiVisibility(0);\n"
        "        }\n"
        "        this.showLoadingScreen();\n"
        "    }\n"
        "    void post() {\n"
        "            mWebView = new WebView(PythonActivity.mActivity);\n"
        "            mWebView.setBackgroundColor(0xFF161618);\n"
        "            mWebView.setWebViewClient(\n"
        "                    new WebViewClient() {\n"
        "                        @Override\n"
        "                        public void onPageFinished(WebView view, String url) {\n"
        "                            CookieManager.getInstance().flush();\n"
        "                            view.setBackgroundColor(0xFF161618);\n"
        "                            if (url != null && (url.contains(\"_load.html\") || url.startsWith(\"http://127.0.0.1\"))) {\n"
        "                                view.postDelayed(new Runnable() {\n"
        "                                    @Override\n"
        "                                    public void run() {\n"
        "                                        PythonActivity.mActivity.removeLoadingScreen();\n"
        "                                    }\n"
        "                                }, 140);\n"
        "                            }\n"
        "                        }\n"
        "                    });\n"
        "            mLayout = new android.widget.FrameLayout(PythonActivity.mActivity);\n"
        "            mLayout.setBackgroundColor(0xFF161618);\n"
        "            mLayout.setFitsSystemWindows(true);\n"
        "            mLayout.setOnApplyWindowInsetsListener(new android.view.View.OnApplyWindowInsetsListener() {\n"
        "                @Override\n"
        "                public android.view.WindowInsets onApplyWindowInsets(android.view.View v, android.view.WindowInsets insets) {\n"
        "                    if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "                        android.graphics.Insets sys = insets.getInsets(\n"
        "                            android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.ime()\n"
        "                        );\n"
        "                        v.setPadding(sys.left, sys.top, sys.right, sys.bottom);\n"
        "                    } else {\n"
        "                        v.setPadding(\n"
        "                            insets.getSystemWindowInsetLeft(),\n"
        "                            insets.getSystemWindowInsetTop(),\n"
        "                            insets.getSystemWindowInsetRight(),\n"
        "                            insets.getSystemWindowInsetBottom()\n"
        "                        );\n"
        "                    }\n"
        "                    return insets;\n"
        "                }\n"
        "            });\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);\n"
        "            mLayout.requestApplyInsets();\n"
        "            if (PythonActivity.mImageView != null) {\n"
        "                if (PythonActivity.mImageView.getParent() != null) {\n"
        "                    ((ViewGroup) PythonActivity.mImageView.getParent()).removeView(PythonActivity.mImageView);\n"
        "                }\n"
        "                mLayout.addView(PythonActivity.mImageView);\n"
        "            }\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    priv = tmp_path / "private"
    (priv / "static" / "icons").mkdir(parents=True)
    (priv / "static" / "icons" / "icon-512.png").write_bytes(b"png")

    fake_tc = types.SimpleNamespace(args=types.SimpleNamespace(private=str(priv)))
    old_cwd = os.getcwd()
    try:
        os.chdir(dist_dir)
        p4a_hook.before_apk_build(fake_tc)
        p4a_hook.before_apk_build(fake_tc)
    finally:
        os.chdir(old_cwd)

    patched_java = java_file.read_text(encoding="utf-8")
    assert patched_java.count("DINOFETCH_SYSTEM_BARS_V4") == 1
    assert "DINOFETCH_SYSTEM_BARS_V2" not in patched_java
    assert patched_java.index("this.showLoadingScreen();") < patched_java.index("getInsetsController()")
    assert "setFitsSystemWindows(true)" not in patched_java
    assert "WindowInsets.CONSUMED" in patched_java
    assert "android.widget.FrameLayout(PythonActivity.mActivity)" in patched_java
    assert "setNavigationBarColor(0xFF0B0E0D)" in patched_java
    assert "setNavigationBarContrastEnforced(false)" in patched_java
    assert "OnApplyWindowInsetsListener" in patched_java


def test_merge_ffmpeg_runtime_deps(tmp_path):
    import zipfile
    import prepare_android

    ff_zip = tmp_path / "libffmpeg.zip.so"
    py_zip = tmp_path / "libpython.zip.so"
    with zipfile.ZipFile(ff_zip, "w") as zf:
        zf.writestr("usr/lib/libavcodec.so.61", b"avcodec")
    with zipfile.ZipFile(py_zip, "w") as zf:
        zf.writestr("usr/lib/libc++_shared.so", b"cpp")
        zf.writestr("usr/lib/libandroid-support.so", b"supp")
        zf.writestr("usr/lib/python3.12/unrelated.py", b"py")

    added = prepare_android.merge_ffmpeg_runtime_deps(str(ff_zip), str(py_zip))
    assert added == 2
    with zipfile.ZipFile(ff_zip, "r") as zf:
        names = set(zf.namelist())
    assert "usr/lib/libavcodec.so.61" in names
    assert "usr/lib/libc++_shared.so" in names
    assert "usr/lib/libandroid-support.so" in names
    assert "usr/lib/python3.12/unrelated.py" not in names


def test_gui_open_item_tracking(tmp_path):
    import gui

    yt_dir = tmp_path / "youtube"
    ig_dir = tmp_path / "instagram"
    fb_dir = tmp_path / "facebook"
    for d in (yt_dir, ig_dir, fb_dir):
        d.mkdir(parents=True)
    clip = ig_dir / "reel_test.mp4"
    clip.write_bytes(b"reel")

    root = gui.tk.Tk()
    root.withdraw()
    try:
        with mock.patch.dict(
            gui.PLATFORM_FOLDERS,
            {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
            clear=True,
        ), mock.patch.dict(
            media_downloader.PLATFORM_FOLDERS,
            {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
            clear=True,
        ):
            app = gui.DinoFetchApp(root)
            app.set_mode("audio")
            app.set_mode("photo")
            assert app.qlbl.cget("text") == "◆ IMAGE CLARITY"
            app.set_mode("video")
            assert app.qlbl.cget("text") == "◆ STRIKE RESOLUTION"
            idx = next(i for i, (_p, n) in enumerate(app._lib_items) if n == "reel_test.mp4")
            app.library.selection_clear(0, "end")
            app.library.selection_set(idx)
            with mock.patch("gui.open_folder") as m_open:
                app.open_item()
                m_open.assert_called_once_with(str(ig_dir), select_file=str(clip))
    finally:
        root.destroy()


def test_cookies_validation_storage_and_api(tmp_path):
    cookie_path = tmp_path / "cookies.txt"
    sample_netscape = (
        "# Netscape HTTP Cookie File\n"
        ".youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\ttest_sid_value\n"
        ".instagram.com\tTRUE\t/\tTRUE\t2147483647\tsessionid\tig_val\n"
    )
    with mock.patch("media_downloader.cookies_file_path", return_value=str(cookie_path)):
        assert media_downloader.get_cookies_status()["configured"] is False

        with pytest.raises(ValueError):
            media_downloader.save_cookies_text("not a cookie file at all")

        saved = media_downloader.save_cookies_text(sample_netscape)
        assert saved["ok"] is True
        assert saved["cookie_count"] == 2
        assert saved["youtube_cookies"] == 1

        st = media_downloader.get_cookies_status()
        assert st["configured"] is True
        assert st["cookie_count"] == 2
        assert "test_sid_value" not in json.dumps(st)

        client = flask_module.app.test_client()
        g = client.get("/api/cookies")
        assert g.status_code == 200
        assert g.get_json()["configured"] is True

        p_bad = client.post("/api/cookies", json={"content": "garbage"})
        assert p_bad.status_code == 400

        p_file = client.post(
            "/api/cookies",
            data={"file": (io.BytesIO(sample_netscape.encode("utf-8")), "cookies.txt")},
            content_type="multipart/form-data",
        )
        assert p_file.status_code == 200
        assert p_file.get_json()["cookie_count"] == 2

        d = client.delete("/api/cookies")
        assert d.status_code == 200
        assert not cookie_path.exists()

        with mock.patch("app.is_android", return_value=True), \
             mock.patch("android_storage.pick_cookies_file_via_picker", return_value={"picked": True, "content": sample_netscape}):
            p_pick = client.post("/api/cookies/pick")
            assert p_pick.status_code == 200
            assert p_pick.get_json()["cookie_count"] == 2

        media_downloader.clear_cookies()


def test_batch_zip_polite_delay(tmp_path):
    entries = [
        {"index": 1, "title": "A", "url": "https://youtu.be/aaa"},
        {"index": 2, "title": "B", "url": "https://youtu.be/bbb"},
    ]

    def fake_dl(url, output_base=None, **kwargs):
        os.makedirs(os.path.join(output_base, "youtube"), exist_ok=True)
        fn = os.path.join(output_base, "youtube", media_downloader.short_name(url) + ".mp4")
        with open(fn, "wb") as fh:
            fh.write(b"v")
        return {"success": True, "files": [fn]}

    logs = []
    with mock.patch("media_downloader.download", side_effect=fake_dl), \
         mock.patch("media_downloader.time.sleep") as m_sleep:
        res = media_downloader.download_batch_zip(
            entries,
            playlist_title="Delay Test",
            output_base=str(tmp_path),
            delay_range=(5.0, 5.0),
            log_callback=logs.append,
        )
    assert res["success"] is True
    m_sleep.assert_called_once_with(5.0)
    assert any("Waiting 5.0s" in l for l in logs)


def test_playlist_cookies_only_used_for_skipped_at_end(tmp_path):
    cookie_path = tmp_path / "cookies.txt"
    cookie_path.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tx\n", encoding="utf-8")

    entries = [
        {"index": 1, "title": "Public A", "url": "https://youtu.be/pub1"},
        {"index": 2, "title": "BotBlocked B", "url": "https://youtu.be/bot2"},
        {"index": 3, "title": "Public C", "url": "https://youtu.be/pub3"},
    ]
    call_log = []

    class FakeTwoPassYDL:
        def __init__(self, opts):
            self.opts = opts
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            has_cookie = "cookiefile" in self.opts
            call_log.append((url, has_cookie))
            if "bot2" in url and not has_cookie:
                self.opts["logger"].error("Sign in to confirm you're not a bot")
                return None
            return {"id": url.split("/")[-1], "title": url.split("/")[-1]}

        def process_ie_result(self, info, download=True):
            out = self.params["outtmpl"]["default"].replace("%(ext)s", "mp4").replace("%%", "%")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as fh:
                fh.write(b"video")
            for h in self.params["progress_hooks"]:
                h({"status": "finished", "filename": out})

    logs = []
    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeTwoPassYDL), \
         mock.patch("media_downloader.get_active_cookies_path", return_value=str(cookie_path)):
        res = media_downloader.download_batch_zip(
            entries,
            playlist_title="Mixed PL",
            output_base=str(tmp_path),
            delay_range=(0.0, 0.0),
            log_callback=logs.append,
        )

    assert res["success"] is True
    assert res["downloaded_count"] == 3
    assert res["cookie_recovered_count"] == 1
    # Pass 1 tried all 3 without cookies; Pass 2 retried ONLY bot2 with cookies at the end
    assert call_log == [
        ("https://youtu.be/pub1", False),
        ("https://youtu.be/bot2", False),
        ("https://youtu.be/pub3", False),
        ("https://youtu.be/bot2", True),
    ]
    import zipfile

    with zipfile.ZipFile(res["zip_file"], "r") as zf:
        assert [n[:3] for n in zf.namelist()] == ["001", "002", "003"]
    assert any("Pass 2/2: Retrying 1 skipped video(s)" in l for l in logs)


def test_single_video_cookieless_first_then_cookie_fallback(tmp_path):
    cookie_path = tmp_path / "cookies.txt"
    cookie_path.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tx\n", encoding="utf-8")
    seen_cookie_flags = []

    class FakeFallbackYDL:
        def __init__(self, opts):
            self.opts = opts
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            has_cookie = "cookiefile" in self.opts
            seen_cookie_flags.append(has_cookie)
            if not has_cookie:
                self.opts["logger"].error("Sign in to confirm you're not a bot")
                return None
            return {"id": "v1", "title": "Protected Video"}

        def process_ie_result(self, info, download=True):
            out = self.params["outtmpl"]["default"].replace("%(ext)s", "mp4")
            with open(out, "wb") as fh:
                fh.write(b"ok")

    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeFallbackYDL), \
         mock.patch("media_downloader.get_active_cookies_path", return_value=str(cookie_path)):
        res = media_downloader.download("https://youtu.be/v1", mode="video", output_base=str(tmp_path), quiet=True)

    assert res["success"] is True
    assert res["used_cookies"] is True
    assert seen_cookie_flags == [False, True]


def test_android_export_prunes_duplicate_and_opens_history(tmp_path):
    yt_dir = tmp_path / "youtube"
    ig_dir = tmp_path / "instagram"
    fb_dir = tmp_path / "facebook"
    for d in (yt_dir, ig_dir, fb_dir):
        d.mkdir(parents=True)
    song = yt_dir / "track.mp3"
    song.write_bytes(b"ID3-audio")

    with mock.patch.dict(
        media_downloader.PLATFORM_FOLDERS,
        {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
        clear=True,
    ), mock.patch.dict(
        flask_module.PLATFORM_FOLDERS,
        {"youtube": str(yt_dir), "instagram": str(ig_dir), "facebook": str(fb_dir)},
        clear=True,
    ), mock.patch("media_downloader.is_android", return_value=True), \
       mock.patch("app.is_android", return_value=True), \
       mock.patch(
           "android_storage.export_to_public_downloads",
           return_value={
               "exported": True,
               "location": "Download/DinoFetch/youtube/track.mp3",
               "uri": "content://media/external/downloads/99",
               "mime": "audio/mpeg",
           },
       ), \
       mock.patch("android_storage.open_exported_file", return_value={"opened": True}) as m_open:
        exp = media_downloader.export_and_record_android_file(str(song), "youtube")
        assert exp["exported"] is True
        assert not song.exists()  # duplicate private copy removed after verified MediaStore export

        client = flask_module.app.test_client()
        lib = client.get("/api/library").get_json()
        assert len(lib["youtube"]) == 1
        assert lib["youtube"][0]["name"] == "track.mp3"
        assert lib["youtube"][0]["exported"] is True
        assert lib["youtube"][0]["uri"] == "content://media/external/downloads/99"

        opened = client.post("/api/open/youtube/track.mp3")
        assert opened.status_code == 200
        m_open.assert_called_once()
        assert m_open.call_args.kwargs["uri_str"] == "content://media/external/downloads/99"
        assert m_open.call_args.kwargs["mime_type"] == "audio/mpeg"


def test_check_update_ssl_and_download_install(tmp_path):
    import ssl as _ssl

    assert isinstance(flask_module._ssl_context(), _ssl.SSLContext)

    class FakeResp:
        def __init__(self, body: bytes, headers=None):
            self._stream = io.BytesIO(body)
            self.headers = headers or {}

        def read(self, n=-1):
            return self._stream.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    client = flask_module.app.test_client()
    meta_newer = json.dumps({
        "version": "2.0.1",
        "version_code": 99,
        "apk_name": "DinoFetch-Android-arm64.apk",
        "size": 1024 * 1024,
        "download_url": "https://github.com/ashwaqahmed56/DinoFeatch/releases/download/v2.0.1/DinoFetch-Android-arm64.apk",
    }).encode("utf-8")

    with mock.patch.dict(flask_module.BUILD_INFO, {"version": "2.0.1", "version_code": 10}), \
         mock.patch("app.urllib.request.urlopen", return_value=FakeResp(meta_newer)) as m_open:
        r = client.get("/api/check-update")
        assert r.status_code == 200
        d = r.get_json()
        assert d["update_available"] is True
        assert d["remote_code"] == 99
        assert d["local_code"] == 10
        assert "context" in m_open.call_args.kwargs

    meta_same = json.dumps({"version": "2.0.1", "version_code": 10}).encode("utf-8")
    with mock.patch.dict(flask_module.BUILD_INFO, {"version": "2.0.1", "version_code": 10}), \
         mock.patch("app.urllib.request.urlopen", return_value=FakeResp(meta_same)):
        r = client.get("/api/check-update")
        assert r.status_code == 200
        d_same = r.get_json()
        assert d_same["update_available"] is False
        assert "Latest version" in d_same["message"]
        assert "up to date" in d_same["message"]

    with mock.patch.dict(flask_module.BUILD_INFO, {"version": "2.0.1", "version_code": 0}), \
         mock.patch("app.is_android", return_value=False), \
         mock.patch("app.urllib.request.urlopen", return_value=FakeResp(meta_newer)):
        r = client.get("/api/check-update")
        assert r.status_code == 200
        assert r.get_json()["update_available"] is False
        assert "Latest version" in r.get_json()["message"]

    bad = client.post("/api/update/download", json={"download_url": "https://evil.example.com/bad.apk"})
    assert bad.status_code == 400

    apk_bytes = b"PK\x03\x04fake-apk-bytes"
    with mock.patch("app.is_android", return_value=True), \
         mock.patch(
             "app.urllib.request.urlopen",
             return_value=FakeResp(apk_bytes, headers={"Content-Length": str(len(apk_bytes))}),
         ), \
         mock.patch(
             "android_storage.export_to_public_downloads",
             return_value={
                 "exported": True,
                 "location": "Download/DinoFetch/DinoFetch-Android-arm64.apk",
                 "uri": "content://media/external/downloads/555",
                 "mime": "application/vnd.android.package-archive",
             },
         ), \
         mock.patch("android_storage.launch_apk_installer", return_value={"launched": True}) as m_inst:
        dl = client.post(
            "/api/update/download",
            json={"download_url": "https://github.com/ashwaqahmed56/DinoFeatch/releases/download/v2.0.1/DinoFetch-Android-arm64.apk"},
        )
        assert dl.status_code == 200
        job_id = dl.get_json()["job_id"]
        deadline = time.time() + 5.0
        status_json = {}
        while time.time() < deadline:
            status_json = client.get(f"/api/status/{job_id}").get_json()
            if status_json["status"] in ("done", "error"):
                break
            time.sleep(0.02)
        assert status_json["status"] == "done"
        assert status_json["result"]["install_uri"] == "content://media/external/downloads/555"
        m_inst.assert_called_once_with("content://media/external/downloads/555")

        inst = client.post("/api/update/install", json={"uri": "content://media/external/downloads/555"})
        assert inst.status_code == 200
        assert inst.get_json()["launched"] is True


def test_cookies_pick_service_loopback_fallback(tmp_path):
    cookie_path = tmp_path / "cookies.txt"
    sample_netscape = (
        "# Netscape HTTP Cookie File\n"
        ".youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tloopback_val\n"
    )

    class FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    bridge_json = json.dumps({"picked": True, "content": sample_netscape}).encode("utf-8")
    with mock.patch("media_downloader.cookies_file_path", return_value=str(cookie_path)), \
         mock.patch("app.is_android", return_value=True), \
         mock.patch("android_storage.pick_cookies_file_via_picker", return_value={"picked": False, "error": "Android activity not ready"}), \
         mock.patch("app.urllib.request.urlopen", return_value=FakeResp(bridge_json)) as m_bridge:
        client = flask_module.app.test_client()
        r = client.post("/api/cookies/pick")
        assert r.status_code == 200
        assert r.get_json()["cookie_count"] == 1
        assert m_bridge.call_args.args[0].full_url == "http://127.0.0.1:5001/pick-cookies"


def test_ui_footer_and_no_clutter():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    assert "Developed by Ashwaq Ahmed" in html
    assert "DOWNLOADS VAULT" in html
    assert "#0b0e0d" in html
    assert "#18b88a" in html
    assert "#c92a2a" in html
    assert "Hashira Max" in html
    assert "2160p" in html
    assert 'data-theme="zenitsu"' in html
    assert 'data-theme="nezuko"' in html
    assert 'data-theme="inosuke"' in html
    assert "/api/theme" in html
    assert "scrollbar-width:none" in html
    assert "fxCanvas" in html
    assert "build #" not in html
    assert "notebox" not in html
    assert os.path.isfile(os.path.join(ROOT, "static", "icons", "icon.svg"))
    assert os.path.isfile(os.path.join(ROOT, "static", "icons", "icon.ico"))
    assert os.path.isfile(os.path.join(ROOT, "static", "icons", "icon-transparent.png"))


def test_theme_api_and_persistence(tmp_path, monkeypatch):
    import app as dinofetch_app

    theme_file = tmp_path / ".dinofetch_theme"
    monkeypatch.setattr(dinofetch_app, "_theme_file_path", lambda: str(theme_file))
    client = dinofetch_app.app.test_client()

    r_bad = client.post("/api/theme", json={"theme": "muzan"})
    assert r_bad.status_code == 400

    for t in ("tanjiro", "zenitsu", "nezuko", "inosuke"):
        r_set = client.post("/api/theme", json={"theme": t})
        assert r_set.status_code == 200
        assert r_set.get_json() == {"ok": True, "theme": t}
        assert client.get("/api/theme").get_json()["theme"] == t
        assert client.get("/api/info").get_json()["theme"] == t


def test_video_quality_selection_and_highest_default(tmp_path):
    assert media_downloader.normalize_quality("video", None) == "best"
    assert media_downloader.normalize_quality("video", "192") == "best"
    assert media_downloader.normalize_quality("video", "2160") == "2160"
    assert media_downloader.normalize_quality("video", "720") == "720"
    assert media_downloader.normalize_quality("audio", "best") == "320"
    assert media_downloader.normalize_quality("audio", "128") == "128"

    captured_formats = []

    class FakeFormatYDL:
        def __init__(self, opts):
            captured_formats.append(opts["format"])
            self.params = dict(opts)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            return {"id": "hq1", "title": "HQ Test"}

        def process_ie_result(self, info, download=True):
            out = self.params["outtmpl"]["default"].replace("%(ext)s", "mp4")
            with open(out, "wb") as fh:
                fh.write(b"hq-video")

    with mock.patch("media_downloader.FFMPEG_EXE", "/usr/bin/ffmpeg"), \
         mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeFormatYDL):
        r_best = media_downloader.download("https://youtu.be/hq1", mode="video", output_base=str(tmp_path), quiet=True)
        r_4k = media_downloader.download("https://youtu.be/hq1", mode="video", quality="2160", output_base=str(tmp_path), quiet=True)
        r_720 = media_downloader.download("https://youtu.be/hq1", mode="video", quality="720", output_base=str(tmp_path), quiet=True)

    assert r_best["success"] and r_4k["success"] and r_720["success"]
    assert captured_formats == [
        "bv*+ba/b",
        "bv*[height<=2160]+ba/b[height<=2160]/b",
        "bv*[height<=720]+ba/b[height<=720]/b",
    ]

    with mock.patch("app.download", return_value={"success": True, "files": ["v.mp4"]}) as m_dl:
        client = flask_module.app.test_client()
        resp = client.post("/api/download", json={"url": "https://youtu.be/hq1", "mode": "video", "quality": "1440"})
        assert resp.status_code == 200
        deadline = time.time() + 5.0
        while time.time() < deadline and not m_dl.called:
            time.sleep(0.02)
        assert m_dl.call_args.kwargs["quality"] == "1440"


def test_photo_carousel_and_auto_fallback(tmp_path):
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    assert 'id="bPhoto"' in html
    assert "PHOTO_QUALITIES" in html
    assert android_storage._MIME_TYPES[".jpg"] == "image/jpeg"
    assert android_storage._MIME_TYPES[".webp"] == "image/webp"

    class FakeImgResp:
        def __init__(self, body: bytes, ctype: str = "image/jpeg", final_url: str = ""):
            self._stream = io.BytesIO(body)
            self.headers = {"Content-Type": ctype}
            self._url = final_url

        def read(self, n=-1):
            return self._stream.read(n)

        def geturl(self):
            return self._url

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeOpener:
        def __init__(self, table):
            self.table = table

        def open(self, req, timeout=25):
            u = req.full_url if hasattr(req, "full_url") else str(req)
            body, ctype = self.table[u]
            return FakeImgResp(body, ctype=ctype, final_url=u)

    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"0" * 64
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"1" * 64
    webp_bytes = b"RIFF\x20\x00\x00\x00WEBPVP8 " + b"2" * 64

    # 1) Instagram carousel extracted via yt-dlp ignores low-res thumbs & picks max resolution
    class FakeCarouselYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            return {
                "_type": "playlist",
                "title": "Summer Trip Carousel",
                "http_headers": {"Referer": "https://www.instagram.com/"},
                "entries": [
                    {
                        "id": "s1",
                        "formats": [],
                        "thumbnails": [
                            {"url": "https://cdn.example.com/s1_small.jpg", "width": 150, "height": 150},
                            {"url": "https://cdn.example.com/s1_full.jpg", "width": 1080, "height": 1350},
                        ],
                    },
                    {
                        "id": "s2",
                        "formats": [],
                        "thumbnails": [
                            {"url": "https://cdn.example.com/s2_full.png", "width": 1080, "height": 1080},
                        ],
                    },
                    {
                        "id": "s3_bad_html",
                        "formats": [],
                        "thumbnails": [
                            {"url": "https://cdn.example.com/login.jpg", "width": 1080, "height": 1080},
                        ],
                    },
                ],
            }

    fake_table = {
        "https://cdn.example.com/s1_full.jpg": (jpeg_bytes, "image/jpeg"),
        "https://cdn.example.com/s2_full.png": (png_bytes, "image/png"),
        "https://cdn.example.com/login.jpg": (b"<!DOCTYPE html><html>login</html>", "text/html"),
    }
    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeCarouselYDL), \
         mock.patch("media_downloader._build_http_opener", return_value=FakeOpener(fake_table)):
        res = media_downloader.download(
            "https://www.instagram.com/p/Cabc123/",
            mode="photo",
            output_base=str(tmp_path),
            quiet=True,
        )
    assert res["success"] is True
    assert res["photo_count"] == 2
    basenames = [os.path.basename(f) for f in res["files"]]
    assert basenames == [
        "Summer Trip Carousel (01).jpg",
        "Summer Trip Carousel (02).png",
    ]

    # 2) Mixed / photo-only URL pasted in video mode auto-falls back when no video exists
    class FakeNoVideoYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def extract_info(self, url, download=False):
            if self.opts.get("ignore_no_formats_error"):
                return {
                    "id": "ig_pic_1",
                    "title": "Sunset Snap",
                    "thumbnails": [{"url": "https://cdn.example.com/pic.webp", "width": 1440, "height": 1800}],
                }
            raise media_downloader.yt_dlp.utils.DownloadError("ERROR: [Instagram] There is no video in this post")

    fake_table["https://cdn.example.com/pic.webp"] = (webp_bytes, "image/webp")
    with mock.patch("media_downloader.yt_dlp.YoutubeDL", FakeNoVideoYDL), \
         mock.patch("media_downloader._build_http_opener", return_value=FakeOpener(fake_table)):
        res_auto = media_downloader.download(
            "https://www.instagram.com/p/Cphoto1/",
            mode="video",
            output_base=str(tmp_path / "auto_fb"),
            quiet=True,
        )
    assert res_auto["success"] is True
    assert res_auto["files"][0].endswith(".webp")

    # 3) Instagram embed HTML fallback parser handles edge_sidecar_to_children carousels
    embed_html = (
        '<title>Beach Carousel</title>'
        '<script>{"edge_sidecar_to_children":{"edges":['
        '{"node":{"display_url":"https:\\/\\/scontent.cdninstagram.com\\/v\\/slide1.jpg?a=1\\u0026b=2"}},'
        '{"node":{"display_url":"https:\\/\\/scontent.cdninstagram.com\\/v\\/slide2.jpg?a=1\\u0026b=2"}}'
        ']}}</script>'
    )
    parsed_imgs = media_downloader._extract_instagram_images_from_html(embed_html)
    assert parsed_imgs == [
        "https://scontent.cdninstagram.com/v/slide1.jpg?a=1&b=2",
        "https://scontent.cdninstagram.com/v/slide2.jpg?a=1&b=2",
    ]

    # 4) Flask /api/download accepts mode="photo"
    with mock.patch("app.download", return_value={"success": True, "files": ["a.jpg"], "photo_count": 1}) as m_dl:
        client = flask_module.app.test_client()
        r = client.post("/api/download", json={"url": "https://www.instagram.com/p/Cphoto1/", "mode": "photo"})
        assert r.status_code == 200
        deadline = time.time() + 5.0
        while time.time() < deadline and not m_dl.called:
            time.sleep(0.02)
        assert m_dl.call_args.kwargs["mode"] == "photo"


def test_service_notification_hidden_when_idle():
    calls = []

    class FakeService:
        def stopForeground(self, arg):
            calls.append(("stopForeground", arg))

        def startForeground(self, svc_id, notif, fg_type=None):
            calls.append(("startForeground", svc_id, fg_type))

        def getApplicationContext(self):
            return types.SimpleNamespace(getApplicationInfo=lambda: types.SimpleNamespace(icon=1))

        def getServiceId(self):
            return 2

        def getSystemService(self, _name):
            return types.SimpleNamespace(createNotificationChannel=lambda _c: None)

    class FakeBuilder:
        def __init__(self, *_a):
            pass

        def setContentTitle(self, _v):
            return self

        def setContentText(self, _v):
            return self

        def setContentIntent(self, _v):
            return self

        def setSmallIcon(self, _v):
            return self

        def setOngoing(self, _v):
            return self

        def build(self):
            return object()

    class FakeChannel:
        def __init__(self, *_a):
            pass

        def setLockscreenVisibility(self, _v):
            pass

    svc = FakeService()

    def autoclass(name):
        mapping = {
            "org.kivy.android.PythonService": types.SimpleNamespace(mService=svc),
            "android.os.Build$VERSION": types.SimpleNamespace(SDK_INT=34),
            "android.app.Service": types.SimpleNamespace(STOP_FOREGROUND_REMOVE=1),
            "android.content.Context": types.SimpleNamespace(NOTIFICATION_SERVICE="notification"),
            "android.content.Intent": lambda *_a: object(),
            "android.app.PendingIntent": types.SimpleNamespace(
                FLAG_UPDATE_CURRENT=1,
                FLAG_IMMUTABLE=2,
                getActivity=lambda *_a: object(),
            ),
            "android.app.Notification$Builder": FakeBuilder,
            "org.kivy.android.PythonActivity": object,
            "android.app.NotificationManager": types.SimpleNamespace(IMPORTANCE_LOW=2),
            "android.app.NotificationChannel": FakeChannel,
            "android.app.Notification": types.SimpleNamespace(VISIBILITY_PRIVATE=0),
            "android.content.pm.ServiceInfo": types.SimpleNamespace(FOREGROUND_SERVICE_TYPE_DATA_SYNC=1),
        }
        return mapping[name]

    fake_jnius = types.SimpleNamespace(autoclass=autoclass)
    with mock.patch.dict(os.environ, {"ANDROID_ARGUMENT": "/tmp/app"}), \
         mock.patch.dict(sys.modules, {"jnius": fake_jnius}):
        assert android_storage.set_service_notification_visible(False) is True
        assert android_storage.set_service_notification_visible(True, "Downloading...") is True
    assert calls == [("stopForeground", 1), ("startForeground", 2, 1)]
