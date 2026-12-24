"""GTA VI (VODKA) for the deck: the game's tile, performance and second screen, Windows only.

The second screen is the leonidual mod (ViceHook, inside the game process): it serves an HTTP + WebSocket page on the PC.
Here deckd is a client of its WebSocket on 127.0.0.1 (no firewall rule, no administrator rights):
it reads the state (`j`: position, wanted, switches, FPS; `w`: weapons) and sends commands (`c` switches, `a` actions).
The box needs no new page: everything goes through the generic detail window (DET/DM/DV...).
Without the mod, the tile, start/close and CPU and GPU performance remain.
"""
import base64
import json
import os
import re
import socket
import struct
import threading
import time
from pathlib import Path

import pc
import performance

try:
    import psutil
except ImportError:
    psutil = None

NAME = "GTA VI"
# leonidual's page (casa-deck branch) as a box web app, 1:1 (app_web.py); "?box" removes the Black tab
APP_WEB = {"id": "leonidual", "name": "GTA VI · leonidual", "url": "http://127.0.0.1:8780/?box", "process": "vodka.exe"}
PROCESS = "vodka.exe"
LAUNCHER = r"C:\Recomp Library\vodka\vodka-launcher.exe"
# (name in the mod, text, icon)
SWITCHES = [("god", "Invincible", "shield"), ("wanted", "Never wanted", "local_police"), ("police", "Police ignore you", "visibility_off"),
                ("ammo", "Infinite ammo", "all_inclusive"), ("reload", "No reload", "bolt"), ("noclip", "Noclip", "flight"),
                ("invisible", "Invisible", "visibility_off"), ("ragdoll", "No ragdoll", "accessibility"), ("stamina", "Infinite stamina", "directions_run")]
BIT = {"god": 1, "wanted": 2, "ammo": 4, "reload": 8, "noclip": 16, "invisible": 32, "police": 64, "ragdoll": 128, "stamina": 256}


def in_progress():
    """The game process, or None."""
    if not psutil:
        return None
    for p in psutil.process_iter(["name", "create_time", "pid"]):
        if (p.info["name"] or "").lower() == PROCESS:
            return p
    return None


class Game:
    def __init__(self, conf, log=print):
        self.c, self.log = conf, log
        self.j, self.w, self.alive = {}, {}, 0.0      # last state, last weapons, when the last message arrived
        self.sock, self.lock = None, threading.Lock()
        self.proc, self.proc_read = None, 0.0
        threading.Thread(target=self._run, daemon=True).start()

    # ---------------------------------------------------------------- the game
    def process(self):
        if time.monotonic() - self.proc_read > 3:
            self.proc, self.proc_read = in_progress(), time.monotonic()
        return self.proc

    def game(self):
        """In the format of functions.game_in_progress(): for the Home tile. None if no game is on."""
        p = self.process()
        if not p:
            return None
        # if it is a Steam shortcut (GTA VI is): its id, hours and the images chosen in Steam (read once a minute)
        if time.monotonic() - getattr(self, "steam_read", -99) > 60:
            import games
            s = next((x for x in games.library() if x.get("shortcut") and re.search(r"grand theft auto|gta", x["name"], re.I)), None) if games.folder_steam() else None
            self.steam, self.steam_read = (s, *games.art(s["id"])) if s else (None, "", ""), time.monotonic()
        s, img, logo = self.steam
        return {"name": NAME, "id": s["id"] if s else "gta6", "since": int(p.info.get("create_time") or time.time()), "minutes": s["minutes"] if s else 0,
                "image": img, "logo": logo, "pid": p.pid}

    def start(self):
        exe = self.c.get("gta", {}).get("launcher") or LAUNCHER
        if not Path(exe).exists():
            return "Cannot find the VODKA launcher"
        import subprocess
        subprocess.Popen([exe], cwd=str(Path(exe).parent), creationflags=0x00000008 | 0x00000200, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

    def close(self):
        p = self.process()
        if not p:
            return None
        try:
            p.terminate()
        except psutil.Error:
            return "The game does not close"

    # ---------------------------------------------------------------- WebSocket to the mod (minimal client, standard library only)
    def _run(self):
        port = self.c.get("gta", {}).get("port", 8780)
        while True:
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=3)
                key = base64.b64encode(os.urandom(16)).decode()
                s.sendall(f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
                head = b""
                while b"\r\n\r\n" not in head:
                    d = s.recv(1024)
                    if not d:
                        raise OSError("closed")
                    head += d
                if b" 101 " not in head.split(b"\r\n", 1)[0]:
                    raise OSError("not a WebSocket")
                resto = head.split(b"\r\n\r\n", 1)[1]
                s.settimeout(4)
                self.sock = s
                self.log("gta: mod connected on port", port)
                self._read(s, resto)
            except (OSError, ValueError):
                pass
            finally:
                if self.sock:
                    self.log("gta: mod disconnected")
                self.sock, self.j, self.w = None, {}, {}
            time.sleep(3)

    def _read(self, s, buf):
        while True:
            while len(buf) < 2:
                buf += self._take(s)
            op, n, i = buf[0] & 0x0F, buf[1] & 0x7F, 2
            if n == 126:
                while len(buf) < 4:
                    buf += self._take(s)
                n, i = struct.unpack(">H", buf[2:4])[0], 4
            elif n == 127:
                while len(buf) < 10:
                    buf += self._take(s)
                n, i = struct.unpack(">Q", buf[2:10])[0], 10
            while len(buf) < i + n:
                buf += self._take(s)
            data, buf = buf[i:i + n], buf[i + n:]
            if op == 8:
                return
            if op == 9:
                self._send(10, data)
            elif op == 1:
                self._message(data.decode("utf-8", "replace"))

    def _take(self, s):
        # the mod closes whoever is silent for 10 s: a ping every 4 s
        while True:
            try:
                d = s.recv(65536)
            except socket.timeout:
                d = None
            if time.monotonic() - getattr(self, "_ping", 0) > 4:     # the mod sends every 200 ms: the timeout alone never fires
                self._ping = time.monotonic()
                self._send(9)
            if d is None:
                continue
            if not d:
                raise OSError("closed")
            return d

    def _message(self, t):
        kind, _, resto = t.partition(" ")
        try:
            if kind == "j":
                self.j, self.alive = json.loads(resto), time.monotonic()
            elif kind == "w":
                self.w = json.loads(resto)
        except ValueError:
            pass

    def _send(self, op, data=b""):
        s = self.sock
        if not s:
            raise OSError("mod not connected")
        m, n = os.urandom(4), len(data)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        with self.lock:
            s.sendall(head + m + bytes(b ^ m[k % 4] for k, b in enumerate(data)))

    def command(self, text):
        try:
            self._send(1, text.encode())
        except OSError:
            return "The GTA mod is not connected"

    def connected(self):
        return bool(self.sock) and time.monotonic() - self.alive < 5 and self.j.get("hook") == "ok"

    # ---------------------------------------------------------------- actions offered by the window
    def act(self, op, *d):
        if op == "start":
            return self.start()
        if op == "close":
            return self.close()
        if op == "switch":
            on = bool(int(self.j.get("on", 0)) & BIT[d[0]])
            return self.command(f"c {d[0]} {int(not on)}")
        if op == "action":
            return self.command("a " + d[0])
        if op == "arma":
            return self.command(f"a equip {int(d[0])}")
        return "Unknown action"

    # ---------------------------------------------------------------- rows for the window (grammar: deck/page_window.c)
    def rows(self, key, voice, machine):
        """voice(op, *data) -> token to tap. machine: pc.Machine (for CPU and memory)."""
        p, mod = self.process(), self.connected()
        j = self.j if mod else {}
        state, color = ("In game", "34d399") if p else ("Closed", "94a3b8")
        r = [("DET", key, NAME, "", "", state, color)]
        if not p:
            return r + [("DT", "Game"), ("DV", "app_fn", voice("start"), "Start GTA VI", -1, 1, "play_arrow")]
        fps = int(j.get("fps") or 0) if mod else 0
        r += [x for x in performance.rows(performance.metrics(machine, fps)) if x[0] != "DN"]   # the same panel as every game
        if not mod:
            r += [("DN", "Switches, weapons and actions need the leonidual mod in the game: it does not seem to be active.")]
        else:
            on = int(j.get("on", 0))
            r += [("DT", "Trainer"), ("DS", "Player")]
            if j.get("wl") is not None:
                r.append(("DR", "Wanted level", str(j["wl"])))
            r += [("DV", "app_fn", voice("switch", n), t, int(bool(on & BIT[n])), 1, ico) for n, t, ico in SWITCHES]
            r += [("DS", "Actions"), ("DV", "app_fn", voice("action", "heal"), "Cura", -1, 1, "healing"),
                  ("DV", "app_fn", voice("action", "clearwanted"), "Clear wanted", -1, 1, "local_police"),
                  ("DV", "app_fn", voice("action", "fp"), "First person", -1, 1, "visibility")]
            weapons = (self.w or {}).get("list") or []
            if weapons:
                r += [("DT", "Weapons")]
                r += [("DV", "app_fn", voice("arma", a["h"]), f"{a['n']} · {a['a']}", int(a["h"] == self.w.get("cur")), 1, "my_location") for a in weapons[:40]]
        r += [("DT", "Game"), ("DV", "app_fn", voice("close"), "Close GTA VI", -1, 1, "close", "Close GTA VI?", "Unsaved data will be lost.")]
        return r
