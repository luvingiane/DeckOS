"""GTA VI (VODKA) for the deck: the game's tile, performance and second screen, Windows only.

The second screen is the leonidual mod (ViceHook, inside the game process): it serves an HTTP + WebSocket page on the PC.
Here deckd is a client of its WebSocket on 127.0.0.1 (no firewall rule, no administrator rights):
it reads the state (`j`: position, wanted, switches, FPS; `w`: weapons) and sends commands (`c` switches, `a` actions).
The box needs no new page: everything goes through the generic detail window (DET/DM/DV...).
Without the mod, the tile, start/close and CPU and GPU performance remain.
"""
import base64
import hashlib
import math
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


# the map (deck/page_window.c, row DZ): an image bigger than the view, composed from leonidual's tiles around the player
# and redone only near its edge; the box moves it and the arrow by itself (MAPPOS rows, 5 a second)
MAP_W, MAP_H, VIEW_W, VIEW_H = 1024, 640, 852, 420
POIS_MAX = 160


def w2m(x, y):
    """Game metres -> map units (0..1024), as leonidual's page does (src/page.html, w2m)."""
    return x / 32 + 512, 512 - y / 32


def m2w(u, v):
    return (u - 512) * 32, (512 - v) * 32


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
        self.zooms, self.zoom, self.view, self.tiles = [], None, None, {}   # view: (key, zoom, u0, v0); tiles: cache by z/x_y
        self.put_img, self.pois = None, None                              # put_img: deckd's (key, PIL image)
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
        if op in ("weapon", "arma"):
            return self.command(f"a equip {int(d[0])}")
        if op == "zoom":
            if self.zooms:
                i = self.zooms.index(self.zoom) if self.zoom in self.zooms else 0
                self.zoom, self.view = self.zooms[max(0, min(len(self.zooms) - 1, i + int(d[0])))], None
            return None
        if op == "dest":                       # a tap on the map: image pixels -> game metres
            if not self.view:
                return None
            _, z, u0, v0 = self.view
            x, y = (float(n) for n in d[0].split())
            return self.command("a dest %.1f %.1f" % m2w(u0 + x / 2 ** z, v0 + y / 2 ** z))
        if op == "nodest":
            return self.command("a nodest")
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
            r += self.map_rows(voice)
            r += [("DT", "Trainer"), ("DS", "Player")]
            if j.get("wl") is not None:
                r.append(("DR", "Wanted level", str(j["wl"])))
            r += [("DV", "app_fn", voice("switch", n), t, int(bool(on & BIT[n])), 1, ico) for n, t, ico in SWITCHES]
            r += [("DS", "Actions"), ("DV", "app_fn", voice("action", "heal"), "Heal", -1, 1, "healing"),
                  ("DV", "app_fn", voice("action", "clearwanted"), "Clear wanted", -1, 1, "local_police"),
                  ("DV", "app_fn", voice("action", "fp"), "First person", -1, 1, "visibility")]
            weapons = (self.w or {}).get("list") or []
            if weapons:
                r += [("DT", "Weapons")]
                r += [("DV", "app_fn", voice("weapon", a["h"]), f"{a['n']} · {a['a']}", int(a["h"] == self.w.get("cur")), 1, "my_location") for a in weapons[:40]]
        r += [("DT", "Game"), ("DV", "app_fn", voice("close"), "Close GTA VI", -1, 1, "close", "Close GTA VI?", "Unsaved data will be lost.")]
        return r

    # ---------------------------------------------------------------- the map
    def _http(self, path):
        import urllib.request
        port = self.c.get("gta", {}).get("port", 8780)
        return urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3).read()

    def _tile(self, z, x, y):
        from PIL import Image
        import io
        k = f"{z}/{x}_{y}"
        if k not in self.tiles:
            if len(self.tiles) > 120:
                self.tiles.pop(next(iter(self.tiles)))
            try:
                self.tiles[k] = Image.open(io.BytesIO(self._http(f"/tiles/{k}.webp"))).convert("RGB")
            except Exception:              # missing tile (the sea, an unfetched zoom): the background shows
                self.tiles[k] = None
        return self.tiles[k]

    def _load_pois(self):
        """Leonida Map's points (gta.pois in the config: the path of its data/pois.json; not in this repo):
        [(u, v, colour, name)] of the categories it shows by default."""
        if self.pois is None:
            self.pois = []
            f = self.c.get("gta", {}).get("pois") or str(Path.home() / "Desktop" / "Leonida Map" / "data" / "pois.json")
            try:
                d = json.loads(Path(f).read_text(encoding="utf-8"))
                cat = {c["id"]: c["color"].lstrip("#") for c in d["categories"] if c.get("defaultOn")}
                self.pois = [(*w2m(i["x"], i["y"]), cat[i["c"]], i.get("n", "")) for i in d["items"] if i.get("c") in cat]
                self.log("gta: points of interest", len(self.pois))
            except (OSError, ValueError, KeyError) as e:
                self.log("gta: no points of interest", f, e.__class__.__name__)
        return self.pois

    def _compose(self, u, v):
        from PIL import Image
        if not self.zooms:
            try:
                self.zooms = sorted(json.loads(self._http("/tiles/info"))["zooms"])
            except (OSError, ValueError, KeyError):
                self.zooms = []
            self.zoom = self.zoom if self.zoom in self.zooms else (self.zooms[len(self.zooms) * 2 // 3] if self.zooms else 0)
        z, s = self.zoom, 2 ** self.zoom
        u0, v0 = u - MAP_W / 2 / s, v - MAP_H / 2 / s
        im = Image.new("RGBA", (MAP_W, MAP_H), (0x14, 0x22, 0x33, 255))
        x0, y0 = int(u0 * s // 256), int(v0 * s // 256)
        for tx in range(x0, int((u0 * s + MAP_W) // 256) + 1):
            for ty in range(y0, int((v0 * s + MAP_H) // 256) + 1):
                if 0 <= tx < 4 * s and 0 <= ty < 4 * s:
                    tl = self._tile(z, tx, ty)
                    if tl:
                        im.paste(tl, (round(tx * 256 - u0 * s), round(ty * 256 - v0 * s)))
        k = "gm" + hashlib.sha1(f"{z} {u0:.2f} {v0:.2f}".encode()).hexdigest()[:10]
        self.put_img(k, im)
        self.view = (k, z, u0, v0)

    def _px(self, u, v):
        _, z, u0, v0 = self.view
        return round((u - u0) * 2 ** z), round((v - v0) * 2 ** z)

    def map_pos(self):
        """MAPPOS row for the box: the player in image pixels and the heading in tenths of a degree; None = the window
        must be sent again (no map yet, or the player is near the image's edge)."""
        pos = self.j.get("pos") if self.connected() else None
        if not pos or not self.view:
            return None
        x, y = self._px(*w2m(*pos[:2]))
        if not (VIEW_W // 2 <= x <= MAP_W - VIEW_W // 2 and VIEW_H // 2 <= y <= MAP_H - VIEW_H // 2):
            self.view = None
            return None
        return f"MAPPOS\t{x}\t{y}\t{round(math.degrees(self.j.get('head') or 0) * 10)}\n"

    def map_rows(self, voice):
        pos = self.j.get("pos")
        if not pos or not self.put_img:
            return []
        u, v = w2m(*pos[:2])
        if not self.view or self.view[1] != self.zoom or self.map_pos() is None:
            self._compose(u, v)
        k, z, u0, v0 = self.view
        dest = self.j.get("dest") or self.j.get("wp")
        dx, dy = self._px(*w2m(*dest)) if dest else (-1, -1)
        near = sorted((p for p in self._load_pois() if 0 <= (p[0] - u0) * 2 ** z < MAP_W and 0 <= (p[1] - v0) * 2 ** z < MAP_H),
                      key=lambda p: (p[0] - u) ** 2 + (p[1] - v) ** 2)[:POIS_MAX]
        pois = ";".join("%d,%d,%s" % (*self._px(p[0], p[1]), p[2]) for p in near)
        # the player where the image was composed (its centre): MAPPOS moves it, so the rows stay the same and the box does not redraw
        return [("DT", "Map"), ("DZ", k, str(MAP_W // 2), str(MAP_H // 2), "0", f"{dx},{dy}", pois,
                                voice("zoom", "1"), voice("zoom", "-1") + "|" + voice("dest", "") + "|" + voice("nodest"))]

