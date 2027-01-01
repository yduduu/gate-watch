"""The gate on the family's phones: a page that only looks, and only inside the Tailscale network."""
import gzip
import hmac
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import logic

PORT, LOCAL = 8765, 8766                    # what the phones call, and where the page really is
TAILSCALE_APP = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def secret(data):
    """The long random part of the address. Without it the page does not exist."""
    f = data / "web_key.txt"
    try:
        key = f.read_text().strip()
        if re.fullmatch(r"[\w-]{20,}", key):
            return key
    except OSError:
        pass
    key = secrets.token_urlsafe(18)
    f.touch(mode=0o600)
    f.write_text(key)
    return key


def own_address(run=subprocess.run):
    """This Mac's address inside Tailscale, or None while Tailscale is off."""
    try:
        text = run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for a in re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", text):
        if ipaddress.ip_address(a) in TAILSCALE:
            return a
    return None


def link(data, address):
    return f"http://{address}:{PORT}/{secret(data)}/"


def state(data, running, lang, clock=time.time):
    t, now = logic.TEXT[lang], clock()
    kind, head, detail, taken = logic.describe(logic.read_now(data), running, "", False, t, now)
    detail = detail.replace("右边", "下面").replace("on the right", "below")   # the phone has the photo below
    found = logic.read_openings(data / "door_log.csv", now)
    hours, hour = logic.spans(found, now)
    return {"kind": kind, "head": head, "detail": detail, "taken": taken, "openings": logic.openings(found, t),
            "spans": hours, "hour": hour}


SEEN = {"time": 0.0, "page": 0.0, "device": "", "error": "", "old": 0.0}
OLD = """<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Peewee</title>
<body style="margin:0;min-height:100vh;display:grid;place-content:center;text-align:center;background:#1D4463;color:#fff;font:20px/1.6 -apple-system,sans-serif;padding:24px;box-sizing:border-box">
这个网址已经不能用了<br><small>请在 Mac 的 Gate Watch 里重新扫方块码</small><br><br>This link is no longer valid<br><small>Scan the code in Gate Watch on the Mac again</small>""".encode()


HITS = []


def hit(data, what, device=""):
    """The last few calls of any kind, for finding out why a phone shows nothing. Never the address."""
    kind = next((k for k in ("iPhone", "iPad", "Android", "Macintosh") if k in device), device[:20])
    if HITS and HITS[-1][1:3] == [what, kind]:
        HITS[-1][0], HITS[-1][3] = time.strftime("%H:%M:%S"), HITS[-1][3] + 1
        if HITS[-1][3] % 10:
            return
    else:
        HITS.append([time.strftime("%H:%M:%S"), what, kind, 1])
        del HITS[:-12]
    (data / "web_hits.json").write_text(json.dumps(HITS))


def note(data, name, query, device, here=False):
    """Remember that a phone got through, and what went wrong there. Never the address."""
    new = name in ("", "oops") or time.time() - SEEN["time"] > 20
    if here:                                # a look from this Mac itself says nothing about the phones
        return
    SEEN["time"] = time.time()
    if name is None:
        SEEN["old"] = time.time()
        new = True
    elif name == "":
        kind = next((k for k in ("iPhone", "iPad", "Android", "Mac") if k in device), "other")
        found = re.search(r"Version/(\d+[.\d]*)", device)
        SEEN.update(page=time.time(), device=f"{kind} {found[1] if found else ''}".strip(), error="")
    elif name == "oops":
        SEEN["error"] = urllib.parse.unquote(query)[:200]
    if new:
        (data / "web_seen.json").write_text(json.dumps(SEEN))


def server(data, page, icon, running, address, port=PORT):
    key, html = secret(data), page.read_bytes()
    tag, small, png = f'"{secrets.token_hex(6)}"', gzip.compress(html, 6), icon.read_bytes()

    class Look(BaseHTTPRequestHandler):
        timeout, server_version, sys_version = 15, "gate", ""

        def log_message(self, *_):
            pass                            # the address holds the secret, so nothing is written down

        def give(self, code, body=b"", kind="text/plain", **more):
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                         "X-Frame-Options": "DENY", **{k.replace("_", "-"): v for k, v in more.items()}}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            _, got, name = (path.split("/", 2) + ["", ""])[:3]
            friend = ipaddress.ip_address(self.client_address[0]) in TAILSCALE or self.client_address[0] == address
            hit(data, {"": "page"}.get(name, name)[:12] if hmac.compare_digest(got.encode(), key.encode()) else "old link", self.headers.get("User-Agent", ""))
            here = not re.search("iPhone|iPad|Android", self.headers.get("User-Agent", ""))
            if not friend:
                return self.give(404)
            if not hmac.compare_digest(got.encode(), key.encode()):
                if name == "" and re.fullmatch(r"[\w-]{20,}", got):
                    note(data, None, "", "", here)
                return self.give(404, OLD, "text/html; charset=utf-8")
            try:
                note(data, name, query, self.headers.get("User-Agent", ""), here)
                if name == "":
                    if self.headers.get("If-None-Match") == tag:
                        return self.give(304, Cache_Control="private, no-cache", ETag=tag)
                    zipped = "gzip" in self.headers.get("Accept-Encoding", "")
                    self.give(200, small if zipped else html, "text/html; charset=utf-8", ETag=tag,
                              Cache_Control="private, no-cache", **({"Content_Encoding": "gzip"} if zipped else {}))
                elif name == "state":
                    lang = "en" if "lang=en" in query else "zh"
                    self.give(200, json.dumps(state(data, running, lang)).encode(), "application/json")
                elif name == "words":
                    self.give(200, json.dumps(logic.TEXT["en" if "lang=en" in query else "zh"]).encode(), "application/json")
                elif name == "photo.jpg":
                    photo = data / "app_photo.jpg"
                    if photo.stat().st_mtime < running:
                        return self.give(404)
                    self.give(200, photo.read_bytes(), "image/jpeg")
                elif name == "oops":
                    self.give(204)
                elif name == "icon.png":
                    self.give(200, png, "image/png")
                else:
                    self.give(404)
            except FileNotFoundError:
                self.give(404)

        def handle(self):
            try:
                self.connection.settimeout(15)
                first = self.connection.recv(1, socket.MSG_PEEK)
                if first == b"\x16":          # Safari first tries https. Say no at once, so that it goes on
                    hit(data, "https")
                    self.connection.sendall(b"\x15\x03\x01\x00\x02\x02\x28")
                    return
                if not first:
                    hit(data, "nothing")
                    return
                super().handle()
            except OSError:                 # a phone that went away
                pass

    class Quiet(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, *_):
            pass

    return Quiet((address, port), Look)


class Share:
    """Lets Tailscale itself hand the phones' calls to the page. Python then needs no opening in the
    Mac's firewall. It runs as a child, so it ends together with the watching."""

    def __init__(self, popen=subprocess.Popen, program=TAILSCALE_APP):
        self.popen, self.program, self.child, self.text = popen, program, None, ""

    def start(self):
        self.text = ""
        self.child = self.popen(
            [str(self.program), "serve", f"--tcp={PORT}", f"tcp://127.0.0.1:{LOCAL}"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "TAILSCALE_BE_CLI": "1"})
        threading.Thread(target=self.listen, args=(self.child,), daemon=True).start()

    def listen(self, child):
        for line in child.stdout:
            self.text = (self.text + line)[-600:]

    def running(self):
        return self.child is not None and self.child.poll() is None

    def stop(self):
        if self.running():
            self.child.send_signal(signal.SIGINT)
            try:
                self.child.wait(5)
            except subprocess.TimeoutExpired:
                self.child.kill()
        self.child = None


def keep_open(data, folder, started, rest=8, share=None):
    """Follow the switch in the settings and the coming and going of Tailscale."""
    now, where, share = None, None, share or Share()
    told = None
    while True:
        try:
            want = own_address() if logic.load_settings(data).get("web") else None
            if want != where:
                share.stop()
                if now:
                    now.shutdown()
                    now.server_close()
                now, where = None, None
                if want:
                    now = server(data, folder / "web.html", folder / "web.png", started, "127.0.0.1", LOCAL)
                    threading.Thread(target=now.serve_forever, daemon=True).start()
                    where = want
            if where and not share.running():
                share.start()
            how = {"on": bool(where), "running": share.running(), "text": share.text}
            if how != told:
                (data / "web_share.json").write_text(json.dumps(how))
                told = how
        except Exception as e:              # the page may fail, the watching may not
            print("phone page:", type(e).__name__, e, flush=True)
            now, where = None, None
        time.sleep(rest)
