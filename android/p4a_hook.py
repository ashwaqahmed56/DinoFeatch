"""
python-for-android hook to replace the default WebView loading screen
(_load.html / _loading_style.css) with DinoFetch's dark terminal splash.
"""
import os
import re
import shutil

_CUSTOM_LOAD_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="tanjiro">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="color-scheme" content="dark">
  <title>DinoFetch v2.0.1</title>
  <script>
  window.__applyLoaderTheme=function(){
    var valid={tanjiro:1,zenitsu:1,nezuko:1,inosuke:1};
    var subs={
      tanjiro:'Water Breathing · chasing your links...',
      zenitsu:'Thunder Breathing · dashing for your links...',
      nezuko:'Blood Demon Art · sprinting for your links...',
      inosuke:'Beast Breathing · charging at your links...'
    };
    var t='';
    try{
      var h=(location.hash||'').replace('#','').trim().toLowerCase();
      if(valid[h])t=h;
      if(!t&&location.search){
        var m=location.search.match(/[?&]theme=([a-z]+)/i);
        if(m&&valid[m[1].toLowerCase()])t=m[1].toLowerCase();
      }
      if(!t){
        var ls=(localStorage.getItem('dinofetch_theme')||'').trim().toLowerCase();
        if(valid[ls])t=ls;
      }
    }catch(_e){}
    t=t||'tanjiro';
    document.documentElement.setAttribute('data-theme',t);
    var el=document.getElementById('subText');
    if(el&&subs[t])el.textContent=subs[t];
  };
  window.__applyLoaderTheme();
  window.addEventListener('hashchange',window.__applyLoaderTheme);
  </script>
  <link href="_loading_style.css" rel="stylesheet" type="text/css">
</head>
<body>
  <div class="boot-wrap">
    <div class="card">
      <div class="stage" aria-hidden="true">
        <div class="links-layer">
          <svg class="link l1" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">
            <path d="M10 13a5 5 0 0 0 7.54.54l2.5-2.5a5 5 0 0 0-7.07-7.07l-1.4 1.4"/>
            <path d="M14 11a5 5 0 0 0-7.54-.54l-2.5 2.5a5 5 0 0 0 7.07 7.07l1.4-1.4"/>
          </svg>
          <svg class="link l2" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">
            <path d="M10 13a5 5 0 0 0 7.54.54l2.5-2.5a5 5 0 0 0-7.07-7.07l-1.4 1.4"/>
            <path d="M14 11a5 5 0 0 0-7.54-.54l-2.5 2.5a5 5 0 0 0 7.07 7.07l1.4-1.4"/>
          </svg>
        </div>

        <div class="char-layer">
          <!-- TANJIRO -->
          <svg class="runner char-tanjiro" data-char="tanjiro" viewBox="0 0 96 78" fill="none" xmlns="http://www.w3.org/2000/svg">
            <g class="runner-body">
              <!-- Nichirin Blade -->
              <path d="M56 44 L86 30 L88 33 L58 47 Z" fill="#cbd5e1"/>
              <path d="M54 44 L59 42 L61 47 L56 49 Z" fill="#f0b429"/>
              <!-- Flowing Green-Black Checkered Haori -->
              <path d="M22 38 L46 32 L48 54 L10 56 C13 48 16 42 22 38 Z" fill="#18b88a"/>
              <path d="M15 47 H23 V55 H13 Z M29 36 H37 V44 H29 Z M29 50 H37 V55 H29 Z M23 43 H29 V50 H23 Z" fill="#0b0e0d"/>
              <!-- Dark Corps Uniform torso -->
              <path d="M36 33 L50 32 L54 52 L36 53 Z" fill="#1f2933"/>
              <!-- Face & Neck -->
              <circle cx="48" cy="21" r="12" fill="#f6d5b8"/>
              <!-- Forehead scar -->
              <path d="M48 12 L52 14 L50 18 L54 19" stroke="#991b1b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              <!-- Hanafuda earring -->
              <rect x="38" y="25" width="3.5" height="6" rx="1" fill="#f8fafc" stroke="#c92a2a" stroke-width="0.8"/>
              <!-- Burgundy-black spiky hair -->
              <path d="M35 22 C33 10 42 5 52 7 C60 8 64 14 61 19 L55 15 L52 20 L47 14 L42 19 L38 15 Z" fill="#2d0f14"/>
              <path d="M35 20 L31 15 L37 15 Z M41 9 L44 3 L48 8 Z M52 8 L58 4 L58 11 Z" fill="#5c1622"/>
              <!-- Determined eye -->
              <circle cx="54" cy="22" r="2.2" fill="#450a0a"/>
              <circle cx="54.7" cy="21.3" r="0.7" fill="#ffffff"/>
              <!-- Front arm -->
              <path d="M48 38 L58 42 L56 47 L46 43 Z" fill="#18b88a"/>
              <circle cx="57" cy="45" r="2.6" fill="#f6d5b8"/>
            </g>
            <!-- Stride legs -->
            <path class="leg leg-a" d="M38 52 L32 69 L40 70 L45 53 Z" fill="#1f2933"/>
            <path class="leg leg-b" d="M48 52 L56 68 L63 67 L54 51 Z" fill="#111827"/>
          </svg>

          <!-- ZENITSU -->
          <svg class="runner char-zenitsu" data-char="zenitsu" viewBox="0 0 96 78" fill="none" xmlns="http://www.w3.org/2000/svg">
            <g class="runner-body">
              <!-- Lightning Spark behind blade -->
              <path d="M74 20 L80 28 L75 30 L84 40 L76 34 L80 31 Z" fill="#fde047"/>
              <!-- Gold Blade -->
              <path d="M56 44 L86 34 L87 37 L57 47 Z" fill="#fef08a"/>
              <path d="M54 44 L59 42 L60 47 L55 48 Z" fill="#d97706"/>
              <!-- Flowing Yellow-Orange Uroko Haori -->
              <path d="M22 38 L46 32 L48 54 L9 57 C13 48 16 42 22 38 Z" fill="#facc15"/>
              <path d="M18 46 L23 53 L13 53 Z M30 40 L35 47 L25 47 Z M40 46 L45 53 L35 53 Z" fill="#fef9c3"/>
              <path d="M10 54 L47 52 L48 55 L9 57 Z" fill="#ea580c"/>
              <!-- Uniform torso -->
              <path d="M36 33 L50 32 L54 52 L36 53 Z" fill="#1f2933"/>
              <!-- Face -->
              <circle cx="48" cy="21" r="12" fill="#f8dbc0"/>
              <!-- Golden yellow spiky hair with orange tips -->
              <path d="M34 22 C33 10 42 5 52 7 C60 8 64 14 61 20 L55 14 L51 20 L46 14 L41 20 L37 16 Z" fill="#facc15"/>
              <path d="M34 21 L29 19 L35 16 Z M41 9 L44 3 L48 8 Z M52 8 L58 4 L58 11 Z M60 15 L66 13 L61 20 Z" fill="#f59e0b"/>
              <!-- Focused eye -->
              <circle cx="54" cy="22" r="2.2" fill="#78350f"/>
              <circle cx="54.7" cy="21.3" r="0.7" fill="#ffffff"/>
              <!-- Front arm -->
              <path d="M48 38 L58 42 L56 47 L46 43 Z" fill="#facc15"/>
              <circle cx="57" cy="45" r="2.6" fill="#f8dbc0"/>
            </g>
            <!-- Stride legs -->
            <path class="leg leg-a" d="M38 52 L31 69 L39 70 L45 53 Z" fill="#1f2933"/>
            <path class="leg leg-b" d="M48 52 L57 68 L64 67 L54 51 Z" fill="#facc15"/>
          </svg>

          <!-- NEZUKO -->
          <svg class="runner char-nezuko" data-char="nezuko" viewBox="0 0 96 78" fill="none" xmlns="http://www.w3.org/2000/svg">
            <g class="runner-body">
              <!-- Flowing black hair with flame-orange tips -->
              <path d="M36 16 C28 24 20 38 14 54 L36 48 Z" fill="#17111a"/>
              <path d="M14 54 L19 46 L25 52 L28 45 L34 49 L14 56 Z" fill="#f97316"/>
              <!-- Dark haori -->
              <path d="M26 37 L44 33 L47 56 L18 57 C20 49 23 42 26 37 Z" fill="#23161d"/>
              <!-- Pink kimono -->
              <path d="M34 34 L50 33 L55 56 L32 56 Z" fill="#f472b6"/>
              <!-- Red-white checkered obi sash -->
              <rect x="33" y="42" width="21" height="6" fill="#be123c"/>
              <rect x="37" y="42" width="4" height="3" fill="#fff1f5"/>
              <rect x="45" y="42" width="4" height="3" fill="#fff1f5"/>
              <rect x="41" y="45" width="4" height="3" fill="#fff1f5"/>
              <!-- Face -->
              <circle cx="48" cy="21" r="12" fill="#fbe2d0"/>
              <!-- Hair bangs & ribbon -->
              <path d="M35 22 C34 10 42 5 52 7 C59 8 63 14 60 19 L54 14 L49 19 L44 14 L39 19 Z" fill="#17111a"/>
              <path d="M39 10 L44 7 L43 13 Z" fill="#f472b6"/>
              <!-- Bright bamboo muzzle -->
              <rect x="51" y="23.5" width="12" height="5" rx="2" fill="#10b981" stroke="#065f46" stroke-width="0.9"/>
              <line x1="41" y1="24" x2="51" y2="25.5" stroke="#e11d48" stroke-width="1.3"/>
              <!-- Cute pink eye -->
              <circle cx="53.5" cy="19.5" r="2.3" fill="#db2777"/>
              <circle cx="54.2" cy="18.8" r="0.75" fill="#ffffff"/>
              <!-- Tiny forward arm -->
              <path d="M47 37 L57 40 L55 44 L45 42 Z" fill="#f472b6"/>
              <circle cx="57" cy="42" r="2.4" fill="#fbe2d0"/>
            </g>
            <!-- Stride legs -->
            <path class="leg leg-a" d="M38 54 L32 69 L39 70 L44 55 Z" fill="#fbe2d0"/>
            <path class="leg leg-b" d="M47 54 L55 68 L62 67 L53 53 Z" fill="#1e151a"/>
          </svg>

          <!-- INOSUKE -->
          <svg class="runner char-inosuke" data-char="inosuke" viewBox="0 0 96 78" fill="none" xmlns="http://www.w3.org/2000/svg">
            <g class="runner-body">
              <!-- Back serrated Nichirin blade -->
              <path d="M30 40 L10 26 L12 24 L15 27 L17 25 L20 29 L33 38 Z" fill="#94a3b8"/>
              <!-- Front serrated Nichirin blade -->
              <path d="M56 44 L86 28 L88 30 L84 32 L82 31 L79 34 L76 33 L73 36 L58 47 Z" fill="#38bdf8"/>
              <path d="M54 44 L60 41 L61 46 L56 48 Z" fill="#f8fafc"/>
              <!-- Muscular shirtless torso -->
              <path d="M36 33 L50 32 L54 50 L36 51 Z" fill="#f2c9a8"/>
              <!-- Brown boar-fur waist pelt -->
              <path d="M31 48 L56 47 L58 55 L28 56 Z" fill="#9a6337"/>
              <path d="M30 55 L34 59 L38 55 L42 59 L47 55 L52 59 L56 54 Z" fill="#7c4a24"/>
              <!-- Iconic Boar Mask Head -->
              <ellipse cx="48" cy="21" rx="14" ry="12" fill="#94a3b8"/>
              <!-- Ears -->
              <path d="M37 13 L35 5 L43 10 Z M52 10 L58 4 L58 13 Z" fill="#64748b"/>
              <!-- Boar hair tuft -->
              <path d="M40 12 L44 6 L48 11 L52 7 L55 12 Z" fill="#475569"/>
              <!-- Pink snout -->
              <ellipse cx="60" cy="24" rx="5.5" ry="4" fill="#d8a2a8"/>
              <circle cx="62" cy="23.5" r="0.9" fill="#334155"/>
              <!-- Pale curved tusk -->
              <path d="M56 26 Q62 29 66 23" stroke="#f8fafc" stroke-width="2.4" stroke-linecap="round" fill="none"/>
              <!-- Glowing fierce blue eye -->
              <ellipse cx="53" cy="18.5" rx="3" ry="2.2" fill="#38bdf8"/>
              <circle cx="53.5" cy="18.5" r="1.2" fill="#0f172a"/>
              <!-- Forward arm -->
              <path d="M48 38 L58 41 L57 46 L46 43 Z" fill="#f2c9a8"/>
            </g>
            <!-- Stride legs -->
            <path class="leg leg-a" d="M38 53 L31 69 L39 70 L45 54 Z" fill="#1e293b"/>
            <path class="leg leg-b" d="M48 53 L56 68 L63 67 L54 52 Z" fill="#0f172a"/>
          </svg>
        </div>

        <div class="ground"><div class="dashes"></div></div>
      </div>
      <div class="prompt"><span class="led"></span><span>DINOFETCH</span> <b>v2.0.1</b></div>
      <div class="sub" id="subText">running after your links...</div>
      <div class="hint">warming up local engine</div>
    </div>
  </div>
  <script>window.__applyLoaderTheme();</script>
</body>
</html>
"""

_CUSTOM_LOAD_CSS = """:root,html[data-theme="tanjiro"]{
  --bg:#0b0e0d;--card:#121916;--well:#070a09;--line:#23362e;
  --accent:#18b88a;--gold:#f0b429;--top:#e8590c;--txt:#f6f1e7;--dim:#94a39d;
  --pat:rgba(24,184,138,.045);
}
html[data-theme="zenitsu"]{
  --bg:#0c0b12;--card:#15131f;--well:#08070d;--line:#36304c;
  --accent:#facc15;--gold:#fde047;--top:#f59e0b;--txt:#fefce8;--dim:#b5aec9;
  --pat:rgba(250,204,21,.05);
}
html[data-theme="nezuko"]{
  --bg:#120a10;--card:#1c1118;--well:#0a0509;--line:#442737;
  --accent:#f472b6;--gold:#34d399;--top:#e11d48;--txt:#fff1f5;--dim:#c2a4b4;
  --pat:rgba(244,114,182,.05);
}
html[data-theme="inosuke"]{
  --bg:#0a0f16;--card:#111a24;--well:#060a10;--line:#273b52;
  --accent:#38bdf8;--gold:#e6b17e;--top:#0284c7;--txt:#f0f7ff;--dim:#9cb1c7;
  --pat:rgba(56,189,248,.05);
}
*{box-sizing:border-box;margin:0;padding:0}
html,body{
  height:100%;background:var(--bg);color:var(--txt);
  font-family:'Segoe UI',system-ui,Consolas,sans-serif;
  overflow:hidden;
  background-image:repeating-linear-gradient(45deg,var(--pat) 0,var(--pat) 2px,transparent 2px,transparent 28px);
}
.boot-wrap{
  min-height:100%;display:flex;align-items:center;justify-content:center;padding:22px;
}
.card{
  width:100%;max-width:340px;background:var(--card);
  border:1px solid var(--line);border-top:3px solid var(--top);border-radius:16px;
  padding:26px 20px 24px;text-align:center;
  box-shadow:0 4px 0 rgba(0,0,0,.35);
}
.stage{
  position:relative;height:112px;width:100%;overflow:hidden;
  background:var(--well);border:1px solid var(--line);border-radius:12px;
  margin-bottom:18px;contain:layout style paint;
}
.links-layer{
  position:absolute;inset:0;z-index:1;pointer-events:none;color:var(--gold);
}
.char-layer{
  position:absolute;inset:0;z-index:3;pointer-events:none;
}
.runner{
  display:none;position:absolute;left:50%;bottom:8px;width:118px;height:94px;
  margin-left:-59px;will-change:transform;
  animation:charBob .36s ease-in-out infinite alternate;
}
html[data-theme="tanjiro"] .char-tanjiro{display:block}
html[data-theme="zenitsu"] .char-zenitsu{display:block}
html[data-theme="nezuko"] .char-nezuko{display:block}
html[data-theme="inosuke"] .char-inosuke{display:block}
.leg-a{transform-origin:41px 52px;will-change:transform;animation:strideA .36s ease-in-out infinite alternate}
.leg-b{transform-origin:51px 52px;will-change:transform;animation:strideB .36s ease-in-out infinite alternate}
.link{
  position:absolute;left:0;width:19px;height:19px;opacity:.6;will-change:transform;
  animation:flyLink 1.8s linear infinite;
}
.link.l1{top:16px;animation-delay:0s}
.link.l2{top:42px;animation-delay:.9s;color:var(--accent)}
.ground{
  position:absolute;left:0;right:0;bottom:14px;height:3px;overflow:hidden;
  background:var(--line);z-index:2;
}
.dashes{
  width:200%;height:100%;will-change:transform;
  background:repeating-linear-gradient(90deg,var(--gold) 0,var(--gold) 14px,transparent 14px,transparent 30px);
  animation:groundRun .52s linear infinite;
}
.prompt{
  display:flex;align-items:center;justify-content:center;gap:7px;
  font-size:15px;color:var(--accent);font-weight:800;letter-spacing:.9px;
}
.prompt b{color:var(--gold)}
.led{
  width:8px;height:8px;border-radius:50%;background:var(--accent);
}
.sub{color:var(--txt);font-size:12px;margin-top:8px;font-weight:600}
.hint{color:var(--dim);font-size:10.5px;letter-spacing:.9px;text-transform:uppercase;margin-top:6px}
@keyframes charBob{
  from{transform:translate3d(0,0,0)}
  to{transform:translate3d(0,-4px,0)}
}
@keyframes strideA{
  from{transform:rotate(-22deg)}
  to{transform:rotate(20deg)}
}
@keyframes strideB{
  from{transform:rotate(20deg)}
  to{transform:rotate(-22deg)}
}
@keyframes flyLink{
  from{transform:translate3d(330px,0,0);opacity:0}
  15%{opacity:.78}
  85%{opacity:.78}
  to{transform:translate3d(-32px,0,0);opacity:0}
}
@keyframes groundRun{
  from{transform:translate3d(0,0,0)}
  to{transform:translate3d(-30px,0,0)}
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


def _patch_theme_splash_url(dist_dir: str) -> None:
    """Pass last chosen theme from SharedPreferences to _load.html as a URL hash."""
    java_path = os.path.join(
        dist_dir, "src", "main", "java", "org", "kivy", "android", "PythonActivity.java"
    )
    if not os.path.isfile(java_path):
        return
    src = open(java_path, encoding="utf-8").read()
    if "DINOFETCH_THEME_SPLASH_V1" in src:
        return

    repl = (
        "\\g<1>/* DINOFETCH_THEME_SPLASH_V1 */\n"
        "\\g<1>String dfTheme = \"tanjiro\";\n"
        "\\g<1>try {\n"
        "\\g<1>    if (PythonActivity.mActivity != null) {\n"
        "\\g<1>        dfTheme = PythonActivity.mActivity.getSharedPreferences(\"dinofetch_prefs\", 0).getString(\"theme\", \"tanjiro\");\n"
        "\\g<1>    }\n"
        "\\g<1>} catch (Throwable ignored) {}\n"
        "\\g<1>if (dfTheme == null || (!dfTheme.equals(\"zenitsu\") && !dfTheme.equals(\"nezuko\") && !dfTheme.equals(\"inosuke\"))) { dfTheme = \"tanjiro\"; }\n"
        "\\g<1>\\g<2> + \"#\" + dfTheme\\g<3>"
    )
    updated, count = re.subn(
        r'^([ \t]*)([A-Za-z0-9_]+\.loadUrl\("file:///android_asset/_load\.html")(\s*\);)$',
        repl,
        src,
        count=1,
        flags=re.M,
    )
    if not count:
        updated, count = re.subn(
            r'^([ \t]*)([A-Za-z0-9_]+\.loadUrl\([^;]*_load\.html[^;\)]*)(\s*\);)$',
            repl,
            src,
            count=1,
            flags=re.M,
        )
    if count:
        with open(java_path, "w", encoding="utf-8") as fh:
            fh.write(updated)


def before_apk_build(toolchain) -> None:
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _patch_styles_xml(dist_dir)
    _patch_python_activity(dist_dir)
    _patch_theme_splash_url(dist_dir)
    _apply_custom_loader(os.path.join(dist_dir, "webview_includes"), private_dir)


def after_apk_build(toolchain) -> None:
    # build.py renders strings.tmpl.xml -> strings.xml between before_apk_build and
    # after_apk_build, so re-apply _patch_styles_xml here before Gradle compiles resources.
    private_dir = getattr(getattr(toolchain, "args", None), "private", None)
    dist_dir = os.getcwd()
    _patch_styles_xml(dist_dir)
    _apply_custom_loader(os.path.join(dist_dir, "src", "main", "assets"), private_dir)
