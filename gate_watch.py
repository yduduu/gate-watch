#!/usr/bin/env python3
"""gate_watch.py - tells you whether a gate or door is CLOSED, OPEN A LITTLE, OPEN WIDE or OPEN FULLY,
using a V380 Pro camera.

Commands (run them in this order the first time):
  python gate_watch.py connect        find the camera's video and save the settings
  python gate_watch.py setup          draw a box on the door, teach it closed / little / wide
  python gate_watch.py notify-test    send a test message to every subscribed phone
  python gate_watch.py telegram       send the alerts to a Telegram group instead
  python gate_watch.py watch          start watching (Ctrl+C to stop)

Later, to improve accuracy (for example at night):
  python gate_watch.py teach closed
  python gate_watch.py teach little
  python gate_watch.py teach wide

The program talks only to the camera on your own Wi-Fi (port 8800) and to the
alert service. An "open" alert on Telegram includes one picture of the gate. To try it with the Mac's own webcam instead:
  python gate_watch.py connect --source 0
"""
import argparse
import csv
import getpass
import json
import os
import platform
import random
import secrets
import shutil
import socket
import string
import struct
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# Must be set before OpenCV opens a stream.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2
import numpy as np
import requests

DATA = Path(__file__).resolve().parent / "door_data"
CONFIG = DATA / "config.json"
SAMPLES = DATA / "samples.npz"
LOG = DATA / "door_log.csv"
LAST = DATA / "last_login.json"
SETTINGS = DATA / "settings.json"

SIZE = 96              # the door picture is shrunk to SIZE x SIZE before comparing
MIN_MATCH = 0.55       # below this, the view looks like nothing it was taught
CHECK_EVERY = 0.5      # seconds between checks
CONFIRM = 4            # same answer this many times in a row before it counts
OFFLINE_AFTER = 180    # seconds without video before an "offline" alert
ONLINE_FOR = 60        # seconds of steady video before a "back online" message
SLEEP_GAP = 30         # a longer pause between checks means the computer was asleep
SLEEP_NOTE_EVERY = 3600  # at most one "computer was asleep" message in this many seconds
UNCLEAR_AFTER = 600    # seconds of not recognising the door before an alert
REPEAT_OPEN = 1800     # seconds between repeated "still open" alerts
CLOSING_WAIT = 300     # "I'm closing it": look again after this many seconds
BEDTIME_WINDOW = 30    # minutes after bedtime in which the bedtime message may be sent
DAILY_HOUR = 9         # hour of the daily "still working" message (24-hour clock)
KINDS = ("closed", "little", "wide", "full")


# ---------- settings ----------
def load_config():
    if not CONFIG.exists():
        sys.exit("No settings yet. Run first:  python gate_watch.py connect")
    return json.loads(CONFIG.read_text())


def save_config(cfg):
    DATA.mkdir(exist_ok=True)
    # The file can hold the camera password, so only this user may read it.
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)


# ---------- direct V380 connection ----------
# Protocol details come from two MIT-licensed projects:
#   github.com/AspirantDrago/V380Decoder and github.com/zmutclik/v380_stream
class CameraRefused(Exception):
    """The camera answered but said no (wrong password, username or ID)."""


def _aes(key, data, decrypt=False):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    c = Cipher(algorithms.AES(key), modes.ECB())
    c = c.decryptor() if decrypt else c.encryptor()
    return c.update(data) + c.finalize()


class V380Capture:
    """Reads a V380 camera like cv2.VideoCapture: isOpened / read / release."""

    KEY_FRAMES = (0x00, 0x28)                 # H.264, H.265
    VIDEO = (0x00, 0x01, 0x28, 0x29)

    def __init__(self, login):
        self.login, self.sock, self.codec = login, None, None
        self.mode = self.parts = None
        self.last_picture = 0.0
        self.pending = []
        self.error = None
        try:
            self._start()
        except (OSError, ValueError, struct.error) as e:
            self.error = e
            self.release()

    # -- login --
    def _connect(self):
        s = socket.create_connection((self.login["ip"], self.login.get("port", 8800)), 6)
        s.settimeout(15)
        return s

    @staticmethod
    def _exact(s, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = s.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("camera closed the connection")
            buf += chunk
        return bytes(buf)

    def _start(self):
        user = self.login["user"].encode()[:32]
        pw = self.login["password"].encode()[:48].ljust(48, b"\0")
        dev = int(self.login["id"])
        rnd = "".join(random.choices(string.ascii_letters + string.digits, k=16)).encode()
        ask = bytearray(520)
        struct.pack_into("<IIBII", ask, 0, 1167, 120, 31, 1, dev)
        ask[49:49 + len(user)] = user
        ask[81:145] = rnd + _aes(rnd, _aes(b"macrovideo+*#!^@", pw))
        with self._connect() as s:
            s.sendall(ask)
            reply = self._exact(s, 256)
        cmd, result = struct.unpack_from("<II", reply)
        if cmd != 1168:
            raise ValueError(f"unexpected login reply {cmd}")
        if result != 1001:
            why = {1011: "wrong username", 1012: "wrong password",
                   1018: "wrong camera ID"}.get(result)
            if why:
                raise CameraRefused(why)
            raise ValueError(f"login result {result}")
        self.version = reply[12]
        ticket = struct.unpack_from("<I", reply, 13)[0]
        self.key = struct.pack("<I", ticket) + bytes.fromhex("5c79142c46238161f00d8082")

        s = self.sock = self._connect()
        ask = bytearray(256)
        struct.pack_into("<IIIHI", ask, 0, 301, dev, 0, 20, ticket)
        struct.pack_into("<II", ask, 22, 0x1000, 1)      # video only, HD
        ask[30:33] = b"\1\1\1"
        s.sendall(ask)
        reply = bytearray(self._exact(s, 8))
        s.settimeout(0.4)                                # the rest varies in length
        try:
            while len(reply) < 412:
                chunk = s.recv(412 - len(reply))
                if not chunk:
                    raise ConnectionError("camera closed the connection")
                reply += chunk
        except socket.timeout:
            pass
        s.settimeout(15)
        cmd, result = struct.unpack_from("<Ii", reply)
        if cmd != 401 or result < 0:
            raise ValueError(f"video request refused ({cmd}, {result})")
        self.media = struct.unpack_from("<H", reply, 8)[0] if len(reply) >= 10 else 0
        ask = bytearray(256)
        struct.pack_into("<IH", ask, 0, 303, 0x3001)
        s.sendall(ask)
        s.sendall(struct.pack("<IIII", 0x2101, 0, 0x1000, 0))
        self.count, self.ack_time = 0, time.time()

    # -- video --
    def _unlock(self, data, mode):
        data = bytearray(data)
        if mode == "full":
            n = len(data) // 16 * 16
            data[:n] = _aes(self.key, bytes(data[:n]), True)
        elif mode == "part":                             # 64 of every 80 bytes
            spots = range(0, len(data) - 63, 80)
            clear = _aes(self.key, b"".join(bytes(data[i:i + 64]) for i in spots), True)
            for n, i in enumerate(spots):
                data[i:i + 64] = clear[n * 64:n * 64 + 64]
        return bytes(data)

    def _payload(self, kind, full):
        """Find the right header size and unlocking method, then remember them."""
        if self.mode:
            options = [self.mode]
        else:
            if kind not in self.KEY_FRAMES:
                return None                              # always begin on a full picture
            locked = ["full", "part"] if self.media == 21 else ["part", "full"]
            methods = locked + ["none"] if self.version > 30 else ["none"]
            options = [(m, h) for m in methods for h in (16, 20)]
        for mode, header in options:
            data = self._unlock(full[header:], mode)
            at = data.find(b"\0\0\1", 0, 24)
            if at < 0 or at + 3 >= len(data):
                continue
            nal = data[at + 3]
            if not self.mode:
                good = ((nal >> 1) in (32, 33, 34, 35, 39, 19, 20) if kind == 0x28
                        else (nal & 31) in (5, 6, 7, 8, 9))
                if nal & 128 or not good:
                    continue
                self.mode = (mode, header)
            return data[at - 1 if at and data[at - 1] == 0 else at:]
        return None

    def _frame(self):
        """Return the next complete video frame as (kind, bytes)."""
        while True:
            head = self._exact(self.sock, 12)
            total, now, size = struct.unpack_from("<HHH", head, 3)
            if head[0] != 0x7F or not 0 < size <= 20000 or now >= total:
                raise ConnectionError("video data out of step")
            data = self._exact(self.sock, size)
            self.count += 1
            if self.version == 31 and self.media == 20 and self.count % 30 == 0:
                t = time.time()
                gap = min(65535, max(0, int((t - self.ack_time) * 1000)))
                self.sock.sendall(struct.pack("<IHHII", 0x138D, self.count & 0xFFFF, gap, 0, 0))
                self.ack_time = t
            kind = head[1]
            if kind not in self.VIDEO:
                continue
            if now == 0:
                self.parts = [kind, total]
            elif not self.parts or self.parts[0] != kind or self.parts[1] != total \
                    or len(self.parts) - 2 != now:
                self.parts = None
                continue
            self.parts.append(data)
            if now == total - 1:
                full, self.parts = b"".join(self.parts[2:]), None
                if len(full) > 20:
                    return kind, full

    def isOpened(self):
        return self.sock is not None

    def read(self):
        import av
        start = time.time()
        try:
            while time.time() - start < 20:
                kind, full = self._frame()
                data = self._payload(kind, full)
                if data is None:
                    continue
                if self.codec is None:
                    if kind not in self.KEY_FRAMES:
                        continue
                    self.codec = av.CodecContext.create("hevc" if kind >= 0x28 else "h264", "r")
                try:
                    pictures = self.codec.decode(av.Packet(data))
                except av.error.FFmpegError:
                    continue
                # Every frame must be decoded, but 3 pictures a second is plenty.
                if pictures and time.time() - self.last_picture > 0.3:
                    self.last_picture = time.time()
                    return True, pictures[-1].to_ndarray(format="bgr24")
            self.error = "no usable picture in 20 seconds"
        except (OSError, struct.error) as e:
            self.error = e
        return False, None

    def release(self):
        if self.sock:
            self.sock.close()
            self.sock = None


# ---------- alert timing ----------
DEFAULTS = {"alert_after_minutes": 5, "night_from": "", "night_to": "", "bedtime": ""}


def load_settings():
    try:
        return {**DEFAULTS, **json.loads(SETTINGS.read_text())}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def is_night(st, when):
    """True inside the hours when every opening is reported at once."""
    a, b = st["night_from"], st["night_to"]
    if not a or not b or a == b:
        return False
    now = when.strftime("%H:%M")
    return a <= now < b if a < b else now >= a or now < b


def minutes_past(clock, when):
    """Minutes since this time of day last came round, also across midnight."""
    h, m = map(int, clock.split(":"))
    return (when.hour * 60 + when.minute - h * 60 - m) % 1440


def length(seconds):
    m = int(seconds // 60)
    if m < 1:
        return "less than a minute"
    if m < 60:
        return f"{m} minute" + ("s" if m != 1 else "")
    return f"{m // 60} h {m % 60} min"


# ---------- camera ----------
def open_capture(source):
    if isinstance(source, dict):
        return V380Capture(source)
    if str(source).isdigit():
        return cv2.VideoCapture(int(source))
    if "://" in str(source):
        return cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])
    return cv2.VideoCapture(str(source))


class Camera:
    """Keeps only the newest picture and reconnects by itself."""

    def __init__(self, source):
        self.source = source
        self.frame = None
        self.stamp = 0.0
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                cap = open_capture(self.source)
                while cap.isOpened():
                    ok, frame = cap.read()
                    if not ok:
                        break
                    with self.lock:
                        self.frame, self.stamp = frame, time.time()
                cap.release()
                wait = 3
            except CameraRefused as e:
                print(f"  ! The camera refused the login: {e}. Run connect again.")
                wait = 300                  # do not hammer the camera with a bad login
            except Exception as e:
                print("  ! Camera problem, retrying:", type(e).__name__)
                wait = 10
            time.sleep(wait)

    def latest(self, max_age=5):
        with self.lock:
            if self.frame is not None and time.time() - self.stamp < max_age:
                return self.frame.copy()
        return None

    def wait(self, seconds=25):
        end = time.time() + seconds
        while time.time() < end:
            frame = self.latest()
            if frame is not None:
                return frame
            time.sleep(0.2)
        sys.exit("No picture from the camera. Check that it is on, on the same "
                 "Wi-Fi, and that its IP address has not changed.")


# ---------- recognising the door ----------
def _norm(a):
    a = a.astype(np.float32).ravel()
    a -= a.mean()
    return a / (np.linalg.norm(a) + 1e-6)


def describe(frame, roi):
    """Turn the door area into numbers that ignore overall brightness."""
    x, y, w, h = roi
    crop = frame[y:y + h, x:x + w]
    if crop.size == 0:
        raise ValueError("The door box is outside the picture. Run setup again.")
    g = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(cv2.resize(g, (SIZE, SIZE), interpolation=cv2.INTER_AREA),
                         (5, 5), 0)
    edges = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return np.concatenate([_norm(g), _norm(edges)]) / np.sqrt(2)


class Judge:
    def __init__(self, s):
        self.closed = np.array(s["closed"])
        self.sizes = {name: np.array(s[k]) for k, name in
                      (("little", "A LITTLE"), ("wide", "WIDE"), ("full", "FULLY"))}
        self.opened = np.concatenate(list(self.sizes.values()))
        # How alike the taught open and closed pictures are (1.0 = identical).
        self.alike = float((self.closed @ self.opened.T).max())
        self.margin = max(0.02, 0.25 * (1 - self.alike))

    def judge(self, d):
        c, o = float((self.closed @ d).max()), float((self.opened @ d).max())
        if max(c, o) < MIN_MATCH or abs(c - o) < self.margin:
            return "UNSURE", c, o
        return ("CLOSED" if c > o else "OPEN"), c, o

    def size(self, d):
        """Only meaningful once judge() has said OPEN."""
        return max(self.sizes, key=lambda name: (self.sizes[name] @ d).max())


class Tracker:
    """Reports a change only after the same answer CONFIRM times in a row."""

    def __init__(self):
        self.state = self.candidate = None
        self.count = 0

    def update(self, answer):
        if answer == "UNSURE":          # e.g. a person in front of the door
            self.candidate, self.count = None, 0
            return None
        if answer != self.candidate:
            self.candidate, self.count = answer, 0
        self.count += 1
        if self.count >= CONFIRM and answer != self.state:
            self.state = answer
            return answer
        return None


def load_samples():
    if not SAMPLES.exists():
        return {k: [] for k in KINDS}
    with np.load(SAMPLES, allow_pickle=False) as z:
        s = {k: list(z[k]) if k in z else [] for k in KINDS}
    if not s["full"] and s["wide"] and len(s["wide"]) % 10 == 0:
        # Older lessons called both open positions "wide": 5 of halfway, then 5 of fully.
        both, s["wide"] = s["wide"], []
        for i in range(0, len(both), 10):
            s["wide"] += both[i:i + 5]
            s["full"] += both[i + 5:i + 10]
    return s


def save_samples(s):
    DATA.mkdir(exist_ok=True)
    np.savez(SAMPLES, **{k: np.array(s[k]) for k in KINDS})


# ---------- phone alerts ----------
def telegram_call(cfg, method, **data):
    """The bot token is part of the address, so never print the address or raw errors."""
    base = cfg.get("tg_api", "https://api.telegram.org")
    try:
        r = requests.post(f"{base}/bot{cfg['tg_token']}/{method}", json=data, timeout=15)
        return r.json()
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "description": type(e).__name__}


def send_photo(cfg, photo, text, keys):
    base = cfg.get("tg_api", "https://api.telegram.org")
    data = {"chat_id": cfg["tg_chat"], "caption": text}
    if keys:
        data["reply_markup"] = json.dumps(keys)
    try:
        return requests.post(f"{base}/bot{cfg['tg_token']}/sendPhoto", data=data, timeout=20,
                             files={"photo": ("gate.jpg", photo, "image/jpeg")}).json()
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "description": type(e).__name__}


BUTTONS = {"ok": "👍 OK, I'm closing it", "30": "⏰ Remind me in 30 minutes",
           "120": "🔕 Open on purpose, 2 hours"}


def buttons(opening):
    """Buttons under an alert. They only work for the opening they were sent for."""
    return {"inline_keyboard": [[{"text": text, "callback_data": f"{key}:{opening}"}]
                                for key, text in BUTTONS.items()]}


def send_telegram(cfg, title, message, urgent, photo=None, opening=None):
    text = f"{'🔴' if urgent else '🟢'} {title}\n{message}"
    keys = buttons(opening) if opening else None
    if photo and send_photo(cfg, photo, text, keys).get("ok"):
        return None                         # if the picture fails, the text below still goes out
    extra = {"reply_markup": keys} if keys else {}
    a = telegram_call(cfg, "sendMessage", chat_id=cfg["tg_chat"], text=text, **extra)
    moved = a.get("parameters", {}).get("migrate_to_chat_id")
    if moved:                               # Telegram upgraded the group and changed its ID
        cfg["tg_chat"] = moved
        save_config(cfg)
        a = telegram_call(cfg, "sendMessage", chat_id=moved, text=text, **extra)
    return None if a.get("ok") else a.get("description", "unknown error")


def send_ntfy(cfg, title, message, urgent, photo=None, opening=None):
    try:
        r = requests.post(cfg.get("server", "https://ntfy.sh"), timeout=10, json={
            "topic": cfg["topic"], "title": title, "message": message,
            "priority": 5 if urgent else 4})
        r.raise_for_status()
    except requests.RequestException as e:
        return type(e).__name__
    return None


def notify(cfg, title, message, urgent=False, photo=None, opening=None):
    """Telegram first, ntfy as backup. Only Telegram gets the picture and the buttons."""
    ways = [("Telegram", send_telegram)] if cfg.get("tg_chat") else []
    ways.append(("ntfy", send_ntfy))
    for name, send in ways:
        for _ in range(3):
            error = send(cfg, title, message, urgent, photo, opening)
            if not error:
                note_alert(f"{name} OK  {title}")
                return True
            time.sleep(2)
        note_alert(f"{name} FAILED ({error})  {title}")
        print(f"  ! {name} alert failed: {error}")
    return False


def gate_photo(frame, roi):
    """A small picture of the gate and a little around it, not the whole camera view."""
    x, y, w, h = roi
    top, left = max(0, y - h // 2), max(0, x - w // 6)
    part = frame[top:y + h + h // 4, left:x + w + w // 6]
    ok, jpg = cv2.imencode(".jpg", part, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return jpg.tobytes() if ok else None


def note_alert(text):
    with (DATA / "alerts.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')}  {text}\n")


# ---------- "is it still running?" ----------
STATUS = {"beat": 0.0, "gate": "not known yet", "since": None, "offline": False, "unclear": False}
STUCK_AFTER = 90       # seconds without a check before the program counts as stuck
PING_EVERY = 300       # seconds between "I am alive" signals


def healthy():
    return time.time() - STATUS["beat"] < STUCK_AFTER


def status_text():
    where = f"On: {platform.node() or 'this computer'}"
    if not healthy():
        return f"⚠️ The program is open but STUCK. Close it and start it again.\n{where}"
    if STATUS["offline"]:
        return f"⚠️ Running, but the camera is OFFLINE. The gate is NOT being watched.\n{where}"
    text = f"✅ Running. Gate is {STATUS['gate']}."
    if STATUS["since"]:
        text += f" Open for {length(time.time() - STATUS['since'])}."
    if STATUS["unclear"]:
        text += "\n⚠️ The camera cannot see the gate clearly right now."
    return f"{text}\n{where}"


PRESSED = {}            # the last button pressed: which opening, and when to look again


def answer_button(cfg, q):
    """Someone in the family's own group pressed a button under an alert."""
    m = q.get("message") or {}
    if m.get("chat", {}).get("id") != cfg["tg_chat"]:
        return
    key, _, opening = (q.get("data") or "").partition(":")
    now_open = STATUS["since"] and str(int(STATUS["since"])) == opening
    if key not in BUTTONS:
        return
    note = "OK" if now_open else f"This alert is old. Gate is {STATUS['gate']}."
    telegram_call(cfg, "answerCallbackQuery", callback_query_id=q["id"], text=note)
    telegram_call(cfg, "editMessageReplyMarkup", chat_id=cfg["tg_chat"],
                  message_id=m.get("message_id"), reply_markup={"inline_keyboard": []})
    if not now_open:
        return
    wait = CLOSING_WAIT if key == "ok" else int(key) * 60
    PRESSED.update(opening=int(opening), until=time.time() + wait)
    who = (q.get("from") or {}).get("first_name") or "Someone"
    text = {"ok": f"👍 {who} is closing the gate. I'll check again in {wait // 60} minutes.",
            "30": f"⏰ {who} asked for a reminder in 30 minutes if the gate is still open.",
            "120": f"🔕 {who} said the gate is open on purpose. No reminder for 2 hours."}[key]
    telegram_call(cfg, "sendMessage", chat_id=cfg["tg_chat"], text=text)


def answer_status(cfg):
    """Reply to /status and to the buttons, but only in the family's own group."""
    offset = 0
    while True:
        a = telegram_call(cfg, "getUpdates", timeout=10, offset=offset,
                          allowed_updates=["message", "callback_query"])
        if not a.get("ok"):
            time.sleep(20)
            continue
        for u in a.get("result", []):
            offset = u["update_id"] + 1
            if u.get("callback_query"):
                answer_button(cfg, u["callback_query"])
                continue
            m = u.get("message") or {}
            word = (m.get("text") or "").split("@")[0].strip().lower()
            fresh = time.time() - m.get("date", 0) < 120
            if word == "/status" and fresh and m.get("chat", {}).get("id") == cfg["tg_chat"]:
                telegram_call(cfg, "sendMessage", chat_id=cfg["tg_chat"], text=status_text())


def ping(url):
    try:
        return requests.get(url, timeout=10).ok
    except requests.RequestException:
        return False


def send_pings(cfg):
    """Tell an outside service we are alive. If the signals stop, it warns the family."""
    while True:
        if healthy():
            ping(cfg["hc_url"])
        time.sleep(PING_EVERY)


# ---------- commands ----------
def note_result(text):
    """Save the outcome (never the password or the alert topic) for troubleshooting."""
    DATA.mkdir(exist_ok=True)
    (DATA / "last_result.txt").write_text(
        f"{datetime.now().isoformat(timespec='seconds')}  {text.strip()}\n", encoding="utf-8")


def ask_password(name="Camera password"):
    """Let the person see the secret while typing, then wipe it from the screen."""
    prompt = name + ": "
    if name == "Camera password" and input(
            "Show the password while you type? (y/n) [y]: ").strip().lower() in ("n", "no"):
        pw = getpass.getpass("Camera password (hidden while typing): ")
    else:
        pw = input(prompt)
        if sys.stdout.isatty():
            width = max(1, shutil.get_terminal_size().columns)
            for _ in range((len(prompt) + len(pw)) // width + 1):
                sys.stdout.write("\033[1A\033[2K")
            sys.stdout.flush()
    if pw != pw.strip():
        print("Note: removed a space before or after it.")
        pw = pw.strip()
    print(f"{name}: received, {len(pw)} characters")
    return pw


def ask(question, default):
    return input(f"{question} [{default}]: " if default else f"{question}: ").strip() or default


def cmd_connect(args):
    old = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    if args.source is not None:
        source = args.source
    else:
        # Remember everything except the password, so a retry needs less typing.
        last = json.loads(LAST.read_text()) if LAST.exists() else {}
        source = {"ip": ask("Camera IP address", last.get("ip", ""))}
        source["id"] = ask("Camera ID (numbers only)", last.get("id", ""))
        source["user"] = ask("Camera username", last.get("user") or source["id"])
        DATA.mkdir(exist_ok=True)
        LAST.write_text(json.dumps(source))
        source["password"] = ask_password()
        if not source["id"].isdigit():
            sys.exit("The camera ID must be numbers only.")
    print("Connecting, please wait up to 30 seconds...")
    try:
        cap = open_capture(source)
    except CameraRefused as e:
        sys.exit(f"\nNOT CONNECTED: {e}. The camera did answer, so check it and try again.")
    ok, frame = cap.read() if cap.isOpened() else (False, None)
    detail = getattr(cap, "error", None)
    about = f"version {cap.version}, video {cap.media}" if hasattr(cap, "media") else ""
    cap.release()
    if not ok:
        sys.exit(f"\nNOT CONNECTED. Reason: {detail or 'no picture'}  {about}")
    cfg = {**old, "source": source}
    cfg.setdefault("topic", "door-" + secrets.token_urlsafe(12))
    save_config(cfg)
    cv2.imwrite(str(DATA / "test_picture.jpg"), frame)
    print(f"\nCONNECTED. Picture size {frame.shape[1]} x {frame.shape[0]}  {about}")
    print("To see the picture:  open door_data/test_picture.jpg")
    print("Phone alert topic (keep it private, share only with family):")
    print("   " + cfg["topic"])


POSITIONS = [("closed", "CLOSE it fully"),
             ("little", "Open it A LITTLE, the way people leave it to walk past"),
             ("wide", "Open it MORE THAN HALFWAY"),
             ("full", "Open it FULLY")]


def teach_positions(cam, roi, s):
    for n, (label, text) in enumerate(POSITIONS, 1):
        input(f"\nStep {n} of {len(POSITIONS)}: {text}. Wait until it stops and nobody is in\n"
              "front of it, then press ENTER here...")
        print("  looking, please wait 6 seconds...")
        time.sleep(3)                       # let the video catch up with real life
        s[label] += collect(cam, roi)
        x, y, w, h = roi
        cv2.imwrite(str(DATA / f"taught_{n}_{label}.jpg"), cam.wait()[y:y + h, x:x + w])
        print("  learned.")


def collect(cam, roi, n=5):
    out = []
    for _ in range(n):
        out.append(describe(cam.wait(), roi))
        time.sleep(0.5)
    return out


def cmd_setup(args):
    cfg = load_config()
    cam = Camera(cfg["source"])
    frame = cam.wait()
    if args.box:
        roi = list(args.box)
        if roi[0] + roi[2] > frame.shape[1] or roi[1] + roi[3] > frame.shape[0]:
            sys.exit("The box does not fit inside the camera picture.")
    else:
        print("A picture will open. Drag a box around the door AND its frame, then press ENTER.")
        scale = min(1.0, 1200 / frame.shape[1], 700 / frame.shape[0])
        shown = cv2.resize(frame, None, fx=scale, fy=scale)
        box = cv2.selectROI("Draw a box around the door, then press ENTER", shown, False)
        cv2.destroyAllWindows()
        cv2.waitKey(1)
        if box[2] < 10 or box[3] < 10:
            sys.exit("No box drawn. Run setup again.")
        roi = [int(v / scale) for v in box]
    s = {k: [] for k in KINDS}
    teach_positions(cam, roi, s)
    save_samples(s)
    cfg.update(roi=roi, frame=[frame.shape[1], frame.shape[0]])
    save_config(cfg)
    alike = Judge(s).alike
    if alike > 0.97:
        print("\nWARNING: open and closed look almost the same from here. Put bright tape\n"
              "on the frame where the closed door hides it, then run setup again.")
    else:
        print(f"\nSetup finished. Difference between open and closed: {1 - alike:.0%}")


def cmd_teach(args):
    cfg = load_config()
    if "roi" not in cfg:
        sys.exit("Run setup first.")
    s, cam = load_samples(), Camera(cfg["source"])
    cam.wait()
    if args.label == "all":
        teach_positions(cam, cfg["roi"], s)
        save_samples(s)
        print("\nLearned all positions in this light.")
        return
    s[args.label] += collect(cam, cfg["roi"])
    save_samples(s)
    print(f"Learned 5 more '{args.label}' pictures.")


def cmd_telegram(args):
    cfg = load_config()
    me = telegram_call(cfg, "getMe") if cfg.get("tg_token") else {}
    if me.get("ok"):
        print("Using the bot token saved last time.")
    else:
        cfg["tg_token"] = ask_password("Bot token from BotFather")
        me = telegram_call(cfg, "getMe")
    if not me.get("ok"):
        sys.exit(f"\nTelegram did not accept that token ({me.get('description')}). "
                 "Copy the whole token from BotFather and try again.")
    save_config(cfg)
    bot = me["result"]["username"]
    print(f"\nYour bot is @{bot}. In Telegram:")
    print(f"  1. Make a group with your family and add @{bot} to it.")
    print(f"  2. In that group, send:   /start@{bot}")
    print("Waiting for that message (up to 60 minutes)...")
    end, offset, refused = time.time() + 3600, 0, set()
    while time.time() < end:
        a = telegram_call(cfg, "getUpdates", timeout=5, offset=offset)
        if not a.get("ok"):
            print("  Telegram problem, trying again:", a.get("description"))
            time.sleep(5)
        for u in a.get("result", []):
            offset = u["update_id"] + 1
            chat = (u.get("message") or u.get("my_chat_member") or {}).get("chat", {})
            if chat.get("type") == "private":
                print("  Got your private message. Please send it in the GROUP instead.")
            if chat.get("type") not in ("group", "supergroup") or chat["id"] in refused:
                continue
            if input(f"\nFound the group \"{chat.get('title')}\". Send alerts there? (y/n) [y]: "
                     ).strip().lower() in ("n", "no"):
                refused.add(chat["id"])
                continue
            cfg["tg_chat"] = chat["id"]
            save_config(cfg)
            if notify(cfg, "Gate alerts are connected", "Everyone in this group will get them."):
                print("\nTELEGRAM IS READY. Check the group for a message.")
                print("If the watching window is open, close it and start it again.")
            return
    sys.exit("\nNo group message arrived. Check that the bot is in the group and try again.")


def only_one_watcher():
    f = (DATA / "watch.lock").open("w")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("Already watching in another window. Close this one and keep that one.")
    return f                                # the lock lasts while this file stays open


def cmd_settings(args):
    st = load_settings()
    while True:
        a = ask("Alert after the gate has been open for how many minutes? (0 = at once)",
                f"{st['alert_after_minutes']:g}")
        try:
            st["alert_after_minutes"] = float(a)
            if 0 <= st["alert_after_minutes"] <= 1440:
                break
        except ValueError:
            pass
        print("  Please type a number, for example 5")
    if ask("Alert AT ONCE during certain night hours? (y/n)",
           "y" if st["night_from"] else "n").lower().startswith("y"):
        for key, text, usual in (("night_from", "Night starts at (24-hour clock)", "00:00"),
                                 ("night_to", "Night ends at (24-hour clock)", "06:00")):
            while True:
                a = ask(text, st[key] or usual)
                try:
                    st[key] = datetime.strptime(a, "%H:%M").strftime("%H:%M")
                    break
                except ValueError:
                    print("  Please type it like 23:30")
    else:
        st["night_from"] = st["night_to"] = ""
    while True:
        a = ask("Bedtime check, one message a day (24-hour clock, or 'off')", st["bedtime"] or "off")
        try:
            st["bedtime"] = "" if a.lower() == "off" else datetime.strptime(a, "%H:%M").strftime("%H:%M")
            break
        except ValueError:
            print("  Please type it like 22:15, or off")
    DATA.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(st, indent=2))
    print("\nSAVED. Close the watching window and start it again to use this.")


def cmd_stopalert(args):
    cfg = load_config()
    url = ask_password("Ping URL from Healthchecks.io")
    if not url.startswith(("https://hc-ping.com/", cfg.get("hc_test", "https://hc-ping.com/"))):
        sys.exit("\nThat is not a ping URL. It must start with https://hc-ping.com/")
    if not ping(url):
        sys.exit("\nHealthchecks.io did not accept that address. Copy it again and retry.")
    cfg["hc_url"] = url
    save_config(cfg)
    print("\nSTOP ALERT IS READY. Close the watching window and start it again to use it.")


def stay_awake():
    """Windows: no automatic sleep while watching (the screen may still turn off)."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.SetThreadExecutionState(0x80000000 | 0x00000001)
        # Also stop a click inside the black window from freezing the program.
        k.GetStdHandle.restype = ctypes.c_void_p
        handle, mode = ctypes.c_void_p(k.GetStdHandle(-10)), ctypes.c_uint32()
        if k.GetConsoleMode(handle, ctypes.byref(mode)):
            k.SetConsoleMode(handle, (mode.value | 0x0080) & ~0x0040)


def cmd_notify_test(args):
    cfg = load_config()
    if notify(cfg, "Door test", "You will get the door alerts here."):
        print("Sent. Check every phone.")


def cmd_watch(args):
    cfg, s = load_config(), load_samples()
    if "roi" not in cfg or not all(s[k] for k in KINDS):
        sys.exit("Run setup first.")
    lock = only_one_watcher()  # noqa: F841 - held until the program ends
    stay_awake()
    cam = Camera(cfg["source"])
    print("Alerts go to:", "Telegram (ntfy as backup)" if cfg.get("tg_chat") else "ntfy")
    args.st = load_settings()
    if args.remind is not None:
        args.st["alert_after_minutes"] = args.remind
    print(f"Alert when open longer than: {args.st['alert_after_minutes']:g} minutes")
    if args.st["night_from"]:
        print(f"Alert at once between {args.st['night_from']} and {args.st['night_to']}")
    if args.st["bedtime"]:
        print(f"Bedtime check: {args.st['bedtime']}")
    if cfg.get("tg_chat"):
        print("Status check: on (send /status in the group)")
        threading.Thread(target=answer_status, args=(cfg,), daemon=True).start()
    print("Stop alert:", "on" if cfg.get("hc_url") else "off")
    STATUS["beat"] = time.time()
    if cfg.get("hc_url"):
        threading.Thread(target=send_pings, args=(cfg,), daemon=True).start()
    print("Watching the door. Press Ctrl+C to stop.")
    while True:
        try:
            watch_loop(args, cfg, Judge(s), cam)
        except Exception as e:              # keep running day and night
            print("  ! Problem, starting again in 10 seconds:", e)
            time.sleep(10)


def watch_loop(args, cfg, judge, cam):
    door, size = Tracker(), Tracker()
    last_ok = last_clear = last_check = time.time()
    offline = unclear = False
    video_since = None                      # start of the current steady video
    slept_from = woke_at = None             # the sleep that still has to be reported
    last_sleep_note = float("-inf")
    next_reminder = opened_at = None
    alerted = False                         # has the family been told it is open?
    now_dt = datetime.now()
    # If started after the daily hour, the first daily message comes tomorrow.
    daily_done = now_dt.date() if now_dt.hour >= DAILY_HOUR else None
    bedtime = args.st["bedtime"]
    started_late = bedtime and minutes_past(bedtime, now_dt) < BEDTIME_WINDOW
    last_bedtime = time.time() if started_late else float("-inf")
    last_frame = None

    def name():
        if door.state is None:
            return "not known yet"
        return "CLOSED" if door.state == "CLOSED" else f"OPEN {size.state or ''}".strip()

    while True:
        time.sleep(CHECK_EVERY)
        now, now_dt = time.time(), datetime.now()
        clock = now_dt.strftime("%I:%M %p").lstrip("0")
        STATUS.update(beat=now, gate=name(), offline=offline, unclear=unclear,
                      since=opened_at if door.state == "OPEN" else None)

        def tell(title, message, urgent=False, show_gate=False):
            nonlocal last_check
            print(f"{clock}  {title}")
            photo = gate_photo(last_frame, cfg["roi"]) if show_gate else None
            notify(cfg, title, message, urgent, photo, int(opened_at) if show_gate else None)
            last_check = time.time()        # a slow connection is not sleep

        # After sleep the video needs a moment to return. That is not a camera fault.
        # A sleeping computer also wakes for a few seconds now and then: stay quiet then.
        if now - last_check > SLEEP_GAP:
            slept_from, woke_at = slept_from or last_check, now
            last_ok = last_clear = now
            video_since = None
            if next_reminder:               # look at the gate again before reminding
                next_reminder = max(next_reminder, now + 15)
        last_check = now
        if woke_at and now - woke_at >= ONLINE_FOR:
            if now - last_sleep_note >= SLEEP_NOTE_EVERY:
                last_sleep_note = now
                tell("This computer was asleep",
                     f"The door was NOT being watched for about {length(woke_at - slept_from)}. "
                     "Keep the lid open and the charger in.", True)
            slept_from = woke_at = None

        if now_dt.hour >= DAILY_HOUR and daily_done != now_dt.date():
            daily_done = now_dt.date()
            tell("Door watcher is running", "Camera is OFFLINE." if offline
                 else "Cannot see the door clearly." if unclear else f"Door is {name()}.")

        if PRESSED and next_reminder:
            if PRESSED["opening"] == int(opened_at):
                next_reminder = PRESSED["until"]
            PRESSED.clear()

        past = minutes_past(bedtime, now_dt) if bedtime else None
        if bedtime and past < BEDTIME_WINDOW and now - last_bedtime > 43200:
            # Use only a recent, clear view. Wait a few minutes for one if needed.
            sure = door.state and not offline and not woke_at and now - last_clear < 20 \
                and now - last_ok < 20
            if sure or past >= 5:
                last_bedtime = now
                if not sure:
                    tell("Bedtime check", "I CANNOT see the gate right now. Please check it.", True)
                elif door.state == "CLOSED":
                    tell("Bedtime check", "Gate is CLOSED. Good night.")
                else:
                    alerted = True
                    next_reminder = now + REPEAT_OPEN
                    tell("Bedtime check: gate is still OPEN",
                         f"Open for {length(now - opened_at)}. Now: {name()}. Please close it.",
                         True, True)

        frame = cam.latest()
        if frame is None:
            video_since = None
            if not offline and now - last_ok > OFFLINE_AFTER:
                offline = True
                tell("Door camera offline", "The door is NOT being watched right now.", True)
            continue
        last_ok, last_frame = now, frame
        video_since = video_since or now
        if offline and now - video_since >= ONLINE_FOR:
            offline, last_clear = False, now
            tell("Door camera back online", "Watching the door again.")
        if [frame.shape[1], frame.shape[0]] != cfg["frame"]:
            notify(cfg, "Door watcher stopped", "The camera picture changed. Run setup again.", True)
            sys.exit("The camera's picture size changed. Run setup again.")

        d = describe(frame, cfg["roi"])
        answer, c, o = judge.judge(d)
        if args.debug:
            print(f"{clock}  {answer:7} closed={c:.2f} open={o:.2f}")
        if answer == "UNSURE":
            if not unclear and now - last_clear > UNCLEAR_AFTER:
                unclear = True
                tell("Cannot see the door clearly",
                     "Too dark, blocked, or the camera moved. Please check the door.", True)
        else:
            last_clear = now

        first = door.state is None
        changed = door.update(answer)
        resized = size.update(judge.size(d)) if answer == "OPEN" else None
        if changed == "CLOSED":
            size, next_reminder = Tracker(), None
        elif changed == "OPEN":
            opened_at, alerted = now, False
            wait = 0 if is_night(args.st, now_dt) else args.st["alert_after_minutes"] * 60
            next_reminder = now + wait
        if unclear and answer != "UNSURE" and door.count >= CONFIRM:
            unclear = False
            if not changed:
                tell("Can see the door again", f"Door is {name()}.")
        if changed or (resized and door.state == "OPEN"):
            new = not LOG.exists()
            with LOG.open("a", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["time", "door"])
                w.writerow([now_dt.isoformat(timespec="seconds"), name()])
            print(f"{clock}  door is {name()}")
            if first:
                tell(f"Door is {name()} (watching started)", f"At {clock}")
            elif changed == "CLOSED" and alerted:
                tell("Door is CLOSED now", f"At {clock}. It was open for {length(now - opened_at)}.")
        if next_reminder and now >= next_reminder:
            next_reminder = now + REPEAT_OPEN
            again, alerted = alerted, True
            if now - opened_at < 30:
                tell(f"Door is {name()}", f"Opened at {clock}", True, True)
            else:
                tell("Door is still OPEN" if again else "Door left OPEN",
                     f"Open for {length(now - opened_at)}. Now: {name()}. Please close it.", True, True)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("connect")
    c.add_argument("--source", help="0 for the Mac webcam, or a full rtsp:// address")
    c.set_defaults(fn=cmd_connect)
    b = sub.add_parser("setup")
    b.add_argument("--box", type=int, nargs=4, metavar=("X", "Y", "W", "H"),
                   help="door area in the camera picture, instead of drawing it")
    b.set_defaults(fn=cmd_setup)
    t = sub.add_parser("teach")
    t.add_argument("label", choices=KINDS + ("all",))
    t.set_defaults(fn=cmd_teach)
    sub.add_parser("stopalert").set_defaults(fn=cmd_stopalert)
    sub.add_parser("settings").set_defaults(fn=cmd_settings)
    sub.add_parser("telegram").set_defaults(fn=cmd_telegram)
    sub.add_parser("notify-test").set_defaults(fn=cmd_notify_test)
    w = sub.add_parser("watch")
    w.add_argument("--remind", type=float, help="open longer than this many minutes = alert")
    w.add_argument("--debug", action="store_true", help="show the scores")
    w.set_defaults(fn=cmd_watch)
    args = p.parse_args()
    if os.name == "nt":
        os.system("")                       # lets the old Windows console wipe a line
    try:
        args.fn(args)
        note_result(f"{args.cmd}: finished OK")
    except SystemExit as e:
        note_result(f"{args.cmd}: {e}")
        raise
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
