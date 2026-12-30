"""
Android storage, permissions, wakelock, file-open, and APK update helpers
for DinoFetch (python-for-android + pyjnius).

Safe to import on desktop/tests: pyjnius is imported lazily inside Android checks.
"""
import os
import shutil
import threading

_MIME_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".zip": "application/zip",
    ".apk": "application/vnd.android.package-archive",
}
_CHUNK_SIZE = 1024 * 1024
_PICK_REQUEST_CODE = 42091
_MAX_COOKIE_BYTES = 2 * 1024 * 1024
_PICK_LOCK = threading.Lock()
_WAKELOCK_LOCK = threading.Lock()
_CPU_WAKELOCK = None


def is_android() -> bool:
    return bool(
        os.environ.get("ANDROID_ARGUMENT")
        or os.environ.get("ANDROID_PRIVATE")
        or os.environ.get("ANDROID_APP_PATH")
    )


def _get_activity():
    from jnius import autoclass  # type: ignore[import-not-found]

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    return PythonActivity.mActivity


def _get_context():
    """Return running Android Activity or PythonService Context."""
    from jnius import autoclass, cast  # type: ignore[import-not-found]

    activity = _get_activity()
    if activity is not None:
        return cast("android.content.Context", activity.getApplicationContext())
    try:
        PythonService = autoclass("org.kivy.android.PythonService")
        svc = PythonService.mService
        if svc is not None:
            return cast("android.content.Context", svc.getApplicationContext())
    except Exception:
        pass
    return None


def get_native_lib_dir() -> str | None:
    if not is_android():
        return None
    try:
        ctx = _get_context()
        if ctx is None:
            return None
        return ctx.getApplicationInfo().nativeLibraryDir
    except Exception:
        return None


def get_files_dir() -> str | None:
    if not is_android():
        return None
    try:
        ctx = _get_context()
        if ctx is None:
            return os.environ.get("ANDROID_PRIVATE")
        return ctx.getFilesDir().getAbsolutePath()
    except Exception:
        return os.environ.get("ANDROID_PRIVATE")


def ensure_runtime_permissions() -> bool:
    """
    Request runtime permissions on Activity startup:
      - POST_NOTIFICATIONS on Android 13+ (API 33+) for the background download notification
      - WRITE/READ_EXTERNAL_STORAGE on Android 7-9 (API < 29)
    """
    if not is_android():
        return True
    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        activity = _get_activity()
        if activity is None:
            return False

        VERSION = autoclass("android.os.Build$VERSION")
        VERSION_CODES = autoclass("android.os.Build$VERSION_CODES")
        Manifest_perm = autoclass("android.Manifest$permission")
        PackageManager = autoclass("android.content.pm.PackageManager")

        needed = []
        if VERSION.SDK_INT >= 33:
            notif_perm = Manifest_perm.POST_NOTIFICATIONS
            if activity.checkSelfPermission(notif_perm) != PackageManager.PERMISSION_GRANTED:
                needed.append(notif_perm)

        if VERSION.SDK_INT < VERSION_CODES.Q:
            for perm in (Manifest_perm.WRITE_EXTERNAL_STORAGE, Manifest_perm.READ_EXTERNAL_STORAGE):
                if activity.checkSelfPermission(perm) != PackageManager.PERMISSION_GRANTED:
                    needed.append(perm)

        if needed:
            activity.requestPermissions(needed)
            return False
        return True
    except Exception:
        return False


def acquire_cpu_wakelock() -> None:
    """Hold a PARTIAL_WAKE_LOCK while active downloads run so CPU stays awake off-screen."""
    global _CPU_WAKELOCK
    if not is_android():
        return
    with _WAKELOCK_LOCK:
        try:
            if _CPU_WAKELOCK is not None and _CPU_WAKELOCK.isHeld():
                return
            from jnius import autoclass  # type: ignore[import-not-found]

            ctx = _get_context()
            if ctx is None:
                return
            Context = autoclass("android.content.Context")
            PowerManager = autoclass("android.os.PowerManager")
            pm = ctx.getSystemService(Context.POWER_SERVICE)
            wl = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "DinoFetch::DownloadLock")
            wl.setReferenceCounted(False)
            wl.acquire()
            _CPU_WAKELOCK = wl
        except Exception:
            pass


def release_cpu_wakelock() -> None:
    global _CPU_WAKELOCK
    if not is_android():
        return
    with _WAKELOCK_LOCK:
        try:
            if _CPU_WAKELOCK is not None and _CPU_WAKELOCK.isHeld():
                _CPU_WAKELOCK.release()
        except Exception:
            pass
        finally:
            _CPU_WAKELOCK = None


def set_service_notification_visible(active: bool, text: str = "Downloading...") -> bool:
    """
    Hide the persistent Android service notification when idle (STOP_FOREGROUND_REMOVE)
    and re-promote it quietly only while a download is actively running so Android does
    not kill large background playlist downloads.
    """
    if not is_android():
        return False
    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        PythonService = autoclass("org.kivy.android.PythonService")
        svc = PythonService.mService
        if svc is None:
            return False

        VERSION = autoclass("android.os.Build$VERSION")
        Service = autoclass("android.app.Service")
        if not active:
            if VERSION.SDK_INT >= 24:
                svc.stopForeground(Service.STOP_FOREGROUND_REMOVE)
            else:
                svc.stopForeground(True)
            return True

        Context = autoclass("android.content.Context")
        Intent = autoclass("android.content.Intent")
        PendingIntent = autoclass("android.app.PendingIntent")
        Notification_Builder = autoclass("android.app.Notification$Builder")
        PythonActivity = autoclass("org.kivy.android.PythonActivity")

        ctx = svc.getApplicationContext()
        try:
            svc_id = int(svc.getServiceId())
        except Exception:
            svc_id = 1
        channel_id = "dinofetch_downloads"

        if VERSION.SDK_INT >= 26:
            NotificationManager = autoclass("android.app.NotificationManager")
            NotificationChannel = autoclass("android.app.NotificationChannel")
            Notification = autoclass("android.app.Notification")
            mgr = svc.getSystemService(Context.NOTIFICATION_SERVICE)
            if mgr is not None:
                chan = NotificationChannel(
                    channel_id,
                    "Downloads",
                    NotificationManager.IMPORTANCE_LOW,
                )
                chan.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE)
                mgr.createNotificationChannel(chan)
            builder = Notification_Builder(ctx, channel_id)
        else:
            builder = Notification_Builder(ctx)

        intent = Intent(ctx, PythonActivity)
        flags = PendingIntent.FLAG_UPDATE_CURRENT
        if VERSION.SDK_INT >= 23:
            flags |= PendingIntent.FLAG_IMMUTABLE
        p_intent = PendingIntent.getActivity(ctx, 0, intent, flags)

        builder.setContentTitle("DinoFetch")
        builder.setContentText(text)
        builder.setContentIntent(p_intent)
        builder.setSmallIcon(ctx.getApplicationInfo().icon)
        builder.setOngoing(True)
        notif = builder.build()

        if VERSION.SDK_INT >= 29:
            ServiceInfo = autoclass("android.content.pm.ServiceInfo")
            svc.startForeground(svc_id, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        else:
            svc.startForeground(svc_id, notif)
        return True
    except Exception:
        return False


def _mime_for(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return _MIME_TYPES.get(ext, "application/octet-stream")


def export_to_public_downloads(source_path: str, platform: str = "youtube", subdir: str | None = None) -> dict:
    """
    Export a file into the phone's public Download/DinoFetch/<platform>/ folder.
    Uses MediaStore.Downloads on Android 10+ (API 29+) and Environment.DIRECTORY_DOWNLOADS
    + MediaScannerConnection on Android 7-9 (API 24-28).
    """
    if not os.path.isfile(source_path):
        return {"exported": False, "error": f"Source file missing: {source_path}"}
    if not is_android():
        return {"exported": False, "error": "Not running on Android"}

    plat = (subdir if subdir is not None else (platform or "youtube")).strip().lower()
    if subdir is None and plat not in ("youtube", "instagram", "facebook"):
        plat = "other"

    filename = os.path.basename(source_path)
    mime_type = _mime_for(source_path)
    rel_sub = f"DinoFetch/{plat}" if plat else "DinoFetch"
    rel_location = f"Download/{rel_sub}/{filename}"

    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        context = _get_context()
        if context is None:
            return {"exported": False, "error": "Android context not ready"}

        VERSION = autoclass("android.os.Build$VERSION")
        VERSION_CODES = autoclass("android.os.Build$VERSION_CODES")
        Environment = autoclass("android.os.Environment")

        if VERSION.SDK_INT >= VERSION_CODES.Q:
            Integer = autoclass("java.lang.Integer")
            ContentValues = autoclass("android.content.ContentValues")
            MediaStore_Downloads = autoclass("android.provider.MediaStore$Downloads")
            MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")

            resolver = context.getContentResolver()
            rel_dir = f"{Environment.DIRECTORY_DOWNLOADS}/{rel_sub}"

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
                    copied_natively = False
                    try:
                        FileInputStream = autoclass("java.io.FileInputStream")
                        FileUtils = autoclass("android.os.FileUtils")
                        in_stream = FileInputStream(source_path)
                    except Exception:
                        in_stream = None
                    if in_stream is not None:
                        try:
                            FileUtils.copy(in_stream, out_stream)
                            copied_natively = True
                        finally:
                            in_stream.close()
                    if not copied_natively:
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
                    "mime": mime_type,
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
        dest_dir = os.path.join(downloads_root, "DinoFetch", plat) if plat else os.path.join(downloads_root, "DinoFetch")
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
            "mime": mime_type,
        }
    except Exception as exc:
        return {"exported": False, "error": str(exc)}


def open_exported_file(uri_str: str | None = None, mime_type: str | None = None, path: str | None = None) -> dict:
    """Open an exported MediaStore file in Android's default player/viewer."""
    if not is_android():
        return {"opened": False, "error": "Not running on Android"}
    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        context = _get_context()
        if context is None:
            return {"opened": False, "error": "Android context not ready"}

        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")

        if uri_str:
            uri = Uri.parse(uri_str)
            intent = Intent(Intent.ACTION_VIEW)
            intent.setDataAndType(uri, mime_type or "*/*")
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            return {"opened": True}

        if path and os.path.exists(path):
            DownloadManager = autoclass("android.app.DownloadManager")
            intent = Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            return {"opened": True}

        return {"opened": False, "error": "File is no longer available"}
    except Exception as exc:
        return {"opened": False, "error": str(exc)}


def launch_apk_installer(uri_str: str | None = None) -> dict:
    """
    Launch Android's native package installer for a downloaded MediaStore APK URI.
    If unknown-app-sources permission is missing, opens Settings for DinoFetch.
    """
    if not is_android():
        return {"launched": False, "error": "Not running on Android"}
    try:
        from jnius import autoclass  # type: ignore[import-not-found]

        context = _get_context()
        if context is None:
            return {"launched": False, "error": "Android context not ready"}

        VERSION = autoclass("android.os.Build$VERSION")
        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")

        if VERSION.SDK_INT >= 26:
            pm = context.getPackageManager()
            if not pm.canRequestPackageInstalls():
                Settings = autoclass("android.provider.Settings")
                pkg_uri = Uri.parse(f"package:{context.getPackageName()}")
                perm_intent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, pkg_uri)
                perm_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(perm_intent)
                return {
                    "launched": False,
                    "needs_permission": True,
                    "message": "Allow 'Install unknown apps' for DinoFetch, then tap Install Update.",
                }

        if uri_str:
            apk_uri = Uri.parse(uri_str)
            intent = Intent(Intent.ACTION_VIEW)
            intent.setDataAndType(apk_uri, "application/vnd.android.package-archive")
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            return {"launched": True}

        DownloadManager = autoclass("android.app.DownloadManager")
        dm_intent = Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)
        dm_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(dm_intent)
        return {"launched": True, "opened_downloads": True}
    except Exception as exc:
        return {"launched": False, "error": str(exc)}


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
        from jnius import PythonJavaClass, autoclass, cast, java_method  # type: ignore[import-not-found]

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


def save_theme_pref(theme: str) -> bool:
    """Persist last selected UI theme in Android SharedPreferences for the splash loader."""
    clean = (theme or "").strip().lower()
    if clean not in ("tanjiro", "zenitsu", "nezuko", "inosuke"):
        return False
    if not is_android():
        return False
    try:
        ctx = _get_context()
        if ctx is None:
            return False
        prefs = ctx.getSharedPreferences("dinofetch_prefs", 0)
        editor = prefs.edit()
        editor.putString("theme", clean)
        editor.apply()
        return True
    except Exception:
        return False


def load_theme_pref(default: str = "tanjiro") -> str:
    """Read last selected UI theme from Android SharedPreferences."""
    if not is_android():
        return default
    try:
        ctx = _get_context()
        if ctx is None:
            return default
        prefs = ctx.getSharedPreferences("dinofetch_prefs", 0)
        val = str(prefs.getString("theme", default) or default).strip().lower()
        return val if val in ("tanjiro", "zenitsu", "nezuko", "inosuke") else default
    except Exception:
        return default
