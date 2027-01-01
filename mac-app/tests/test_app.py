import json, os, signal, subprocess, sys, time, types
from pathlib import Path
from unittest.mock import MagicMock
import pytest
SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
import logic

# ---- what the window says
def now(**k):
    return {**dict(time=1000, beat=1000, gate="CLOSED", since=None, offline=False, unclear=False, seen=998, picture=995), **k}
Z, E = logic.TEXT["zh"], logic.TEXT["en"]
@pytest.mark.parametrize("n,run,at,kind", [
    (now(), 900, 1001, "closed"), (now(gate="OPEN FULLY", since=700), 900, 1001, "full"),
    (now(seen=900), 800, 1001, "unsure"), (now(offline=True), 900, 1001, "offline"),
    (now(), 900, 1100, "stuck"), (now(time=1090, beat=900), 900, 1095, "stuck"),   # never an old CLOSED
    (now(time=800), 900, 901, "starting"), (None, 900, 1001, "starting"), (now(), 0, 1001, "stopped"),
    (now(gate="not known yet", picture=0), 900, 1001, "offline"), (now(gate="not known yet", picture=0), 980, 1001, "starting")])
def test_kind(n, run, at, kind):
    for t in (Z, E):
        got = logic.describe(n, run, "Boom", False, t, at); assert got[0] == kind and got[1] == t[kind] and "{" not in got[2]
def test_open_time_and_other():
    assert logic.describe(now(gate="OPEN WIDE", since=700), 900, "", False, Z, 1001)[2] == "已经开了 5 分钟"
    assert logic.describe(now(), 0, "x", True, Z, 1001)[2] == Z["s_other"]
def test_languages_match():
    import re as _re, string
    assert Z.keys() == E.keys()
    for k in Z: assert {f[1] for f in string.Formatter().parse(Z[k]) if f[1]} == {f[1] for f in string.Formatter().parse(E[k]) if f[1]}, k
    html = (SRC / "ui.html").read_text()
    assert set(_re.findall(r'data-t="(\w+)"', html)) | set(_re.findall(r"\b[Tt]\.(\w+)", html.split("<script>")[1])) - {"textContent", "min", "dataset"} <= Z.keys() | {"target", "has"}
def test_openings(tmp_path):
    from datetime import datetime
    f = tmp_path / "l.csv"; clock = datetime(2027, 1, 2, 12).timestamp()
    f.write_text("time,door\n2027-01-01T20:00:00,OPEN WIDE\n2027-01-01T20:05:00,CLOSED\n2027-01-01T23:59:00,OPEN A LITTLE\n"
                 "2027-01-02T00:03:00,CLOSED\n2027-01-02T01:00:00,CLOSED\njunk\n2027-01-02T07:00:00,OPEN A LITTLE\n2027-01-02T07:00:20,OPEN FULLY\n"
                 "2027-01-02T07:00:40,OPEN A LITTLE\n2027-01-02T07:01:00,CLOSED\n2027-01-02T11:50:00,OPEN A LITTLE\n")
    found = logic.read_openings(f, clock); o = logic.openings(found, Z)
    hours, hour = logic.spans(found, clock); assert hour == 12 and [[round(x, 2) for x in y] for y in hours] == [[0, .05], [7, 7.02], [11.83, 12]]
    assert [(x["what"], x["at"], x["long"], x["now"]) for x in o] == [("大门开了一点", "11:50 AM", "现在还开着", True),
        ("大门全开", "7:00 AM", "开了 1 分钟", False), ("大门开了一点", "11:59 PM", "开了 4 分钟", False)]
    assert logic.read_openings(tmp_path / "none", clock) == [] and logic.openings([], Z) == []
def test_settings(tmp_path):
    f = tmp_path / "settings.json"; f.write_text(json.dumps({"language": "zh", "picture_every": 10, "offline_help": "看"}))
    ok = {"alert_after_minutes": 5, "night_from": "22:30", "night_to": "07:00", "bedtime": ""}
    assert logic.save_settings(tmp_path, json.dumps(ok)); got = json.loads(f.read_text())
    assert got["picture_every"] == 10 and got["offline_help"] == "看" and got["night_from"] == "22:30"
    for bad in ({"night_to": ""}, {"bedtime": "25:00"}, {"alert_after_minutes": -1}, {"alert_after_minutes": "x"}, {"bedtime": "9:00"}):
        assert not logic.save_settings(tmp_path, json.dumps({**ok, **bad}))
    assert not logic.save_settings(tmp_path, "{") and json.loads(f.read_text()) == got

# ---- keeping it running
class P:
    def __init__(s, *a, **k): s.code, s.pid, s.a = None, 999999, a
    def poll(s): return s.code
    def wait(s, t): return s.code
def runner(tmp_path):
    (tmp_path / "door_data").mkdir()
    t, made = [1000.0], []
    def popen(*a, **k):
        made.append(P(*a)); return made[-1]
    return logic.Runner(tmp_path, "py", "w.py", popen, lambda: t[0]), t, made
def test_restart_after_crash(tmp_path):
    r, t, made = runner(tmp_path); r.start(); assert r.check() == 1000
    made[0].code = 1; r.log.write_text("hello\nBoom\n")
    assert r.check() == 0 and "Boom" in r.problem
    t[0] += 10; assert r.check() == 0 and len(made) == 1
    t[0] += 15; assert r.check() == t[0] and len(made) == 2 and not r.problem
    for _ in range(9):
        made[-1].code = 1; r.check(); w = r.again - t[0]; assert w <= 300; t[0] = r.again; assert r.check()
def test_other_window(tmp_path):
    r, t, made = runner(tmp_path); r.start(); made[0].code = 1
    r.log.write_text(logic.ALREADY + ". Close this one and keep that one.\n")
    r.check(); assert r.other

# ---- the real child process, with a stand-in gate program
FAKE = '''
import time
from pathlib import Path
DATA = Path(__file__).parent / "door_data"
STATUS = {"beat": time.time(), "gate": "CLOSED", "since": None, "offline": False, "unclear": False, "seen": time.time()}
LATEST = {"frame": "x", "time": time.time(), "live": None}
def load_config(): return {"roi": [1, 2, 3, 4]}
def gate_photo(f, roi): return b"JPG"
def main():
    print("watching", flush=True)
    try:
        while True: time.sleep(.2)
    except KeyboardInterrupt: (DATA / "ended").write_text("nicely")
'''
def wait(f, s=8):
    e = time.time() + s
    while time.time() < e:
        if f(): return True
        time.sleep(.1)
    return False
def child(tmp_path, pid):
    d = tmp_path / "door_data"; d.mkdir(); (tmp_path / "gate_watch.py").write_text(FAKE)
    return d, subprocess.Popen([sys.executable, str(SRC / "watcher.py"), str(tmp_path), str(pid)], start_new_session=True)
def test_child_reports_and_stops_nicely(tmp_path):
    d, p = child(tmp_path, os.getpid())
    assert wait((d / "app_photo.jpg").exists) and json.loads((d / "now.json").read_text())["gate"] == "CLOSED"
    os.killpg(p.pid, signal.SIGINT); p.wait(5); assert (d / "ended").exists()
def test_child_ends_when_app_is_gone(tmp_path):
    app = subprocess.Popen(["sleep", "60"]); d, p = child(tmp_path, app.pid)
    assert wait((d / "now.json").exists)
    app.kill(); app.wait(); p.wait(8); assert (d / "ended").exists()

# ---- lid
def lid(tmp_path, ok=True, off=(False,)):
    calls, off = [], list(off)
    l = logic.Lid(tmp_path, "S", lambda *a, **k: calls.append(a) or ok, lambda: off.pop(0) if len(off) > 1 else off[0])
    return l, calls
def test_lid_cancelled_password(tmp_path):
    l, _ = lid(tmp_path, ok=False); assert not l.turn_on() and not l.is_on()
def test_lid_out(tmp_path):
    l, c = lid(tmp_path, off=[True, True, False]); assert l.turn_on() and l.is_on()
    assert l.turn_off(nap=lambda s: 0) and not l.is_on() and len(c) == 1
def test_lid_out_when_file9_left_it(tmp_path):
    l, c = lid(tmp_path, off=[True, False]); assert l.turn_off() and c == [("pmset -a disablesleep 0",)]
def test_lid_out_admits_failure(tmp_path):
    l, c = lid(tmp_path, ok=False, off=[True]); assert not l.turn_off()
def test_login(tmp_path):
    a = logic.Login("/x/Gate Watch.app", tmp_path); assert not a.is_on(); a.set(True); assert a.is_on()
    a.file.write_bytes(a.file.read_bytes().replace(b"Gate Watch.app", b"4 Start.command")); assert not a.is_on()
    a.set(True); a.set(False); assert not a.file.exists()

# ---- the administrator script, with stand-ins for the Mac's own commands
def helper(tmp_path, power="Battery Power", level=80, mac="a:1b:2:3c:4:5", closed="Yes", app=None):
    b = tmp_path / "bin"; b.mkdir(); w = lambda n, t: ((b / n).write_text("#!/bin/sh\n" + t), (b / n).chmod(0o755))
    s = lambda n, t: (tmp_path / n).write_text(t)
    s("power", power); s("level", str(level)); s("mac", mac); s("lid", closed)
    T = tmp_path
    w("pmset", f'[ "$1" = -g ] && {{ echo "Now drawing from \'$(cat {T}/power)\'"; echo " -Batt (id=1) $(cat {T}/level)%; x"; exit; }}\necho "$*" >> {T}/calls')
    w("route", f'[ -s {T}/mac ] && echo "    gateway: 10.0.0.1"'); w("ping", ":")
    w("arp", f'echo "? (10.0.0.1) at $(cat {T}/mac) on en0"'); w("sleep", "exec /bin/sleep 0.003")
    w("ioreg", f'echo "  \\"AppleClamshellState\\" = $(cat {T}/lid)"')
    (T / "flag").touch()
    p = subprocess.Popen(["/bin/sh", "-c", (SRC / "lid.sh").read_text(), "gate", str(T / "flag"), str(T / "log"), str(app or os.getpid())],
                         env={"PATH": f"{b}:/usr/bin:/bin"})
    return p, s, lambda: (T / "calls").read_text().split("\n")[:-1] if (T / "calls").exists() else [], lambda: (T / "log").read_text()
def test_helper_keeps_going_on_battery_here(tmp_path):
    p, s, calls, log = helper(tmp_path); time.sleep(3); assert p.poll() is None and calls() == ["-a disablesleep 1"]
    (tmp_path / "flag").unlink(); p.wait(5)
    assert calls() == ["-a disablesleep 1", "-a disablesleep 0", "sleepnow"] and "turned off in the app" in log()
@pytest.mark.parametrize("mac", ["", "9:9:9:9:9:9"])
def test_helper_leaves_home(tmp_path, mac):
    p, s, calls, log = helper(tmp_path); time.sleep(.5); s("mac", mac); p.wait(20)
    assert "away from this Wi-Fi" in log() and calls()[-1] == "sleepnow" and not (tmp_path / "flag").exists()
def test_helper_low_battery_lid_open(tmp_path):
    p, s, calls, log = helper(tmp_path, closed="No"); s("level", "20"); p.wait(20)
    assert "battery was down to 20%" in log() and calls()[-1] == "-a disablesleep 0"
def test_helper_charger_in_no_wifi(tmp_path):
    p, s, calls, log = helper(tmp_path, power="AC Power", level=5, mac=""); time.sleep(3); assert p.poll() is None
    p.terminate(); p.wait(5); assert calls()[-2:] == ["-a disablesleep 0", "sleepnow"]
def test_helper_app_closed(tmp_path):
    a = subprocess.Popen(["sleep", "60"]); p, s, calls, log = helper(tmp_path, app=a.pid); time.sleep(.3); a.kill(); a.wait(); p.wait(10)
    assert "the app was closed" in log() and "-a disablesleep 0" in calls()

# ---- window code runs through once, with the Mac's window parts replaced
def test_window_code(tmp_path, monkeypatch):
    d = tmp_path / "door_data"; d.mkdir()
    ak, fo, ob = MagicMock(), types.ModuleType("Foundation"), types.ModuleType("objc")
    class NSObject:
        @classmethod
        def alloc(c): return c()
        def init(s): return s
    fo.NSObject, fo.NSTimer, ob.python_method = NSObject, MagicMock(), lambda f: f
    for n, m in (("AppKit", ak), ("Foundation", fo), ("objc", ob), ("WebKit", MagicMock())): monkeypatch.setitem(sys.modules, n, m)
    monkeypatch.setattr(sys, "argv", ["app.py", str(tmp_path), "/x/Gate Watch.app"]); monkeypatch.delitem(sys.modules, "app", raising=False)
    import app
    monkeypatch.setattr(logic.Runner, "start", lambda s: setattr(s, "started", 1)); monkeypatch.setattr(logic.Login, "set", lambda *a: None)
    monkeypatch.setattr(logic, "sleep_is_off", lambda: False)
    monkeypatch.setattr(logic.Lid, "turn_on", lambda s: s.flag.touch() or True); monkeypatch.setattr(logic.Lid, "turn_off", lambda s: s.flag.unlink() or True)
    g = app.Gate.alloc().init(); g.applicationDidFinishLaunching_(None)
    (d / "app_photo.jpg").write_bytes(b"x"); app.SHOW.touch(); g.tick_(None); assert not app.SHOW.exists()
    msg = lambda **b: g.userContentController_didReceiveScriptMessage_(None, types.SimpleNamespace(body=lambda: b))
    msg(do="ready"); assert g.ready
    msg(do="lidOn"); assert wait(lambda: not g.busy) and g.lid.is_on(); g.tick_(None)
    msg(do="goOut"); assert wait(lambda: not g.busy); g.tick_(None); assert g.note == g.t["safe"] and g.good
    msg(do="save", settings="{"); assert not g.good
    msg(do="save", settings=json.dumps({"alert_after_minutes": 4, "night_from": "", "night_to": "", "bedtime": "22:00"}))
    assert g.good and logic.load_settings(d)["bedtime"] == "22:00"
    msg(do="nonsense"); msg(do="login"); msg(do="restart"); g.hide_(None); g.settings_(None); g.show_(None); g.applicationWillTerminate_(None)

# ---- live view: the real gate program reads a stand-in camera that locks its video like the V380
ROOT = Path(__file__).resolve().parents[2]
@pytest.fixture
def camera(tmp_path, monkeypatch):
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    p = subprocess.Popen([sys.executable, str(ROOT / "tests/fake_camera.py"), "hevc", "31", "20", "part", "16", str(port)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "ready"
    d = tmp_path / "door_data"; d.mkdir()
    monkeypatch.setattr(sys, "argv", ["watcher.py", str(ROOT), "1"]); monkeypatch.delitem(sys.modules, "watcher", raising=False)
    sys.path.insert(0, str(ROOT)); import watcher; dw = watcher.dw
    monkeypatch.setattr(dw, "DATA", d)
    cam = dw.Camera({"ip": "127.0.0.1", "port": port, "id": "12345678", "user": "admin", "password": "p@ss 1"}, 10)
    monkeypatch.setitem(dw.LATEST, "camera", cam); cam.wait()
    import threading; live = watcher.Live(); threading.Thread(target=live.run, daemon=True).start()
    yield d, cam, dw
    (d / "live.json").unlink(missing_ok=True); time.sleep(.5); p.kill()
def test_live_view(camera):
    import cv2, av, numpy as np
    d, cam, dw = camera; time.sleep(1)
    assert not (d / "app_live.jpg").exists()                     # nothing is sent until somebody asks
    L = logic.Live(d); L.start(); shots = []
    def look(seconds):
        e = time.time() + seconds
        while time.time() < e:
            p = L.picture()
            if p: shots.append(p)
            time.sleep(.03)
    look(4); n = len(shots); assert n > 15 and L.state()["on"] and not L.state()["first"] and L.state()["left"] > 50
    first = cv2.imdecode(np.frombuffer(shots[-1], np.uint8), 1); assert first.shape[:2] == (360, 640)
    L.change("lens"); look(1); other = cv2.imdecode(np.frombuffer(shots[-1], np.uint8), 1)
    assert L.state()["lens"] == "yard" and np.abs(first.astype(int) - other).mean() > 20
    L.change("snap"); look(1); assert L.news() == "photo" and L.news() is None
    L.change("film"); assert L.state()["left"] > 170; look(3); L.change("film"); look(1); assert L.news() == "film"
    files = sorted(d.parent.glob("照片和录像/*")); assert [f.suffix for f in files] == [".jpg", ".mp4"]
    with av.open(str(files[1])) as v:
        frames = [f.time for f in v.decode(video=0)]; assert len(frames) > 15 and 2 < frames[-1] - frames[0] < 4.5
    L.stop(); time.sleep(4.5); stamp = cam.stamp; time.sleep(2); assert cam.stamp == stamp and dw.V380Capture.GAP == .3   # back to saving data
    assert wait(lambda: cam.stamp > stamp, 14)                   # and the slow pictures for the watching go on
def test_film_is_finished_when_time_runs_out(camera):
    d, cam, dw = camera; L = logic.Live(d); L.start(); assert wait(lambda: L.picture())
    L.change("film"); time.sleep(1.5); L.ask["until"] = time.time() + .2; L.write()
    assert wait(lambda: L.news() == "film") and not L.on()
def test_live_never_runs_by_an_old_request(camera):
    d, cam, dw = camera
    for until in (time.time() - 1, time.time() + 9999): (d / "live.json").write_text(json.dumps({"from": 0, "until": until, "lens": "gate"})); time.sleep(.7); assert not (d / "app_live.jpg").exists()
    (d / "live.json").write_text("{oops"); time.sleep(.5); assert not (d / "app_live.jpg").exists()
def test_live_without_a_camera(tmp_path):
    clock = [1000.0]; L = logic.Live(tmp_path, lambda: clock[0]); L.change("snap"); L.stop(); assert not (tmp_path / "live.json").exists()
    L.start(); assert L.picture() is None and not L.failed(); clock[0] += 26; assert L.failed(); clock[0] += 40; assert not L.on()
def test_live_in_the_window(tmp_path, monkeypatch):
    test_window_code(tmp_path, monkeypatch); import app
    g = app.Gate.alloc().init(); g.applicationDidFinishLaunching_(None); said = []; g.js = lambda *a: said.append(a)
    msg = lambda **b: g.userContentController_didReceiveScriptMessage_(None, types.SimpleNamespace(body=lambda: b))
    msg(do="live"); assert g.live.on() and g.live_timer; (app.DATA / "app_live.jpg").write_bytes(b"x"); os.utime(app.DATA / "app_live.jpg", (time.time() + 1,) * 2)
    g.liveTick_(None); assert any(a[0] == "liveShot" for a in said)
    msg(do="lens"); msg(do="film"); msg(do="files"); (app.DATA / "live_saved.json").write_text(json.dumps({"id": time.time(), "kind": "film"}))
    msg(do="live"); assert not g.live.on(); g.filmSaved_(None); assert ("saved", g.t["got_film"]) in said and g.live_timer is None
    msg(do="live"); g.live.seen = 9e9; g.live.ask["until"] = 0; g.liveTick_(None); assert g.live_timer is None and not [a for a in said if a[0] == "live"][-1][1]["on"]

def test_language_choice(tmp_path):
    f = tmp_path / "settings.json"; f.write_text(json.dumps({"language": "zh", "picture_every": 10}))
    assert logic.languages(tmp_path) == ("zh", "zh")
    logic.set_language(tmp_path, "app", "en"); assert logic.languages(tmp_path) == ("en", "zh")          # the family's messages stay Chinese
    logic.set_language(tmp_path, "telegram", "en"); logic.set_language(tmp_path, "app", "zh"); assert logic.languages(tmp_path) == ("zh", "en")
    for a in (("app", "fr"), ("picture_every", "en")): logic.set_language(tmp_path, *a)
    assert logic.languages(tmp_path) == ("zh", "en") and json.loads(f.read_text())["picture_every"] == 10
    f.write_text(json.dumps({"language": "zh"})); logic.set_language(tmp_path, "telegram", "en"); assert logic.languages(tmp_path) == ("zh", "en")
def test_language_in_the_window(tmp_path, monkeypatch):
    test_window_code(tmp_path, monkeypatch); import app
    logic.store(app.DATA, language="zh"); g = app.Gate.alloc().init(); g.applicationDidFinishLaunching_(None); said = []; g.js = lambda *a: said.append(a)
    send = lambda **b: g.userContentController_didReceiveScriptMessage_(None, types.SimpleNamespace(body=lambda: b)); send(do="ready")
    send(do="language", which="app", lang="en"); assert g.t is E and ("setup", E, False) in said and ("page", True) in said
def test_sound_choice(tmp_path, monkeypatch):
    test_window_code(tmp_path, monkeypatch); import app
    g = app.Gate.alloc().init(); g.applicationDidFinishLaunching_(None); said = []; g.js = lambda *a: said.append(a)
    send = lambda **b: g.userContentController_didReceiveScriptMessage_(None, types.SimpleNamespace(body=lambda: b)); send(do="ready")
    assert said[-1][1]["sound"] if said[-1][0] == "render" else True
    send(do="sound", on=False); assert [a for a in said if a[0] == "render"][-1][1]["sound"] is False and logic.load_settings(app.DATA)["bedtime"] == "22:00"

# ---- the page for the phones
def test_phone_page(tmp_path, monkeypatch):
    import web, threading, http.client
    d = tmp_path / "door_data"; d.mkdir(); (tmp_path / "web.html").write_text("<p>hi"); (tmp_path / "web.png").write_bytes(b"png"); t0 = time.time() - 60
    s = web.server(d, tmp_path / "web.html", tmp_path / "web.png", t0, "127.0.0.1", 0); threading.Thread(target=s.serve_forever, daemon=True).start(); key = web.secret(d)
    assert len(key) >= 20 and key == web.secret(d) and (d / "web_key.txt").stat().st_mode & 0o77 == 0
    def get(path, how="GET", **h):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5); c.request(how, path, headers=h); r = c.getresponse(); return r.status, r.read(), dict(r.getheaders())
    for p in ("/", "/state", "/wrong/state", "/" + key, "/" + key + "/../config.json", f"/{key}/config.json", f"/{key}/settings.json", f"/{key}/%2e%2e/config.json", f"/{key[:-1]}/state", "/é"[:1] + "x"):
        if p != "/" + key: assert get(p)[0] == 404, p
    code, body, h = get(f"/{key}/"); assert code == 200 and body == b"<p>hi" and get(f"/{key}/", **{"If-None-Match": h["ETag"]})[0] == 304
    now_ = now(time=time.time(), beat=time.time(), seen=time.time(), picture=time.time(), gate="OPEN WIDE", since=time.time() - 300); (d / "now.json").write_text(json.dumps(now_))
    (d / "door_log.csv").write_text("time,door\n")
    got = json.loads(get(f"/{key}/state?lang=en")[1]); assert got["kind"] == "wide" and got["head"] == E["wide"] and json.loads(get(f"/{key}/words")[1]) == Z
    (d / "now.json").write_text(json.dumps({**now_, "time": time.time() - 99, "beat": 0})); assert json.loads(get(f"/{key}/state")[1])["kind"] not in ("closed", "wide")   # never old news
    assert get(f"/{key}/photo.jpg")[0] == 404; (d / "app_photo.jpg").write_bytes(b"jpg"); assert get(f"/{key}/photo.jpg")[1] == b"jpg"
    assert b"no longer valid" in get("/wrong/")[1] and not (d / "web_seen.json").exists()
    get(f"/{key}/oops?x"); web.note(d, None, "", ""); web.note(d, "", "", "x iPhone Version/27.3"); web.note(d, "oops", "bad%20thing", "")
    assert get(f"/{key}/oops?bad%20thing")[0] == 204 and json.loads((d / "web_seen.json").read_text())["error"] == "bad thing" and key not in (d / "web_seen.json").read_text()
    import ssl, socket
    t = time.time(); c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    with pytest.raises(ssl.SSLError): c.wrap_socket(socket.create_connection(("127.0.0.1", s.server_address[1]), 5))
    assert time.time() - t < 1 and '"https"' in (d / "web_hits.json").read_text() and key not in (d / "web_hits.json").read_text()
    for how in ("POST", "PUT", "DELETE"): assert get(f"/{key}/state", how)[0] == 501
    monkeypatch.setattr(web, "TAILSCALE", web.ipaddress.ip_network("10.0.0.0/8")); s.shutdown(); s.server_close()
def test_phone_page_refuses_other_networks(tmp_path):
    import web, threading, http.client
    d = tmp_path / "door_data"; d.mkdir(); (tmp_path / "web.html").write_text("x"); (tmp_path / "web.png").write_bytes(b"x")
    s = web.server(d, tmp_path / "web.html", tmp_path / "web.png", 0, "0.0.0.0", 0); threading.Thread(target=s.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5); c.request("GET", f"/{web.secret(d)}/"); assert c.getresponse().status == 404; s.shutdown(); s.server_close()
def test_own_address():
    import web
    run = lambda text: lambda *a, **k: types.SimpleNamespace(stdout=text)
    assert web.own_address(run("inet 127.0.0.1\n\tinet 192.168.0.9 netmask\n\tinet 100.64.0.5 --> 100.64.0.5")) == "100.64.0.5" and web.own_address(run("inet 100.20.1.1\ninet 10.0.0.2")) is None
def test_phone_page_follows_the_switch(tmp_path, monkeypatch):
    import web, threading, socket
    d = tmp_path / "door_data"; d.mkdir(); (tmp_path / "web.html").write_text("x"); (tmp_path / "web.png").write_bytes(b"x")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); monkeypatch.setattr(web, "LOCAL", port); monkeypatch.setattr(web, "own_address", lambda: "100.64.0.5")
    cli = tmp_path / "Tailscale"; cli.write_text('#!/bin/sh\necho "$TAILSCALE_BE_CLI $@" >> ' + str(tmp_path / "calls") + "\necho Available within your tailnet\nexec sleep 30\n"); cli.chmod(0o755)
    share = web.Share(program=cli); threading.Thread(target=web.keep_open, args=(d, tmp_path, 0, .1, share), daemon=True).start()
    def up():
        try: socket.create_connection(("127.0.0.1", port), 1).close(); return True
        except OSError: return False
    time.sleep(.4); assert not up() and not share.running(); logic.store(d, web=True); assert wait(lambda: up() and share.running())
    assert (tmp_path / "calls").read_text().strip() == f"1 serve --tcp=8765 tcp://127.0.0.1:{port}"
    assert wait(lambda: "Available" in (d / "web_share.json").read_text()); share.child.kill(); assert wait(lambda: len((tmp_path / "calls").read_text().splitlines()) == 2 and share.running())
    logic.store(d, web=False); assert wait(lambda: not up() and not share.running())

def test_the_words_can_be_seen():
    """The big words once vanished while the picture around them was changed. Look at the real page."""
    import subprocess as sp
    code = """
import sys; sys.path.insert(0, sys.argv[1]); import logic
from playwright.sync_api import sync_playwright
html = open(sys.argv[2]).read()
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome')
    for w, h in ((920, 640), (390, 844)):
        g = b.new_page(viewport={'width': w, 'height': h}); g.set_content(html); g.wait_for_timeout(300)
        g.evaluate("t=>setup(t,true)", logic.TEXT['zh'])
        for kind in ('closed', 'little', 'wide', 'full', 'unsure', 'offline', 'stopped'):
            g.evaluate("([k,h])=>render({kind:k,head:h,detail:'11:19 PM 的画面',taken:'',openings:[],spans:[],hour:1,langs:['zh','zh'],sound:false,settings:{}})", [kind, logic.TEXT['zh'][kind]])
            for q in ('#say h1', '#say p'):
                x, y, bw, bh, top, size = g.evaluate("q=>{const e=document.querySelector(q),r=e.getBoundingClientRect(),c=document.elementsFromPoint(r.x+20,r.y+r.height/2)[0];return [r.x,r.y,r.width,r.height,e.contains(c)||c==e,parseFloat(getComputedStyle(e).fontSize)]}", q)
                assert 0 < x and 0 < y < 200 and bh > 15 and top and size >= (36 if 'h1' in q else 14), (w, kind, q, x, y, bh, top, size)
"""
    res = SRC.parent / "dist/Gate Watch.app/Contents/Resources"
    if not res.exists() or sp.run(["python3", "-c", "import playwright"], capture_output=True).returncode: pytest.skip("needs the built app and playwright")
    for page in ("ui.html", "web.html"):
        r = sp.run(["python3", "-c", code, str(SRC), str(res / page)], capture_output=True, text=True); assert r.returncode == 0, page + r.stderr[-600:]
