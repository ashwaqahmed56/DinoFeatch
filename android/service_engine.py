"""
DinoFetch — Android Foreground Service entrypoint (:service_engine).

Runs the Flask server + yt-dlp download engine inside an Android foreground
service (foregroundServiceType="dataSync") so large playlists continue
downloading smoothly while the user switches to other apps or locks the screen.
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

from app import app as flask_app  # noqa: E402
from media_downloader import FFMPEG_EXE, PLATFORM_FOLDERS  # noqa: E402


def main():
    for folder in PLATFORM_FOLDERS.values():
        os.makedirs(folder, exist_ok=True)
    # Remove the startup foreground notification while idle (re-shown only during active downloads).
    try:
        from android_storage import set_service_notification_visible

        set_service_notification_visible(False)
    except Exception:
        pass
    print(
        f"DinoFetch service listening on http://127.0.0.1:{PORT} "
        f"(ffmpeg={'yes' if FFMPEG_EXE else 'no'})",
        flush=True,
    )
    flask_app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
