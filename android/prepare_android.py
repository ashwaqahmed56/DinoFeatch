"""
Stage a complete, self-contained Buildozer project for DinoFetch Android APK.

Copies shared Python code + templates/ + static/ + android/ files into the
output directory (default: build/android) and optionally downloads prebuilt
arm64-v8a FFmpeg + runtime shared libraries + QuickJS from
yausername/youtubedl-android so MP3 conversion, 1080p MP4 merging, and
YouTube JS challenges work on-device.

Usage:
  python android/prepare_android.py
  python android/prepare_android.py --out build/android --version-code 115
"""
import argparse
import json
import os
import shutil
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANDROID_DIR = os.path.join(ROOT, "android")

YTDL_ANDROID_FFMPEG_BASE = (
    "https://raw.githubusercontent.com/yausername/youtubedl-android/master/"
    "ffmpeg/src/main/jniLibs/arm64-v8a"
)
YTDL_ANDROID_LIB_BASE = (
    "https://raw.githubusercontent.com/yausername/youtubedl-android/master/"
    "library/src/main/jniLibs/arm64-v8a"
)
FFMPEG_FILES = ("libffmpeg.so", "libffprobe.so", "libffmpeg.zip.so")

# Shared libs needed by libffmpeg.zip.so's codecs/crypto that live in libpython.zip.so
EXTRA_RUNTIME_PREFIXES = (
    "usr/lib/libc++_shared.so",
    "usr/lib/libandroid-support.so",
    "usr/lib/libandroid-posix-semaphore.so",
    "usr/lib/libbz2.so",
    "usr/lib/libcrypto.so",
    "usr/lib/libexpat.so",
    "usr/lib/liblzma.so",
    "usr/lib/libz.so",
)


def _download(url: str, dest: str, retries: int = 3) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            print(f"Downloading {os.path.basename(dest)} (attempt {attempt}/{retries})...")
            req = urllib.request.Request(url, headers={"User-Agent": "DinoFetch-Build/2.0.1"})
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


def _need_extra_runtime_lib(name: str) -> bool:
    return any(name == p or name.startswith(p + ".") for p in EXTRA_RUNTIME_PREFIXES)


def merge_ffmpeg_runtime_deps(ffmpeg_zip_path: str, python_zip_path: str) -> int:
    """
    Merge missing runtime .so dependencies (libc++_shared.so, libandroid-support.so,
    libcrypto.so.3, libexpat.so.1, etc.) from libpython.zip.so into libffmpeg.zip.so
    so libffmpeg.so / libffprobe.so are 100% self-contained on Android.
    """
    with zipfile.ZipFile(ffmpeg_zip_path, "r") as ff_in:
        existing = {info.filename for info in ff_in.infolist()}

    with zipfile.ZipFile(python_zip_path, "r") as py_in:
        to_add = [
            info
            for info in py_in.infolist()
            if _need_extra_runtime_lib(info.filename) and info.filename not in existing
        ]
        if not to_add:
            return 0

        tmp_zip = ffmpeg_zip_path + ".merged.tmp"
        try:
            with zipfile.ZipFile(ffmpeg_zip_path, "r") as ff_in, zipfile.ZipFile(
                tmp_zip, "w", compression=zipfile.ZIP_DEFLATED
            ) as out_zf:
                for info in ff_in.infolist():
                    out_zf.writestr(info, ff_in.read(info.filename))
                for info in to_add:
                    out_zf.writestr(info, py_in.read(info.filename))
            os.replace(tmp_zip, ffmpeg_zip_path)
        finally:
            if os.path.exists(tmp_zip):
                os.remove(tmp_zip)
        return len(to_add)


def stage(
    out_dir: str,
    with_ffmpeg: bool = True,
    with_qjs: bool = True,
    version_code: int | None = None,
) -> str:
    out_dir = os.path.abspath(out_dir)
    if os.path.normcase(out_dir) == os.path.normcase(ANDROID_DIR):
        raise ValueError("Output directory must be separate from source android/ folder")

    os.makedirs(out_dir, exist_ok=True)

    for rel in ("app.py", "media_downloader.py"):
        shutil.copy2(os.path.join(ROOT, rel), os.path.join(out_dir, rel))

    for rel in ("main.py", "service_engine.py", "android_storage.py", "buildozer.spec", "p4a_hook.py"):
        shutil.copy2(os.path.join(ANDROID_DIR, rel), os.path.join(out_dir, rel))

    for folder in ("templates", "static"):
        src = os.path.join(ROOT, folder)
        dst = os.path.join(out_dir, folder)
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    if version_code is not None:
        spec_path = os.path.join(out_dir, "buildozer.spec")
        spec_txt = open(spec_path, encoding="utf-8").read()
        spec_txt = spec_txt.replace(
            "android.numeric_version = 100",
            f"android.numeric_version = {int(version_code)}",
        )
        with open(spec_path, "w", encoding="utf-8") as fh:
            fh.write(spec_txt)

    with open(os.path.join(out_dir, "build_info.json"), "w", encoding="utf-8") as fh:
        json.dump(
            {
                "version": "2.0.1",
                "version_code": int(version_code or 100),
            },
            fh,
        )

    libs_dir = os.path.join(out_dir, "libs", "arm64-v8a")
    os.makedirs(libs_dir, exist_ok=True)

    if with_ffmpeg:
        for fname in FFMPEG_FILES:
            dest = os.path.join(libs_dir, fname)
            if not os.path.exists(dest):
                _download(f"{YTDL_ANDROID_FFMPEG_BASE}/{fname}", dest)

        ffmpeg_zip = os.path.join(libs_dir, "libffmpeg.zip.so")
        with zipfile.ZipFile(ffmpeg_zip, "r") as zf:
            has_cpp = "usr/lib/libc++_shared.so" in zf.namelist()
        if not has_cpp:
            py_zip_cache = os.path.join(out_dir, ".cache_libpython.zip.so")
            try:
                if not os.path.exists(py_zip_cache):
                    _download(f"{YTDL_ANDROID_LIB_BASE}/libpython.zip.so", py_zip_cache)
                added = merge_ffmpeg_runtime_deps(ffmpeg_zip, py_zip_cache)
                print(f"Merged {added} runtime .so entries into libffmpeg.zip.so")
            finally:
                if os.path.exists(py_zip_cache):
                    os.remove(py_zip_cache)

    if with_qjs:
        qjs_dest = os.path.join(libs_dir, "libqjs.so")
        # Always ensure Android Bionic libqjs.so from youtubedl-android (~916 KB)
        if not os.path.exists(qjs_dest) or os.path.getsize(qjs_dest) > 1_500_000:
            _download(f"{YTDL_ANDROID_LIB_BASE}/libqjs.so", qjs_dest)

    staged_libs = sorted(f for f in os.listdir(libs_dir) if f.endswith(".so"))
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
        "service_engine.py",
        "app.py",
        "media_downloader.py",
        "android_storage.py",
        "p4a_hook.py",
        "buildozer.spec",
        os.path.join("templates", "index.html"),
        os.path.join("static", "icons", "icon-512.png"),
        os.path.join("static", "icons", "presplash.png"),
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
    ap.add_argument("--version-code", type=int, default=None,
                    help="Override android.numeric_version in staged buildozer.spec")
    ap.add_argument("--skip-ffmpeg", action="store_true",
                    help="Skip downloading arm64 ffmpeg binaries")
    ap.add_argument("--skip-qjs", action="store_true",
                    help="Skip downloading arm64 QuickJS binary")
    args = ap.parse_args()
    stage(
        args.out,
        with_ffmpeg=not args.skip_ffmpeg,
        with_qjs=not args.skip_qjs,
        version_code=args.version_code,
    )


if __name__ == "__main__":
    main()
