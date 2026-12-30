"""
python-for-android hook to replace the default WebView loading screen
(_load.html / _loading_style.css) with DinoFetch's dark terminal splash.
"""
import os
import re
import shutil

_CUSTOM_LOAD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="color-scheme" content="dark">
  <title>DinoFetch v2.0.1</title>
  <link href="_loading_style.css" rel="stylesheet" type="text/css">
</head>
<body style="background:#0b0e0d;color:#f6f1e7">
  <div class="boot-wrap">
    <div class="card">
      <div class="logo-ring">
        <img class="logo" src="dinofetch-logo.png" alt="DinoFetch" onerror="this.style.display='none'">
      </div>
      <div class="prompt"><span class="led"></span><span>DINOFETCH</span> <b>CORPS v2.0.1</b></div>
      <div class="sub">total concentration · awakening engine...</div>
      <div class="track"><div class="fill"></div></div>
      <div class="hint">sharpening nichirin blade</div>
    </div>
  </div>
</body>
</html>
"""

_CUSTOM_LOAD_CSS = """*{box-sizing:border-box;margin:0;padding:0}
html,body{
  height:100%;background:#0b0e0d;color:#f6f1e7;
  font-family:'Segoe UI',system-ui,Consolas,sans-serif;
  background-image:
    linear-gradient(45deg,rgba(24,184,138,.07) 25%,transparent 25%),
    linear-gradient(-45deg,rgba(24,184,138,.07) 25%,transparent 25%),
    linear-gradient(45deg,transparent 75%,rgba(24,184,138,.07) 75%),
    linear-gradient(-45deg,transparent 75%,rgba(24,184,138,.07) 75%),
    radial-gradient(circle at 50% 25%,rgba(201,42,42,.20),transparent 60%);
  background-size:40px 40px,40px 40px,40px 40px,40px 40px,100% 100%;
  background-position:0 0,0 20px,20px -20px,-20px 0,0 0;
}
.boot-wrap{
  min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px;
}
.card{
  width:100%;max-width:340px;background:rgba(18,25,22,.96);
  border:1px solid #23362e;border-top:3px solid #e8590c;border-radius:16px;padding:30px 22px;text-align:center;
  box-shadow:0 20px 50px rgba(0,0,0,.6),0 0 36px rgba(24,184,138,.14);
}
.logo-ring{
  width:98px;height:98px;border-radius:22px;margin:0 auto 18px;padding:3px;
  background:linear-gradient(135deg,#18b88a,#f0b429,#c92a2a);
  box-shadow:0 0 26px rgba(24,184,138,.30);
}
.logo{
  width:100%;height:100%;border-radius:19px;display:block;background:#070a09;object-fit:cover;
}
.prompt{
  display:flex;align-items:center;justify-content:center;gap:7px;
  font-size:15px;color:#18b88a;font-weight:800;letter-spacing:.9px;
}
.prompt b{color:#f0b429}
.led{
  width:8px;height:8px;border-radius:50%;background:#18b88a;
  box-shadow:0 0 10px #18b88a;animation:pulse 1.2s infinite;
}
.sub{color:#94a39d;font-size:12px;margin-top:10px}
.track{
  margin:18px auto 10px;height:7px;width:100%;background:#070a09;
  border:1px solid #23362e;border-radius:999px;overflow:hidden;
}
.fill{
  height:100%;width:44%;border-radius:999px;
  background:linear-gradient(90deg,#c92a2a,#e8590c,#f0b429,#18b88a);
  animation:slide 1.1s ease-in-out infinite;
}
.hint{color:#f6f1e7;font-size:10.5px;letter-spacing:1.2px;text-transform:uppercase;opacity:.85}
@keyframes slide{
  0%{transform:translateX(-110%)}
  100%{transform:translateX(260%)}
}
@keyframes pulse{
  50%{opacity:.3}
}
"""


def _patch_styles_xml(dist_dir: str) -> None:
    """Replace KivySupportCutout translucent bars with solid Charcoal status & navigation bars."""
    styles_path = os.path.join(dist_dir, "src", "main", "res", "values", "strings.xml")
    if not os.path.isfile(styles_path):
        return
    src = open(styles_path, encoding="utf-8").read()
    if 'name="dinofetch_bg"' in src:
        if "#0b0e0d" not in src:
            updated = src.replace("#161618", "#0b0e0d")
            with open(styles_path, "w", encoding="utf-8") as fh:
                fh.write(updated)
        return

    replacement = (
        '<color name="dinofetch_bg">#0b0e0d</color>\n'
        '    <style name="KivySupportCutout" parent="@android:style/Theme.NoTitleBar">\n'
        '        <item name="android:windowNoTitle">true</item>\n'
        '        <item name="android:windowBackground">@color/dinofetch_bg</item>\n'
        '        <item name="android:statusBarColor">@color/dinofetch_bg</item>\n'
        '        <item name="android:navigationBarColor">@color/dinofetch_bg</item>\n'
        '        <item name="android:windowDrawsSystemBarBackgrounds">true</item>\n'
        '        <item name="android:windowTranslucentStatus">false</item>\n'
        '        <item name="android:windowTranslucentNavigation">false</item>\n'
        '        <item name="android:windowFullscreen">false</item>\n'
        '        <item name="android:windowLightStatusBar">false</item>\n'
        '        <item name="android:windowLightNavigationBar">false</item>\n'
        '    </style>'
    )
    updated, count = re.subn(
        r'<style\s+name="KivySupportCutout"[^>]*>.*?</style>',
        replacement,
        src,
        count=1,
        flags=re.S,
    )
    if count:
        with open(styles_path, "w", encoding="utf-8") as fh:
            fh.write(updated)


def _patch_python_activity(dist_dir: str) -> None:
    """Eliminate Android white bars/flash safely after setContentView and avoid inset loops."""
    java_path = os.path.join(
        dist_dir, "src", "main", "java", "org", "kivy", "android", "PythonActivity.java"
    )
    if not os.path.isfile(java_path):
        return
    src = open(java_path, encoding="utf-8").read()
    if "DINOFETCH_SYSTEM_BARS_V4" in src:
        return
    if "DINOFETCH_SYSTEM_BARS_V3" in src:
        updated = src.replace("DINOFETCH_SYSTEM_BARS_V3", "DINOFETCH_SYSTEM_BARS_V4").replace(
            "0xFF161618", "0xFF0B0E0D"
        )
        with open(java_path, "w", encoding="utf-8") as fh:
            fh.write(updated)
        return

    # Window dark background before showLoadingScreen(), and system bar setup ONLY AFTER
    # showLoadingScreen() (which calls setContentView) so getInsetsController() never NPEs.
    window_setup = (
        "        /* DINOFETCH_NO_WHITE_FLASH DINOFETCH_SYSTEM_BARS_V4 */\n"
        "        try {\n"
        "            final android.view.Window dfPreWin = getWindow();\n"
        "            if (dfPreWin != null) {\n"
        "                dfPreWin.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0xFF0B0E0D));\n"
        "            }\n"
        "        } catch (Throwable ignored) {}\n"
        "        this.showLoadingScreen();\n"
        "        try {\n"
        "            final android.view.Window dfWin = getWindow();\n"
        "            if (dfWin != null) {\n"
        "                dfWin.addFlags(android.view.WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);\n"
        "                dfWin.clearFlags(\n"
        "                    android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS\n"
        "                    | android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION\n"
        "                    | android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN\n"
        "                );\n"
        "                dfWin.setStatusBarColor(0xFF0B0E0D);\n"
        "                dfWin.setNavigationBarColor(0xFF0B0E0D);\n"
        "                if (android.os.Build.VERSION.SDK_INT >= 29) {\n"
        "                    dfWin.setNavigationBarContrastEnforced(false);\n"
        "                }\n"
        "                if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "                    dfWin.setDecorFitsSystemWindows(true);\n"
        "                    final android.view.View dfDecor = dfWin.getDecorView();\n"
        "                    if (dfDecor != null) {\n"
        "                        dfDecor.post(new Runnable() {\n"
        "                            @Override\n"
        "                            public void run() {\n"
        "                                try {\n"
        "                                    if (isFinishing() || isDestroyed()) return;\n"
        "                                    android.view.WindowInsetsController dfWc = dfWin.getInsetsController();\n"
        "                                    if (dfWc != null) {\n"
        "                                        dfWc.setSystemBarsAppearance(0,\n"
        "                                            android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS\n"
        "                                            | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);\n"
        "                                    }\n"
        "                                } catch (Throwable ignored) {}\n"
        "                            }\n"
        "                        });\n"
        "                    }\n"
        "                } else {\n"
        "                    final android.view.View dfDecor = dfWin.getDecorView();\n"
        "                    if (dfDecor != null) {\n"
        "                        dfDecor.setSystemUiVisibility(0);\n"
        "                    }\n"
        "                }\n"
        "            }\n"
        "        } catch (Throwable dfErr) {\n"
        "            android.util.Log.w(TAG, \"System bars setup skipped\", dfErr);\n"
        "        }\n"
    )

    v2_oncreate = (
        "        /* DINOFETCH_NO_WHITE_FLASH DINOFETCH_SYSTEM_BARS_V2 */\n"
        "        android.view.Window dfWin = getWindow();\n"
        "        dfWin.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0xFF161618));\n"
        "        dfWin.addFlags(android.view.WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);\n"
        "        dfWin.clearFlags(\n"
        "            android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS\n"
        "            | android.view.WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION\n"
        "            | android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN\n"
        "        );\n"
        "        dfWin.setStatusBarColor(0xFF161618);\n"
        "        dfWin.setNavigationBarColor(0xFF161618);\n"
        "        if (android.os.Build.VERSION.SDK_INT >= 29) {\n"
        "            dfWin.setNavigationBarContrastEnforced(false);\n"
        "        }\n"
        "        if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "            dfWin.setDecorFitsSystemWindows(true);\n"
        "            android.view.WindowInsetsController dfWc = dfWin.getInsetsController();\n"
        "            if (dfWc != null) {\n"
        "                dfWc.setSystemBarsAppearance(0,\n"
        "                    android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS\n"
        "                    | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);\n"
        "            }\n"
        "        } else {\n"
        "            dfWin.getDecorView().setSystemUiVisibility(0);\n"
        "        }\n"
        "        this.showLoadingScreen();\n"
    )
    v1_oncreate = (
        "        /* DINOFETCH_NO_WHITE_FLASH */\n"
        "        getWindow().setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(0xFF161618));\n"
        "        this.showLoadingScreen();\n"
    )
    if v2_oncreate in src:
        src = src.replace(v2_oncreate, window_setup, 1)
    elif v1_oncreate in src:
        src = src.replace(v1_oncreate, window_setup, 1)
    elif "DINOFETCH_NO_WHITE_FLASH" in src:
        src = re.sub(
            r"[ \t]*/\* DINOFETCH_.*?\*/.*?this\.showLoadingScreen\(\);\n",
            window_setup,
            src,
            count=1,
            flags=re.S,
        )
    else:
        src = src.replace("        this.showLoadingScreen();\n", window_setup, 1)

    if "mWebView.setBackgroundColor(0xFF0B0E0D);" not in src:
        src = src.replace(
            "            mWebView = new WebView(PythonActivity.mActivity);\n",
            "            mWebView = new WebView(PythonActivity.mActivity);\n"
            "            mWebView.setBackgroundColor(0xFF0B0E0D);\n",
            1,
        )

    old_finished = (
        "                        @Override\n"
        "                        public void onPageFinished(WebView view, String url) {\n"
        "                            CookieManager.getInstance().flush();\n"
        "                        }"
    )
    if old_finished in src:
        src = src.replace(
            old_finished,
            "                        @Override\n"
            "                        public void onPageFinished(WebView view, String url) {\n"
            "                            CookieManager.getInstance().flush();\n"
            "                            view.setBackgroundColor(0xFF0B0E0D);\n"
            "                            if (url != null && (url.contains(\"_load.html\") || url.startsWith(\"http://127.0.0.1\"))) {\n"
            "                                view.postDelayed(new Runnable() {\n"
            "                                    @Override\n"
            "                                    public void run() {\n"
            "                                        if (PythonActivity.mActivity != null) {\n"
            "                                            PythonActivity.mActivity.removeLoadingScreen();\n"
            "                                        }\n"
            "                                    }\n"
            "                                }, 140);\n"
            "                            }\n"
            "                        }",
            1,
        )

    new_layout_block = (
        "            mLayout = new android.widget.FrameLayout(PythonActivity.mActivity);\n"
        "            mLayout.setBackgroundColor(0xFF0B0E0D);\n"
        "            mLayout.setOnApplyWindowInsetsListener(new android.view.View.OnApplyWindowInsetsListener() {\n"
        "                @Override\n"
        "                public android.view.WindowInsets onApplyWindowInsets(android.view.View v, android.view.WindowInsets insets) {\n"
        "                    try {\n"
        "                        int l = 0, t = 0, r = 0, b = 0;\n"
        "                        if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "                            android.graphics.Insets sys = insets.getInsets(\n"
        "                                android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.ime()\n"
        "                            );\n"
        "                            l = sys.left; t = sys.top; r = sys.right; b = sys.bottom;\n"
        "                        } else {\n"
        "                            l = insets.getSystemWindowInsetLeft();\n"
        "                            t = insets.getSystemWindowInsetTop();\n"
        "                            r = insets.getSystemWindowInsetRight();\n"
        "                            b = insets.getSystemWindowInsetBottom();\n"
        "                        }\n"
        "                        if (v.getPaddingLeft() != l || v.getPaddingTop() != t || v.getPaddingRight() != r || v.getPaddingBottom() != b) {\n"
        "                            v.setPadding(l, t, r, b);\n"
        "                        }\n"
        "                        if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "                            return android.view.WindowInsets.CONSUMED;\n"
        "                        }\n"
        "                        return insets.consumeSystemWindowInsets();\n"
        "                    } catch (Throwable ignored) {\n"
        "                        return insets;\n"
        "                    }\n"
        "                }\n"
        "            });\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);\n"
        "            mLayout.requestApplyInsets();\n"
        "            if (PythonActivity.mImageView != null) {\n"
        "                if (PythonActivity.mImageView.getParent() != null) {\n"
        "                    ((ViewGroup) PythonActivity.mImageView.getParent()).removeView(PythonActivity.mImageView);\n"
        "                }\n"
        "                mLayout.addView(PythonActivity.mImageView);\n"
        "            }"
    )

    v2_layout = (
        "            mLayout = new android.widget.FrameLayout(PythonActivity.mActivity);\n"
        "            mLayout.setBackgroundColor(0xFF161618);\n"
        "            mLayout.setFitsSystemWindows(true);\n"
        "            mLayout.setOnApplyWindowInsetsListener(new android.view.View.OnApplyWindowInsetsListener() {\n"
        "                @Override\n"
        "                public android.view.WindowInsets onApplyWindowInsets(android.view.View v, android.view.WindowInsets insets) {\n"
        "                    if (android.os.Build.VERSION.SDK_INT >= 30) {\n"
        "                        android.graphics.Insets sys = insets.getInsets(\n"
        "                            android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.ime()\n"
        "                        );\n"
        "                        v.setPadding(sys.left, sys.top, sys.right, sys.bottom);\n"
        "                    } else {\n"
        "                        v.setPadding(\n"
        "                            insets.getSystemWindowInsetLeft(),\n"
        "                            insets.getSystemWindowInsetTop(),\n"
        "                            insets.getSystemWindowInsetRight(),\n"
        "                            insets.getSystemWindowInsetBottom()\n"
        "                        );\n"
        "                    }\n"
        "                    return insets;\n"
        "                }\n"
        "            });\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);\n"
        "            mLayout.requestApplyInsets();\n"
        "            if (PythonActivity.mImageView != null) {\n"
        "                if (PythonActivity.mImageView.getParent() != null) {\n"
        "                    ((ViewGroup) PythonActivity.mImageView.getParent()).removeView(PythonActivity.mImageView);\n"
        "                }\n"
        "                mLayout.addView(PythonActivity.mImageView);\n"
        "            }"
    )
    prev_layout = (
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
        "            }"
    )
    raw_layout = (
        "            mLayout = new AbsoluteLayout(PythonActivity.mActivity);\n"
        "            mLayout.addView(mWebView);\n"
        "\n"
        "            setContentView(mLayout);"
    )
    if v2_layout in src:
        src = src.replace(v2_layout, new_layout_block, 1)
    elif prev_layout in src:
        src = src.replace(prev_layout, new_layout_block, 1)
    elif raw_layout in src:
        src = src.replace(raw_layout, new_layout_block, 1)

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
    _patch_styles_xml(dist_dir)
    _patch_python_activity(dist_dir)
    _apply_custom_loader(os.path.join(dist_dir, "webview_includes"), private_dir)


def after_apk_build(toolchain) -> None:
    # build.py renders strings.tmpl.xml -> strings.xml between before_apk_build and
    # after_apk_build, so re-apply _patch_styles_xml here before Gradle compiles resources.
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _patch_styles_xml(dist_dir)
    _apply_custom_loader(os.path.join(dist_dir, "src", "main", "assets"), private_dir)
