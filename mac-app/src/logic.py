"""Everything the app decides, without any window code, so it can be tested anywhere."""
import json
import os
import plistlib
import re
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

LABEL = "home.gatewatch.start"
ALREADY = "Already watching in another window"


TEXT = {
    "zh": {
        "closed": "大门关着", "little": "大门开了一点", "wide": "大门开得很大", "full": "大门全开", "open": "大门开着",
        "unsure": "看不准大门", "offline": "摄像头断线了", "starting": "正在连接…", "stuck": "程序卡住了", "stopped": "没有在看门",
        "s_closed": "Peewee 在看门，{seen}", "s_open": "已经开了 {open}", "s_unsure": "请看右边的照片确认一下",
        "s_offline": "现在没有在看大门", "s_starting": "马上就好，大约 1 分钟", "s_stuck": "请打开“设置”，按“重新开始”",
        "s_stopped": "会自己再开始：{why}", "s_other": "终端机的窗口还在看门",
        "lid": "合上盖子也看门", "lid_on": "可以合上盖子了，会继续看门", "lid_off": "现在合上盖子就会停止看门",
        "typing": "请在弹出的窗口输入 Mac 密码", "sleeping": "正在恢复正常睡眠…", "out": "我要出门",
        "safe": "可以合上盖子放进书包了", "unsafe": "Mac 在书包里还会醒着！请再按一次“我要出门”", "no_lid": "没有打开，密码可能没输入",
        "lid_ended": "合盖看门停了：{why}", "failed": "没有成功，请再试一次",
        "today": "今天", "fence": "栅栏缺一块，就是大门开过", "theapp": "这个 app", "photo": "大门现在的照片", "pet": "摸摸 Peewee", "none": "今天还没有开过", "still": "现在还开着", "for": "开了 {open}",
        "alerts": "提醒时间", "after": "开多久才提醒", "min": "分钟", "night": "晚上一打开就提醒", "nightsay": "从几点到几点",
        "bed": "睡前检查", "bedsay": "每晚告诉大家大门有没有关", "save": "保存", "saved": "已保存，正在用新的时间重新开始",
        "bad": "时间没有填好，没有保存", "login": "开机后自动打开", "web": "爸妈手机的网页", "websay": "用手机扫一扫，再加到主屏幕", "weboff": "手机和这台 Mac 都要开着 Tailscale", "webno": "这台 Mac 的 Tailscale 没有打开", "webseen": "上次有手机打开：{at}", "webbad": "Tailscale 没有帮忙转：", "webnone": "还没有手机连进来", "webold": "{at} 有手机打开旧网址，请重新扫", "copy": "复制网址", "copied": "已复制", "newlink": "换新网址", "sound": "声音", "soundsay": "按钮、玩具和 Peewee 的声音", "lang": "这个 app 的语言", "tglang": "Telegram 通知的语言", "tgsay": "全家人在群组里看到的语言", "again": "重新开始看门", "againsay": "画面卡住时再用", "againgo": "重新开始",
        "take": "由这个 app 接手看门", "nophoto": "等一下就有照片", "settings": "设置", "back": "返回", "bark": "汪汪", "show": "打开窗口", "quit": "退出（停止看门）",
        "quitting": "退出后就没有人看大门了", "quitinfo": "要继续看门，按“取消”，再把窗口关掉就可以。", "cancel": "取消", "doquit": "退出",
        "live": "看现场", "stop": "停止", "connecting": "正在连接摄像头…", "lens_gate": "看大门", "lens_yard": "看车位", "snap": "拍照",
        "film": "录像", "filming": "停止录像", "got_photo": "照片已保存", "got_film": "录像已保存", "files": "打开文件夹", "nolive": "连不到摄像头，请再试一次",
        "under": "不到 1 分钟", "mins": "{m} 分钟", "hours": "{h} 小时 {m} 分钟"},
    "en": {
        "closed": "Gate is closed", "little": "Gate is open a little", "wide": "Gate is open wide", "full": "Gate is fully open",
        "open": "Gate is open", "unsure": "Not sure", "offline": "Camera offline", "starting": "Connecting…",
        "stuck": "The program is stuck", "stopped": "Not watching",
        "s_closed": "Peewee is on guard, {seen}", "s_open": "Open for {open}", "s_unsure": "Check the picture on the right",
        "s_offline": "Nobody is watching the gate right now", "s_starting": "Ready in about a minute",
        "s_stuck": "Open Settings and press Start again", "s_stopped": "It will start again by itself: {why}",
        "s_other": "A Terminal window is still watching",
        "lid": "Watch with the lid closed", "lid_on": "You can close the lid. The gate is still watched.",
        "lid_off": "Closing the lid now stops the watching", "typing": "Type your Mac password in the window that opens",
        "sleeping": "Turning normal sleep back on…", "out": "I'm going out", "safe": "Safe to close the lid and go",
        "unsafe": "The Mac would stay awake in your bag! Press I'm going out again.", "no_lid": "Not turned on. Was the password typed?",
        "lid_ended": "Lid watching stopped: {why}", "failed": "That did not work. Please try again.",
        "today": "Today", "fence": "A missing picket means the gate was open", "theapp": "This app", "photo": "The gate right now", "pet": "Pet Peewee", "none": "Not opened today", "still": "still open", "for": "open for {open}",
        "alerts": "Alert times", "after": "Alert when open for", "min": "min", "night": "Alert at once at night", "nightsay": "From and until",
        "bed": "Bedtime check", "bedsay": "Tells everyone each night if the gate is closed", "save": "Save",
        "saved": "Saved. Starting again with the new times.", "bad": "A time is missing. Nothing was saved.",
        "login": "Open after login", "web": "Page for the family's phones", "websay": "Scan it with a phone, then add it to the Home Screen", "weboff": "The phone and this Mac both need Tailscale on", "webno": "Tailscale is off on this Mac", "webseen": "Last opened on a phone: {at}", "webbad": "Tailscale did not pass it on:", "webnone": "No phone has connected yet", "webold": "{at}: a phone opened an old link. Scan again.", "copy": "Copy link", "copied": "Copied", "newlink": "New link", "sound": "Sounds", "soundsay": "Buttons, toys and Peewee", "lang": "Language of this app", "tglang": "Language of Telegram alerts", "tgsay": "What the whole family sees in the group", "again": "Start watching again", "againsay": "If the picture is stuck", "againgo": "Start again",
        "take": "Let this app do the watching", "nophoto": "The picture is on its way", "settings": "Settings", "back": "Back", "bark": "Woof", "show": "Show window", "quit": "Quit (stops watching)",
        "quitting": "Nobody watches the gate after you quit", "quitinfo": "To keep watching, press Cancel and just close the window.",
        "cancel": "Cancel", "doquit": "Quit",
        "live": "Watch live", "stop": "Stop", "connecting": "Connecting to the camera…", "lens_gate": "Gate", "lens_yard": "Car park", "snap": "Photo",
        "film": "Record", "filming": "Stop recording", "got_photo": "Photo saved", "got_film": "Video saved", "files": "Open folder", "nolive": "No picture from the camera. Please try again.",
        "under": "less than a minute", "mins": "{m} min", "hours": "{h} h {m} min"}}
WHY_ZH = {"away from this Wi-Fi without the charger": "没插电，也离开了这个 Wi-Fi", "the app was closed": "app 关掉了",
          "turned off in the app": "你关掉了", "the Mac refused": "Mac 不允许", "stopped": "被停止了"}
KINDS = {"CLOSED": "closed", "OPEN A LITTLE": "little", "OPEN WIDE": "wide", "OPEN FULLY": "full", "OPEN": "open"}
LIGHT = {"closed": "🟢", "unsure": "🟡", **dict.fromkeys(("little", "wide", "full", "open"), "🔴")}


def length(seconds, t):
    m = int(max(0, seconds) // 60)
    if m < 1:
        return t["under"]
    return t["mins"].format(m=m) if m < 60 else t["hours"].format(h=m // 60, m=m % 60)


def clock_text(stamp, seconds=False):
    return datetime.fromtimestamp(stamp).strftime("%I:%M:%S %p" if seconds else "%I:%M %p").lstrip("0")


def read_now(data):
    try:
        return json.loads((data / "now.json").read_text())
    except (OSError, ValueError):
        return None


def kind_of(now, running, clock):
    """What can honestly be said right now. An old answer is never repeated as if it were new."""
    if not running:
        return "stopped"
    if not now or now["time"] < running or not now["beat"]:
        return "starting"
    if clock - now["time"] > 30 or clock - now["beat"] > 90:
        return "stuck"
    if now["offline"] or (not now["picture"] and clock - running > 60):
        return "offline"
    if now["gate"] not in KINDS:
        return "starting"
    return "unsure" if clock - now["seen"] > 45 else KINDS[now["gate"]]


def describe(now, running, runner_problem, other, t, clock=None):
    """(kind, headline, detail, time of the picture)"""
    clock = clock or time.time()
    kind = kind_of(now, running, clock)
    seen = clock_text(now["picture"], True) if now and now["picture"] and kind not in ("stopped", "starting") else ""
    if other:
        detail = t["s_other"]
    elif kind in ("little", "wide", "full", "open"):
        detail = t["s_open"].format(open=length(clock - (now["since"] or clock), t)).replace("了 不到", "了不到")
    else:
        detail = t[f"s_{kind}"].format(seen=seen, why=runner_problem or "…")
    return kind, t[kind], detail, seen


ORDER = ["open", "little", "wide", "full"]


def read_openings(log, clock):
    """Every opening that touches today: (start, end or None, how wide)."""
    day = datetime.fromtimestamp(clock).date()
    found, start, widest = [], None, 0
    try:
        rows = log.read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return []
    for row in rows:
        stamp, _, name = row.partition(",")
        try:
            when, kind = datetime.fromisoformat(stamp), KINDS[name.strip()]
        except (ValueError, KeyError):
            continue
        if kind == "closed":
            if start:
                found.append((start, when, widest))
            start = None
        else:
            if not start:
                start, widest = when, 0
            widest = max(widest, ORDER.index(kind))
    if start:
        found.append((start, None, widest))
    return [x for x in found if (x[1] or datetime.fromtimestamp(clock)).date() == day]


def spans(found, clock):
    """The same openings as hours of today, for the fence."""
    now = datetime.fromtimestamp(clock)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    hours = [[max(0.0, (x - midnight).total_seconds() / 3600) for x in (a, b or now)] for a, b, _ in found]
    return hours, (now - midnight).total_seconds() / 3600


def openings(found, t, most=3):
    """The latest openings as text, newest first."""
    out = []
    for a, b, w in reversed(found):
        out.append({"what": t[ORDER[w]], "at": clock_text(a.timestamp()), "now": b is None,
                    "long": t["still"] if b is None else t["for"].format(open=length((b - a).total_seconds(), t)).replace("了 不到", "了不到")})
    return out[:most]


DEFAULTS = {"alert_after_minutes": 5, "night_from": "", "night_to": "", "bedtime": "", "language": "en"}


def load_settings(data):
    try:
        return {**DEFAULTS, **json.loads((data / "settings.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(data, text):
    """Save only the alert times, and only if they make sense. Everything else stays."""
    try:
        new = json.loads(text)
        minutes = float(new["alert_after_minutes"])
        times = {k: str(new[k]) for k in ("night_from", "night_to", "bedtime")}
    except (ValueError, KeyError, TypeError):
        return False
    good = all(not v or re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) for v in times.values())
    if not good or not 0 <= minutes <= 1440 or bool(times["night_from"]) != bool(times["night_to"]):
        return False
    store(data, alert_after_minutes=minutes, **times)
    return True


def store(data, **new):
    part = data / "settings.json.part"
    part.write_text(json.dumps({**load_settings(data), **new}, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(part, data / "settings.json")


def languages(data):
    """(language of this window, language of the Telegram messages). The family can have their own."""
    s = load_settings(data)
    family = "zh" if s["language"] == "zh" else "en"
    return (s["app_language"] if s.get("app_language") in TEXT else family), family


def set_language(data, which, lang):
    if lang in TEXT and which in ("app", "telegram"):
        window, _ = languages(data)
        store(data, **({"app_language": lang} if which == "app" else {"app_language": window, "language": lang}))


class Runner:
    """Keeps the gate program running: starts it, and starts it again if it stops."""

    def __init__(self, folder, python, script, popen=subprocess.Popen, clock=time.time):
        self.folder, self.python, self.script = Path(folder), python, script
        self.popen, self.clock = popen, clock
        self.log = self.folder / "door_data" / "app.log"
        self.proc, self.started, self.problem = None, 0.0, ""
        self.again, self.fails, self.other = 0.0, 0, False

    def start(self):
        self.stop()
        (self.folder / "door_data" / "now.json").unlink(missing_ok=True)
        with self.log.open("wb") as out:
            self.proc = self.popen(
                ["/usr/bin/caffeinate", "-i", str(self.python), "-u", str(self.script),
                 str(self.folder), str(os.getpid())],
                cwd=self.folder, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                start_new_session=True)
        self.started, self.problem, self.other = self.clock(), "", False

    def stop(self):
        if self.proc and self.proc.poll() is None:
            for sig, wait in ((signal.SIGINT, 6), (signal.SIGTERM, 3), (signal.SIGKILL, 3)):
                try:
                    os.killpg(self.proc.pid, sig)
                    self.proc.wait(wait)
                    break
                except ProcessLookupError:
                    break
                except subprocess.TimeoutExpired:
                    continue
        self.proc = None

    def last_line(self):
        try:
            lines = [x.strip() for x in self.log.read_text(errors="replace").splitlines()]
            return next((x for x in reversed(lines) if x), "")
        except OSError:
            return ""

    def check(self):
        """Call often. Returns the start time while the program runs, else 0."""
        if self.proc and self.proc.poll() is None:
            if self.clock() - self.started > 600:
                self.fails = 0
            return self.started
        if self.proc:                       # it has just stopped
            self.proc = None
            line = self.last_line()
            self.other = ALREADY in line
            self.fails += 1
            self.again = self.clock() + (15 if self.other else min(300, 10 * 2 ** self.fails))
            self.problem = line[:90]
        elif self.again and self.clock() >= self.again:
            self.again = 0.0
            self.start()
            return self.started
        return 0.0


def other_watchers(run=subprocess.run):
    out = run(["/usr/bin/pgrep", "-f", "gate_watch.py watch"], capture_output=True, text=True).stdout
    return [int(x) for x in out.split() if int(x) != os.getpid()]


def sleep_is_off(run=subprocess.run):
    out = run(["/usr/bin/pmset", "-g"], capture_output=True, text=True).stdout
    return any(x.split()[-1] == "1" for x in out.splitlines() if "SleepDisabled" in x)


PROMPT = "Gate Watch needs your Mac password to change sleep with the lid closed."
ADMIN = """on run argv
set c to "/bin/sh -c " & quoted form of (item 1 of argv) & " gate"
repeat with i from 3 to count of argv
set c to c & " " & quoted form of (item i of argv)
end repeat
if item 2 of argv is "behind" then set c to c & " > /dev/null 2>&1 &"
do shell script c with prompt "Gate Watch needs your Mac password to change sleep with the lid closed." with administrator privileges
end run"""


def as_admin(script, *args, behind=False, run=subprocess.run):
    """macOS itself asks for the password. This program never sees it."""
    r = run(["/usr/bin/osascript", "-e", ADMIN, script, "behind" if behind else "wait", *map(str, args)],
            capture_output=True, text=True)
    return r.returncode == 0


class Live:
    """Asks the watcher for live pictures. Ends by itself, so mobile data is not wasted."""

    LONG, FILM_LONG, PATIENCE = 60, 180, 25

    def __init__(self, data, clock=time.time):
        self.data, self.clock, self.ask, self.seen = data, clock, {}, 0.0
        self.saved = self.read_saved().get("id", 0)

    def read_saved(self):
        try:
            return json.loads((self.data / "live_saved.json").read_text())
        except (OSError, ValueError):
            return {}

    def write(self):
        part = self.data / "live.json.part"
        part.write_text(json.dumps(self.ask))
        os.replace(part, self.data / "live.json")

    def start(self):
        now = self.clock()
        self.ask, self.seen = {"from": now, "until": now + self.LONG, "lens": self.ask.get("lens", "gate"), "film": False}, 0.0
        self.write()

    def on(self):
        return self.clock() < self.ask.get("until", 0)

    def stop(self):
        if self.ask:
            self.ask.update(until=0, film=False)
            self.write()

    def change(self, what):
        if not self.on():
            return
        now = self.clock()
        if what == "lens":
            self.ask["lens"] = "yard" if self.ask["lens"] == "gate" else "gate"
        elif what == "snap":
            self.ask["snap"] = now
        elif what == "film":
            self.ask["film"] = not self.ask["film"]
            if self.ask["film"]:
                self.ask["until"] = now + self.FILM_LONG
        self.write()

    def picture(self):
        """The next live picture, or None when there is nothing new."""
        f = self.data / "app_live.jpg"
        try:
            when = f.stat().st_mtime
            if when <= max(self.seen, self.ask.get("from", 0)):
                return None
            if not self.seen:               # the time to connect does not count
                self.ask["until"] = self.clock() + self.LONG
                self.write()
            self.seen = when
            return f.read_bytes()
        except OSError:
            return None

    def failed(self):
        return self.on() and not self.seen and self.clock() - self.ask["from"] > self.PATIENCE

    def news(self):
        """What was saved since the last look: "photo", "film" or None."""
        got = self.read_saved()
        if got.get("id", 0) <= self.saved:
            return None
        self.saved = got["id"]
        return got.get("kind")

    def state(self):
        return {"on": self.on(), "left": max(0, round(self.ask.get("until", 0) - self.clock())), "first": not self.seen,
                "lens": self.ask.get("lens", "gate"), "film": bool(self.ask.get("film"))}


class Lid:
    def __init__(self, data, script, admin=as_admin, off=sleep_is_off):
        self.flag, self.log = Path(data) / "lid_on", Path(data) / "lid.txt"
        self.script, self.admin, self.off = script, admin, off
        self.flag.unlink(missing_ok=True)   # left over from a crash

    def is_on(self):
        return self.flag.exists()

    def turn_on(self):
        self.flag.write_text(str(os.getpid()))
        self.log.touch()
        if self.admin(self.script, self.flag, self.log, os.getpid(), behind=True):
            return True
        self.flag.unlink(missing_ok=True)
        return False

    def turn_off(self, wait=10, nap=time.sleep):
        """True once the Mac really sleeps again when the lid is closed."""
        was_on = self.is_on()
        self.flag.unlink(missing_ok=True)
        for _ in range(wait if was_on else 0):
            if not self.off():
                return True
            nap(1)
        if self.off():                      # file 9, or left over from before a restart
            self.admin("pmset -a disablesleep 0")
        return not self.off()

    def why_off(self):
        try:
            last = [x for x in self.log.read_text().splitlines() if "app: " in x][-1]
            return last.split("OFF: ")[1].split(" (result")[0] if "OFF: " in last else ""
        except (OSError, IndexError):
            return ""


class Login:
    """Open the app after login. Takes the place of '11 Open 4 after login'."""

    def __init__(self, app, home=None):
        self.app = str(app)
        self.file = Path(home or Path.home()) / "Library/LaunchAgents" / f"{LABEL}.plist"

    def is_on(self):
        try:
            return self.app in plistlib.loads(self.file.read_bytes())["ProgramArguments"]
        except (OSError, ValueError, KeyError, plistlib.InvalidFileException):
            return False

    def set(self, on):
        if on:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_bytes(plistlib.dumps({
                "Label": LABEL, "RunAtLoad": True,
                "ProgramArguments": ["/usr/bin/open", self.app]}))
        else:
            self.file.unlink(missing_ok=True)
