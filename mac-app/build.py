"""Build "Gate Watch.app" and a zip of it."""
import base64
import plistlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
APP = HERE / "dist/Gate Watch.app"
VERSION = "5.5"


def phone(page):
    """The same page for a phone: it asks the Mac for news, and has no buttons that change anything."""
    def swap(a, b):
        nonlocal page
        assert page.count(a) == 1, a
        page = page.replace(a, b)
    swap("img-src data:;", "img-src data: blob: 'self'; connect-src 'self';")
    swap("<title>Gate Watch</title>", '<title>Peewee</title><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
         '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
         '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><meta name="apple-mobile-web-app-title" content="Peewee">'
         '<meta name="referrer" content="no-referrer"><link rel="apple-touch-icon" href="icon.png">')
    swap("</style>", (HERE / "src/phone.css").read_text(encoding="utf-8") + "</style>")
    swap("</head><body>", """</head><body data-time="day"><div id="wait">Peewee 来了…<small id="why">第一次打开要等几秒</small></div>
<script>onerror=(m,f,l,c)=>{const w=document.getElementById("why");if(w)w.textContent="出错了，请截图："+m+" "+l+":"+c;fetch("oops?"+encodeURIComponent((m+" "+l+":"+c).slice(0,200))).catch(()=>{})};onunhandledrejection=e=>onerror(String(e.reason),"",0,0)</script>""")
    swap('send("ready");', (HERE / "src/phone.js").read_text(encoding="utf-8"))
    return page


def main(wheels):
    shutil.rmtree(HERE / "dist", ignore_errors=True)
    res, mac = APP / "Contents/Resources", APP / "Contents/MacOS"
    (res / "lib").mkdir(parents=True)
    mac.mkdir()
    shutil.copy(HERE / "src/launcher", mac / "Gate Watch")
    (mac / "Gate Watch").chmod(0o755)
    for f in ("app.py", "logic.py", "watcher.py", "web.py", "lid.sh"):
        shutil.copy(HERE / "src" / f, res)
    art = {f.stem: "data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()
           for f in (HERE / "src/art").glob("*.webp")}
    art.update({"snd-" + f.stem: base64.b64encode(f.read_bytes()).decode() for f in (HERE / "src/sounds").glob("*.wav")})
    page = re.sub(r"\{\{([\w-]+)\}\}", lambda m: art[m[1]], (HERE / "src/ui.html").read_text(encoding="utf-8"))
    (res / "ui.html").write_text(page, encoding="utf-8")
    (res / "web.html").write_text(phone(page), encoding="utf-8")
    icon = Image.open(HERE / "src/icon.png").convert("RGBA").crop((100, 100, 924, 924))
    flat = Image.new("RGBA", icon.size, (100, 165, 205, 255))
    flat.alpha_composite(icon)
    flat.convert("RGB").resize((180, 180), Image.LANCZOS).save(res / "web.png")
    for w in sorted(Path(wheels).glob("*.whl")):
        zipfile.ZipFile(w).extractall(res / "lib")
    Image.open(HERE / "src/icon.png").save(res / "gate.icns")
    (APP / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Gate Watch", "CFBundleDisplayName": "Gate Watch",
        "CFBundleIdentifier": "home.gatewatch.app", "CFBundleExecutable": "Gate Watch",
        "CFBundleIconFile": "gate", "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "12.0", "NSHighResolutionCapable": True,
        "NSLocalNetworkUsageDescription": "Gate Watch gets the picture of the gate from your camera."}))
    subprocess.run(["zip", "-qry", "../GateWatch.zip", "Gate Watch.app"], cwd=APP.parent, check=True)


main(sys.argv[1])
