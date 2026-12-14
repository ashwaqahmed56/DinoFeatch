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
  height:100%;background:#0D0D0D;color:#f2ede8;
  font-family:Consolas,Menlo,monospace;
  background-image:
    linear-gradient(rgba(137,28,28,.11) 1px,transparent 1px),
    linear-gradient(90deg,rgba(137,28,28,.11) 1px,transparent 1px);
  background-size:28px 28px;
}
.boot-wrap{
  min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px;
}
.card{
  width:100%;max-width:340px;background:rgba(20,20,20,.96);
  border:1px solid #891C1C;border-radius:14px;padding:28px 22px;text-align:center;
  box-shadow:0 0 32px rgba(137,28,28,.25);
}
.logo{
  width:92px;height:92px;border-radius:20px;margin:0 auto 18px;display:block;
  border:1px solid #891C1C;box-shadow:0 0 22px rgba(249,200,14,.20);
}
.prompt{
  display:flex;align-items:center;justify-content:center;gap:8px;
  font-size:14px;color:#F9C80E;font-weight:bold;
}
.prompt b{color:#ffffff}
.led{
  width:8px;height:8px;border-radius:50%;background:#F9C80E;
  box-shadow:0 0 8px #F9C80E;animation:pulse 1.2s infinite;
}
.sub{color:#9d928c;font-size:12px;margin-top:10px}
.track{
  margin:18px auto 10px;height:6px;width:100%;background:#070707;
  border:1px solid #3b1a1a;border-radius:999px;overflow:hidden;
}
.fill{
  height:100%;width:42%;border-radius:999px;
  background:linear-gradient(90deg,#891C1C,#F9C80E);
  animation:slide 1.15s ease-in-out infinite;
}
.hint{color:#F9C80E;font-size:11px;letter-spacing:1px;text-transform:uppercase}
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
        for cand in ("icon-transparent.png", "icon-512.png"):
            icon_src = os.path.join(private_dir, "static", "icons", cand)
            if os.path.isfile(icon_src):
                shutil.copy2(icon_src, os.path.join(target_dir, "dinofetch-logo.png"))
                break


def before_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _apply_custom_loader(os.path.join(dist_dir, "webview_includes"), private_dir)


def after_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _apply_custom_loader(os.path.join(dist_dir, "src", "main", "assets"), private_dir)
