"""Gate Watch: the window and the menu bar light for the gate program."""
import base64
import fcntl
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

import objc
from AppKit import (
    NSAlert, NSAlertSecondButtonReturn, NSApplication, NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered, NSColor, NSImage, NSMakeRect, NSMakeSize, NSMenu, NSMenuItem, NSStatusBar,
    NSVariableStatusItemLength, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskFullSizeContentView,
    NSWindowStyleMaskMiniaturizable, NSWindowStyleMaskResizable, NSWindowStyleMaskTitled,
    NSWindowTitleHidden, NSWorkspace, NSPasteboard, NSPasteboardTypeString)
from Foundation import NSObject, NSTimer
from WebKit import WKWebView, WKWebViewConfiguration

import logic
import web

FOLDER, APP = Path(sys.argv[1]), Path(sys.argv[2])
DATA, RES = FOLDER / "door_data", Path(__file__).resolve().parent
SHOW = DATA / "app_show"
WIDTH, HEIGHT = 920, 640


class Gate(NSObject):
    def applicationDidFinishLaunching_(self, _):
        self.lang = logic.languages(DATA)[0]
        self.bar = None
        self.t = logic.TEXT[self.lang]
        self.lid = logic.Lid(DATA, (RES / "lid.sh").read_text())
        self.login = logic.Login(APP)
        self.runner = logic.Runner(FOLDER, FOLDER / "venv/bin/python", RES / "watcher.py")
        self.photo_time, self.busy, self.note, self.good = 0, "", "", False
        self.lid_was = self.ready = self.turning = False
        self.live, self.live_timer = logic.Live(DATA), None
        self.build_window()
        self.build_menu()
        self.runner.start()
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "tick:", None, True)
        self.tick_(None)
        self.show_(None)

    @objc.python_method
    def build_window(self):
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
                 | NSWindowStyleMaskResizable | NSWindowStyleMaskFullSizeContentView)
        box = NSMakeRect(0, 0, WIDTH, HEIGHT)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            box, style, NSBackingStoreBuffered, False)
        self.win.setTitle_("Gate Watch")
        self.win.setTitleVisibility_(NSWindowTitleHidden)
        self.win.setTitlebarAppearsTransparent_(True)
        self.win.setBackgroundColor_(NSColor.windowBackgroundColor())
        self.win.setReleasedWhenClosed_(False)
        self.win.setContentMinSize_(NSMakeSize(820, 560))
        self.win.center()
        config = WKWebViewConfiguration.alloc().init()
        config.setMediaTypesRequiringUserActionForPlayback_(0)
        config.userContentController().addScriptMessageHandler_name_(self, "gate")
        self.web = WKWebView.alloc().initWithFrame_configuration_(box, config)
        self.win.setContentView_(self.web)
        self.web.loadHTMLString_baseURL_((RES / "ui.html").read_text(encoding="utf-8"), None)

    @objc.python_method
    def item(self, menu, title, action=None, key=""):
        i = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        if action:
            i.setTarget_(self)
        menu.addItem_(i)
        return i

    @objc.python_method
    def build_menu(self):
        if self.bar:
            NSStatusBar.systemStatusBar().removeStatusItem_(self.bar)
        self.bar = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self.line = self.item(menu, "…")
        self.line.setEnabled_(False)
        menu.addItem_(NSMenuItem.separatorItem())
        self.item(menu, self.t["show"], "show:")
        self.item(menu, self.t["lid"], "lidOn:")
        self.item(menu, self.t["out"], "goOut:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.item(menu, self.t["quit"], "quit:")
        self.bar.setMenu_(menu)
        # The app's own menu, so that Command+W and Command+Q work.
        top, first, sub = NSMenu.alloc().init(), NSMenuItem.alloc().init(), NSMenu.alloc().init()
        self.item(sub, self.t["show"], "show:", "1")
        self.item(sub, self.t["settings"] + "…", "settings:", ",")
        self.item(sub, "Close", "hide:", "w")
        self.item(sub, self.t["quit"], "quit:", "q")
        first.setSubmenu_(sub)
        top.addItem_(first)
        NSApplication.sharedApplication().setMainMenu_(top)

    @objc.python_method
    def js(self, name, *args):
        self.web.evaluateJavaScript_completionHandler_(
            f"{name}({','.join(json.dumps(a) for a in args)})", None)

    def userContentController_didReceiveScriptMessage_(self, _, message):
        body = message.body()
        do = str(body["do"])
        if do == "ready":
            self.js("setup", self.t, self.lang == "zh")
            self.ready, self.photo_time = True, 0
            self.show_link()
        elif do == "save":
            self.save(str(body["settings"]))
        elif do == "live":
            self.live_(None)
        elif do in ("lens", "snap", "film"):
            self.live.change(do)
            self.js("live", self.live.state())
        elif do in ("web", "newlink"):
            if do == "web":
                logic.store(DATA, web=bool(body["on"]))
            else:
                (DATA / "web_key.txt").unlink(missing_ok=True)
                self.restart_(None)
            self.show_link()
        elif do == "copy":
            board = NSPasteboard.generalPasteboard()
            board.clearContents()
            board.setString_forType_(self.link, NSPasteboardTypeString)
        elif do == "sound":
            logic.store(DATA, app_sound=bool(body["on"]))
        elif do == "language":
            logic.set_language(DATA, str(body["which"]), str(body["lang"]))
            if logic.languages(DATA)[0] != self.lang:
                self.lang = logic.languages(DATA)[0]
                self.t = logic.TEXT[self.lang]
                self.say("")
                self.build_menu()
                self.js("setup", self.t, self.lang == "zh")
                self.js("page", True)
                self.show_link()
                self.photo_time = 0
        elif do == "files":
            folder = FOLDER / "照片和录像"
            folder.mkdir(exist_ok=True)
            NSWorkspace.sharedWorkspace().openFile_(str(folder))
        elif do in ("lidOn", "goOut", "takeOver", "restart", "login"):
            getattr(self, do + "_")(None)
        self.tick_(None)

    def tick_(self, _):
        running = self.runner.check()
        kind, head, detail, taken = logic.describe(
            logic.read_now(DATA), running, self.runner.problem, self.runner.other, self.t)
        self.bar.button().setTitle_(logic.LIGHT.get(kind, "⚪️"))
        self.line.setTitle_(f"{head} · {detail}")
        on = self.lid.is_on()
        if self.lid_was and not on and not self.busy and not self.note:
            why = self.lid.why_off() or "stopped"
            self.say(self.t["lid_ended"].format(why=logic.WHY_ZH.get(why, why) if self.lang == "zh" else why))
        self.lid_was = on
        if self.ready:
            found = logic.read_openings(DATA / "door_log.csv", time.time())
            hours, hour = logic.spans(found, time.time())
            self.js("render", {
                "kind": kind, "head": head, "detail": detail, "taken": taken, "other": self.runner.other,
                "note": self.note, "good": self.good, "busy": bool(self.busy), "turning": self.turning,
                "lid": on and not self.busy,
                "lidsay": self.busy or self.t["lid_on" if on else "lid_off"],
                "login": self.login.is_on(), "langs": logic.languages(DATA), "webseen": self.web_seen(),
                "sound": bool(logic.load_settings(DATA).get("app_sound", True)), "openings": logic.openings(found, self.t), "spans": hours, "hour": hour,
                "settings": {k: v for k, v in logic.load_settings(DATA).items()
                             if k in ("alert_after_minutes", "night_from", "night_to", "bedtime")}})
            self.send_photo()
        if SHOW.exists():                   # the app was opened a second time
            SHOW.unlink(missing_ok=True)
            self.show_(None)

    @objc.python_method
    def send_photo(self):
        photo = DATA / "app_photo.jpg"
        if not self.win.isVisible() or not photo.exists():
            return
        when = photo.stat().st_mtime
        if when != self.photo_time and when >= self.runner.started:
            self.photo_time = when
            self.js("photo", "data:image/jpeg;base64," + base64.b64encode(photo.read_bytes()).decode())

    @objc.python_method
    def web_seen(self):
        try:
            share = json.loads((DATA / "web_share.json").read_text())
            if share["on"] and not share["running"]:
                return self.t["webbad"] + " " + share["text"][-160:]
        except (OSError, ValueError, KeyError):
            pass
        try:
            seen = json.loads((DATA / "web_seen.json").read_text())
            if seen["old"] > seen["page"]:
                return self.t["webold"].format(at=logic.clock_text(seen["old"]))
            at = logic.clock_text(seen["page"], False) + (f" ({seen['error']})" if seen["error"] else "")
            return self.t["webseen"].format(at=at)
        except (OSError, ValueError, KeyError):
            return self.t["webnone"]

    @objc.python_method
    def show_link(self):
        """The address for the phones, as a square to scan. Only ever shown on this Mac."""
        on = bool(logic.load_settings(DATA).get("web"))
        where = web.own_address() if on else None
        self.link, square = "", ""
        if where:
            import segno
            self.link = web.link(DATA, where)
            square = segno.make(self.link, error="m").svg_data_uri(scale=4, border=3, light="#fff")
        self.js("web", on, square)

    def live_(self, _):
        if self.live.on():
            self.end_live()
            return
        self.live.start()
        if not self.live_timer:
            self.live_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                0.1, self, "liveTick:", None, True)
        self.js("live", self.live.state())

    def liveTick_(self, _):
        picture = self.live.picture()
        if picture:
            self.js("liveShot", "data:image/jpeg;base64," + base64.b64encode(picture).decode())
        saved = self.live.news()
        if saved:
            self.js("saved", self.t["got_" + saved])
        bad = self.live.failed()
        if bad or not self.live.on() or not self.win.isVisible():
            self.end_live()
            if bad:
                self.js("saved", self.t["nolive"], False)
            return
        self.js("live", self.live.state())

    @objc.python_method
    def end_live(self):
        filming = self.live.ask.get("film")
        self.live.stop()
        if self.live_timer and not filming:
            self.live_timer.invalidate()
            self.live_timer = None
        if filming:                         # wait for the message that the video was saved
            self.live_timer.invalidate()
            self.live_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1.5, self, "filmSaved:", None, False)
        self.js("live", self.live.state())

    def filmSaved_(self, _):
        self.live_timer = None
        saved = self.live.news()
        if saved:
            self.js("saved", self.t["got_" + saved])

    @objc.python_method
    def say(self, text, good=False):
        self.note, self.good = text, good

    @objc.python_method
    def behind(self, text, work, turning=False):
        """Do slow work (a password window) without freezing the app. work gives (text, good)."""
        if self.busy:
            return
        self.busy, self.turning = text, turning
        self.say("")

        def go():
            try:
                self.say(*work())
            except Exception:
                self.say(self.t["failed"])
            self.busy, self.turning = "", False
        threading.Thread(target=go, daemon=True).start()

    def lidOn_(self, _):
        if not self.lid.is_on():
            self.behind(self.t["typing"],
                        lambda: ("",) if self.lid.turn_on() else (self.t["no_lid"],), turning=True)

    def goOut_(self, _):
        self.behind(self.t["sleeping"], lambda: (
            (self.t["safe"], True) if self.lid.turn_off() else (self.t["unsafe"],)))

    def takeOver_(self, _):
        for pid in logic.other_watchers():
            try:
                os.kill(pid, signal.SIGINT)
            except OSError:
                pass
        self.runner.again = self.runner.clock() + 4

    def restart_(self, _):
        self.runner.fails = 0
        self.say("")
        self.runner.start()

    @objc.python_method
    def save(self, text):
        if logic.save_settings(DATA, text):
            self.restart_(None)
            self.say(self.t["saved"], True)
        else:
            self.say(self.t["bad"])

    def login_(self, _):
        self.login.set(not self.login.is_on())

    def show_(self, _):
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.win.makeKeyAndOrderFront_(None)

    def settings_(self, _):
        self.show_(None)
        self.js("page", True)

    def hide_(self, _):
        self.win.orderOut_(None)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _, visible):
        self.show_(None)
        return True

    def quit_(self, _):
        a = NSAlert.alloc().init()
        a.setMessageText_(self.t["quitting"])
        a.setInformativeText_(self.t["quitinfo"])
        a.addButtonWithTitle_(self.t["cancel"])
        a.addButtonWithTitle_(self.t["doquit"])
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        if a.runModal() == NSAlertSecondButtonReturn:
            NSApplication.sharedApplication().terminate_(None)

    def applicationWillTerminate_(self, _):
        self.lid.flag.unlink(missing_ok=True)
        self.live.stop()
        if self.live_timer:
            time.sleep(0.5)                 # let the video file be finished
        self.runner.stop()


def main():
    lock = (DATA / "app.lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        SHOW.touch()
        return
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    icon = NSImage.alloc().initWithContentsOfFile_(str(RES / "gate.icns"))
    if icon:
        app.setApplicationIconImage_(icon)
    gate = Gate.alloc().init()
    app.setDelegate_(gate)
    signal.signal(signal.SIGTERM, lambda *_: app.terminate_(None))
    app.run()


if __name__ == "__main__":
    main()
