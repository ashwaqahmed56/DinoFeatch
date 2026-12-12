"""
Stage a complete, self-contained Buildozer project for DinoFetch Android APK.

Copies shared Python code + templates/ + static/ + android/ files into the
output directory (default: build/android) and optionally downloads prebuilt
arm64-v8a FFmpeg (yt-dlp/youtubedl-android) and QuickJS-ng binaries so MP3
conversion, 1080p MP4 merging, and YouTube JS challenges work on-device.

Usage:
  python android/prepare_android.py
  python android/prepare_android.py --out build/android --skip-ffmpeg --skip-qjs
"""
import argparse
import os
import shutil
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANDROID_DIR = os.path.join(ROOT, "android")

FFMPEG_BASE_URL = (
    "https://raw.githubusercontent.com/yausername/youtubedl-android/master/"
    "ffmpeg/src/main/jniLibs/arm64-v8a"
)
FFMPEG_FILES = ("libffmpeg.so", "libffprobe.so", "libffmpeg.zip.so")
QJS_URL = (
    "https://github.com/quickjs-ng/quickjs/releases/download/v0.18.0/"
    "qjs-linux-aarch64"
)


def _download(url: str, dest: str, retries: int = 3) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            print(f"Downloading {os.path.basename(dest)} (attempt {attempt}/{retries})...")
            req = urllib.request.Request(url, headers={"User-Agent": "DinoFetch-Build/2.0"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as fh:
                shutil.copyfileobj(resp, fh)
            if os.path.getsize(dest) == 0:
                raise RuntimeError(f"Downloaded empty file: {dest}")
            return
        except Exception as exc:
            last_err = exc
            if os.path.exists(dest):
                os.remove(dest)
            time.sleep(2 * attempt)
    raise RuntimeError(f"Failed to download {url}: {last_err}")


def stage(out_dir: str, with_ffmpeg: bool = True, with_qjs: bool = True) -> str:
    out_dir = os.path.abspath(out_dir)
    if os.path.normcase(out_dir) == os.path.normcase(ANDROID_DIR):
        raise ValueError("Output directory must be separate from source android/ folder")

    # Preserve .buildozer cache if rebuilding inside the same staging directory
    os.makedirs(out_dir, exist_ok=True)

    for rel in ("app.py", "media_downloader.py"):
        shutil.copy2(os.path.join(ROOT, rel), os.path.join(out_dir, rel))

    for rel in ("main.py", "android_storage.py", "buildozer.spec"):
        shutil.copy2(os.path.join(ANDROID_DIR, rel), os.path.join(out_dir, rel))

    for folder in ("templates", "static"):
        src = os.path.join(ROOT, folder)
        dst = os.path.join(out_dir, folder)
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    libs_dir = os.path.join(out_dir, "libs", "arm64-v8a")
    os.makedirs(libs_dir, exist_ok=True)

    if with_ffmpeg:
        for fname in FFMPEG_FILES:
            dest = os.path.join(libs_dir, fname)
            if not os.path.exists(dest):
                _download(f"{FFMPEG_BASE_URL}/{fname}", dest)

    if with_qjs:
        qjs_dest = os.path.join(libs_dir, "libqjs.so")
        if not os.path.exists(qjs_dest):
            _download(QJS_URL, qjs_dest)

    # Disable add_libs if no .so files were staged so buildozer stays happy
    staged_libs = [f for f in os.listdir(libs_dir) if f.endswith(".so")]
    if not staged_libs:
        spec_path = os.path.join(out_dir, "buildozer.spec")
        spec_txt = open(spec_path, encoding="utf-8").read()
        spec_txt = spec_txt.replace(
            "android.add_libs_arm64_v8a = libs/arm64-v8a/*.so",
            "# android.add_libs_arm64_v8a disabled (no native libs staged)",
        )
        with open(spec_path, "w", encoding="utf-8") as fh:
            fh.write(spec_txt)

    required = [
        "main.py",
        "app.py",
        "media_downloader.py",
        "android_storage.py",
        "buildozer.spec",
        os.path.join("templates", "index.html"),
        os.path.join("static", "icons", "icon-512.png"),
    ]
    missing = [r for r in required if not os.path.exists(os.path.join(out_dir, r))]
    if missing:
        raise RuntimeError(f"Staging failed; missing: {missing}")

    print(f"Staged Android project at: {out_dir}")
    print(f"Packaged arm64-v8a libs : {staged_libs or ['none']}")
    return out_dir


def main():
    ap = argparse.ArgumentParser(description="Stage DinoFetch Android build directory")
    ap.add_argument("--out", default=os.path.join(ROOT, "build", "android"),
                    help="Staging directory (default: build/android)")
    ap.add_argument("--skip-ffmpeg", action="store_true",
                    help="Skip downloading arm64 ffmpeg binaries")
    ap.add_argument("--skip-qjs", action="store_true",
                    help="Skip downloading arm64 QuickJS binary")
    args = ap.parse_args()
    stage(args.out, with_ffmpeg=not args.skip_ffmpeg, with_qjs=not args.skip_qjs)


if __name__ == "__main__":
    main()
