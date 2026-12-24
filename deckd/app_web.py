"""Web apps on the box ("second screen"): a PC page, like leonidual's, shown 1:1 on the box.

The PC does all the work: it opens the page in a windowless browser (Chromium/Chrome on Linux, Edge or Chrome on
Windows), as the user, with its own profile in the user's cache; from the browser's debug protocol (CDP) it takes the
page's frames and sends them to the box on the video channel (video.py, port 8766) as baseline 4:2:0 JPEG, the format
the box decodes. The box's touches go back to the page as real touches (Input.dispatchTouchEvent).
No ports open to the outside: the browser's debugger listens only on 127.0.0.1.

An app is a configuration entry: {"id": "leonidual", "name": "GTA VI", "url": "http://127.0.0.1:8780/",
"process": "vodka.exe"}  ("process", optional: the app shows only while that program runs).
"""
import asyncio
import base64
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from ws import Ws

SIZE = (928, 592)          # next to the dock (1024 - 96) x (600 - 8); multiples of 16 for the box's JPEG
IN_FLIGHT = 2
CLOSE_AFTER = 120            # seconds with nobody watching: the browser closes


def browser():
    """The browser to use, or None. Only the user's or the system's: no installs."""
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe", r"Chromium\Application\chrome.exe"):
                p = Path(base) / rel
                if base and p.exists():
                    return str(p)
        return None
    for n in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "microsoft-edge-stable"):
        if p := shutil.which(n):
            return p
    return None


def ycbcr709(im):
    """RGB -> YCbCr BT.709 limited range (16-235), what the box's video layer expects (video_layer.h, like
    the PiP coming out of GStreamer). Pillow alone would use full-range BT.601: crushed blacks and shifted tints."""
    from PIL import Image
    kr, kg, kb, y, cb, cr = 0.2126, 0.7152, 0.0722, 219 / 255, 224 / 255 / 1.8556, 224 / 255 / 1.5748
    return Image.merge("YCbCr", im.convert("RGB", (kr * y, kg * y, kb * y, 16, -kr * cb, -kg * cb, (1 - kb) * cb, 128,
                                                   (1 - kr) * cr, -kg * cr, -kb * cr, 128)).split())


def jpeg_box(data, size):
    """A frame (the browser's bytes, or an RGB image already open) in the box's format: exact size, baseline 4:2:0 JPEG in BT.709."""
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(data)).convert("RGB") if isinstance(data, bytes) else data
    if im.size != tuple(size):
        canvas = Image.new("RGB", size)
        im = ImageOps.contain(im, size)          # enlarged too: a PiP is small
        canvas.paste(im, ((size[0] - im.width) // 2, (size[1] - im.height) // 2))
        im = canvas
    b = io.BytesIO()
    ycbcr709(im).save(b, "JPEG", quality=93, subsampling=2, progressive=False, optimize=False)   # YCbCr: Pillow does not convert
    return b.getvalue()


class Session:
    """A windowless browser with a page inside, its frames and the touches."""

    def __init__(self, app, folder, log=print, size=SIZE):
        self.app, self.size, self.log = app, tuple(size), log
        self.folder = Path(folder) / "app-web" / re.sub(r"[^a-z0-9_-]", "_", app["id"].lower())
        self.proc, self.ws, self.n_cdp = None, None, 0
        self.last, self.n, self.view = None, 0, time.monotonic()
        self.alerts = []                   # who is waiting for a new frame: (asyncio loop, event)
        self.error = ""

    # ------------------------------------------------------------ start and close
    def start(self):
        b = browser()
        if not b:
            self.error = "No browser (Chromium, Chrome or Edge)"
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        w, h = self.size
        self.proc = subprocess.Popen(
            [b, "--headless=new", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
             f"--user-data-dir={self.folder}", f"--window-size={w},{h}", "--force-device-scale-factor=1",
             "--hide-scrollbars", "--mute-audio", "--no-first-run", "--no-default-browser-check",
             "--disable-background-timer-throttling", "--disable-renderer-backgrounding", self.app["url"]],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        port, end = None, time.monotonic() + 20
        while time.monotonic() < end and port is None:
            row = self.proc.stderr.readline()
            if not row and self.proc.poll() is not None:
                break
            if m := re.search(r"DevTools listening on ws://127\.0\.0\.1:(\d+)/", row):
                port = int(m.group(1))
        if port is None:
            self.error = "The browser did not start"
            self.close()
            return False
        threading.Thread(target=lambda: [None for _ in iter(self.proc.stderr.readline, "")], daemon=True).start()   # empty it
        page = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                    page = next((t for t in json.loads(r.read()) if t.get("type") == "page"), None)
            except OSError:
                pass
            if page:
                break
            time.sleep(0.25)
        if not page:
            self.error = "The page did not open"
            self.close()
            return False
        self.ws = Ws("127.0.0.1", port, "/devtools/page/" + page["id"])
        self.cdp("Page.enable")
        self.cdp("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
        self.cdp("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
        # PNG from the browser: no loss before our encoding (one compression, not two)
        self.cdp("Page.startScreencast", format="png", maxWidth=w, maxHeight=h, everyNthFrame=1)
        threading.Thread(target=self._read, daemon=True).start()
        self.log(f"app {self.app['id']}: open ({self.app['url']}) in the windowless browser")
        return True

    def close(self):
        if self.ws:
            try:
                self.cdp("Page.stopScreencast")
            except OSError:
                pass
            self.ws.close()
            self.ws = None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def alive(self):
        return self.ws is not None and self.proc is not None and self.proc.poll() is None

    # ------------------------------------------------------------ debug protocol
    def cdp(self, method, **params):
        self.n_cdp += 1
        self.ws.text(json.dumps({"id": self.n_cdp, "method": method, "params": params}))

    def _read(self):
        ws = self.ws
        try:
            while True:
                m = json.loads(ws.receive())
                if m.get("method") != "Page.screencastFrame":
                    continue
                p = m["params"]
                self.cdp("Page.screencastFrameAck", sessionId=p["sessionId"])   # without it, the browser stops after a few
                try:
                    self.last = jpeg_box(base64.b64decode(p["data"]), self.size)
                except Exception as e:
                    self.log("web app: unreadable frame", repr(e))
                    continue
                self.n += 1
                for loop, ev in list(self.alerts):
                    loop.call_soon_threadsafe(ev.set)
        except (OSError, ValueError):
            pass
        if self.ws is ws:
            self.log(f"app {self.app['id']}: connection to the browser lost")
            self.ws = None

    def touch(self, x, y, phase):
        """phase: 0 down, 1 move, 2 up. Coordinates in the page (size)."""
        if not self.alive():
            return "The app is not open"
        kind = ("touchStart", "touchMove", "touchEnd")[phase]
        points = [] if phase == 2 else [{"x": max(0, min(self.size[0] - 1, x)), "y": max(0, min(self.size[1] - 1, y))}]
        self.cdp("Input.dispatchTouchEvent", type=kind, touchPoints=points)
        return None


class App:
    """The configured web apps and their sessions (at most one per app, open while the box watches it)."""

    def __init__(self, conf, folder, log=print):
        self.conf, self.folder, self.log = conf, folder, log
        self.sessions = {}
        self.lock = threading.Lock()

    def listing(self):
        return [a for a in self.conf() if a.get("id") and a.get("url")]

    def find(self, id_):
        return next((a for a in self.listing() if a["id"] == id_), None)

    def session(self, id_):
        """The open one, or a new one; None (and the reason in the log) if it does not start."""
        with self.lock:
            s = self.sessions.get(id_)
            if s and s.alive():
                return s
            app = self.find(id_)
            if not app:
                return None
            s = Session(app, self.folder, self.log)
            if not s.start():
                self.log(f"app {id_}: {s.error}")
                return None
            self.sessions[id_] = s
            return s

    def touch(self, id_, val):
        s = self.sessions.get(id_)
        try:
            x, y, phase = (int(v) for v in val.split(","))
        except ValueError:
            return "Invalid touch"
        return s.touch(x, y, phase) if s else "The app is not open"

    def clean(self):
        """Closes the browsers nobody has watched for a while."""
        with self.lock:
            for id_, s in list(self.sessions.items()):
                if not s.alerts and time.monotonic() - s.view > CLOSE_AFTER:
                    s.close()
                    del self.sessions[id_]
                    self.log(f"app {id_}: closed (nobody was watching)")

    async def serve(self, id_, r, w, log=print):
        s = await asyncio.to_thread(self.session, id_)
        if not s:
            w.write(struct.pack("<I", 0))
            return
        await self.send(s, f"app {id_}", r, w, log)

    @staticmethod
    async def send(s, name, r, w, log=print):
        """The box's video channel for a session (here, or windows_win.Capture): same messages as video.py (length + JPEG, a confirmation byte)."""
        ev, loop, inflight, sent = asyncio.Event(), asyncio.get_running_loop(), 0, -1
        s.alerts.append((loop, ev))
        ev.set()

        async def acks():
            nonlocal inflight
            try:
                while b := await r.read(256):
                    inflight -= len(b)
                    ev.set()
            except OSError:
                pass
            inflight = -999
            ev.set()

        c = asyncio.create_task(acks())
        log(f"{name}: on the box")
        try:
            while inflight > -999 and s.alive():
                await ev.wait()
                ev.clear()
                if s.last and s.n != sent and 0 <= inflight < IN_FLIGHT:
                    sent, f = s.n, s.last
                    w.write(struct.pack("<I", len(f)) + f)
                    inflight += 1
                    await w.drain()
            if not s.alive():
                w.write(struct.pack("<I", 0))
        except OSError:
            pass
        finally:
            c.cancel()
            s.alerts.remove((loop, ev))
            s.view = time.monotonic()
            log(f"{name}: off the box, {sent + 1 if sent >= 0 else 0} frames")


if __name__ == "__main__":      # test: python3 app_web.py URL -> 3 frames in the current folder
    a = Session({"id": "test", "url": sys.argv[1]}, Path.cwd() / "test-cache")
    assert a.start(), a.error
    t = time.monotonic()
    while a.n < 3 and time.monotonic() - t < 15:
        time.sleep(0.2)
    print("frames:", a.n, "last:", len(a.last or b""), "byte")
    if a.last:
        Path("test.jpg").write_bytes(a.last)
    a.touch(100, 100, 0)
    a.touch(100, 100, 2)
    a.close()
