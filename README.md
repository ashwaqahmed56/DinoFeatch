# 🦖 DinoFetch v2.0

Download **YouTube / Instagram / Facebook** as **Video (MP4)** or **Audio (MP3)**.
Runs as a Windows `.exe`, a web/PWA server, CLI, or a standalone Android `.apk`.

```
downloads/
  youtube/      <- YouTube files
  instagram/    <- Instagram reels
  facebook/     <- Facebook reels
```

## 🤖 Android APK (GitHub Actions or WSL2)

Push this repository to GitHub and the workflow in [android-apk.yml](.github/workflows/android-apk.yml) automatically builds:
- `DinoFetch-Android-arm64.apk` (on `ubuntu-latest`, bundled with `yt-dlp`, `yt-dlp-ejs`, `ffmpeg`, and `QuickJS`)
- `DinoFetch.exe` (on `windows-latest`)

Both are attached to workflow artifacts and GitHub Release `v2.0`.

On Android:
- Downloads automatically export to your phone's public **`Download/DinoFetch/<platform>/`** folder via `MediaStore.Downloads` (Android 10+) or `Environment.DIRECTORY_DOWNLOADS` (Android 7–9).
- Use the **SAVE** button in the Local Storage list to re-export any saved file to `Download/DinoFetch/`.

### Building the APK locally with WSL2 (Ubuntu)

Buildozer requires Linux (not native Windows). Inside **WSL2 (Ubuntu)**:

```bash
sudo apt-get update && sudo apt-get install -y \
  ant autoconf automake autopoint build-essential ccache cmake git lbzip2 \
  libffi-dev libltdl-dev libncurses-dev libssl-dev libtool lld openjdk-17-jdk \
  patch patchelf pkg-config python3-pip python3-venv unzip zip zlib1g-dev gettext
python3 -m venv ~/.buildozer-venv && source ~/.buildozer-venv/bin/activate
pip install --upgrade pip buildozer "cython<3.2" packaging
bash android/build_apk.sh
```

Output: `dist/DinoFetch-*.apk`.

## 🪟 Windows — `DinoFetch.exe`

Double-click **`dist\DinoFetch.exe`**. A standalone native window opens — no
browser, no server, no console.

- Paste a link, pick **AUTO** (or YouTube / Instagram / Facebook), choose
  Video or Audio, set the bitrate for audio, hit **execute**.
- Live progress bar + file name, log line, and a library of everything saved.
- Double-click any saved file in the list to reveal it in Explorer.
- `[open folder]` opens `downloads\` next to the exe.
- Includes Python, `yt-dlp`, `yt-dlp-ejs`, and `ffmpeg`.

**Rebuild the exe** after changing any code:

```bat
build_exe.bat
```

Output: `dist\DinoFetch.exe` (single file).

### Phone browser access (optional)

`app.py` serves the same engine over your local WiFi:

```bat
python app.py
```

It prints a LAN address (`http://192.168.1.5:5000`) for phones on the same WiFi.

## ⌨️ Terminal version

```bat
python download.py
```

```bat
:: YouTube audio playlist (with range)
python download.py --url "https://www.youtube.com/playlist?list=ID" --mode audio --quality 192 --start 1 --end 5

:: YouTube video
python download.py --url "https://youtu.be/VIDEO_ID" --mode video

:: Instagram reel
python download.py --url "https://www.instagram.com/reel/XXX/" --platform instagram --mode video

:: Facebook reel
python download.py --url "https://www.facebook.com/reel/XXX" --platform facebook --mode video

:: Private reels (login needed)
python download.py --url "REEL_URL" --platform instagram --mode video --cookies cookies.txt

:: Show the library
python download.py --list
```

> `cookies.txt` comes from the browser extension "Get cookies.txt LOCALLY".

## 🔧 Run from source

```bat
pip install -r requirements.txt
python app.py
```

## 📁 Project layout

```
gui.py                      native Windows app (this is what DinoFetch.exe runs)
app.py                      Flask server (WiFi LAN + Android WebView)
media_downloader.py         yt-dlp core: platform detection, formats, output folders
download.py                 terminal front-end
templates/index.html        web UI (phone / Android)
static/                     PWA manifest, service worker, icons
android/main.py             Android WebView entry point
android/android_storage.py  Android MediaStore public Downloads exporter
android/buildozer.spec      Buildozer / python-for-android configuration
android/prepare_android.py  stages app + arm64 ffmpeg/QuickJS into build/android
android/build_apk.sh        one-command WSL2 / Linux APK build script
.github/workflows/          GitHub Actions Windows EXE + Android APK automation
DinoFetch.spec              PyInstaller build recipe
build_exe.bat               one-click exe build
```

## ⚖️ Notes

Personal / fair-use only. Respect the ToS and copyright of YouTube, Instagram and
Facebook. `ffmpeg` is bundled via `imageio-ffmpeg` in the Windows build and
`yausername/youtubedl-android` prebuilt `arm64-v8a` libs in the Android APK build.
