import re
import time
import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import gate_watch as g  # noqa: E402

ROI = [200, 60, 240, 410]
rng = np.random.default_rng(1)


def scene(opening, light=1.0):
    """Draw a simple gate. opening: 0 = closed, 1 = fully open."""
    f = np.full((480, 640, 3), (150, 165, 170), np.uint8)
    cv2.rectangle(f, (220, 80), (420, 460), (60, 80, 100), -1)
    cv2.rectangle(f, (232, 92), (408, 460), (45, 40, 38), -1)
    right = int(408 - 158 * opening)
    cv2.rectangle(f, (232, 92), (right, 460), (120, 170, 205), -1)
    cv2.circle(f, (right - 14, 280), 6, (30, 30, 30), -1)
    noisy = f.astype(float) * light + rng.normal(0, 6, f.shape)
    return np.clip(noisy, 0, 255).astype(np.uint8)


def look(opening, light=1.0):
    return g.describe(scene(opening, light), ROI)


@pytest.fixture(scope="module")
def judge():
    return g.Judge({"closed": [look(0)] * 3, "little": [look(.2)] * 3,
                    "wide": [look(.6)], "full": [look(1)]})


@pytest.mark.parametrize("light", [0.5, 1.0, 1.2])
@pytest.mark.parametrize("opening,expected", [(0, "CLOSED"), (.2, "OPEN"), (1, "OPEN")])
def test_position_in_different_light(judge, opening, expected, light):
    assert judge.judge(look(opening, light))[0] == expected


def test_size(judge):
    assert judge.size(look(.2)) == "A LITTLE"
    assert judge.size(look(.6)) == "WIDE"
    assert judge.size(look(1)) == "FULLY"


def test_older_lessons_are_split_into_wide_and_full(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "SAMPLES", tmp_path / "samples.npz")
    wide, full = look(.6), look(1)
    np.savez(g.SAMPLES, closed=[look(0)] * 10, little=[look(.2)] * 10,
             wide=([wide] * 5 + [full] * 5) * 2)
    s = g.load_samples()
    assert np.allclose(s["wide"], [wide] * 10) and np.allclose(s["full"], [full] * 10)


def test_car_in_front_of_part_of_the_gate(judge):
    for opening, expected in [(0, "CLOSED"), (.6, "OPEN"), (1, "OPEN")]:
        f = scene(opening)
        cv2.rectangle(f, (200, 300), (330, 470), (225, 225, 225), -1)
        cv2.circle(f, (260, 400), 40, (20, 20, 20), -1)
        d = g.describe(f, ROI)
        assert judge.judge(d)[0] in (expected, "UNSURE")
        assert judge.judge_parts(d) == expected


def test_fully_blocked_or_dark_view_is_unsure(judge):
    for f in (np.zeros((480, 640, 3), np.uint8), np.full((480, 640, 3), 240, np.uint8),
              rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)):
        assert judge.judge(g.describe(f, ROI))[0] == "UNSURE"


class Lights:
    """Feed the self-teacher steady views, the way the watch loop does."""

    def __init__(self, monkeypatch, tmp_path, taught):
        monkeypatch.setattr(g, "DATA", tmp_path)
        monkeypatch.setattr(g, "LEARNED", tmp_path / "learned.npz")
        self.t, self.now = g.SelfTeacher(taught), 0
        self.picture = np.zeros((10, 10, 3), np.uint8)

    def show(self, kind, d, seconds=5, sure=True):
        out = None
        for _ in range(seconds * 2):
            self.now += .5
            out = self.t.look(self.now, d, kind, sure, self.picture) or out
        return out


def other_light(opening):
    f = scene(opening).astype(float)
    f[:, :320] *= .45                        # a hard shadow over half the picture
    return g.describe(np.clip(f, 0, 255).astype(np.uint8), ROI)


@pytest.fixture
def taught():
    return {"closed": [look(0)], "little": [look(.2)], "wide": [look(.6)], "full": [look(1)]}


def test_learns_a_new_light_only_from_closed_and_little_together(monkeypatch, tmp_path, taught):
    x = Lights(monkeypatch, tmp_path, taught)
    assert x.show("closed", other_light(0), 3600) is None      # closed alone: never
    assert x.show("little", other_light(.2), 2) is None        # not steady long enough
    better = x.show("little", other_light(.2))
    assert better and better.judge(other_light(0))[0] == "CLOSED"
    assert better.judge(other_light(.2))[0] == "OPEN"
    assert len(g.load_learned()) == 1                          # still there after a restart
    assert x.show("closed", other_light(0)) is None            # this light is known now
    assert len(x.t.learned) == 1


def test_does_not_learn_from_unsure_old_or_confusing_views(monkeypatch, tmp_path, taught):
    x = Lights(monkeypatch, tmp_path, taught)
    x.show("closed", other_light(0))
    assert x.show("little", other_light(.2), sure=False) is None
    x.now += g.LEARN_WINDOW + 60
    assert x.show("little", other_light(.2)) is None           # closed was too long ago
    assert x.show("closed", other_light(.2)) is None           # would make both look the same
    assert not x.t.learned


def test_pieces_cannot_overrule_a_picture_that_leans_open(judge):
    assert judge.judge_parts(look(0), True) == "CLOSED"
    assert judge.judge_parts(look(0), False) == "UNSURE"


def test_state_needs_repeated_agreement():
    t = g.Tracker()
    assert [t.update("OPEN") for _ in range(g.CONFIRM - 1)] == [None] * (g.CONFIRM - 1)
    assert t.update("UNSURE") is None          # an unclear picture restarts the count
    answers = [t.update("OPEN") for _ in range(g.CONFIRM)]
    assert answers[-1] == "OPEN" and not any(answers[:-1])


@pytest.mark.parametrize("clock,expected", [
    ("22:59", False), ("23:00", True), ("03:00", True), ("06:59", True), ("07:00", False)])
def test_night_hours_cross_midnight(clock, expected):
    st = {"night_from": "23:00", "night_to": "07:00"}
    assert g.is_night(st, datetime.strptime(clock, "%H:%M")) is expected


def run_day(monkeypatch, tmp_path, start, plan, press=None, judge=None, seen=None, slow=None, **settings):
    """Play a plan of (state, minutes) through the real watch loop on a fake clock."""
    clock, sent, pressed = [start], [], []
    g.PRESSED.clear()
    monkeypatch.setattr(g, "telegram_call", lambda *a, **k: {"ok": True})

    class Time:
        time = staticmethod(lambda: clock[0].timestamp())

        @staticmethod
        def sleep(s):
            clock[0] += timedelta(seconds=s)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0]

    class Camera:
        def latest(self):
            # press = (button, minute): the family presses it under the current alert
            if press and not pressed and clock[0] >= start + timedelta(minutes=press[1]):
                pressed.append(1)
                g.answer_button({"tg_chat": 7}, {
                    "id": "1", "data": f"{press[0]}:{int(g.STATUS['since'])}",
                    "message": {"chat": {"id": 7}, "message_id": 5}})
            end = start
            for state, minutes in plan:
                end += timedelta(minutes=minutes)
                if clock[0] < end and state == "sleep":
                    clock[0] = end          # nothing runs while the computer sleeps
                    return None
                if clock[0] < end:
                    return None if state is None else np.full((1, 1, 3), state, np.uint8)
            raise KeyboardInterrupt

    class FakeJudge:
        def judge(self, d):
            return ("OPEN" if d else "CLOSED"), 0, 0

        def size(self, d):
            return "WIDE"

    monkeypatch.setattr(g, "time", Time)
    monkeypatch.setattr(g, "datetime", Clock)
    monkeypatch.setattr(g, "LOG", tmp_path / "log.csv")
    monkeypatch.setattr(g, "DATA", tmp_path)
    monkeypatch.setattr(g, "describe", lambda frame, roi: int(frame[0, 0, 0]))
    monkeypatch.setattr(g, "notify", lambda c, title, m, urgent=False, photo=None, opening=None: (
        sent.append(title), seen is not None and seen.append((title, photo, opening))))
    args = argparse.Namespace(st={**g.DEFAULTS, **settings}, debug=False)
    with pytest.raises(KeyboardInterrupt):
        cam = Camera()
        if slow:                           # a new picture only every few seconds
            cam.live = slow[0].live
            look = cam.latest
            kept = {}

            def latest():
                tick = int(clock[0].timestamp() // slow[1])
                now = look()
                if kept.get("tick") != tick:
                    kept.update(tick=tick, frame=now)
                cam.stamp = tick
                return kept["frame"]
            cam.latest = latest
        g.watch_loop(args, {"frame": [1, 1], "roi": [0, 0, 1, 1]}, judge or FakeJudge(), cam)
    return sent[1:]                            # skip the "watching started" message


NOON = datetime(2027, 1, 1, 12, 0)


def test_short_opening_is_silent(monkeypatch, tmp_path):
    assert run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 2), (0, 2)]) == []


def test_left_open_reminder_and_closed(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 40), (0, 1)])
    assert sent == ["Door left OPEN", "Door is still OPEN", "Door is CLOSED now"]


def test_night_opening_alerts_at_once(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, datetime(2027, 1, 1, 3, 0), [(0, 1), (1, 1), (0, 1)],
                   night_from="23:00", night_to="07:00")
    assert sent == ["Door is OPEN WIDE", "Door is CLOSED now"]


def test_offline_camera(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (None, 5), (0, 2)])
    assert sent == ["Door camera offline", "Door camera back online"]


def test_short_video_drops_are_silent(monkeypatch, tmp_path):
    assert run_day(monkeypatch, tmp_path, NOON, [(0, 2), (None, 2)] * 10) == []


def test_unsteady_video_sends_one_offline_message(monkeypatch, tmp_path):
    plan = [(0, 1), (None, 5)] + [(0, .5), (None, 4)] * 10
    assert run_day(monkeypatch, tmp_path, NOON, plan) == ["Door camera offline"]


def test_sleeping_computer_waking_briefly_is_silent(monkeypatch, tmp_path):
    plan = [(0, 1)] + [("sleep", 15), (None, .1), (0, .4)] * 10
    assert run_day(monkeypatch, tmp_path, NOON, plan) == []


def test_sleep_is_reported_once_after_waking(monkeypatch, tmp_path):
    plan = [(0, 1)] + [("sleep", 15), (None, .1), (0, .4)] * 3 + [("sleep", 15), (0, 3)] * 2
    assert run_day(monkeypatch, tmp_path, NOON, plan) == ["This computer was asleep"]


def test_gate_closed_while_asleep_gives_no_false_reminder(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 1), ("sleep", 60), (None, .1), (0, .5)])
    assert sent == []


def test_gate_still_open_after_sleep_alerts(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 1), ("sleep", 60), (1, .5)])
    assert sent == ["Door left OPEN"]


def test_im_closing_it_checks_again_soon(monkeypatch, tmp_path):
    plan = [(0, 1), (1, 12), (0, 1)]           # alert at minute 6, pressed at 7, again at 12
    assert run_day(monkeypatch, tmp_path, NOON, plan, press=("ok", 7)) == [
        "Door left OPEN", "Door is still OPEN", "Door is CLOSED now"]
    assert run_day(monkeypatch, tmp_path, NOON, plan) == ["Door left OPEN", "Door is CLOSED now"]


def test_open_on_purpose_is_quiet_for_two_hours(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 115), (0, 1)], press=("120", 7))
    assert sent == ["Door left OPEN", "Door is CLOSED now"]
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 130), (0, 1)], press=("120", 7))
    assert sent == ["Door left OPEN", "Door is still OPEN", "Door is CLOSED now"]


def test_button_does_not_silence_the_next_opening(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 1), (1, 8), (0, 1), (1, 6)], press=("120", 7))
    assert sent == ["Door left OPEN", "Door is CLOSED now", "Door left OPEN"]


def test_old_button_and_other_group_are_ignored(monkeypatch):
    calls = []
    monkeypatch.setattr(g, "telegram_call", lambda c, method, **k: calls.append(method))
    monkeypatch.setitem(g.STATUS, "since", 2000.0)
    g.PRESSED.clear()
    press = {"id": "1", "data": "120:1000", "message": {"chat": {"id": 7}, "message_id": 5}}
    g.answer_button({"tg_chat": 7}, press)
    assert not g.PRESSED and "sendMessage" not in calls
    calls.clear()
    g.answer_button({"tg_chat": 8}, {**press, "data": "120:2000"})
    assert not g.PRESSED and not calls


EVENING = datetime(2027, 1, 1, 22, 10)


@pytest.mark.parametrize("plan,expected", [
    ([(0, 60)], ["Bedtime check"]),
    ([(0, 3), (1, 10)], ["Bedtime check: gate is still OPEN"]),
    ([(0, 3), (1, 10), (0, 1)], ["Bedtime check: gate is still OPEN", "Door is CLOSED now"]),
    ([(0, 3), (None, 20)], ["Door camera offline", "Bedtime check"]),
])
def test_bedtime_check(monkeypatch, tmp_path, plan, expected):
    sent = run_day(monkeypatch, tmp_path, EVENING, plan, bedtime="22:15", alert_after_minutes=30)
    assert sent == expected


def test_bedtime_check_once_a_day_and_not_after_a_late_start(monkeypatch, tmp_path):
    sent = run_day(monkeypatch, tmp_path, EVENING, [(0, 60 * 24 + 30)], bedtime="22:15")
    assert sent == ["Bedtime check", "Door watcher is running", "Bedtime check"]
    late = datetime(2027, 1, 1, 22, 20)
    assert run_day(monkeypatch, tmp_path, late, [(0, 60)], bedtime="22:15") == []


def test_photo_shows_only_the_gate_area():
    frame = np.zeros((2160, 1920, 3), np.uint8)
    jpg = g.gate_photo(frame, [500, 1200, 640, 260])
    h, w = cv2.imdecode(np.frombuffer(jpg, np.uint8), 1).shape[:2]
    assert w < 1920 / 2 and h < 2160 / 4


def test_text_still_goes_out_when_the_photo_fails(monkeypatch):
    sent = []
    monkeypatch.setattr(g, "send_photo", lambda *a: {"ok": False})
    monkeypatch.setattr(g, "telegram_call", lambda c, m, **k: sent.append((m, k)) or {"ok": True})
    assert g.send_telegram({"tg_chat": 7}, "Door left OPEN", "x", True, b"jpg", 99) is None
    assert sent[0][0] == "sendMessage" and len(sent[0][1]["reply_markup"]["inline_keyboard"]) == 4


def ask_bot(monkeypatch, text, chat=7, age=0):
    """Send one group message through the real answering loop and collect the replies."""
    calls, updates = [], [[{"update_id": 1, "message": {
        "text": text, "date": g.time.time() - age, "chat": {"id": chat}}}]]

    def fake(cfg, method, **k):
        if method != "getUpdates":
            calls.append(method)
            return {"ok": True}
        if not updates:
            raise KeyboardInterrupt
        return {"ok": True, "result": updates.pop()}

    monkeypatch.setattr(g, "telegram_call", fake)
    monkeypatch.setattr(g, "send_photo", lambda *a: calls.append("sendPhoto") or {"ok": True})
    with pytest.raises(KeyboardInterrupt):
        g.answer_status({"tg_chat": 7, "roi": [100, 100, 200, 100]})
    return calls


def test_status_admits_when_it_is_not_sure(monkeypatch):
    now = g.time.time()
    for key, value in dict(beat=now, gate="CLOSED", since=None, offline=False, seen=now).items():
        monkeypatch.setitem(g.STATUS, key, value)
    assert "Gate is CLOSED" in g.status_text()
    monkeypatch.setitem(g.STATUS, "seen", now - 30)
    assert "NOT SURE" in g.status_text() and "Gate is CLOSED" not in g.status_text()


def test_photo_command(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "DATA", tmp_path)
    g.LATEST.update(frame=np.zeros((480, 640, 3), np.uint8), time=g.time.time())
    assert ask_bot(monkeypatch, "/photo@somebot") == ["sendPhoto"]
    assert ask_bot(monkeypatch, "/status") == ["sendMessage"]
    assert ask_bot(monkeypatch, "/photo", chat=8) == []       # another group
    assert ask_bot(monkeypatch, "/photo", age=600) == []      # an old message
    g.LATEST.update(time=g.time.time() - 60)
    assert ask_bot(monkeypatch, "/photo") == ["sendMessage"]  # says the picture is not fresh


def test_unclear_view_sends_a_photo_without_buttons(monkeypatch, tmp_path):
    seen = []

    class Unsure:
        def judge(self, d):
            return "UNSURE", 0, 0

    plan = [(0, 15)]
    monkeypatch.setattr(g, "gate_photo", lambda *a: b"jpg")
    run_day(monkeypatch, tmp_path, NOON, plan, judge=Unsure(), seen=seen)
    assert seen == [("Cannot see the door clearly", b"jpg", None)]


class FakeVideo:
    opened = reads = 0

    def __init__(self, source):
        FakeVideo.opened += 1

    def isOpened(self):
        return True

    def read(self):
        FakeVideo.reads += 1
        g.time.sleep(.02)
        return True, np.zeros((4, 4, 3), np.uint8)

    def release(self):
        pass


def test_saving_data_takes_single_pictures_and_goes_live_when_asked(monkeypatch):
    monkeypatch.setattr(g, "open_capture", FakeVideo)
    FakeVideo.opened = FakeVideo.reads = 0
    cam = g.Camera("x", every=.3)
    g.time.sleep(1)
    assert 2 <= FakeVideo.opened == FakeVideo.reads <= 4       # one picture for each visit
    assert cam.latest() is not None
    before = FakeVideo.reads
    cam.live(.5)
    g.time.sleep(.4)
    assert FakeVideo.reads - before > 8                        # video while live
    cam.live_until, cam.every = 0, 1000                        # let the thread rest
    g.time.sleep(.2)


def test_same_picture_is_not_counted_twice(monkeypatch, tmp_path):
    """Saving data: one wrong-looking picture must not be enough to change the answer."""
    asked = []

    class Slow:
        stamp = 0

        def live(self, seconds):
            asked.append(seconds)

    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 2), (1, .15), (0, 2)], slow=(Slow(), 10))
    assert sent == [] and asked
    sent = run_day(monkeypatch, tmp_path, NOON, [(0, 2), (1, 8), (0, 2)], slow=(Slow(), 10))
    assert sent == ["Door left OPEN", "Door is CLOSED now"]


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
FORMATS = [("hevc", 32, 21, "full", 16), ("hevc", 32, 20, "part", 16), ("hevc", 31, 21, "full", 20),
           ("h264", 31, 20, "part", 16), ("h264", 30, 20, "none", 16)]


@needs_ffmpeg
@pytest.mark.parametrize("n,spec", list(enumerate(FORMATS)))
def test_simulated_camera(n, spec):
    port = 18800 + n
    p = subprocess.Popen([sys.executable, str(ROOT / "tests/fake_camera.py"), *map(str, spec), str(port)],
                         stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        login = {"ip": "127.0.0.1", "port": port, "id": "12345678", "user": "admin", "password": "p@ss 1"}
        cap = g.V380Capture(login)
        ok, frame = cap.read()
        cap.release()
        assert ok and frame.shape == (720, 640, 3)
        assert g.TRAFFIC["full"] and g.TRAFFIC["bytes"] > g.TRAFFIC["full_bytes"] > 0
        with pytest.raises(g.CameraRefused, match="wrong password"):
            g.V380Capture({**login, "password": "nope"})
    finally:
        p.kill()


GATES = ["CLOSED", "OPEN", "OPEN A LITTLE", "OPEN WIDE", "OPEN FULLY"]
LENGTHS = ["less than a minute", "1 minute", "4 minutes", "1 h 20 min"]
LINES = [
    "This computer was asleep", "Door watcher is running", "Camera is OFFLINE.", "Cannot see the door clearly.",
    "Cannot see the door clearly", "Too dark, blocked, or the camera moved. Please check the door.",
    "Bedtime check", "I CANNOT see the gate right now. Please check it.", "Gate is CLOSED. Good night.",
    "Bedtime check: gate is still OPEN", "Door camera offline", "The door is NOT being watched right now.",
    "Door camera back online", "Watching the door again.", "Door watcher stopped", "Can see the door again",
    "The camera picture changed. Run setup again.", "Door is CLOSED now", "Door is still OPEN", "Door left OPEN",
    "At 9:05 PM", "Opened at 12:30 AM", "📷 9:05:07 PM",
    *(f"The door was NOT being watched for about {x}. Keep this computer awake and plugged in." for x in LENGTHS),
    *(f"At 6:00 AM. It was open for {x}." for x in LENGTHS),
    *(f"Open for {x}. Now: {y}. Please close it." for x in LENGTHS for y in GATES),
    *(t.format(y) for y in GATES for t in ("Door is {}", "Door is {}.", "Door is {} (watching started)")),
    *g.BUTTONS.values(), *g.ASK.values(), "Getting a picture…", "OK", "This alert is old. Gate is not known yet.",
    "👍 Mum is closing the gate. I'll check again in 5 minutes.",
    "⏰ Mum asked for a reminder in 30 minutes if the gate is still open.",
    "🔕 Mum said the gate is open on purpose. No reminder for 2 hours."]


@pytest.mark.parametrize("line", LINES)
def test_every_message_has_chinese(line):
    left = re.sub(r"Mum|AM|PM", "", g.zh(line))
    assert g.zh(line) != line and not re.search("[A-Za-z]", left), g.zh(line)


def test_every_alert_in_the_code_is_in_the_list():
    code = Path(g.__file__).read_text(encoding="utf-8")
    titles = re.findall(r'(?:tell|notify)\((?:cfg, )?"([^"]+)"', code)
    assert len(titles) > 8 and all(g.zh(t) != t for t in titles)


def test_status_in_chinese(monkeypatch):
    now = time.time()
    for s in ({}, {"since": now - 300, "gate": "OPEN WIDE"}, {"offline": True}, {"seen": now - 120}, {"beat": now - 500}):
        monkeypatch.setattr(g, "STATUS", {"beat": now, "gate": "CLOSED", "since": None, "offline": False,
                                          "unclear": False, "seen": now, "answer": "", **s})
        for line in g.status_text().split("\n")[:-1]:
            assert g.zh(line) != line, line


def test_unknown_lines_and_names_stay():
    assert g.zh("Something new\nDoor is CLOSED") == "Something new\n大门关着"


def test_language_setting(monkeypatch):
    sent = []
    monkeypatch.setattr(g, "send_telegram", lambda c, t, m, *a: sent.append((t, m)))
    monkeypatch.setattr(g, "note_alert", lambda t: sent.append(t))
    for lang in ("en", "zh"):
        monkeypatch.setattr(g, "load_settings", lambda: {**g.DEFAULTS, "language": lang})
        g.notify({"tg_chat": 7}, "Door left OPEN", "Open for 3 minutes. Now: OPEN WIDE. Please close it.")
    assert sent[0][0] == "Door left OPEN"
    assert sent[2] == ("大门没关", "已经开了 3 分钟，现在开得很大。请去关门。")
    assert sent[3] == "Telegram OK  Door left OPEN"       # the log stays English


def press(monkeypatch, data, chat=7):
    calls = []
    monkeypatch.setattr(g, "telegram_call", lambda c, m, **k: calls.append((m, k)) or {"ok": True})
    monkeypatch.setattr(g, "keep_view", lambda c: None)
    monkeypatch.setattr(g, "send_latest_photo", lambda c: calls.append(("photo", {})))
    g.answer_button({"tg_chat": chat}, {"id": "1", "data": data, "message": {"chat": {"id": 7}, "message_id": 5}})
    return [c[0] for c in calls]


def test_the_two_buttons(monkeypatch):
    g.ASKED.clear()
    assert press(monkeypatch, "photo:") == ["answerCallbackQuery", "photo"]
    assert press(monkeypatch, "photo:") == ["answerCallbackQuery"]          # pressed twice
    assert press(monkeypatch, "status:") == ["answerCallbackQuery", "sendMessage"]
    assert press(monkeypatch, "photo:", chat=8) == []                       # another group
