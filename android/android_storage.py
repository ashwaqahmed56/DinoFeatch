"""
Android storage & runtime helpers for DinoFetch (python-for-android + pyjnius).

Safe to import on desktop/tests: pyjnius is imported lazily inside Android checks.
"""
import os
import shutil
import threading

_PICK_REQUEST_CODE = 42091
_MAX_COOKIE_BYTES = 2 * 1024 * 1024
_PICK_LOCK = threading.Lock()

_MIME_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".zip": "application/zip",
}
_CHUNK_SIZE = 64 * 1024


def is_android() -> bool:
    return bool(
        os.environ.get("ANDROID_ARGUMENT")
        or os.environ.get("ANDROID_PRIVATE")
        or os.environ.get("ANDROID_APP_PATH")
    )


def _get_activity():
    from jnius import autoclass

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    return PythonActivity.mActivity


def get_native_lib_dir() -> str | None:
    if not is_android():
        return None
    try:
        activity = _get_activity()
        if activity is None:
            return None
        return activity.getApplicationInfo().nativeLibraryDir
    except Exception:
        return None


def get_files_dir() -> str | None:
    if not is_android():
        return None
    try:
        activity = _get_activity()
        if activity is None:
            return os.environ.get("ANDROID_PRIVATE")
        return activity.getFilesDir().getAbsolutePath()
    except Exception:
        return os.environ.get("ANDROID_PRIVATE")


def ensure_runtime_permissions() -> bool:
    """
    On Android 7-9 (API < 29), request legacy external storage permission if needed.
    Android 10+ (API >= 29) uses MediaStore.Downloads with zero storage permissions.
    """
    if not is_android():
        return True
    try:
        from jnius import autoclass

        VERSION = autoclass("android.os.Build$VERSION")
        VERSION_CODES = autoclass("android.os.Build$VERSION_CODES")
        if VERSION.SDK_INT >= VERSION_CODES.Q:
            return True

        activity = _get_activity()
        if activity is None:
            return False
        Manifest_perm = autoclass("android.Manifest$permission")
        PackageManager = autoclass("android.content.pm.PackageManager")
        write_perm = Manifest_perm.WRITE_EXTERNAL_STORAGE
        read_perm = Manifest_perm.READ_EXTERNAL_STORAGE
        if activity.checkSelfPermission(write_perm) == PackageManager.PERMISSION_GRANTED:
            return True
        activity.requestPermissions([write_perm, read_perm])
        return False
    except Exception:
        return False


def _mime_for(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return _MIME_TYPES.get(ext, "application/octet-stream")


def export_to_public_downloads(source_path: str, platform: str = "youtube") -> dict:
    """
    Export a downloaded media file into the phone's public Downloads/DinoFetch/<platform>/ folder.
    Uses MediaStore.Downloads on Android 10+ (API 29+) and Environment.DIRECTORY_DOWNLOADS
    + MediaScannerConnection on Android 7-9 (API 24-28).
    """
    if not os.path.isfile(source_path):
        return {"exported": False, "error": f"Source file missing: {source_path}"}
    if not is_android():
        return {"exported": False, "error": "Not running on Android"}

    plat = (platform or "youtube").strip().lower()
    if plat not in ("youtube", "instagram", "facebook"):
        plat = "other"

    filename = os.path.basename(source_path)
    mime_type = _mime_for(source_path)
    rel_location = f"Download/DinoFetch/{plat}/{filename}"

    try:
        from jnius import autoclass, cast

        activity = _get_activity()
        if activity is None:
            return {"exported": False, "error": "Android activity not ready"}
        context = cast("android.content.Context", activity.getApplicationContext())
        VERSION = autoclass("android.os.Build$VERSION")
        VERSION_CODES = autoclass("android.os.Build$VERSION_CODES")
        Environment = autoclass("android.os.Environment")

        if VERSION.SDK_INT >= VERSION_CODES.Q:
            Integer = autoclass("java.lang.Integer")
            ContentValues = autoclass("android.content.ContentValues")
            MediaStore_Downloads = autoclass("android.provider.MediaStore$Downloads")
            MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")

            resolver = context.getContentResolver()
            rel_dir = f"{Environment.DIRECTORY_DOWNLOADS}/DinoFetch/{plat}"

            values = ContentValues()
            values.put(MediaColumns.DISPLAY_NAME, filename)
            values.put(MediaColumns.MIME_TYPE, mime_type)
            values.put(MediaColumns.RELATIVE_PATH, rel_dir)
            values.put(MediaColumns.IS_PENDING, Integer(1))

            uri = resolver.insert(MediaStore_Downloads.EXTERNAL_CONTENT_URI, values)
            if uri is None:
                return {"exported": False, "error": "MediaStore insert returned null"}

            try:
                out_stream = resolver.openOutputStream(uri)
                if out_stream is None:
                    raise RuntimeError("Could not open MediaStore output stream")
                try:
                    with open(source_path, "rb") as src:
                        while True:
                            chunk = src.read(_CHUNK_SIZE)
                            if not chunk:
                                break
                            out_stream.write(chunk)
                    out_stream.flush()
                finally:
                    out_stream.close()

                done_values = ContentValues()
                done_values.put(MediaColumns.IS_PENDING, Integer(0))
                resolver.update(uri, done_values, None, None)
                return {
                    "exported": True,
                    "location": rel_location,
                    "uri": uri.toString(),
                }
            except Exception:
                try:
                    resolver.delete(uri, None, None)
                except Exception:
                    pass
                raise

        # Legacy Android 7-9 (API 24-28)
        ensure_runtime_permissions()
        downloads_root = Environment.getExternalStoragePublicDirectory(
            Environment.DIRECTORY_DOWNLOADS
        ).getAbsolutePath()
        dest_dir = os.path.join(downloads_root, "DinoFetch", plat)
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, filename)
        with open(source_path, "rb") as src, open(dest_path, "wb") as dst:
            shutil.copyfileobj(src, dst, _CHUNK_SIZE)

        try:
            MediaScannerConnection = autoclass("android.media.MediaScannerConnection")
            MediaScannerConnection.scanFile(context, [dest_path], [mime_type], None)
        except Exception:
            pass

        return {
            "exported": True,
            "location": rel_location,
            "path": dest_path,
        }
    except Exception as exc:
        return {"exported": False, "error": str(exc)}


def pick_cookies_file_via_picker(timeout: float = 120.0) -> dict:
    """
    Launch Android's native ACTION_OPEN_DOCUMENT picker via PythonActivity and
    read the chosen cookies.txt file via ContentResolver.
    """
    if not is_android():
        return {"picked": False, "error": "Not running on Android"}

    if not _PICK_LOCK.acquire(blocking=False):
        return {"picked": False, "error": "File picker is already open"}

    try:
        from jnius import PythonJavaClass, autoclass, cast, java_method

        activity = _get_activity()
        if activity is None:
            return {"picked": False, "error": "Android activity not ready"}

        Activity = autoclass("android.app.Activity")
        Intent = autoclass("android.content.Intent")

        done_ev = threading.Event()
        outcome = {"result_code": None, "intent": None}

        class _ResultListener(PythonJavaClass):
            __javainterfaces__ = ["org/kivy/android/PythonActivity$ActivityResultListener"]
            __javacontext__ = "app"

            @java_method("(IILandroid/content/Intent;)V")
            def onActivityResult(self, request_code, result_code, data):
                if request_code == _PICK_REQUEST_CODE:
                    outcome["result_code"] = result_code
                    outcome["intent"] = data
                    done_ev.set()

        listener = _ResultListener()
        activity.registerActivityResultListener(listener)
        try:
            intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.setType("*/*")
            intent.putExtra(Intent.EXTRA_MIME_TYPES, ["text/plain", "text/*"])
            activity.startActivityForResult(intent, _PICK_REQUEST_CODE)

            if not done_ev.wait(timeout=timeout):
                return {"picked": False, "error": "File picker timed out"}

            if outcome["result_code"] != Activity.RESULT_OK or outcome["intent"] is None:
                return {"picked": False, "cancelled": True, "error": "Cancelled"}

            uri = outcome["intent"].getData()
            if uri is None:
                return {"picked": False, "error": "No file selected"}

            context = cast("android.content.Context", activity.getApplicationContext())
            resolver = context.getContentResolver()
            in_stream = resolver.openInputStream(uri)
            if in_stream is None:
                return {"picked": False, "error": "Could not open selected file"}

            chunks = []
            total = 0
            try:
                buf = bytearray(8192)
                while True:
                    n = in_stream.read(buf)
                    if n is None or n <= 0:
                        break
                    total += n
                    if total > _MAX_COOKIE_BYTES:
                        return {"picked": False, "error": "Selected file is too large (max 2 MB)"}
                    chunks.append(bytes(buf[:n]))
            finally:
                in_stream.close()

            text = b"".join(chunks).decode("utf-8", errors="replace")
            return {"picked": True, "content": text}
        finally:
            try:
                activity.unregisterActivityResultListener(listener)
            except Exception:
                pass
    except Exception as exc:
        return {"picked": False, "error": str(exc)}
    finally:
        _PICK_LOCK.release()
