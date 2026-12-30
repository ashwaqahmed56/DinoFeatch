# 🦖 DinoFetch v2.0.1

Download **YouTube / Instagram / Facebook** playlists or single links as **Video (MP4)** or **Audio (MP3)**.
Runs as an Android app (`.apk`), Windows desktop app (`.exe`), web/PWA server, or CLI.

Developed by **Ashwaq Ahmed**.

---

## 📦 Releases — What to Download (and What Gets Uploaded)

Go to the [**Latest Releases page**](https://github.com/ashwaqahmed56/DinoFeatch/releases/latest):

| File on Release `v2.0.1` | Who needs it | What to do |
| --- | --- | --- |
| **`DinoFetch-Android-arm64.apk`** | **Android phones** (`arm64`) | **Download & tap to install** on your phone. For later updates, just tap **`[check for updates]`** inside the app footer. |
| **`DinoFetch.exe`** | **Windows PCs** | **Download & double-click** to open the desktop app (`downloads\` folder is created next to it). |
| `apk-version.json` | *Auto-updater only* | **Do not download** — the Android app reads this file automatically when checking for updates. |
| `Source code (zip)` / `(tar.gz)` | *Developers only* | **Do not download** unless you want to run or edit the Python code directly. |

### How new releases are added (automated)
- You do **not** need to upload APK/EXE files to Releases by hand.
- Every `git push` to `main` runs [.github/workflows/android-apk.yml](.github/workflows/android-apk.yml), which automatically builds **`DinoFetch.exe`**, **`DinoFetch-Android-arm64.apk`**, and **`apk-version.json`** and overwrites them on Release `v2.0.1`.
- **Upgrading an old phone install:** Builds from commit `41e86c8` onward share [android/debug.keystore](android/debug.keystore), so updates install in-place without uninstalling. If you still have an older build from before that commit and Android says *"package conflicts with an existing package"*, uninstall DinoFetch once (Settings → Apps → DinoFetch → Uninstall) and install the latest `DinoFetch-Android-arm64.apk` from Releases.

---

```
downloads/
  youtube/      <- YouTube files
  instagram/    <- Instagram reels
  facebook/     <- Facebook reels
```

## 🤖 Android APK Features & Local Build (WSL2)

GitHub Actions (`ubuntu-24.04`) builds `DinoFetch-Android-arm64.apk` automatically with `yt-dlp`, `yt-dlp-ejs`, `ffmpeg`, `QuickJS`, and an Android foreground download service.

On Android:
- Downloads save directly into **`Download/DinoFetch/<platform>/`** via `MediaStore.Downloads` (Android 10+) or `Environment.DIRECTORY_DOWNLOADS` (Android 7–9), without keeping duplicate copies inside private app storage.
- Use **`OPEN`** in **`[2] DOWNLOADS`** to open any saved video/audio/ZIP directly (`RETRY` only appears if an export failed).
- Playlists continue downloading in the background even when switching apps.
- Tap **`[check for updates]`** in the footer to auto-download newer APK releases inside the app and launch Android's installer.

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
android/main.py             Android launcher (permissions, foreground service + picker bridge)
android/service_engine.py   Android DataSync foreground service running the Flask server
android/android_storage.py  Android MediaStore Downloads exporter, wakelock, file open & APK installer
android/p4a_hook.py         Custom dark boot screen + eliminates Android WebView white flash
android/patch_buildozer.py  Filters preview SDK build-tools RC versions during CI builds
android/buildozer.spec      Buildozer / python-for-android configuration
android/debug.keystore      Persistent debug signing keystore for seamless in-place APK updates
android/prepare_android.py  Stages app + arm64 ffmpeg/QuickJS into build/android
android/build_apk.sh        One-command WSL2 / Linux APK build script
.github/workflows/          GitHub Actions Windows EXE + Android APK automation
DinoFetch.spec              PyInstaller build recipe
build_exe.bat               one-click exe build
```

## ⚖️ Notes

Personal / fair-use only. Respect the ToS and copyright of YouTube, Instagram and
Facebook. `ffmpeg` is bundled via `imageio-ffmpeg` in the Windows build and
`yausername/youtubedl-android` prebuilt `arm64-v8a` libs in the Android APK build.
