"""
DinoFetch — Android entry point.

The python-for-android `webview` bootstrap runs this file, pings
http://127.0.0.1:5000 until it answers, then opens it in a native WebView.
"""
import os
import sys

PORT = 5000

APP_ROOT = (
    os.environ.get("ANDROID_ARGUMENT")
    or os.environ.get("ANDROID_APP_PATH")
    or os.path.dirname(os.path.abspath(__file__))
)

if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

try:
    from jnius import autoclass

    autoclass("org.kivy.android.PythonActivity").mOpenExternalLinksInBrowser = True
except Exception as exc:
    print("External link setup skipped:", exc, flush=True)

try:
    from android_storage import ensure_runtime_permissions

    ensure_runtime_permissions()
except Exception as exc:
    print("Permission check skipped:", exc, flush=True)

from app import app as flask_app  # noqa: E402
from media_downloader import FFMPEG_EXE, PLATFORM_FOLDERS  # noqa: E402


def main():
    for folder in PLATFORM_FOLDERS.values():
        os.makedirs(folder, exist_ok=True)
    print(
        f"DinoFetch serving http://127.0.0.1:{PORT} from {APP_ROOT} "
        f"(ffmpeg={'yes' if FFMPEG_EXE else 'no'})",
        flush=True,
    )
    flask_app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
