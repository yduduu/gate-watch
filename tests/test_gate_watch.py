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


def run_day(monkeypatch, tmp_path, start, plan, press=None, **settings):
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
    monkeypatch.setattr(g, "describe", lambda frame, roi: int(frame[0, 0, 0]))
    monkeypatch.setattr(g, "notify", lambda c, title, m, urgent=False, photo=None, opening=None: sent.append(title))
    args = argparse.Namespace(st={**g.DEFAULTS, **settings}, debug=False)
    with pytest.raises(KeyboardInterrupt):
        g.watch_loop(args, {"frame": [1, 1], "roi": [0, 0, 1, 1]}, FakeJudge(), Camera())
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
    assert sent[0][0] == "sendMessage" and len(sent[0][1]["reply_markup"]["inline_keyboard"]) == 3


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
        with pytest.raises(g.CameraRefused, match="wrong password"):
            g.V380Capture({**login, "password": "nope"})
    finally:
        p.kill()
