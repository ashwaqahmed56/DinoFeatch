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
  <meta name="color-scheme" content="dark">
  <title>DinoFetch v2.0</title>
  <link href="_loading_style.css" rel="stylesheet" type="text/css">
</head>
<body style="background:#161618;color:#FFF3E6">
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
  height:100%;background:#161618;color:#FFF3E6;
  font-family:Consolas,Menlo,monospace;
  background-image:
    linear-gradient(rgba(245,158,11,.055) 1px,transparent 1px),
    linear-gradient(90deg,rgba(245,158,11,.055) 1px,transparent 1px);
  background-size:28px 28px;
}
.boot-wrap{
  min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px;
}
.card{
  width:100%;max-width:340px;background:rgba(30,30,34,.96);
  border:1px solid #3a3228;border-radius:14px;padding:28px 22px;text-align:center;
  box-shadow:0 0 32px rgba(245,158,11,.12);
}
.logo{
  width:92px;height:92px;border-radius:20px;margin:0 auto 18px;display:block;
  border:1px solid #F59E0B;box-shadow:0 0 22px rgba(245,158,11,.20);
}
.prompt{
  display:flex;align-items:center;justify-content:center;gap:8px;
  font-size:14px;color:#F59E0B;font-weight:bold;
}
.prompt b{color:#FFF3E6}
.led{
  width:8px;height:8px;border-radius:50%;background:#F59E0B;
  box-shadow:0 0 8px #F59E0B;animation:pulse 1.2s infinite;
}
.sub{color:#b8a898;font-size:12px;margin-top:10px}
.track{
  margin:18px auto 10px;height:6px;width:100%;background:#101012;
  border:1px solid #3a3228;border-radius:999px;overflow:hidden;
}
.fill{
  height:100%;width:42%;border-radius:999px;
  background:linear-gradient(90deg,#D97706,#F59E0B);
  animation:slide 1.15s ease-in-out infinite;
}
.hint{color:#FFF3E6;font-size:11px;letter-spacing:1px;text-transform:uppercase}
@keyframes slide{
  0%{transform:translateX(-110%)}
  100%{transform:translateX(260%)}
}
@keyframes pulse{
  50%{opacity:.3}
}
"""


def _patch_python_activity(dist_dir: str) -> None:
    """Eliminate Android white flash between presplash, WebView init, and page navigation."""
    java_path = os.path.join(
        dist_dir, "src", "main", "java", "org", "kivy", "android", "PythonActivity.java"
    )
    if not os.path.isfile(java_path):
        return
    src = open(java_path, encoding="utf-8").read()
    if "DINOFETCH_NO_WHITE_FLASH" in src:
        return

    src = src.replace(
        "        this.showLoadingScreen();\n",
        "        /* DINOFETCH_NO_WHITE_FLASH */\n"
        "        getWindow().setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0xFF161618));\n"
        "        this.showLoadingScreen();\n",
        1,
    )
    src = src.replace(
        "            mWebView = new WebView(PythonActivity.mActivity);\n",
        "            mWebView = new WebView(PythonActivity.mActivity);\n"
        "            mWebView.setBackgroundColor(0xFF161618);\n",
        1,
    )
    src = src.replace(
        "                        @Override\n"
        "                        public void onPageFinished(WebView view, String url) {\n"
        "                            CookieManager.getInstance().flush();\n"
        "                        }",
        "                        @Override\n"
        "                        public void onPageFinished(WebView view, String url) {\n"
        "                            CookieManager.getInstance().flush();\n"
        "                            view.setBackgroundColor(0xFF161618);\n"
        "                            if (url != null && (url.contains(\"_load.html\") || url.startsWith(\"http://127.0.0.1\"))) {\n"
        "                                view.postDelayed(new Runnable() {\n"
        "                                    @Override\n"
        "                                    public void run() {\n"
        "                                        PythonActivity.mActivity.removeLoadingScreen();\n"
        "                                    }\n"
        "                                }, 140);\n"
        "                            }\n"
        "                        }",
        1,
    )
    src = src.replace(
        "            mLayout = new AbsoluteLayout(PythonActivity.mActivity);\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);",
        "            mLayout = new AbsoluteLayout(PythonActivity.mActivity);\n"
        "            mLayout.setBackgroundColor(0xFF161618);\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);\n"
        "            if (PythonActivity.mImageView != null) {\n"
        "                if (PythonActivity.mImageView.getParent() != null) {\n"
        "                    ((ViewGroup) PythonActivity.mImageView.getParent()).removeView(PythonActivity.mImageView);\n"
        "                }\n"
        "                mLayout.addView(PythonActivity.mImageView);\n"
        "            }",
        1,
    )
    with open(java_path, "w", encoding="utf-8") as fh:
        fh.write(src)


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
    _patch_python_activity(dist_dir)
    _apply_custom_loader(os.path.join(dist_dir, "webview_includes"), private_dir)


def after_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _apply_custom_loader(os.path.join(dist_dir, "src", "main", "assets"), private_dir)
