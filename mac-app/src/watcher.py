"""Runs the gate program for the app, and writes what it sees where the app can read it."""
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

folder, app_pid = Path(sys.argv[1]), int(sys.argv[2])
sys.path.insert(0, str(folder))
import gate_watch as dw  # noqa: E402
import web  # noqa: E402


def put(path, data):
    """Replace a file in one step, so the app never reads half of it."""
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def snapshot(now=None):
    s = dw.STATUS
    return {"time": now or time.time(), "beat": s["beat"], "gate": s["gate"], "since": s["since"],
            "offline": bool(s["offline"]), "unclear": bool(s["unclear"]),
            "seen": s.get("seen") or 0.0, "picture": dw.LATEST["time"]}


class Film:
    """A video file of what the window shows. It can be played even if the program stops halfway."""

    def __init__(self, path, picture):
        import av
        from fractions import Fraction
        self.path, self.start, self.last = path, time.time(), -1
        self.box = av.open(str(path), "w", format="mp4", options={"movflags": "frag_keyframe+empty_moov+default_base_moof"})
        self.track = self.box.add_stream("libx264", rate=15, options={"preset": "veryfast", "crf": "24", "tune": "zerolatency"})
        self.size = tuple(n // 2 * 2 for n in picture.shape[1::-1])
        code = self.track.codec_context
        code.width, code.height = self.size
        code.pix_fmt, code.time_base = "yuv420p", Fraction(1, 1000)
        self.av = av

    def add(self, picture, when):
        ms = max(self.last + 1, int((when - self.start) * 1000))
        self.last = ms
        if picture.shape[1::-1] != self.size:
            import cv2
            picture = cv2.resize(picture, self.size)
        f = self.av.VideoFrame.from_ndarray(picture, format="bgr24")
        f.pts, f.time_base = ms, self.track.codec_context.time_base
        self.box.mux(self.track.encode(f))

    def close(self):
        self.box.mux(self.track.encode())
        self.box.close()


def one_lens(frame, lens):
    """The camera stacks the pictures of its two lenses. The lower one looks at the gate."""
    h, w = frame.shape[:2]
    if h <= w:
        return frame
    return frame[h // 2:] if lens == "gate" else frame[:h // 2]


class Live:
    """Shows the camera as it is right now, while the window asks for it. The watching goes on."""

    def __init__(self):
        self.stamp, self.snap, self.film = 0.0, None, None

    def file(self, ending):
        folder = dw.DATA.parent / "照片和录像"
        folder.mkdir(exist_ok=True)
        return folder / f"{datetime.now():%Y-%m-%d %H.%M.%S}{ending}"

    def done(self, name, kind):
        put(dw.DATA / "live_saved.json", json.dumps({"id": time.time(), "file": name, "kind": kind}).encode())

    def stop_film(self):
        if self.film:
            film, self.film = self.film, None
            film.close()
            self.done(film.path.name, "film")

    def step(self):
        """One look. Returns how long to rest before the next."""
        import cv2
        try:
            ask = json.loads((dw.DATA / "live.json").read_text())
        except (OSError, ValueError):
            ask = {}
        cam = dw.LATEST.get("camera")
        if cam is None or not time.time() < ask.get("until", 0) < time.time() + 600:
            dw.V380Capture.GAP = 0.3
            self.stop_film()
            self.snap = ask.get("snap")
            return 0.3
        dw.V380Capture.GAP = 0.08
        cam.live(3)
        with cam.lock:
            frame, stamp = cam.frame, cam.stamp
        if frame is None or stamp == self.stamp or stamp < ask["from"]:
            return 0.02
        self.stamp = stamp
        picture = one_lens(frame, ask.get("lens"))
        h, w = picture.shape[:2]
        small = cv2.resize(picture, (960, round(h * 960 / w)), interpolation=cv2.INTER_AREA) if w > 960 else picture
        ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if ok:
            put(dw.DATA / "app_live.jpg", jpg.tobytes())
        if ask.get("snap") not in (None, self.snap):
            ok, jpg = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 93])
            if ok:
                path = self.file(".jpg")
                put(path, jpg.tobytes())
                self.done(path.name, "photo")
        self.snap = ask.get("snap")
        if ask.get("film"):
            self.film = self.film or Film(self.file(".mp4"), small)
            self.film.add(small, stamp)
        else:
            self.stop_film()
        return 0.02

    def run(self):
        while True:
            try:
                rest = self.step()
            except Exception as e:          # nothing here may ever stop the watching
                print("live view:", type(e).__name__, e, flush=True)
                self.film, rest = None, 1
            time.sleep(rest)


def report(roi):
    shown = 0.0
    while True:
        try:
            os.kill(app_pid, 0)
        except OSError:                     # the app is gone: do not stay behind unseen
            os.kill(os.getpid(), signal.SIGINT)
            return
        try:
            put(dw.DATA / "now.json", json.dumps(snapshot()).encode())
            frame, taken = dw.LATEST["frame"], dw.LATEST["time"]
            if frame is not None and taken - shown >= 5:
                shown = taken
                photo = dw.gate_photo(frame, roi)
                if photo:
                    put(dw.DATA / "app_photo.jpg", photo)
        except Exception as e:              # a full disk must not stop the watching
            print("app report:", type(e).__name__, flush=True)
        time.sleep(2)


if __name__ == "__main__":
    roi = dw.load_config().get("roi")
    here = Path(__file__).resolve().parent
    threading.Thread(target=web.keep_open, args=(dw.DATA, here, time.time()), daemon=True).start()
    threading.Thread(target=Live().run, daemon=True).start()
    threading.Thread(target=report, args=(roi,), daemon=True).start()
    sys.argv = ["gate_watch.py", "watch"]
    dw.main()
