[app]

# (str) Title of your application
title = DinoFetch

# (str) Package name
package.name = dinofetch

# (str) Package domain (needed for android/ios packaging)
package.domain = org.dinofetch

# (str) Source code where main.py lives (staged by android/prepare_android.py)
source.dir = .

# (str) File extensions to include — the web UI + icons + Python code
source.include_exts = py,html,js,webmanifest,png,ico,svg,css,json

# (str) Application versioning (method 1)
version = 2.0.1

# (int) Monotonic versionCode (overridden by CI run number so APKs update in-place)
android.numeric_version = 100

# (str) App icon & dark presplash screen
icon.filename = static/icons/icon-512.png
presplash.filename = static/icons/presplash.png
android.presplash_color = #0b0e0d

# (list) Application requirements
#   python3 + flask -> python-for-android picks the `webview` bootstrap.
#   yt-dlp-ejs + websockets + pycryptodome enable full yt-dlp JS/HLS support.
#   ffmpeg + qjs native binaries are packaged via android.add_libs_arm64_v8a.
requirements = python3,openssl,pyjnius,flask,yt-dlp,yt-dlp-ejs,certifi,urllib3,requests,mutagen,websockets,pycryptodome

# (list) Background Foreground Service for uninterrupted playlist downloads
services = engine:service_engine.py:foreground:foregroundServiceType=dataSync

# (str) Supported orientation
orientation = portrait

# (list) Permissions
android.permissions = INTERNET,ACCESS_NETWORK_STATE,WAKE_LOCK,FOREGROUND_SERVICE,FOREGROUND_SERVICE_DATA_SYNC,POST_NOTIFICATIONS,REQUEST_INSTALL_PACKAGES,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE

# (bool) Keep screen/CPU awake while DinoFetch is open for downloads
android.wakelock = True

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0

#
# Android specific section
#

# (int) Target Android API
android.api = 34

# (int) Minimum API your APK will support
android.minapi = 24

# (str) Android NDK version to use
android.ndk = 25b

# (int) Android NDK API to use
android.ndk_api = 24

# (bool) Skip updating Android SDK
android.skip_update = False

# (bool) Automatically accept SDK licenses
android.accept_sdk_license = True

# (str) Target CPU architecture (covers modern Android phones)
android.archs = arm64-v8a

# (bool) Enable Android auto backup
android.allow_backup = True

# (list) Native binaries (libffmpeg.so, libffprobe.so, libffmpeg.zip.so, libqjs.so)
android.add_libs_arm64_v8a = libs/arm64-v8a/*.so

# (str) Release artifact format
android.release_artifact = apk

#
# Python for android (p4a) specific section
#

# (str) Use develop branch for Python 3.14 + Flask/Markupsafe recipe fixes
p4a.branch = develop

# (str) Native WebView bootstrap
p4a.bootstrap = webview

# (int) Port the WebView loads — must match android/service_engine.py
p4a.port = 5000

# (str) Custom p4a hook for DinoFetch loading splash
p4a.hook = p4a_hook.py

#
# Buildozer specific section
#
[buildozer]

# (int) Log level (0 = error only, 1 = info, 2 = debug)
log_level = 2

# (int) Suppress root warning in CI/containers
warn_on_root = 0

# (str) Build artifact storage
build_dir = ./.buildozer
bin_dir = ./bin
