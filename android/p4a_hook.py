"""
python-for-android hook to replace the default WebView loading screen
(_load.html / _loading_style.css) with DinoFetch's dark terminal splash.
"""
import os
import shutil

_CUSTOM_LOAD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>DinoFetch v2.0</title>
  <link href="_loading_style.css" rel="stylesheet" type="text/css">
</head>
<body>
  <div class="boot-wrap">
    <div class="card">
      <img class="logo" src="dinofetch-logo.png" alt="DinoFetch" onerror="this.style.display='none'">
      <div class="prompt"><span class="led"></span><span>root@dinofetch:~$</span> <b>./dinofetch</b></div>
      <div class="sub">starting local python + yt-dlp engine...</div>
      <div class="track"><div class="fill"></div></div>
      <div class="hint">loading interface</div>
    </div>
  </div>
</body>
</html>
"""

_CUSTOM_LOAD_CSS = """*{box-sizing:border-box;margin:0;padding:0}
html,body{
  height:100%;background:#04060c;color:#c9d6e8;
  font-family:Consolas,Menlo,monospace;
  background-image:
    linear-gradient(rgba(0,229,255,.045) 1px,transparent 1px),
    linear-gradient(90deg,rgba(0,229,255,.045) 1px,transparent 1px);
  background-size:28px 28px;
}
.boot-wrap{
  min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px;
}
.card{
  width:100%;max-width:340px;background:rgba(10,15,26,.95);
  border:1px solid #1b2740;border-radius:14px;padding:28px 22px;text-align:center;
  box-shadow:0 0 32px rgba(0,255,136,.10);
}
.logo{
  width:88px;height:88px;border-radius:20px;margin:0 auto 18px;display:block;
  border:1px solid #1b2740;box-shadow:0 0 22px rgba(0,255,136,.18);
}
.prompt{
  display:flex;align-items:center;justify-content:center;gap:8px;
  font-size:14px;color:#00ff88;font-weight:bold;
}
.prompt b{color:#ffffff}
.led{
  width:8px;height:8px;border-radius:50%;background:#00ff88;
  box-shadow:0 0 8px #00ff88;animation:pulse 1.2s infinite;
}
.sub{color:#5b6b87;font-size:12px;margin-top:10px}
.track{
  margin:18px auto 10px;height:6px;width:100%;background:#02040a;
  border:1px solid #1b2740;border-radius:999px;overflow:hidden;
}
.fill{
  height:100%;width:42%;border-radius:999px;
  background:linear-gradient(90deg,#00ff88,#00e5ff);
  animation:slide 1.15s ease-in-out infinite;
}
.hint{color:#00e5ff;font-size:11px;letter-spacing:1px;text-transform:uppercase}
@keyframes slide{
  0%{transform:translateX(-110%)}
  100%{transform:translateX(260%)}
}
@keyframes pulse{
  50%{opacity:.3}
}
"""


def _apply_custom_loader(target_dir: str, private_dir: str | None) -> None:
    if not os.path.isdir(target_dir):
        return
    with open(os.path.join(target_dir, "_load.html"), "w", encoding="utf-8") as fh:
        fh.write(_CUSTOM_LOAD_HTML)
    with open(os.path.join(target_dir, "_loading_style.css"), "w", encoding="utf-8") as fh:
        fh.write(_CUSTOM_LOAD_CSS)
    if private_dir:
        icon_src = os.path.join(private_dir, "static", "icons", "icon-512.png")
        if os.path.isfile(icon_src):
            shutil.copy2(icon_src, os.path.join(target_dir, "dinofetch-logo.png"))


def before_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _apply_custom_loader(os.path.join(dist_dir, "webview_includes"), private_dir)


def after_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _apply_custom_loader(os.path.join(dist_dir, "src", "main", "assets"), private_dir)
