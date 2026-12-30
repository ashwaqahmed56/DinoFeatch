"""
DinoFetch — Android Activity entry point.

Requests runtime permissions, starts the background Foreground Service
(ServiceEngine) which serves Flask on 127.0.0.1:5000, and exposes a tiny
loopback helper on 127.0.0.1:5001 for Activity-only intents (file picker).
Falls back to in-process Flask on :5000 if the service fails to bind in time.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import sys
import time

PORT = 5000
PICKER_PORT = 5001

APP_ROOT = (
    os.environ.get("ANDROID_ARGUMENT")
    or os.environ.get("ANDROID_APP_PATH")
    or os.path.dirname(os.path.abspath(__file__))
)

if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

try:
    from jnius import autoclass  # type: ignore[import-not-found]

    autoclass("org.kivy.android.PythonActivity").mOpenExternalLinksInBrowser = True
except Exception as exc:
    print("External link setup skipped:", exc, flush=True)

try:
    from android_storage import ensure_runtime_permissions

    ensure_runtime_permissions()
except Exception as exc:
    print("Permission check skipped:", exc, flush=True)


def _port_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _start_foreground_service() -> bool:
    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        if activity is None:
            return False
        ServiceEngine = autoclass("org.dinofetch.dinofetch.ServiceEngine")
        ServiceEngine.start(
            activity,
            "",
            "DinoFetch",
            "Ready for background downloads",
            "",
        )
        return True
    except Exception as exc:
        print("Foreground service launch warning:", exc, flush=True)
        return False


def _serve_picker_bridge():
    from android_storage import pick_cookies_file_via_picker

    class _PickerHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path != "/pick-cookies":
                self.send_response(404)
                self.end_headers()
                return
            res = pick_cookies_file_via_picker()
            body = json.dumps(res).encode("utf-8")
            self.send_response(200 if res.get("picked") else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", PICKER_PORT), _PickerHandler)
    print(f"DinoFetch Activity picker bridge listening on 127.0.0.1:{PICKER_PORT}", flush=True)
    server.serve_forever()


def main():
    started = _start_foreground_service()
    if started:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if _port_open(PORT):
                _serve_picker_bridge()
                return
            time.sleep(0.2)
        print("Service did not answer on :5000 in 10s; falling back to in-process Flask", flush=True)

    from app import app as flask_app
    from media_downloader import PLATFORM_FOLDERS

    for folder in PLATFORM_FOLDERS.values():
        os.makedirs(folder, exist_ok=True)
    flask_app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
