"""
DinoFetch — native Windows desktop app.

Double-click DinoFetch.exe: a standalone window, no browser, no server.
Downloads land in the downloads/ folder next to the exe.

The web UI (app.py) is still there for the phone + Android build; this file is
the desktop shell and calls the exact same media_downloader engine.
"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from media_downloader import (BASE_DIR, FFMPEG_EXE, PLATFORM_FOLDERS,
                              clear_cookies, detect_platform, download,
                              get_cookies_status, list_downloads,
                              save_cookies_text)

APP_NAME = "DinoFetch"
VERSION = "2.0.1"


def _enable_dpi_awareness():
    """
    Must run before the first window exists. Without it Windows treats the app as
    DPI-unaware and stretches the rendered bitmap — that is the blurry, pixelated
    text you get on a scaled (125%/150%) display.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:  # Windows 10 1703+
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            return
        except Exception:
            pass
        try:  # Windows 8.1
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_enable_dpi_awareness()

BG = "#0b0e0d"
PANEL = "#121916"
PANEL2 = "#18221e"
WELL = "#070a09"
SAVE_BG = "#16201c"
AMB_DEEP = "#c92a2a"
AMB_TINT = "#193028"
LINE = "#23362e"
GRN = "#18b88a"
CYN = "#f0b429"
TXT = "#f6f1e7"
DIM = "#94a39d"
RED = "#ff6b6b"
AMB = "#f0b429"

PLATFORMS = [
    ("auto", "AUTO"),
    ("youtube", "YOUTUBE"),
    ("instagram", "INSTAGRAM"),
    ("facebook", "FACEBOOK"),
]
VIDEO_QUALITIES = [
    ("best", "Hashira Max  //  4K / 8K"),
    ("2160", "Upper Moon  //  2160p (4K)"),
    ("1440", "Kinoe  //  1440p (2K QHD)"),
    ("1080", "Full HD  //  1080p"),
    ("720", "Standard  //  720p HD"),
    ("480", "Data Saver  //  480p"),
]
QUALITIES = [
    ("128", "Light  //  128 kbps"),
    ("192", "Balanced  //  192 kbps"),
    ("256", "Sharp  //  256 kbps"),
    ("320", "Master  //  320 kbps"),
]
PHOTO_QUALITIES = [
    ("best", "Original Master Resolution"),
]
BROWSERS = [
    (None, "Saved cookies.txt / None"),
    ("firefox", "Firefox (desktop cookies)"),
    ("edge", "Edge (desktop cookies)"),
    ("chrome", "Chrome (desktop cookies)"),
    ("brave", "Brave (desktop cookies)"),
]

FONT = ("Consolas", 11)
FONT_SM = ("Consolas", 10)
FONT_B = ("Consolas", 11, "bold")


def resource_path(*parts) -> str:
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, *parts)


def open_folder(path: str, select_file: str | None = None) -> None:
    """Open a folder in the system file browser, optionally selecting a file on Windows."""
    try:
        os.makedirs(path, exist_ok=True)
        if sys.platform == "win32":
            if select_file and os.path.exists(select_file):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(select_file)])
            else:
                os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            if select_file and os.path.exists(select_file):
                subprocess.Popen(["open", "-R", select_file])
            else:
                subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        messagebox.showerror(APP_NAME, f"Could not open folder:\n{exc}")


# ---------------------------------------------------------------- engine
# No Tk here, so this is testable on its own and safe to call from a thread.

def run_download(url, platform, mode, quality, emit, cookies_from_browser=None):
    """Download in the calling thread, reporting through emit(dict)."""
    try:
        result = download(url, platform=platform, mode=mode, quality=quality,
                          cookies_from_browser=cookies_from_browser,
                          progress_callback=lambda ev: emit(ev), quiet=True)
    except Exception as exc:  # never let a worker die silently
        result = {"success": False, "error": str(exc)}
    emit({"status": "done", "result": result})


# ---------------------------------------------------------------- window

def _Evt(widget):
    """A tiny stand-in so _resize_columns can be called outside a real event."""
    return type("E", (), {"widget": widget})()


class DinoFetchApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events = queue.Queue()
        self.busy = False
        self.platform = "auto"
        self.mode = "video"
        self._video_q_idx = 0
        self._audio_q_idx = 1
        self._pct = 0.0
        self._lib_items: list[tuple[str, str | None]] = []

        root.title(f"{APP_NAME} v{VERSION}")
        root.configure(bg=BG)
        self._center(root, 1380, 820)
        root.minsize(900, 640)

        try:
            root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72.0)
        except Exception:
            pass

        for ico_name in ("icon-transparent.png", "icon-512.png"):
            icon = resource_path("static", "icons", ico_name)
            if os.path.exists(icon):
                try:
                    root.iconphoto(True, tk.PhotoImage(file=icon))
                    break
                except Exception:
                    pass

        self._style()
        self._build()
        self.refresh_library()
        self.root.after(100, self._drain)

    # ---------- helpers ----------
    @staticmethod
    def _center(win, width, height):
        """Fit the window to the screen (sizes are physical pixels once DPI-aware)."""
        win.update_idletasks()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w = max(1040, min(width, int(sw * 0.88)))
        h = max(660, min(height, int(sh * 0.88)))
        x, y = max(0, (sw - w) // 2), max(0, (sh - h) // 2 - 20)
        win.geometry(f"{w}x{h}+{x}+{y}")

    def _style(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TXT,
                        fieldbackground=PANEL2, bordercolor=LINE,
                        lightcolor=LINE, darkcolor=LINE)
        style.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2,
                        foreground=TXT, arrowcolor=TXT, bordercolor=LINE,
                        selectbackground=PANEL2, selectforeground=TXT)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL2)],
                  foreground=[("readonly", TXT)], bordercolor=[("focus", GRN)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", TXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", GRN)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#161618")

    def _panel(self, parent, **kw) -> tk.Frame:
        return tk.Frame(parent, bg=kw.pop("bg", PANEL), highlightbackground=LINE,
                        highlightthickness=1, bd=0, **kw)

    def _label(self, parent, text, color=DIM, font=FONT_SM, padx=0, pady=0,
               pack=True, **kw) -> tk.Label:
        lab = tk.Label(parent, text=text, bg=kw.pop("bg", PANEL), fg=color,
                       font=font, anchor=kw.pop("anchor", "w"),
                       justify=kw.pop("justify", "left"))
        if pack:
            lab.pack(fill="x", padx=padx, pady=pady, **kw)
        return lab

    def _button(self, parent, text, command, **kw):
        return tk.Button(parent, text=text, command=command, font=kw.pop("font", FONT_SM),
                         bg=kw.pop("bg", PANEL2), fg=kw.pop("fg", TXT),
                         activebackground=kw.pop("activebackground", GRN),
                         activeforeground=kw.pop("activeforeground", "#161618"),
                         relief="flat", bd=0, highlightthickness=1,
                         highlightbackground=kw.pop("highlightbackground", LINE),
                         highlightcolor=GRN, cursor="hand2",
                         padx=kw.pop("padx", 12), pady=kw.pop("pady", 8), **kw)

    # ---------- layout ----------
    def _build(self):
        wrap = tk.Frame(self.root, bg=BG)
        wrap.pack(fill="both", expand=True, padx=16, pady=14)

        # ---- header ----
        head = self._panel(wrap)
        head.pack(fill="x")
        row = tk.Frame(head, bg=PANEL)
        row.pack(fill="x", padx=18, pady=(14, 2))
        self.led = tk.Label(row, text="■", bg=PANEL, fg=GRN, font=FONT_B)
        self.led.pack(side="left")
        tk.Label(row, text="DINOFETCH", bg=PANEL, fg=TXT,
                 font=FONT_B).pack(side="left", padx=(8, 12))
        tk.Label(row, text=f"鬼殺隊 v{VERSION}", bg=PANEL,
                 fg=AMB, font=FONT_B).pack(side="left")
        self._label(
            head,
            f"engine yt-dlp   ·   ffmpeg {'yes' if FFMPEG_EXE else 'no'}   ·   out mp4|mp3|jpg",
            color=DIM,
            padx=18,
            pady=(0, 14),
        )

        # ---- two columns: controls left, activity + library right ----
        cols = tk.Frame(wrap, bg=BG)
        cols.pack(fill="both", expand=True, pady=(14, 0))
        self.cols = cols

        left = self._panel(cols)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = self._panel(cols)
        right.pack(side="left", fill="both", expand=True)
        self.left_panel, self.right_panel = left, right
        cols.bind("<Configure>", self._resize_columns, add="+")

        # ============ LEFT: the download form ============
        self._label(left, "壱  SELECT REALM", color=CYN, font=FONT_B, padx=20, pady=(16, 12))
        body = tk.Frame(left, bg=PANEL)
        body.pack(fill="both", expand=True, padx=20, pady=(0, 18))

        targets = tk.Frame(body, bg=PANEL)
        targets.pack(fill="x")
        self.tgt_buttons = {}
        for idx, (key, label) in enumerate(PLATFORMS):
            btn = self._button(targets, label, lambda k=key: self.set_platform(k), font=FONT_SM)
            btn.pack(side="left", fill="x", expand=True, padx=(0 if idx == 0 else 6, 0))
            self.tgt_buttons[key] = btn
        self.set_platform("auto")

        self._label(body, "◆ TARGET SCROLL LINK", pady=(18, 6))
        self.url_var = tk.StringVar()
        self.url = tk.Entry(body, textvariable=self.url_var, bg=WELL, fg="#ffffff",
                            insertbackground=GRN, relief="flat", bd=0,
                            highlightthickness=1, highlightbackground=LINE,
                            highlightcolor=GRN, font=FONT)
        self.url.pack(fill="x", ipady=12, padx=2)
        self.url.bind("<Return>", lambda _e: self.start())

        self._label(body, "◆ BREATHING STYLE", pady=(18, 6))
        modes = tk.Frame(body, bg=PANEL)
        modes.pack(fill="x")
        self.mode_buttons = {}
        for idx, (key, label) in enumerate((("video", "VIDEO"), ("audio", "AUDIO"), ("photo", "PHOTO"))):
            btn = self._button(modes, label, lambda k=key: self.set_mode(k), font=FONT)
            btn.pack(side="left", fill="x", expand=True,
                     padx=(0 if idx == 0 else 6, 0))
            self.mode_buttons[key] = btn

        self.qlbl = self._label(body, "◆ STRIKE RESOLUTION", pady=(18, 6))
        self.quality = ttk.Combobox(body, values=[label for _, label in VIDEO_QUALITIES],
                                    state="readonly", font=FONT, height=8)
        self.quality.current(0)
        self.quality.pack(fill="x", padx=2, pady=(0, 2))

        self.auth_lbl = self._label(body, "◆ KASUGAI CROW · COOKIES", pady=(14, 6))
        self.browser_box = ttk.Combobox(body, values=[label for _, label in BROWSERS],
                                        state="readonly", font=FONT_SM, height=6)
        self.browser_box.current(0)
        self.browser_box.pack(fill="x", padx=2, pady=(0, 6))
        ck_row = tk.Frame(body, bg=PANEL)
        ck_row.pack(fill="x")
        self._button(ck_row, "[ import cookies.txt ]", self.import_cookies,
                     font=FONT_SM, pady=6).pack(side="left", fill="x", expand=True)
        self._button(ck_row, "[ clear ]", self.clear_saved_cookies,
                     font=FONT_SM, pady=6).pack(side="left", padx=(6, 0))
        self.cookies_label = self._label(body, "", color=DIM, font=FONT_SM, pady=(4, 0))
        self._refresh_cookies_label()
        self.set_mode("video")

        self.go_btn = tk.Button(body, text="TOTAL CONCENTRATION · FETCH", command=self.start,
                                font=("Consolas", 12, "bold"), bg=AMB_DEEP, fg=TXT,
                                activebackground=AMB, activeforeground=WELL,
                                relief="flat", bd=0, highlightthickness=1,
                                highlightbackground=AMB, cursor="hand2", pady=14)
        self.go_btn.pack(fill="x", pady=(20, 0))

        # progress: bar on the left, percentage on the right
        prog = tk.Frame(body, bg=PANEL)
        prog.pack(fill="x", pady=(20, 0))
        self.bar = tk.Frame(prog, bg=PANEL2, height=20,
                            highlightthickness=1, highlightbackground=LINE)
        self.bar.pack(side="left", fill="both", expand=True)
        self.bar_fill = tk.Frame(self.bar, bg=GRN)
        self.bar_fill.place(x=2, y=2, relheight=0.72, relwidth=0)
        self.bar_text = tk.Label(prog, text="0%", bg=PANEL, fg=TXT,
                                 font=FONT_B, width=6, anchor="e")
        self.bar_text.pack(side="left", padx=(10, 0))

        self.status = self._label(body, "Awaiting mission target...", color=DIM, font=FONT, pady=(12, 0))

        # ============ RIGHT: activity, save location, library ============
        self._label(right, "参  BATTLE LOG", color=CYN, font=FONT_B, padx=20, pady=(16, 10))
        rbody = tk.Frame(right, bg=PANEL)
        rbody.pack(fill="both", expand=True, padx=20, pady=(0, 18))

        self.log = tk.Text(rbody, height=5, width=48, bg=WELL, fg=DIM, relief="flat", bd=0,
                           font=FONT_SM, wrap="word", state="disabled",
                           highlightthickness=1, highlightbackground=LINE,
                           padx=10, pady=8)
        self.log.pack(fill="both", expand=True)

        # where the files land — big, readable, one click away
        save = tk.Frame(rbody, bg=SAVE_BG, highlightthickness=1,
                        highlightbackground=LINE)
        save.pack(fill="x", pady=(12, 0))
        tk.Label(save, text="SAVED TO", bg=SAVE_BG, fg=CYN, font=FONT_SM,
                 anchor="w").pack(fill="x", padx=16, pady=(12, 4))
        self.path_label = tk.Label(save, text=BASE_DIR, bg=SAVE_BG, fg=TXT,
                                   font=FONT, anchor="w", justify="left",
                                   wraplength=360)
        self.path_label.pack(fill="x", padx=16, pady=(0, 10))
        btns = tk.Frame(save, bg=SAVE_BG)
        btns.pack(fill="x", padx=16, pady=(0, 12))
        self._button(btns, "[ open folder ]", self.open_library,
                     bg=AMB_TINT, fg=GRN, highlightbackground=GRN,
                     activebackground=GRN, activeforeground="#161618",
                     font=FONT_B).pack(side="left", fill="x", expand=True)
        self._button(btns, "[ copy path ]", self.copy_path,
                     font=FONT_SM).pack(side="left", fill="x", expand=True,
                                        padx=(10, 0))

        # library
        lib_head = tk.Frame(rbody, bg=PANEL)
        lib_head.pack(fill="x", pady=(16, 8))
        self._label(lib_head, "弐  DOWNLOADS VAULT", color=CYN, font=FONT_B,
                    pack=False).pack(side="left")
        self._button(lib_head, "[refresh]", self.refresh_library,
                     font=FONT_SM).pack(side="right")

        listbody = tk.Frame(rbody, bg=PANEL)
        listbody.pack(fill="both", expand=True)
        self.library = tk.Listbox(listbody, width=48, bg=PANEL2, fg=TXT, relief="flat", bd=0,
                                  font=FONT_SM, highlightthickness=1,
                                  highlightbackground=LINE, selectbackground=GRN,
                                  selectforeground="#161618", activestyle="none",
                                  borderwidth=0, highlightcolor=LINE)
        scroll = ttk.Scrollbar(listbody, orient="vertical", command=self.library.yview)
        self.library.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.library.pack(side="left", fill="both", expand=True)
        self.library.bind("<Double-Button-1>", lambda _e: self.open_item())
        tk.Label(rbody, text="double-click a file to reveal it in Explorer",
                 bg=PANEL, fg=DIM, font=FONT_SM, anchor="w").pack(fill="x", pady=(6, 0))

        # keep the long status/path text wrapped to its own column width
        left.bind("<Configure>", lambda e: self._rewrap_widget(self.status, e.width), add="+")
        right.bind("<Configure>", lambda e: self._rewrap_widget(self.path_label, e.width), add="+")
        self.root.after(60, lambda: self._resize_columns(_Evt(cols)))

        tk.Label(wrap, text=f"{APP_NAME} v{VERSION}   ·   Developed by Ashwaq Ahmed",
                 bg=BG, fg=DIM, font=FONT_SM).pack(pady=(12, 0))

    def _resize_columns(self, event):
        """Pin the left column to ~52% so the layout never drifts on resize."""
        total = event.widget.winfo_width()
        if total <= 1:
            return
        left_w = max(420, int(total * 0.52))
        self.left_panel.configure(width=left_w)
        self._rewrap_widget(self.status, left_w)
        self._rewrap_widget(self.path_label, max(320, total - left_w))

    @staticmethod
    def _rewrap_widget(label: tk.Label, panel_width: int):
        label.configure(wraplength=max(200, panel_width - 60))

    # ---------- state ----------
    def set_platform(self, key: str):
        self.platform = key
        for name, btn in self.tgt_buttons.items():
            on = name == key
            btn.configure(bg=AMB_TINT if on else PANEL2,
                          fg=GRN if on else DIM,
                          highlightbackground=GRN if on else LINE)

    def set_mode(self, mode: str):
        prev_mode = getattr(self, "mode", mode)
        if prev_mode == "video" and self.quality.current() >= 0:
            self._video_q_idx = self.quality.current()
        elif prev_mode == "audio" and self.quality.current() >= 0:
            self._audio_q_idx = self.quality.current()
        self.mode = mode
        for name, btn in self.mode_buttons.items():
            on = name == mode
            btn.configure(bg=GRN if on else PANEL2,
                          fg="#161618" if on else DIM,
                          highlightbackground=GRN if on else LINE)
        if mode == "video":
            self.qlbl.configure(text="◆ STRIKE RESOLUTION")
            self.quality.configure(values=[label for _, label in VIDEO_QUALITIES])
            self.quality.current(min(self._video_q_idx, len(VIDEO_QUALITIES) - 1))
        elif mode == "photo":
            self.qlbl.configure(text="◆ IMAGE CLARITY")
            self.quality.configure(values=[label for _, label in PHOTO_QUALITIES])
            self.quality.current(0)
        else:
            self.qlbl.configure(text="◆ RESONANCE BITRATE")
            self.quality.configure(values=[label for _, label in QUALITIES])
            self.quality.current(min(self._audio_q_idx, len(QUALITIES) - 1))

    # ---------- actions ----------
    def start(self):
        if self.busy:
            self.write("ERR: already downloading")
            return
        url = self.url_var.get().strip()
        if not url:
            self.set_status("ERR: empty_url — paste a link first", RED)
            return

        platform = self.platform
        detected = detect_platform(url)
        if platform == "auto":
            target_desc = detected if detected != "unknown" else "youtube (fallback)"
            self.write(f"> auto-detected target: {target_desc}")
        elif detected != "unknown" and detected != platform:
            self.write(f"> url looks like {detected}, using {platform}")
        q_idx = max(0, self.quality.current())
        if self.mode == "video":
            quality = VIDEO_QUALITIES[q_idx][0]
        elif self.mode == "photo":
            quality = "best"
        else:
            quality = QUALITIES[q_idx][0]
        browser = BROWSERS[self.browser_box.current()][0]

        self.busy = True
        self.set_progress(0)
        self.go_btn.configure(state="disabled", bg=DIM, fg=PANEL, cursor="arrow")
        self.set_status(f"> fetching :: {url[:64]}", CYN)
        threading.Thread(target=run_download,
                         args=(url, platform, self.mode, quality, self.events.put, browser),
                         daemon=True).start()

    def _refresh_cookies_label(self):
        st = get_cookies_status()
        if st.get("configured"):
            self.cookies_label.configure(
                text=f"cookies.txt: {st.get('cookie_count', 0)} active", fg=GRN
            )
        else:
            self.cookies_label.configure(text="cookies.txt: none", fg=DIM)

    def import_cookies(self):
        path = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Cookies file", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                res = save_cookies_text(fh.read())
            self._refresh_cookies_label()
            self.write(f"+ imported cookies.txt ({res.get('cookie_count', 0)} cookies)")
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Invalid cookies file:\n{exc}")

    def clear_saved_cookies(self):
        clear_cookies()
        self._refresh_cookies_label()
        self.write("> cleared saved cookies.txt")

    def refresh_library(self):
        self.library.delete(0, "end")
        self._lib_items.clear()
        libs = list_downloads()
        for platform in ("youtube", "instagram", "facebook"):
            files = libs.get(platform, [])
            self.library.insert("end", f"{platform.upper()}  —  {len(files)} file(s)"
                                       f"   ·   {os.path.join(BASE_DIR, platform)}")
            self._lib_items.append((platform, None))
            if not files:
                self.library.insert("end", "      (nothing saved yet)")
                self._lib_items.append((platform, None))
            for item in reversed(files[-50:]):
                self.library.insert("end", f"      {item['name']}   [{item['size_mb']} MB]")
                self._lib_items.append((platform, item["name"]))

    def open_library(self):
        open_folder(BASE_DIR)

    def copy_path(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(BASE_DIR)
        self.set_status(f"copied to clipboard :: {BASE_DIR}", CYN)

    def open_item(self):
        """Double-click a file row: reveal it in the system file browser."""
        sel = self.library.curselection()
        if not sel:
            return self.open_library()
        idx = sel[0]
        if 0 <= idx < len(self._lib_items):
            platform, name = self._lib_items[idx]
            folder = PLATFORM_FOLDERS.get(platform, BASE_DIR)
            if name:
                target = os.path.join(folder, name)
                if os.path.exists(target):
                    return open_folder(folder, select_file=target)
            return open_folder(folder)
        self.open_library()

    # ---------- worker events ----------
    def _drain(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _handle(self, ev):
        status = ev.get("status")
        if status == "downloading":
            pct = ev.get("percent")
            if pct is not None:
                self.set_progress(pct)
                self.set_status(f"> [{self._pct:3.0f}%]  "
                                f"{(ev.get('filename') or '')[:56]}", GRN)
        elif status == "processing":
            self.set_progress(100)
            self.set_status("> processing (converting / merging)...", AMB)
        elif status == "done":
            self._finish(ev.get("result") or {})

    def _finish(self, result):
        self.busy = False
        self.go_btn.configure(state="normal", bg=GRN, fg="#161618", cursor="hand2")
        if not result.get("success"):
            full_error = result.get("error") or "error"
            self.set_status(f"[FAIL] {full_error[:140]}", RED)
            self.write("ERR: " + full_error)
            return

        self.set_progress(100)
        files = result.get("files") or []
        if files:
            path = files[0]
            self.set_status(f"[OK] saved  ->  {path}", GRN)
            for f in files:
                self.write("+ " + f)
        else:
            self.set_status("[OK] done", GRN)
        self.path_label.configure(text=result.get("folder") or BASE_DIR)
        self.refresh_library()

    def set_progress(self, pct: float):
        self._pct = max(0.0, min(100.0, float(pct)))
        self.bar_fill.place_configure(relwidth=self._pct / 100.0)
        self.bar_text.configure(text=f"{self._pct:.0f}%")

    def set_status(self, text, color=TXT):
        self.status.configure(text=text, fg=color)

    def write(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")


# ---------------------------------------------------------------- startup

def main():
    root = tk.Tk()
    try:
        DinoFetchApp(root)
    except Exception as exc:
        messagebox.showerror(APP_NAME, f"DinoFetch failed to start:\n{exc}")
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
