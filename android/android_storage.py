"""
Android storage & runtime helpers for DinoFetch (python-for-android + pyjnius).

Safe to import on desktop/tests: pyjnius is imported lazily inside Android checks.
"""
import os
import shutil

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
