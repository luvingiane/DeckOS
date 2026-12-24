#!/usr/bin/env python3
"""deckd: service on the PC for the deck of the F133 CarPlay box.

The box connects over the USB network (192.168.7.2 -> 192.168.7.1:8765) and receives the state
every second in a protocol of tab-separated lines; it sends commands "C\taction\tid\tvalue".
The service collects data from PipeWire, MPRIS (ShairportSync), DDC/CI, Proxmox and Homebridge,
and loads the system onto the box by itself when it finds it in FEL mode.
Images (covers, background, logo and icons) are prepared here with Pillow: see images.py.
"""
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
from pathlib import Path

from home import Home, log
import link
import migrate
import ai
import limits
import steam
import app_web
import performance
import widget
import games
import box_speaker
import screens
import podcast
import video
import pc
# on a machine without a screen (a Raspberry, a server) these libraries may be missing: the rest stays,
# the box panel included (computers, server, lights and AI come from the hub)
WIN = sys.platform == "win32"
if WIN:
    import win          # the Windows branch: SMTC media, WASAPI audio, Start menu apps, psutil. Runs as the user
    import windows
    import windows_win
    import functions
    import voice         # Discord: the CasaDeck plugin connects to a named pipe
    try:
        import gta      # the game (optional): tile, performance, second screen
    except ImportError:
        gta = None
    SCREEN = True
else:
  try:
    import fel
    import windows
    import functions
    import media
    import voice
    # a real desktop also has PipeWire's audio: a Raspberry or a server may have the libraries, not the audio
    SCREEN = bool(shutil.which("wpctl") and shutil.which("pactl"))
  except (ImportError, ValueError):
    SCREEN = False
try:
    import images          # Pillow: without it, the panel works anyway, just without logos
except ImportError:
    images = None


class NoDesktop:
    """In place of windows, Discord, players and spectrum where there is no desktop: all empty, every action does nothing."""
    listing, proc = [], None

    def __init__(self):
        self.state = {"channel": None, "mute": False, "deaf": False, "people": [], "incoming": [], "outputs": [], "mics": []}

    def __getattr__(self, name):
        return lambda *a, **k: None

VERSION = "2.0"
CONF_DIR = win.home() if WIN else Path.home() / ".config" / "carplay-deck"
CONF = CONF_DIR / "config.json"
DATA = CONF_DIR / "data" if WIN else Path.home() / ".local" / "share" / "carplay-deck"
PORT = 8765
PIPE = r"\\.\pipe\casa-deck-deckd"     # Windows: the launcher's desk (deckd.py hub)
BOX_COMMON = ("box_brightness", "shutdown_s", "lang", "home", "timezone", "home_layout", "pause_s", "dock_hidden", "background_si", "clock", "airplay_s", "glass_mode")
HOME_BASE = ["lights", "server", "app", "screens", "pc", "audio", "ai", "options"]   # the Home tiles, in pages of 4, 6 (2x3) or 8 (2x4)
HOME_MAX = 24   # box settings, not the PC's: the same on every deckd

CONFIG_BASE = {
    "weather": ["Rossano", "Roma"],    # weather widget in Home: one tile per place (city name, Open-Meteo)
    "calendars_hidden": [],        # GNOME calendars not to show (name, e.g. a duplicate of the holidays)
    "calendars": [],                 # besides KDE's: [{"name": "Google", "url": "https://.../basic.ics"}] (private links: they stay here)
    "messages": {"telegram": {"name": "Telegram", "search": ["telegram"], "color": "38bdf8", "desktop": "org.telegram.desktop"},
                 "whatsapp": {"name": "WhatsApp", "search": ["zapzap", "whatsapp", "whatsie"], "color": "4ade80", "desktop": "com.rtosta.zapzap"}},
    "mode_network": "auto",
    "shutdown_s": 60,
    "box_brightness": 80,
    "lang": "it",                  # deck language: "it" or "en"
    "timezone": "",                      # box time zone (e.g. Europe/Rome): empty = this PC's
    "home": list(HOME_BASE),   # Home tiles: pages, app:id, light:id, guest:type:id
    "home_layout": "row",
    "pause_s": 600,                  # after how long, when paused, Home goes back to the clock (0 = never)
    "airplay_s": 900,
    "glass_mode": "everywhere",         # blurred glass: "everywhere", "dock" (dock only), "no"; airplay_s: after how long, not playing, this AirPlay session closes (0 = never)
    "dock_hidden": [],             # pages removed from the dock in Settings (lights, server, ...)
    "background_si": True,               # the background chosen in the hub, when nothing plays
    "clock": "center",            # Home as a grid, idle: time and date "center" or "bottom"; home_layout: tiles in a "row" under the player, or in a "2x3" / "2x4" grid beside it
    "name_pc": "",          # empty: the PC's host name
    "server": {"name": "Server", "lan": "", "tailscale": "",
               "user": "root", "key": "~/.ssh/id_ed25519", "nodo": "pve", "proxmenux_port": 8008,
               "token": "",         # Proxmox API: user@pve!name=secret (CasaDeck role)
               "alerts": {"100": "It hosts Docker, agent-dashboard and casa-hub: they stop too."}},
    "homebridge": {"url": "", "user": "", "password": ""},
    "monitor": {"display": 1},
    "outputs_hidden": ["raop_sink."],
    "names_outputs": {},              # names chosen from the box (Settings > Audio outputs): PipeWire id -> name
    "app": "auto",          # "auto": the apps pinned in noctalia's dock (or in Plasma's panel)
    "hub": {"addresses": [], "port": 8771, "fingerprint": ""},   # the hub writes them when it installs deckd
    "app_extra": [],        # other apps: {"id": ..., "name": ..., "start": [...], "process": ...}
    "loading_automatic": True,
}


def src_key(sources):
    """Image key from local files (their bytes) or addresses (the address: the bytes are downloaded only if missing)."""
    return images.key("", b"".join(p.encode() if p.startswith("http") else Path(p).read_bytes() for p in sources))


def src_image(p):
    from PIL import Image
    import io
    return Image.open(io.BytesIO(images.read_url(p) or b"") if p.startswith("http") else p)


def load_config():
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    migrate.file(CONF)              # a configuration from before the English rename
    if not CONF.exists():
        CONF.write_text(json.dumps(CONFIG_BASE, indent=2, ensure_ascii=False))
        os.chmod(CONF, 0o600)
    c = json.loads(CONF.read_text())
    for k, v in CONFIG_BASE.items():
        c.setdefault(k, v)
    for k, v in CONFIG_BASE["server"].items():
        c["server"].setdefault(k, v)
    if isinstance(c["app"], list) and c.get("version_config", 1) < 2:
        c["app"] = "auto"      # 1.0 had a fixed list written here: now the apps come from the dock
    c["version_config"] = 2
    return c


def save_config(c):
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, indent=2, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    tmp.replace(CONF)


def run(cmd, timeout=6, env=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout
    except Exception as e:  # command missing or stuck: the state stays the previous one
        return 1, str(e)


def name_system(d):
    """The name PipeWire gives an output, without the connection type: "AC511 USB SoundBar Analog Stereo" -> "AC511 USB SoundBar"."""
    d = re.sub(r"\s+(Analog|Digital)\s+(Stereo|Surround[^()]*|Mono)\b", "", d)
    d = re.sub(r"\s*\((HDMI)[^)]*\)", " (HDMI)", d)
    return re.sub(r"\s{2,}", " ", d).strip()


def functions_process(name):
    """Is a program with that name running? (psutil if available, otherwise /proc on Linux)."""
    name = name.lower()
    try:
        import psutil
        return any((p.info["name"] or "").lower() == name for p in psutil.process_iter(["name"]))
    except ImportError:
        return any(Path(f"/proc/{p}/comm").read_text().strip().lower() == name[:15]
                   for p in os.listdir("/proc") if p.isdigit() and Path(f"/proc/{p}/comm").exists())


def clean(v):
    # NFKC: "decorative" letters (𝓣𝓱𝓮, 𝐁𝐨𝐥𝐝, ｆｕｌｌ) become normal letters, which the box's fonts have
    return unicodedata.normalize("NFKC", str(v)).translate(QUOTES).replace("\t", " ").replace("\n", " ").replace("\r", " ")


QUOTES = str.maketrans({**str.maketrans("❛❜❝❞❮❯", "‘’“”‹›"), 0xFE0F: None, 0xFE0E: None, 0x200D: None})   # and no variation selectors   # ornamental quotes: the fonts have the normal ones


def id_unit(u):
    """app-flatpak-org.telegram.desktop-151.scope, app-discord\\x2dcanary-48.scope, app-zen@ab12.service -> .desktop id"""
    u = re.sub(r"\.(scope|service)$", "", u)[4:]
    u = re.sub(r"^flatpak-", "", u)
    u = u.split("@")[0] if "@" in u else re.sub(r"-\d+$", "", u)
    return re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), u)


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December"]


class Deck(Home):
    def __init__(self):
        self.c = load_config()
        self.apply_timezone()
        self.s = {"volume": 0, "mute": 0, "play": 0, "title": "", "artist": "",
                  "album": "", "player": "", "monitor_brightness": 50, "monitor_ok": 0}
        self.outputs, self.app = [], []
        self.ca = CONF_DIR / "pve-ca.pem"
        self.home_new()
        self.img = {}              # key -> (width, height, BGRA pixels)
        self.art_url = None
        self.art = {"art": "", "background": "", "glass": "", "accent": 0}
        self.fixed = None          # the background chosen in the hub, ready for the box (update_background)
        self.player = ""           # this machine's player as MPRIS calls it ("AirPlay", "Zen Browser"); the box has the long name
        self.box_screen = {}      # link -> screen on
        self.wake = set()     # for every connected box: send the state right away
        if WIN:
            self.players, self.spectrum = win.Players(lambda: 0 if self.pip_open() else self.c.get("pause_s", 600)), win.Spectrum()
            self.windows, self.volume_win = windows_win.Windows(self.poke, win.app_di_window), win.Volume()
            self.voice = voice.Discord(self.poke)
        elif SCREEN:
            # with a PiP window open the player stays even when paused: otherwise the video would be left without buttons
            self.players, self.spectrum = media.Players(lambda: 0 if self.pip_open() else self.c.get("pause_s", 600)), media.Spectrum()
            self.windows = windows.Windows(self.poke)
            self.voice = voice.Discord(self.poke)
        else:
            self.players = self.spectrum = self.windows = self.voice = NoDesktop()
            if "media" in globals():   # no desktop but with the libraries: the AirPlay receiver on the system bus
                # usually on the system bus; if shairport runs as a user service, on the session one
                for system in (True, False):
                    try:
                        l = media.Players(lambda: self.c.get("pause_s", 600), system=system)
                        if system or l.ha_shairport():
                            self.players = l
                        if l.ha_shairport():
                            break
                    except Exception as e:
                        log("AirPlay not readable on the bus", "system" if system else "session", repr(e))
        self.gta = gta.Game(self.c, log) if WIN and gta else None
        # web apps ("second screen" like leonidual): PC pages shown 1:1 on the box, on Linux and Windows
        self.app_web = app_web.App(lambda: self.c.get("app_web", []) + ([gta.APP_WEB] if self.gta else []), DATA, log)
        self.remoto = None         # id of the computer whose AirPlay session is in the panel, if the local one is silent
        self.player_chosen = ""   # chosen by hand from the box's list: "loc:<bus>" or "pc:<id>"
        self.machine, self.logs, self.ai_sent = (win.Machine() if WIN else pc.Machine()), ai.Logs(), 0
        v = Path(__file__).with_name("VERSION")
        self.hub = link.Link(
            self.c["hub"], link.identity(CONF_DIR),
            {"name": self.c.get("name_pc") or socket.gethostname(), "version": v.read_text().strip() if v.exists() else link.version(v.parent)},
            self.since_un_other, self.poke, lambda _: save_config(self.c), log, self.window_pc)
        self.downloading = set()
        self.limits = limits.Limits(CONF_DIR, self.notify, log=log)
        for k, v in CONFIG_BASE["messages"].items():      # the new entries (desktop) in older configurations too
            for kk, vv in v.items():
                self.c["messages"].setdefault(k, {}).setdefault(kk, vv)
        self.weather, self.calendar = widget.Weather(), widget.Calendar()
        self.kde_mirror = widget.KdeMirror(DATA / "calendars")
        self.messages = widget.Messages(self.c["messages"], CONF_DIR / "messages.json")
        self.logos_wid, self.games_lib = {}, []
        self.podcast = podcast.Podcast(CONF_DIR / "podcast.json", log)
        # the box's speaker as an output of this PC (PipeWire): same port as the episodes, which here play through it
        self.speaker = box_speaker.Speaker(self.c.get("port_box", PORT) + 2, log) if SCREEN and not WIN and shutil.which("parec") else None
        self.speaker_t = 0
        self.writes = set()     # for every connected box: send a row
        self.game, self.game_read = None, -9.0
        self.choice = {}           # app -> window chosen by the deck
        self.offers = {}          # token -> (what, data): the box can only ask for what it was shown

        self.app_def = []
        self.loading = False
        self.last_link = 0.0
        self.starts_failed = 0
        self.started_alle = 0.0

    def poke(self):
        """Something changed: do not wait for the next second. Callable from any thread."""
        for f in list(self.wake):
            f()

    def notify(self, title, text):
        """Notification on the PC and alert on the deck."""
        log("alert:", title, "-", text)
        win.notify(title, text) if WIN else run(["notify-send", "-a", "casa-deck", title, text], 5)
        for f in list(self.writes):
            f(f"N\t{clean(title)} · {clean(text)}\n".encode())

    # ---------------------------------------------------------------- casa-hub
    def casa_hub(self):
        """The snapshot of the house sent by the hub, or None: then we do it ourselves."""
        return self.hub.home if self.hub.state == "connected" else None

    def publish(self):
        """The state of this computer, for the hub and the others."""
        # only the music played here: a session taken from another computer is not republished
        audio = {k: self.s.get(k) for k in ("title", "artist", "play", "volume", "mute")}
        audio["player"] = self.player
        if self.remoto:
            audio.update(title="", artist="", play=0, player="")
        elif audio["player"] == "AirPlay" and audio["title"]:
            audio["art"] = self.art_small()
            # for the playback time elsewhere: position, duration and when it was read
            audio.update(pos=self.s.get("pos", -1), duration=self.s.get("duration", 0), read=time.time(), commands=self.s.get("commands", 1), seek=self.s.get("seek", 0))
        v = {**self.machine.state(), "screen": SCREEN, "audio": audio,
             "limits": self.limits.data, "steam_id": games.steam_id() if SCREEN else ""}
        if time.monotonic() - self.ai_sent > 60 or not self.ai_sent:
            self.logs.update()
            v["ai"] = self.logs.rows()
        v["panel"] = self.addresses_own()
        if SCREEN:
            v["mac"] = self.__dict__.setdefault("mac", link.mac_address())
        v["podcast"] = self.podcast.subscriptions() if podcast.DB.exists() else ""   # for the Windows deckd, which has no GNOME Podcasts
        if SCREEN and time.monotonic() - getattr(self, "lib_read", -1e9) > 600:   # the Steam library, for the hub (PC off: Games still there)
            self.lib_read, lib = time.monotonic(), [{k: g[k] for k in ("id", "name", "minutes", "last", "shortcut")} for g in games.library()[:80]]
            if lib and lib != getattr(self, "lib_sent", None):
                v["games"], self.lib_sent = lib, lib
        own = widget.events_json(self.calendar.own)      # this PC's calendars, for the hub to keep (only when they change)
        h = hashlib.sha1(json.dumps(own).encode()).hexdigest()
        if own and (h != getattr(self, "cal_sent", "") or time.monotonic() - getattr(self, "cal_sent_t", -1e9) > 1800):
            v["calendar"] = own
            self.cal_sent_pending = h
        if self.hub.state == "connected":
            self.hub.loop.call_soon_threadsafe(self.hub.send, v)
            if time.monotonic() - getattr(self, "box_aligned", -1e9) > 30:
                self.box_aligned = time.monotonic()
                self.align_box()
            if "ai" in v:
                self.ai_sent = time.monotonic()
            if "calendar" in v:
                self.cal_sent, self.cal_sent_t = self.cal_sent_pending, time.monotonic()
        else:
            self.ai_sent = 0

    def since_un_other(self, act, id_, val):
        """Command from another computer through the hub: only these actions."""
        if act == "pc_fn":              # only what its card has just offered
            return self.function(id_) if self.offers.get(id_, ("",))[0] == "pc" else "Reopen the window and try again"
        if act == "media" and not isinstance(self.players, NoDesktop):
            val = val if id_ == "seek" and str(val).isdigit() else ""
            e = self.podcast.command(id_, val) if self.s.get("player") == "Podcast" and self.podcast.active() else self.players.command(id_, val)   # always this machine's player: never bounced to a third computer
            time.sleep(0.3)
            self.media()
            self.publish()                 # whoever asked sees the new state right away
            return e
        if act not in ("volume", "mute") or not SCREEN:
            return "Action not allowed remotely"
        return self.command(act, id_, val)

    def server(self):
        c = self.casa_hub()
        if not c:
            return super().server()
        self.s.update({k: v for k, v in c["s"].items() if k.startswith("srv_") and k != "srv_name"})
        self.guest, self.extra = c["guest"], c["extra"]

    def lights_collect(self):
        c = self.casa_hub()
        if not c:
            return super().lights_collect()
        self.s.update(lights_ok=c["s"]["lights_ok"], lights_conf=c["s"].get("lights_conf", c["s"]["lights_ok"]), lights_msg=c["s"]["lights_msg"])
        self.lights = c["lights"]

    def command_home(self, act, id_, val):
        if not self.casa_hub():
            return super().command_home(act, id_, val)
        try:
            return self.hub.ask(t="cmd", a=None, act=act, id=id_, val=val)["e"]
        except OSError:
            return "casa-hub is not responding"

    def window_guest(self, resto):
        if self.c["server"].get("token") or not self.casa_hub():
            return super().window_guest(resto)
        e = self.hub.ask(t="window", k=resto)
        return e["v"] if "v" in e else [("DE", e["e"])]

    # ---------------------------------------------------------------- data collection
    def detect_network(self):
        t, r = getattr(self, "network_read", (0, None))
        if r and time.monotonic() - t < 5 and r[2] == self.c["mode_network"]:
            return r[:2]
        ip, via = self.find_network()
        self.network_read = (time.monotonic(), (ip, via, self.c["mode_network"]))
        return ip, via

    def find_network(self):
        srv = self.c["server"]
        ip = srv["tailscale"] if self.c["mode_network"] == "tailscale" else srv["lan"]
        if WIN:
            via = win.route(ip)
        else:
            rc, out = run(["ip", "route", "get", ip], 3)
            via = "Tailscale" if "tailscale" in out else "LAN" if rc == 0 else "Offline"
        self.s["ts"] = self.tailscale()
        return ip, via

    def tailscale(self):
        """1 = connected, 0 = installed but not connected, -1 = not there."""
        if not shutil.which("tailscale"):
            return -1
        rc, out = run(["tailscale", "status", "--json", "--peers=false"], 3)
        try:
            d = json.loads(out)
            return int(d["BackendState"] == "Running" and bool(d["Self"]["Online"]))
        except (ValueError, KeyError, TypeError):
            return 0

    def audio(self):
        if WIN:
            v = self.volume_win.read()
            if v:
                self.s["volume"], self.s["mute"] = v
            self.outputs = self.volume_win.outputs(self.c["outputs_hidden"], self.c["names_outputs"])
            return
        rc, out = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], 3)
        if rc == 0 and "Volume:" in out:
            self.s["volume"] = round(float(out.split()[1]) * 100)
            self.s["mute"] = 1 if "MUTED" in out else 0
        if self.speaker and time.monotonic() - self.speaker_t > 60:
            self.speaker_t = time.monotonic()
            self.speaker.ensure()
        rc, out = run(["pactl", "-f", "json", "list", "sinks"], 4)
        _, pred = run(["pactl", "get-default-sink"], 3)
        if self.speaker:
            self.speaker.update(pred.strip())
        if rc == 0:
            pred = pred.strip()
            outputs = []
            for k in json.loads(out):
                name = k.get("name", "")
                if any(name.startswith(x) for x in self.c["outputs_hidden"]):
                    continue
                kind = ("airplay" if name.startswith("airplay_rx_") else "group" if name.startswith("airplay_mr_")
                        else "tv" if "hdmi" in name else "speakers")
                nice = self.c["names_outputs"].get(name) or name_system(k.get("description", "")) or name
                if kind == "airplay" and nice == name:
                    nice = name.replace("airplay_rx_", "").capitalize()
                if kind == "group" and nice == name:
                    nice = " + ".join(p.capitalize() for p in name.replace("airplay_mr_", "").split("_"))
                outputs.append({"id": name, "name": nice, "kind": kind, "active": int(name == pred)})
            order = {"airplay": 0, "group": 1, "speakers": 2, "tv": 3}
            outputs.sort(key=lambda u: (-u["active"], order[u["kind"]], u["name"]))
            self.outputs = outputs[:16]

    def art_small(self):
        """The cover of what is playing here, small, for the other computers (changes only with the track)."""
        url = (self.art_url or ("",))[0]
        if getattr(self, "art_sent", ("", ""))[0] != url:
            data = images.read_url(url) if images and url else None
            self.art_sent = (url, images.thumbnail_jpeg(data) if data else "")
        return self.art_sent[1]

    def pip_open(self):
        return any(w["pip"] and not w["minimized"] for w in getattr(self, "windows", NoDesktop()).listing or [])

    def name_player(self, name):
        """As the box sees it: AirPlay also says where it plays."""
        return f"AirPlay on {self.name_pc()}" if name == "AirPlay" else name

    def airplay_elsewhere(self, only=None):
        """If nothing plays here: the AirPlay session playing on another computer at home (Raspberry, server).
        only: that computer, chosen by hand on the box; then paused is fine too (to resume it)."""
        mine = self.hub.io["id"] if self.hub.state == "connected" else None
        for d in (self.casa_hub() or {}).get("devices", []):
            au = (d.get("state") or {}).get("audio") or {}
            if only and d["id"] != only:
                continue
            if d["id"] != mine and d.get("alive") and d.get("controllable") and (au.get("play") or only) \
                    and au.get("player") == "AirPlay" and au.get("title"):
                if getattr(self, "remoto_seen", None) != d["id"]:
                    self.remoto_seen = d["id"]
                    log("AirPlay elsewhere:", d["id"], d["name"], d.get("so", ""), "last", d.get("last"), au.get("title"), au.get("play"))
                art = f"data:image/jpeg;base64,{au['art']}" if au.get("art") else ""
                pos = au.get("pos", -1)
                if pos >= 0 and au.get("play"):    # moves on from when the other computer read it
                    pos = min(au.get("duration", 0), pos + int((time.time() - au.get("read", time.time())) * 1000))
                return d["id"], {"bus": "", "name": f"AirPlay on {d['name']}", "plays": int(bool(au.get("play"))), "title": au.get("title", ""),
                                 "artist": au.get("artist", ""), "album": "", "art": art, "url": "", "duration": au.get("duration", 0), "pos": pos,
                                 "mixed": -1, "repeat": -1, "forward": 1, "back": 1, "commands": au.get("commands", 1), "seek": au.get("seek", 0)}
        return None, None

    def players_home(self):
        """For the box's list: the players here and the AirPlay sessions playing on the other computers."""
        att = f"pc:{self.remoto}" if self.remoto else f"loc:{self.players.chosen}" if not isinstance(self.players, NoDesktop) else ""
        t = [] if isinstance(self.players, NoDesktop) else \
            [{"k": f"loc:{x['bus']}", "name": self.name_player(x["name"]), "title": x["title"], "artist": x["artist"], "plays": x["plays"]}
             for x in self.players.listing()]
        mine = self.hub.io["id"] if self.hub.state == "connected" else None
        for d in (self.casa_hub() or {}).get("devices", []):
            au = (d.get("state") or {}).get("audio") or {}
            if d["id"] != mine and d.get("alive") and d.get("controllable") and au.get("player") == "AirPlay" and au.get("title") \
                    and (au.get("play") or f"pc:{d['id']}" == att):
                t.append({"k": f"pc:{d['id']}", "name": f"AirPlay on {d['name']}", "title": au.get("title", ""),
                          "artist": au.get("artist", ""), "plays": int(bool(au.get("play")))})
        seen, unique = set(), []
        for x in t:   # the same video from two sides (the browser and Plasma's integration): only one
            key = x["title"][:40]   # the two titles of the same video differ at the end (" - YouTube", the channel name)
            if key not in seen or x["k"] == att:
                seen.add(key)
                unique.append(x)
        for x in unique:
            x["chosen"] = int(x["k"] == att)
        return unique[:8]

    def media(self):
        locale = not isinstance(self.players, NoDesktop)
        if locale and self.players.detach_stopped(self.c.get("airplay_s", 900)):
            log("AirPlay session stopped for too long: detached")
        sc = self.player_chosen
        if locale:
            self.players.force = sc[4:] if sc.startswith("loc:") else None
        a = self.players.current() if locale else None
        pod = self.podcast.state() if locale or self.on_box() else None      # the episode in progress is a player like the others
        if pod and (pod["plays"] or not (a and a["plays"])):
            a = pod
        self.remoto = None
        if sc.startswith("pc:"):   # chosen by hand on the box: that one, as long as it is there
            other, r = self.airplay_elsewhere(sc[3:])
            if r:
                self.remoto, a = other, r
            else:
                self.player_chosen = ""
        elif sc.startswith("loc:") and not (a and a["bus"] == sc[4:]):
            self.player_chosen = ""
        # the manual choice holds while it plays: if it is paused and something plays elsewhere, back to the automatic choice
        now = time.monotonic()
        if a and a["plays"]:
            self.chosen_plays = now
        if self.player_chosen and not (a and a["plays"]) and now - getattr(self, "chosen_plays", 0) > 20:
            here = locale and any(x["plays"] for x in self.players.listing())
            if here or self.airplay_elsewhere()[1]:
                self.player_chosen = ""
                return self.media()
        # without a manual choice: if here is silent or paused, an AirPlay session playing elsewhere wins
        if not self.remoto and not self.player_chosen and not (a and a["plays"]):
            other, r = self.airplay_elsewhere()
            if r:
                self.remoto, a = other, r
        at = getattr(self, "remoto_expected", None)   # command just sent to another computer: its state is on the way
        if self.remoto and a and at and at[0] == self.remoto and time.monotonic() < at[2]:
            if a["plays"] == at[1]:
                self.remoto_expected = None
            else:
                a["plays"] = at[1]
        if a:
            self.player = "" if self.remoto else a["name"]
            self.s.update(commands=a.get("commands", 1), play=a["plays"], title=a["title"], artist=a["artist"], album=a["album"],
                          player=a["name"] if self.remoto else self.name_player(a["name"]),
                          pos=a["pos"], duration=a["duration"], mixed=a["mixed"], repeat=a["repeat"],
                          forward=a["forward"], back=a["back"], seek=a.get("seek", 0),
                          video=int(a["url"].startswith("http")))
        else:
            self.player = ""
            self.s.update(commands=1, play=0, title="", artist="", album="", player="", pos=-1, duration=0, mixed=-1, repeat=-1,
                          forward=0, back=0, seek=0, video=0)
        # if nothing plays but a game is on, the Home panel and the background belong to the game
        if SCREEN and time.monotonic() - self.game_read > 5:
            self.game, self.game_read = ((self.gta.game() if self.gta else None) or win.game_steam()) if WIN else functions.game_in_progress(), time.monotonic()
            # the game panel: the metrics and the tile's summary line (Linux and Windows)
            self.game_metrics = performance.metrics(self.machine, self.fps_game()) if self.game else None
            self.s["game_perf"] = performance.summary(self.game_metrics) if self.game_metrics else ""
        g = self.game or {}
        self.s["game_logo"] = self.logo_game(g.get("logo", ""), (316, 130), "g")      # in the player: before the game's buttons
        self.s["game_logo_p"] = self.logo_game(g.get("logo", ""), (290, 64), "j")     # in the game card
        self.s.update(game=g.get("name", ""), game_id=g.get("id", ""), game_since=g.get("since", 0), game_min=g.get("minutes", 0),
                      game_friends=steam.listing((self.casa_hub() or {}).get("friends", {}).get(g.get("id"), [])))
        self.update_background()
        if a or g:
            self.cover(a["art"] if a else g.get("image", ""), not a, a["url"] if a else "")
        else:
            self.cover("")
        # the spectrum is of this machine's audio output: for another computer's session it would be other music
        self.spectrum.active(bool(a and a["plays"] and not self.remoto and any(self.box_screen.values())))

    def cover(self, url, game=False, page=""):
        """Prepares art, background and accent when the track's image changes."""
        if (url, page) == self.art_url or images is None:
            return
        self.art_url = (url, page)
        self.art = {"art": "", "background": "", "glass": "", "accent": 0}
        data = images.thumbnail_youtube(page) or (images.read_url(url) if url else None)
        if not data:
            return
        try:
            art, sf, acc, glasses = images.cover(data, game)
        except Exception as e:
            log("cover:", e)
            return
        k = images.key("", data)
        keep = self.fixed["chiavi"] if self.fixed else set()
        for old in [x for x in self.img if x[0] in "hsvtqpo" and x not in keep]:   # nothing of the previous track is needed anymore
            del self.img[old]
        self.img["h" + k], self.img["s" + k] = art, sf
        for n, v in glasses.items():
            self.img[n + k] = v
        self.art = {"art": "h" + k, "background": "s" + k, "glass": k, "accent": acc}

    def put_img(self, k, im):
        if k not in self.img:
            # at most 120 MB of ready images (the service has 350 usually and 500 at most): the oldest go,
            # except cover and background of what is playing ("h", "s")
            tot = sum(len(v[3]) for v in self.img.values())
            for old in [x for x in self.img if x[0] not in "hs"]:
                if tot < 120 << 20:
                    break
                tot -= len(self.img.pop(old)[3])
            self.img[k] = (im.width, im.height, "A", images.bgra(im))

    def monitor(self):
        """All the monitors (deckd/screens.py); bright_monitor and monitor_ok stay for older boxes."""
        self.monitors = screens.listing()
        self.s["monitor_ok"] = int(bool(self.monitors))
        if self.monitors:
            self.s["monitor_brightness"] = self.monitors[0]["bright"]

    def app_pinned(self):
        """The apps pinned in noctalia's dock, or in Plasma's or Windows' taskbar."""
        if WIN:
            return win.app_pinned()
        names = []
        try:
            d = json.loads((Path.home() / ".config/noctalia/settings.json").read_text())
            names = d.get("dock", {}).get("pinnedApps") or d.get("appLauncher", {}).get("pinnedApps") or []
        except Exception:
            pass
        if not names:
            try:
                for row in (Path.home() / ".config/plasma-org.kde.plasma.desktop-appletsrc").read_text().splitlines():
                    if row.startswith("launchers="):
                        names = [x.split(":", 1)[1].rsplit("/", 1)[-1] for x in row[10:].split(",") if ":" in x
                                and not x.startswith("preferred:")]
                        break
            except Exception:
                pass
        app, seen = [], set()
        for n in names:
            p = images.find_desktop(n)
            d = images.read_desktop(p) if p else None
            if not d or d["id"] in seen:
                continue
            seen.add(d["id"])
            app.append(d)
        return app

    def app_state(self):
        if not self.app_def or time.time() - getattr(self, "app_read", 0) > 300:
            # the apps chosen from the box (.desktop ids); "auto": those pinned in noctalia's or Plasma's dock
            defs = self.app_pinned() if self.c["app"] == "auto" else [x for x in map(self.app_since_id, self.c["app"]) if x]
            defs += self.c.get("app_extra", [])
            for d in defs:
                self.app_logo(d)
            self.app_def, self.app_read = defs[:24], time.time()
        # open = it has a window (even minimized): a background process (Bazaar, services) does not count
        app = []
        for a in self.app_def:
            w = self.windows.di(a)
            app.append({"id": a["id"], "name": a["name"], "logo": a.get("logo", ""), "active": 2 if any(x["active"] for x in w) else int(bool(w)), "pinned": 1})
        # and the open ones that are not in the list: they show in "Running"
        for w in self.windows.listing:
            k = w["app"] or w["class"]
            if not k or w["pip"] or any(x["id"].lower() in (w["app"].lower(), w["class"].lower()) for x in app):
                continue
            a = self.app_since_id(k)
            if not a or any(x["id"] == a["id"] for x in app):
                continue
            self.app_logo(a)
            app.append({"id": a["id"], "name": a["name"], "logo": a["logo"], "active": 2 if w["active"] else 1, "pinned": 0})
        if any(w["pip"] for w in self.windows.listing) and video.capture_present():
            app.insert(0, {"id": "pip", "name": "Picture-in-picture video", "logo": self.logo_pip(), "active": 0})
        if WIN and self.gta:
            app.insert(0, {"id": "gta", "name": gta.NAME, "logo": "", "active": 2 if self.gta.process() else 0})
        self.app = app

    def app_since_id(self, x):
        """An app from its .desktop (id or configuration entry); cached: the windows ask for it every 3 seconds."""
        if isinstance(x, dict):
            return x
        if WIN:
            return win.app_since_id(x)
        c = self.__dict__.setdefault("desktop_cache", {})
        if x not in c:
            p = images.find_desktop(x) if images else None
            c[x] = images.read_desktop(p) if p else None
        return dict(c[x]) if c[x] else None

    def app_note(self, id_):
        """An app in the box's list, or an installed one (those open but not listed, those of the widgets)."""
        return next((x for x in self.app_def if x["id"] == id_), None) or self.app_since_id(id_)

    def app_logo(self, d):
        d.setdefault("logo", "")
        if WIN and d.get("appid") and not d["logo"]:
            png = win.app_icon(d)
            if png:
                try:
                    k = "a" + images.key("", png)
                    self.put_img(k, images.logo(png, 56))
                    d["logo"] = k
                except Exception:
                    pass
        elif d.get("icon") and not d["logo"]:
            png = images.png_icon(d["icon"])
            if png:
                try:
                    k = "a" + images.key("", png)
                    self.put_img(k, images.logo(png, 56))
                    d["logo"] = k
                except Exception:
                    pass

    def app_installed(self):
        """The apps with a .desktop to show (not NoDisplay), by name: to add them from the box."""
        if WIN:
            return win.app_installed()
        seen, out = set(), []
        for c in images.FOLDERS_DESKTOP if images else []:
            for p in sorted(c.glob("*.desktop")):
                if p.stem in seen:
                    continue
                try:
                    t = p.read_text(errors="replace")
                except OSError:
                    continue
                if re.search(r"^(NoDisplay|Hidden)\s*=\s*true", t, re.M | re.I) or "[Desktop Entry]" not in t:
                    continue
                d = images.read_desktop(p)
                if d:
                    seen.add(p.stem)
                    out.append(d)
        return sorted(out, key=lambda d: d["name"].lower())

    def logo_pip(self):
        if "apip" not in self.img:
            png = images.png_icon("video-x-generic")
            if not png:
                return ""
            self.put_img("apip", images.logo(png, 56))
        return "apip"

    def watch(self, wid):
        """Opens a window's video on the deck."""
        for f in list(self.writes):
            f(f"W\t{wid}\n".encode())

    # ---------------------------------------------------------------- commands from the box
    def env(self):
        env = dict(os.environ)
        if WIN:
            return env
        _, out = run(["systemctl", "--user", "show-environment"], 3)
        for row in out.splitlines():
            if "=" in row:
                k, v = row.split("=", 1)
                env[k] = v
        return env

    def entries_app_web(self):
        """The web apps for the box's Apps page ("web:<id>"); with "process", only while that program runs."""
        entries = []
        for a in self.app_web.listing():
            if a.get("process") and not functions_process(a["process"]):
                continue
            entries.append({"id": "web:" + a["id"], "name": a.get("name") or a["id"], "logo": "", "active": 1})
        return entries

    def command(self, act, id_, val):
        """Runs a command from the box. Returns None, or the text to show if it did not work."""
        if act == "app_touch":                  # 30 a second while dragging: no log, straight to the browser
            return self.app_web.touch(id_, val)
        if act == "window_touch":             # touches on the window watched full screen ("Watch on the deck")
            return self.touch_window(id_, val)
        log("command", act, id_, val)
        if act in ("volume", "mute") and self.on_box():     # the episode plays on the box: its volume, in software
            self.c["box_volume"] = max(0, min(100, int(val))) if act == "volume" else 0
            save_config(self.c)
        elif WIN and act in ("volume", "mute"):
            try:
                self.volume_win.set_to(val) if act == "volume" else self.volume_win.mute()
            except Exception as e:
                return f"Volume not reachable ({e.__class__.__name__})"
        elif act == "volume":
            run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{max(0, min(100, int(val))) / 100:.2f}"])
        elif act == "mute":
            run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
        elif act == "media" and id_ in ("play_pause", "previous", "next", "precedente", "successivo", "mixed", "repeat", "seek"):
            if id_ == "seek" and not str(val).isdigit():
                return "Bad position"
            if self.remoto:   # the session is on another computer: it takes care of it, through the hub
                e = self.hub.ask(t="cmd", a=self.remoto, act="media", id=id_, val=val if id_ == "seek" else "").get("e")
                if not e:   # commanded from here: it stays in the panel even when paused
                    self.player_chosen, self.chosen_plays = f"pc:{self.remoto}", time.monotonic()
                if not e and id_ == "play_pause":   # until its state comes back from the hub
                    self.remoto_expected = (self.remoto, int(not self.s.get("play")), time.monotonic() + 8)
                return e
            if self.s.get("player") == "Podcast" and self.podcast.active():
                return self.podcast.command(id_, val)
            return self.players.command(id_, val)
        elif act == "podcast_play":
            self.podcast.box_port = self.podcast_port()
            self.podcast.plays(id_)
        elif act == "podcast_where":           # PC with a desktop: the episodes on the PC (mpv) or on the box's speaker
            self.c["podcast_box"] = not self.c.get("podcast_box", False)
            save_config(self.c)
        elif act == "podcast_stop":
            self.podcast.stop()
        elif act == "player" and any(x["k"] == id_ for x in self.players_home()):
            self.player_chosen, self.chosen_plays = id_, time.monotonic()   # 20 s to get it started before it expires
        elif WIN and act == "output" and any(u["id"] == id_ for u in self.outputs):
            self.volume_win.choose(id_)
        elif act == "output" and any(u["id"] == id_ for u in self.outputs):
            run(["pactl", "set-default-sink", id_])
            _, out = run(["pactl", "list", "short", "sink-inputs"])
            for row in out.splitlines():
                run(["pactl", "move-sink-input", row.split()[0], id_])
        elif act == "monitor_brightness":         # id: one monitor; empty: all together
            ok = 0
            for m in getattr(self, "monitors", []):
                if id_ in ("", m["id"]):
                    try:
                        screens.set_to(m["id"], val)
                        m["bright"], ok = int(val), ok + 1
                    except Exception as e:
                        log("monitor", m["id"], e)
            if not ok:
                return "The monitor is not responding"
            self.s["monitor_brightness"] = int(val)
        elif act in ("box_brightness", "shutdown", "mode_network", "lang", "home_layout", "pause_s", "dock", "background_si", "clock", "airplay_s", "glass_mode"):
            if act == "clock" and val in ("center", "bottom"):
                self.c["clock"] = val
            elif act == "background_si" and val in ("0", "1"):
                self.c["background_si"] = val == "1"
                self.art_url = None
            elif act == "glass_mode" and val in ("everywhere", "ovunque", "dock", "no"):
                self.c["glass_mode"] = val
            elif act == "airplay_s" and val in ("300", "900", "1800", "0"):
                self.c["airplay_s"] = int(val)
            elif act == "pause_s" and val in ("60", "300", "900", "0"):
                self.c["pause_s"] = int(val)
            elif act == "dock" and id_ in ("audio", "lights", "server", "pc", "app", "ai", "screens"):
                n = [x for x in self.c.get("dock_hidden", []) if x != id_]
                self.c["dock_hidden"] = n + ([id_] if val == "0" else [])
            elif act == "lang" and val in ("it", "en"):
                self.c["lang"] = val
            elif act == "home_layout" and val in ("row", "2x3", "2x4"):
                self.c["home_layout"] = val
            elif act == "mode_network" and val in ("auto", "lan", "tailscale"):
                self.c["mode_network"] = val
            elif act == "box_brightness":
                self.c["box_brightness"] = max(5, min(100, int(val)))
            elif act == "shutdown":
                self.c["shutdown_s"] = max(0, int(val))
            save_config(self.c)
            if act != "mode_network":
                self.align_box(True)
        elif act.startswith("guest_") or act in ("light", "light_brightness", "lights_all"):
            return self.command_home(act, id_, val)
        elif act == "name_output":      # the name of an audio output, chosen from the box; empty = the system's
            if not re.fullmatch(r"[^\t\n|]{0,40}", val):
                return "Invalid name"
            if val.strip():
                self.c["names_outputs"][id_] = val.strip()
            else:
                self.c["names_outputs"].pop(id_, None)
            save_config(self.c)
        elif act == "pc_wake":
            try:
                return self.hub.ask(t="wake", id=id_).get("e")
            except OSError as e:
                return str(e)
        elif act == "cal":              # the calendar's month view: "YYYY-MM" (another month) or "YYYY-MM-DD" (a day)
            m = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", id_)
            if not m or not 1 <= int(m.group(2)) <= 12:
                return "Invalid date"
            y, mo = int(m.group(1)), int(m.group(2))
            today = time.localtime()
            self.cal_view = (y, mo, int(m.group(3)) if m.group(3) else (today.tm_mday if (y, mo) == (today.tm_year, today.tm_mon) else 1))
        elif act == "home":             # a Home tile: which one (0-23) and what it shows; "" = empty (the box shows +)
            if not id_.isdigit() or int(id_) >= HOME_MAX or not re.fullmatch(r"[^\s|]{0,90}", val):
                return "Invalid tile"
            l, i = list(self.c["home"]), int(id_)
            l += [""] * (i + 1 - len(l))
            l[i] = val
            while l and not l[-1]:
                l.pop()
            self.c["home"] = l
            save_config(self.c)
            self.align_box(True)
        elif act == "pip" and not WIN:
            w = next((x for x in self.windows.listing if x["pip"]), None)
            if val == "close":
                return self.windows.act(w["id"], "close") if w else None
            b = self.windows.del_video(self.s["title"])
            return None if w else self.windows.open_pip(b, video.program("casa-pip"), self.env()) if b else "The video tab is not in front"
        elif WIN and self.gta and act == "game" and not self.game:
            return self.gta.act("start") if val != "close" else None
        elif WIN and self.gta and act == "game" and val == "close" and self.game["name"] == gta.NAME:
            return self.gta.act("close")
        elif WIN and self.gta and act in ("app_start", "app_close") and id_ == "gta":
            return self.gta.act("start" if act == "app_start" else "close") if (act == "app_close") == bool(self.game) else None
        elif act in ("app_remove", "app_put"):     # the box chooses the list of apps
            if self.c["app"] == "auto":
                self.c["app"] = [a["id"] for a in self.app_def if not a.get("web")]
            l = [x if isinstance(x, str) else x.get("id", "") for x in self.c["app"]]
            l = [x for x in l if x != id_]
            if act == "app_put":
                if not self.app_since_id(id_):
                    return "App not found"
                l.append(id_)
            self.c["app"] = l[:24]
            save_config(self.c)
            self.app_def = []                     # re-read at the next round
        elif act == "game_close":       # the game page's button always sends "1"
            return self.command("game", id_, "close")
        elif act == "game" and self.game:
            w = [x for x in self.windows.listing if x["class"] == f"steam_app_{self.game['id']}" or x["title"].strip() == self.game["name"]
                 or (win if WIN else functions).descends(x["pid"], self.game["pid"])]
            if not w:
                return "The game has no window yet"
            return self.windows.act(w[0]["id"], "close" if val == "close" else "active")
        elif act == "voice":
            return self.voice.command(id_, val)
        elif act == "pc_fn":
            a, _, k = id_.partition(":")
            return self.function(k) if a == self.hub.io["id"] else self.hub.ask(t="cmd", a=a, act="pc_fn", id=k, val="1").get("e")
        elif act == "app_fn":
            return self.function(id_, val)
        elif act == "game_start" and id_.isdigit():   # from the Games page: Steam starts it (shortcuts have a 64-bit id)
            g = next((x for x in self.games_lib if x["id"] == id_), None)
            if not g:
                return "Game not found"
            uri = f"steam://rungameid/{(int(id_) << 32) | 0x02000000 if g['shortcut'] else id_}"
            if WIN:
                os.startfile(uri)
            else:
                subprocess.Popen(["steam", "-silent", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        elif act == "app_start" and id_ == "pip":
            w = next((x for x in self.windows.listing if x["pip"]), None)
            if w and w["minimized"]:
                self.windows.act(w["id"], "show")
                time.sleep(0.4)
                self.poke()
            for f in list(self.writes) if w else []:
                f(b"WP\n")
            return None if w else "The picture-in-picture video was closed"
        elif act in ("app_start", "app_close"):
            a = self.app_note(id_)
            if a:
                if act == "app_start":
                    cmd = a.get("start") or ["gtk-launch", Path(a["desktop"]).name]
                    return self.launch(a["name"], cmd)
                else:
                    w = self.windows.di(a)
                    if w and not a.get("close"):       # like the window's X: the app may ask to save
                        for x in w:
                            self.windows.act(x["id"], "close")
                    elif WIN:
                        win.app_close(a)
                    else:
                        run(a.get("close") or ["pkill", "-TERM", "-x", a.get("process", a["id"])[:15]])

    def download_img(self, k, url, work):
        """Image key, "" until it is ready: another thread downloads it, the state does not wait for the network."""
        if k in self.img:
            return k
        if url and k not in self.downloading:
            self.downloading.add(k)

            def download():
                data = images.read_url(url)
                try:
                    if data:
                        self.put_img(k, work(data))
                        self.downloading.discard(k)
                        self.poke()
                except Exception as e:
                    log("image:", url, e)
            threading.Thread(target=download, daemon=True).start()
        return ""

    def face(self, url, side):
        if not images:          # without Pillow no images
            return ""
        if not url.startswith("https://cdn.discordapp.com/"):
            return ""
        return self.download_img(f"f{side}" + images.key("", url.encode()), url, lambda d: images.rounded(d, side))   # "f": not "v", which is the glass (the box keeps only two)

    def logo(self, url):
        if not images:          # without Pillow no images
            return ""
        return self.download_img("l" + images.key("", url.encode()), url, lambda d: images.logo(d, 28)) if url.startswith("https://") else ""

    def brand(self, state, side=40):
        """A computer's distro logo, from its state."""
        if not images:          # without Pillow no images
            return ""
        name = state.get("logo") or pc.logo_since(state.get("so"))
        if not re.fullmatch(r"[a-z0-9-]{2,40}", name or ""):
            return ""
        url = f"https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/{name}.png"
        return self.download_img(f"l{side}" + images.key("", url.encode()), url, lambda d: images.brand(d, side))

    # ---------------------------------------------------------------- detail windows
    def fps_game(self):
        """The game's frames per second, if something provides them (0 otherwise): the leonidual mod for GTA, MangoHud on Linux."""
        if WIN:
            return int((self.gta.j or {}).get("fps") or 0) if self.gta and self.gta.connected() else 0
        return performance.fps_mangohud()

    # ---------------------------------------------------------------- Home widgets (deckd/widget.py)
    def widget_update(self):
        """The calendar every 5 minutes, the weather every 15."""
        hub = self.casa_hub() or {}           # the hub: the places chosen on its page, and iCloud and Google already read
        if time.time() - getattr(self, "weather_t", 0) > 880 or hub.get("weather", self.c["weather"]) != getattr(self, "weather_places", None):
            self.weather_places = hub.get("weather", self.c["weather"])
            self.weather.update(self.weather_places)
            self.weather_t = time.time()
        sources = [(x["name"], x["url"]) for x in self.c["calendars"]]
        if SCREEN and not WIN:
            try:
                ev = widget.evolution_calendars(self.c.get("calendars_hidden", []))
                sources += [(c["name"], c["ics"]) for c in ev] + [(n, p) for n, p in widget.sources_kde() if p.startswith(("http", "webcal"))
                                                                and not any(c["url"] and widget.KdeMirror._norm(c["url"]) == widget.KdeMirror._norm(p) for c in ev)]
                self.kde_mirror.update(ev)
                self.calendar.colors.update({c["name"]: c["color"] for c in ev if c["color"]})
            except Exception as e:             # no evolution-data-server: KDE's own files, as before
                log("GNOME calendars:", e)
                sources += widget.sources_kde()
        self.calendar.update(sources, hub.get("events", []))

    def logo_game(self, path, side, pre):
        """The game's Steam logo (the title lettering), already at the size the box shows it (side: max width and
        height): the box does not resize. pre tells the sizes apart (player, card)."""
        if not path or not images:
            return ""
        try:
            key = pre + images.key("", Path(path).read_bytes())
            if key not in self.img:
                from PIL import Image
                im = Image.open(path).convert("RGBA")
                im = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))
                im.thumbnail(side, Image.LANCZOS)
                self.put_img(key, im)
            return key
        except Exception as e:
            log("game logo:", e)
            return ""

    def app_messages(self, k):
        """The app of a messages widget: on Linux its .desktop, on Windows the Start menu program with one of its names ("search")."""
        c = self.c["messages"][k]
        if WIN:
            return next((dict(a) for a in win.app_installed() if any(x.lower() in a["name"].lower() for x in c.get("search", []))), None)
        p = images.find_desktop(c.get("desktop", "")) if images else None
        return images.read_desktop(p) if p else None

    def logo_wid(self, k):
        """The messaging app's real logo (from its .desktop), like the dock's apps. "" if missing."""
        if k in self.logos_wid and self.logos_wid[k] in self.img:
            return self.logos_wid[k]
        self.logos_wid[k] = ""
        try:
            d = self.app_messages(k)
            png = win.app_icon(d) if WIN and d else images.png_icon(d["icon"]) if d and d.get("icon") else None
            if png:
                self.logos_wid[k] = "a" + images.key("", png)
                self.put_img(self.logos_wid[k], images.logo(png, 40))
        except Exception as e:
            log("widget logo", k, e)
        return self.logos_wid[k]

    def widget_rows(self):
        """(id, icon, value, name, below, color, logo) for the box's X rows."""
        r = [(k, *self.weather.row(n), "") for k, n in self.weather.ids().items()]
        r.append(("calendar", *self.calendar.row(), ""))
        present = [f"{a['id']} {a['name']}" for a in self.app]
        r += [(k, *self.messages.row(k), self.logo_wid(k)) for k in self.messages.ids(present)]
        return r

    def window_widget(self, key, resto):
        if resto.startswith("weather-") and resto in self.weather.ids():
            return self.weather.window(key, self.weather.ids()[resto])
        if resto == "calendar":
            return self.calendar.window(key, getattr(self, "cal_view", None))
        if resto in self.c["messages"]:
            r = self.messages.window(key, resto)
            r[0] = (*r[0], self.logo_wid(resto))
            p = self.app_messages(resto)
            if p:
                r.append(("DB", "app_start", p["id"], f"Open {self.c['messages'][resto]['name']}", self.logo_wid(resto) or "apps", self.c["messages"][resto].get("color", "60a5fa"), 1, "", ""))
            return r
        return [("DE", "Widget not available")]

    # ---------------------------------------------------------------- Games page (deckd/games.py)
    def poster(self, g):
        """Steam's vertical cover at 132x198, already sized for the box's grid. If missing: the wide image
        blurred and darkened with the logo in the middle. "" if there is nothing."""
        if not images or not (g["poster"] or (g["logo"] and g["wide"])):
            return ""
        try:
            sources = [g["poster"]] if g["poster"] else [g["wide"], g["logo"]]
            k = "k" + src_key(sources)
            if k not in self.img:
                from PIL import Image, ImageOps, ImageFilter, ImageEnhance
                if g["poster"]:
                    im = ImageOps.fit(src_image(g["poster"]).convert("RGBA"), (132, 198), Image.LANCZOS)
                else:
                    im = ImageOps.fit(src_image(g["wide"]).convert("RGBA"), (132, 198), Image.LANCZOS, centering=(1, 0.5))
                    im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(4))).enhance(0.55)
                    lg = src_image(g["logo"]).convert("RGBA")
                    lg = lg.crop(lg.getchannel("A").getbbox() or (0, 0, *lg.size))
                    lg.thumbnail((116, 120), Image.LANCZOS)
                    im.alpha_composite(lg, ((132 - lg.width) // 2, (198 - lg.height) // 2))
                self.put_img(k, im)
            return k
        except Exception as e:
            log("game cover:", e)
            return ""

    def window_games(self, key, resto):
        if time.monotonic() - getattr(self, "games_read", -1e9) > 60:
            self.games_lib, self.games_read = games.library() or games.from_hub((self.casa_hub() or {}).get("games", [])), time.monotonic()
        runs = (self.game or {}).get("id")
        if key == "games:":
            lib = self.games_lib[:30]          # images cost memory on the box: the 30 played last
            self.img_win = [self.poster(g) for g in lib]
            r = [("DET", key, "Games", "", "", f"{len(self.games_lib)} games", "94a3b8")]
            for g, k in zip(lib, self.img_win):
                below = "In game" if g["id"] == runs else f"{games.hours(g['minutes'])} · {games.when(g['last'])}" if g["minutes"] else "Never played"
                r.append(("DP", "open", f"game_lib:{g['id']}", k, g["name"], below))
            return r
        g = next((x for x in self.games_lib if x["id"] == resto), None)
        if not g:
            return [("DE", "Game not found")]
        band = self.band_game(g)
        self.img_win = [band]
        in_progress = g["id"] == runs
        r = [("DET", key, g["name"], "", "", "In game" if in_progress else f"Last played {games.when(g['last'])}",
              "34d399" if in_progress else "94a3b8")]
        if band:
            r.append(("DW", band))
        r += [("DK", "sports_esports", "Hours played", games.hours(g["minutes"])), ("DK", "event", "Last session", games.when(g["last"]))]
        friends = (self.casa_hub() or {}).get("friends", {}).get(g["id"], [])
        r.append(("DK", "chat", "Friends in game", steam.listing(friends) if friends else "nobody"))
        if not g["shortcut"]:
            ob = self.achievements(g["id"])
            if ob:
                finished = [x for x in ob if x.get("achieved")]
                r.append(("DK", "check_circle", "Achievements", f"{len(finished)} of {len(ob)}"))
                finished.sort(key=lambda x: -x.get("unlocktime", 0))
                if finished:
                    r.append(("DS", "Latest achievements"))
                    r += [("DR", x.get("name") or x.get("apiname", ""), games.when(x.get("unlocktime"))) for x in finished[:6]]
            c = self.__dict__.setdefault("news_cache", {})
            if g["id"] not in c or time.time() - c[g["id"]][0] > 600:     # the page is re-read every 3 s
                try:
                    c[g["id"]] = (time.time(), games.news(g["id"]))
                except Exception:
                    c[g["id"]] = (time.time(), [])
            nz = c[g["id"]][1]
            if nz:
                r.append(("DS", "News"))
                r += [("DR", time.strftime("%d/%m/%Y", time.localtime(t)), title) for t, title in nz]
        if in_progress:
            r += [("DB", "game", g["id"], "Go to game", "sports_esports", "60a5fa", 1, "", ""),
                  ("DB", "game_close", g["id"], "Close", "close", "f87171", 1, f"Close {g['name']}?", "Unsaved data will be lost.")]
        else:
            r.append(("DB", "game_start", g["id"], "Play", "play_arrow", "34d399", 1, "", ""))
        return r

    def band_game(self, g):
        """The detail header: the wide image (kept to the right, where the characters are) faded on the left,
        with the big logo over it; 852x220, already sized. "" if the image is missing."""
        if not images or not g["wide"]:
            return ""
        try:
            sources = [g["wide"]] + ([g["logo"]] if g["logo"] else [])
            k = "b" + src_key(sources)
            if k not in self.img:
                import numpy as np
                from PIL import Image, ImageOps
                im = ImageOps.fit(src_image(g["wide"]).convert("RGBA"), (852, 220), Image.LANCZOS, centering=(1, 0.4))
                a = np.asarray(im).astype(np.float32)
                a[..., :3] *= np.interp(np.arange(852), [0, 380, 852], [0.25, 0.75, 1])[None, :, None]   # dark on the left: the logo goes there
                im = Image.fromarray(a.astype(np.uint8), "RGBA")
                if g["logo"]:
                    lg = src_image(g["logo"]).convert("RGBA")
                    lg = lg.crop(lg.getchannel("A").getbbox() or (0, 0, *lg.size))
                    lg.thumbnail((340, 170), Image.LANCZOS)
                    im.alpha_composite(lg, (28, (220 - lg.height) // 2))
                self.put_img(k, im)
            return k
        except Exception as e:
            log("game band:", e)
            return ""

    def img_url(self, url, side, pre):
        """An image from an address (a podcast cover), square and already sized; cached by address."""
        if not url or not images:
            return ""
        k = pre + hashlib.sha1(f"{url}{side}".encode()).hexdigest()[:12]
        if k not in self.img:
            try:
                from PIL import Image, ImageOps
                import io
                f = (DATA / "img" if WIN else Path.home() / ".cache/casa-deck/img") / (k + ".png")      # survives restarts: nothing to download again
                if f.exists():
                    self.put_img(k, Image.open(f).convert("RGBA"))
                    return k
                data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "casa-deck"}), timeout=10).read()
                im = ImageOps.fit(Image.open(io.BytesIO(data)).convert("RGBA"), (side, side), Image.LANCZOS)
                f.parent.mkdir(parents=True, exist_ok=True)
                im.save(f)
                self.put_img(k, im)
            except Exception as e:
                log("image:", e)
                return ""
        return k

    def podcast_port(self):
        """The port the box plays episodes from (BoxStream), 0 = here with mpv: on the box where there is no desktop or mpv,
        and on the PC when chosen."""
        port = self.c.get("port_box", PORT) + 2
        if WIN:                    # no virtual output on Windows: the episodes go to the box only when chosen
            return port if self.c.get("podcast_box", False) else 0
        # Linux with a desktop: mpv, and the box through the "Deck speaker" output (box_speaker.py)
        return 0 if not isinstance(self.players, NoDesktop) and shutil.which("mpv") else port

    def on_box(self):
        return isinstance(self.podcast.proc, podcast.BoxStream) and self.podcast.active()

    def window_podcast(self, key, resto):
        """podcast: the subscriptions (and what is playing, and the episodes started); pod:<id>: a podcast's episodes."""
        if not podcast.DB.exists():              # Windows: the subscriptions published by the Linux deckd, kept by the hub
            self.podcast.external = next((x["state"]["podcast"] for x in (self.casa_hub() or {}).get("devices", [])
                                         if isinstance(x.get("state", {}).get("podcast"), list)), [])
        show = self.podcast.subscriptions()
        duration = lambda s: f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min"
        if key == "podcast:":
            r = [("DET", key, "Podcast", "", "", f"{len(show)} podcast", "94a3b8")]
            now = self.podcast.now if self.podcast.active() else None
            if now:
                r += [("DS", "Listening"), ("DL", "podcast_stop", "", now["title"], now["show"], "close")]
            if WIN:
                box = self.c.get("podcast_box", False)
                r += [("DS", "Play on"), ("DL", "podcast_where", "", "Deck speaker" if box else "This computer",
                                           "next episode" if now else "", "speaker" if box else "computer")]
            started = [p for s in show for p in self.podcast.episodes(s) if p["url"] in self.podcast.points and (not now or p["url"] != now["url"])]
            if started:
                r.append(("DS", "Continue"))
                r += [("DL", "podcast_play", p["k"], p["title"], f"{p['show']} · {duration(max(0, p['duration'] - self.podcast.points[p['url']]))} left",
                       "replay") for p in started[:5]]
            r.append(("DS", "Subscriptions"))
            self.img_win = [self.img_url(s["image"], 132, "n") for s in show]
            for s, k in zip(show, self.img_win):
                l = self.podcast.episodes(s)
                r.append(("DP", "open", f"pod:{s['id']}", k, s["title"], f"last {games.when(l[0]['data'])}" if l else ""))
            return r
        s = next((x for x in show if x["id"] == resto), None)
        if not s:
            return [("DE", "Podcast not found")]
        self.img_win = [self.img_url(s["image"], 64, "n")]
        r = [("DET", key, s["title"], "", "", "", "94a3b8", self.img_win[0]), ("DS", "Episodes")]
        for p in self.podcast.episodes(s):
            done = self.podcast.points.get(p["url"])
            below = " · ".join(x for x in (time.strftime("%d/%m/%Y", time.localtime(p["data"])) if p["data"] else "",
                                            duration(p["duration"]) if p["duration"] else "",
                                            f"to continue, {duration(max(0, p['duration'] - done))} left" if done and p["duration"] else "") if x)
            r.append(("DL", "podcast_play", p["k"], p["title"], below, "replay" if done else "play_arrow"))
        return r

    def achievements(self, appid):
        """The Steam achievements of this PC's account, asked from the hub (which has the key); cached 10 minutes."""
        c = getattr(self, "ob_cache", {})
        self.ob_cache = c
        if appid in c and time.time() - c[appid][0] < 600:
            return c[appid][1]
        sid = games.steam_id() if SCREEN else ""
        if not sid or not self.casa_hub():
            return []
        try:
            e = self.hub.ask(t="steam", m="ISteamUserStats/GetPlayerAchievements/v1/", p={"appid": appid, "steamid": sid, "l": "italian"})
            ob = ((e.get("v") or {}).get("playerstats") or {}).get("achievements") or []
        except OSError:
            ob = []
        c[appid] = (time.time(), ob)
        return ob

    def window(self, key):
        """Content of the window open on the box: DET, DT, DM, DR, DS, DI, DN, DB tuples (see deck/page_window.c)."""
        what, _, resto = key.partition(":")
        if what in ("games", "game_lib"):
            return self.window_games(key, resto)
        if what in ("podcast", "pod"):
            return self.window_podcast(key, resto)
        if what == "app_aggiungi":              # the installed apps, to add them to the box's list
            own = {a["id"] for a in self.app_def}
            r = [("DET", key, "Add an app", "", "", "", "94a3b8"), ("DT", "Installed")]
            r += [("DV", "app_put", a["id"], a["name"], -1, 1, "add", "", "") for a in self.app_installed() if a["id"] not in own][:120]
            return r
        if what == "wid":
            return self.window_widget(key, resto)
        if what == "game":                    # the panel of the game in progress (Linux and Windows)
            g = self.game
            if not g:
                return [("DET", key, "Game", "", "", "No game running", "94a3b8")]
            m = performance.metrics(self.machine, self.fps_game())
            hours = int(time.time() - g.get("since", time.time())) // 60
            r = [("DET", key, g["name"], "", "", "In game", "34d399"), *performance.rows(m), ("DT", "Session"),
                 ("DR", "For", f"{hours // 60} h {hours % 60} min" if hours >= 60 else f"{hours} min")]
            if g.get("minutes"):
                r.append(("DR", "In total", f"{g['minutes'] // 60} hours"))
            if self.s.get("game_friends"):
                r.append(("DR", "Friends in the game", self.s["game_friends"]))
            return r
        if what == "guest":
            g = next((g for g in self.guest if f"{g['kind']}:{g['id']}" == resto), {})
            return [(*x, self.brand(g)) if x[0] == "DET" else x for x in self.window_guest(resto)]
        if what == "voice":
            v = self.voice.state
            return [("DET", key, "Discord audio", "", "", "In a call" if v["channel"] else "Not in a call", "34d399" if v["channel"] else "94a3b8"),
                    ("DT", "Devices"), *self.rows_audio_discord()]
        if what == "pc":
            return self.window_pc(key)
        if what == "app":
            return self.window_app(resto)
        raise ValueError(key)

    def window_pc(self, key):
        """A computer's card. For another one it asks the hub, which asks it; the commands carry its id."""
        mine = self.hub.io["id"]
        a = key[3:]
        d = next((d for d in (self.casa_hub() or {}).get("devices", []) if d["id"] == a), None)
        if a != mine and d and not d.get("alive"):      # off: when it was last seen, and Turn on if it told its address
            r = [("DET", key, d["name"], "", "", "Off", "94a3b8", self.brand(d["state"])),
                 ("DR", "Last seen", time.strftime("%d/%m %H:%M", time.localtime(d["last"])) if d.get("last") else "never")]
            if d["state"].get("mac"):
                r.append(("DB", "pc_wake", a, "Turn on", "power_settings_new", "34d399", 1, "", ""))
            return r
        if a != mine:
            m = self.hub.ask(t="window", k=key)
            suo = next((x[2] for x in m.get("v") or [] if x[0] == "DET"), "")
            for x in m.get("v") or []:
                if x[0] == "DB" and d and suo:
                    x[7] = x[7].replace(suo, d["name"])
                if x[0] == "DET" and d:        # the name given on the hub's page, and the logo
                    x[2:] = [d["name"], *x[3:7], self.brand(d["state"])]
            return [tuple(x) for x in m["v"]] if m.get("v") else [("DE", m.get("e") or "That computer is not responding")]
        rows = self.machine.window(key, self.name_pc(), lambda op, *d: f"{mine}:{self.offer('pc', op, *d)}", bool(self.wake))
        if SCREEN:
            rows[0] += (self.brand(self.machine.fixed),)
        return rows

    def name_pc(self):
        return self.c.get("name_pc") or socket.gethostname()

    def pc_action(self, op, *d):
        if op == "finish":
            return self.machine.finish(*d)
        if op == "service":
            return self.machine.restart_service(d[0])
        if op == "energy":
            return self.machine.power(d[0])

    def rows_pc(self, c):
        """The computers for the PC page: the hub's, or just this one if the hub is missing."""
        mine, now = self.hub.io["id"], time.time()
        D = c["devices"] if c else [{"id": mine, "name": self.name_pc(), "alive": True, "last": now, "state": self.machine.last}]
        r = []
        for d in D:
            s = self.machine.last if d["id"] == mine else d["state"]
            q = limits.when(d["last"], now) if d["last"] and not d["alive"] else ""
            when = "today " + q if q.startswith("alle") else q
            r.append(f"K\t{d['id']}\t{clean(d['name'])}\t{clean(s.get('so', ''))}\t{int(d['alive'])}\t{when}\t{int(d['id'] == mine)}\t{s.get('cpu', 0)}"
                     f"\t{s.get('mem', 0)}\t{s.get('maxmem', 0)}\t{s.get('disk', 0)}\t{s.get('temp', -1)}\t{s.get('on_since', 0)}\t{s.get('batt', -1)}\t{self.brand(s)}")
        return r

    def offer(self, what, *data):
        if len(self.offers) > 2000:
            self.offers.clear()
        k = hashlib.sha1(repr((what, data)).encode()).hexdigest()[:12]
        self.offers[k] = (what, data)
        return k

    def rows_audio_discord(self):
        """Output and microphone for Discord only: the music stays where it is."""
        r = []
        for title, k, cmd, ico in (("Output", "outputs", "output", "speaker"), ("Microphone", "mics", "mic", "mic")):
            if self.voice.state[k]:
                r += [("DS", title)] + [("DV", "app_fn", self.offer("voice", cmd, x["id"]), x["name"], int(x["chosen"]), 1, ico) for x in self.voice.state[k]]
        return r or [("DN", "Discord is not connected.")]

    def window_app(self, id_):
        if id_ == "gta" and self.gta:
            self.gta.put_img = self.put_img
            r = self.gta.rows(f"app:{id_}", lambda op, *d: self.offer("gta", op, *d), self.machine)
            self.img_win = [self.gta.view[0]] if self.gta.view else []     # the map image, composed by rows()
            return r
        a = self.app_note(id_)
        if not a:
            raise ValueError(id_)
        w = self.windows.di(a)
        front = any(x["active"] for x in w)
        su = next((x["active"] for x in self.app if x["id"] == id_), 0)
        r = [("DET", f"app:{id_}", a["name"], f"{len(w)} windows" if len(w) > 1 else "", "",
              "In front" if front else "Open" if su else "Closed", "34d399" if su else "94a3b8"), ("DT", "Actions")]
        voice = lambda text, icon, what, *d: ("DV", "app_fn", self.offer(what, *d), text, -1, 1, icon)
        if id_.startswith("discord") or id_.startswith("com.discordapp"):
            v = self.voice.state
            if v["channel"]:
                r += [("DS", f"In {v['channel']['name']}"),
                      ("DV", "app_fn", self.offer("voice", "mute"), "Microphone", int(not v["mute"]), 1, "mic_off" if v["mute"] else "mic"),
                      ("DV", "app_fn", self.offer("voice", "deaf"), "Headphones", int(not v["deaf"]), 1, "headset_off" if v["deaf"] else "headphones"),
                      voice("Leave call", "call_end", "voice", "exit")]
            if v["outputs"]:
                r += self.rows_audio_discord()
        # the window commands and menus refer to: the one chosen by the deck, otherwise the active one
        q = next((x for x in w if x["id"] == self.choice.get(id_)), None) or next((x for x in w if x["active"]), w[0] if w else None)
        names = windows.titles(w, a["name"])
        if len(w) > 1:
            r += [("DS", "Windows")] + [("DV", "app_fn", self.offer("window", id_, x["id"], "active"), n, int(x is q), 1,
                                          "bedtime" if x["minimized"] else "desktop_windows") for x, n in list(zip(w, names))[:12]]
        if q:
            f = lambda text, icon, what: voice(text, icon, "window", id_, q["id"], what)
            r += [("DS", names[w.index(q)] if len(w) > 1 else "Window"),
                  f("Restore", "open_in_new", "active") if q["minimized"] else f("Minimize", "expand_more", "minimize"), f("Maximize", "desktop_windows", "maximize"),
                  f("Left half", "arrow_back", "left"), f("Right half", "chevron_right", "right")]
            if video.capture_present() and not q["minimized"]:
                r.append(voice("Watch on the deck", "play_arrow", "watch", q["id"]))
            if self.windows.screens > 1:
                r.append(f("Other screen", "monitor", "screen"))
            if len(w) > 1:
                r.append(f("Close this one", "close", "close"))
        if id_ == "steam" and (g := self.games_recenti()):
            r += [("DS", "Recently played")] + [voice(n, "sports_esports", "run", n, ("steam", f"steam://rungameid/{i}")) for n, i in g]
        act = win.actions(a) if WIN else functions.actions_desktop(a["desktop"]) if a.get("desktop") else []
        if act:
            r += [("DS", "Actions")] + [voice(t, "open_in_new", "run", a["name"], tuple(c)) for t, c in act]
        fl = (self.volume_win if WIN else functions).streams(a, {str(x["pid"]) for x in w})
        if fl:
            mute = all(m for _, m in fl)
            r += [("DS", "Audio"), ("DV", "app_fn", self.offer("mute", tuple(i for i, _ in fl), not mute), "App sound", int(not mute), 1,
                                    "volume_off" if mute else "volume_up")]
        if len(r) == 2:
            r.append(("DN", "This app has no other actions."))
        if w:
            where, menu = self.windows.menu(q["pid"])
            for title, entries in menu:
                if not entries:
                    continue
                r.append(("DT", title))
                sect = ""
                for i, t, on, check, s in entries[:40]:
                    if s != sect:
                        r.append(("DS", s or title))
                        sect = s
                    r.append(("DV", "app_fn", self.offer("menu", q["id"], where, i, t), t, check, int(on), ""))
        r += [("DB", "app_fn", self.offer("front", id_), "Front" if su else "Open", "open_in_new", "60a5fa", int(not front), "", ""),
              ("DB", "app_close", id_, "Close all" if len(w) > 1 else "Close", "close", "f87171", int(bool(su)), f"Close all {len(w)} windows of {a['name']}?" if len(w) > 1 else f"Close {a['name']}?", "")]
        return r

    def games_recenti(self):
        """[(name, id for steam://rungameid)] of the last played; shortcuts have a 64-bit id."""
        if not WIN:
            return functions.games_steam()
        return [(g["name"], int(g["id"]) << 32 | 0x02000000 if g["shortcut"] else g["id"]) for g in games.library()[:8] if g["last"]]

    def function(self, k, val=""):
        what, d = self.offers.get(k, (None, ()))
        if d and d[-1] == "" and val:           # an offer waiting for the box's value (the point tapped on the GTA map)
            d = (*d[:-1], val)
        if what == "voice":
            return self.voice.command(*d)
        if what == "pc":
            return self.pc_action(*d)
        if what == "gta" and self.gta:
            return self.gta.act(*d)
        if what == "window":
            app, wid, gesture = d
            self.choice[app] = wid
            return self.windows.act(wid, gesture)
        if what == "watch":
            return self.watch(d[0])
        if what == "run":
            return self.launch(d[0], list(d[1]))
        if what == "mute":
            for i in d[0]:
                self.volume_win.mute_flusso(i, d[1]) if WIN else run(["pactl", "set-sink-input-mute", str(i), "1" if d[1] else "0"], 3)
            return None
        if what == "menu":
            self.windows.act(d[0], "active")     # many entries act on the active window
            return self.windows.press(d[1], d[2])
        if what == "front":
            a = self.app_note(d[0])
            w = self.windows.di(a)
            q = next((x for x in w if x["id"] == self.choice.get(d[0])), w[0] if w else None)
            return self.windows.act(q["id"], "active") if q else self.command("app_start", d[0], "1")
        return "Reopen the window and try again"

    def launch(self, name, cmd):
        try:
            if WIN:
                return win.launch(cmd)
            # in a scope of its own: inside deckd's service the apps would die at every restart of it
            if shutil.which("systemd-run"):
                cmd = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *cmd]
            p = subprocess.Popen(cmd, env=self.env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if p.wait(3) != 0:
                return f"{name}: failed"
        except subprocess.TimeoutExpired:
            pass                       # the program started and stays alive
        except OSError:
            return f"{name}: program not found"

    # ---------------------------------------------------------------- protocol
    def snapshot(self, sent):
        """The state as text rows; before them, in IMG blocks, the images the box does not have yet."""
        now = time.localtime()
        sf, glass, accent = self.background_current()
        _, via = self.detect_network()
        active = next((u["name"] for u in self.outputs if u["active"]), "")
        s = dict(self.s, network=via, now=time.strftime("%H:%M"), epoch=int(time.time()),
                 tz=-time.timezone + (3600 if now.tm_isdst > 0 else 0),
                 data=f"{DAYS[now.tm_wday]} {now.tm_mday} {MONTHS[now.tm_mon - 1]}",
                 box_brightness=self.c["box_brightness"], mode_network=self.c["mode_network"], lang=self.c.get("lang", "it"),
                 shutdown=self.c["shutdown_s"], version=VERSION,
                 pc_name=self.name_pc(), srv_name=self.c["server"]["name"],
                 pip=next((w["id"] for w in self.windows.listing if w["pip"] and not w["minimized"]), "")
                 if video.capture_present() and not self.remoto and self.player != "AirPlay" else "",
                 ai_conf=int(bool(self.c["hub"].get("fingerprint"))),
                 pip_si=int(bool(self.s.get("video") and video.program("casa-pip") and self.windows.del_video(self.s["title"]))),
                 **({"volume": self.c.get("box_volume", 70), "mute": int(not self.c.get("box_volume", 70))} if self.on_box() else {}),
                 box_audio=self.podcast.box_port if self.on_box() and not self.podcast.proc.paused else self.speaker.port if self.speaker and self.speaker.live() else 0,
                 box_volume=100 if self.speaker and self.speaker.live() else self.c.get("box_volume", 70),     # the Deck speaker output: the PC's volume
                 output=active, art=self.art["art"], background=sf, glass=glass, background_fixed=(self.fixed or {}).get("background", ""),
                 glass_fixed=(self.fixed or {}).get("glass", ""), home="|".join(self.c["home"][:HOME_MAX]), home_layout={"2x2": "2x4"}.get(self.c.get("home_layout"), self.c.get("home_layout", "row")), pause_s=self.c.get("pause_s", 600), airplay_s=self.c.get("airplay_s", 900), glass_mode={"ovunque": "everywhere"}.get(self.c.get("glass_mode", "everywhere"), self.c.get("glass_mode", "everywhere")), background_si=int(bool(self.c.get("background_si", True))), desktop=int(SCREEN), clock=self.c.get("clock", "center"), dock_hidden=",".join(self.c.get("dock_hidden", [])), accent=f"{accent:06x}")
        v = self.voice.state
        v_rows = []
        if v["channel"]:
            c = v["channel"]
            v_rows.append(f"V\t{clean(c['name'])}\t{clean(c['place'])}\t{int(v['mute'])}\t{int(v['deaf'])}\t{c['since']}")
            v_rows += [f"P\t{clean(p['name'])}\t{self.face(p['avatar'], 64)}\t{int(p['speaks'])}\t{int(p['mute'] or p['deaf'])}"
                        for p in v["people"]]
        v_rows += [f"R\t{clean(a['id'])}\t{clean(a['name'])}\t{self.face(a['avatar'], 128)}\t{int(a['group'])}" for a in v["incoming"]]
        grid = self.c.get("home_layout", "row") != "row"        # the tiles' glass: only the area needed
        fv = (self.fixed or {}).get("glass", "")
        needed = ([n + glass for n in ("v", "p", "o", "q" if grid else "t") if n + glass in self.img] if glass else []) + ([n + fv for n in "vp"] if fv else [])
        needed += [(self.fixed or {}).get("background", "")] + [self.art["art"], sf] + [a["logo"] for a in self.app] + list(self.logos_wid.values()) + [self.s.get("game_logo", ""), self.s.get("game_logo_p", "")] + getattr(self, "img_win", [])
        needed += [self.brand(d["state"]) for d in (self.casa_hub() or {"devices": []})["devices"]] + [self.brand(self.machine.fixed)]
        needed += [self.brand(g, n) for g in self.guest for n in (28, 40)]
        needed += [self.logo(x["url"]) for g in self.guest for x in g["app"]]
        needed += [self.face(p["avatar"], 64) for p in v["people"]] + [self.face(a["avatar"], 128) for a in v["incoming"]]
        blocks = []
        for k in needed:
            if k and k not in sent and k in self.img:
                width, alt, fmt, px = self.img[k]
                blocks.append(f"IMG\t{k}\t{width}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                sent.add(k)
        rows = ["BEGIN"]
        rows += [f"S\t{k}\t{clean(v)}" for k, v in s.items()]
        rows += [f"Y\t{clean(x['k'])}\t{clean(x['name'])}\t{clean(x['title'])}\t{clean(x['artist'])}\t{x['plays']}\t{x['chosen']}"
                  for x in self.players_home()]
        rows += [f"U\t{clean(u['id'])}\t{clean(u['name'])}\t{u['kind']}\t{u['active']}" for u in self.outputs]
        rows += [f"L\t{clean(l['id'])}\t{clean(l['name'])}\t{clean(l['room'])}\t{l['on']}\t{l['bright']}\t{l['dimmer']}"
                  for l in self.lights]
        for g in self.guest:
            app = ",".join(f"{clean(a['name']).replace(',', ' ')}|{self.logo(a['url'])}|{a['agg']}" for a in g["app"])
            rows.append(f"G\t{g['id']}\t{clean(g['name'])}\t{g['kind']}\t{g['state']}\t{g['ip']}\t{g['cpu']}\t{g['ncpu']}"
                         f"\t{g['mem']}\t{g['maxmem']}\t{g['disk']}\t{g['uptime']}\t{clean(g['tag'])}\t{app}\t{self.brand(g, 28)}\t{self.brand(g)}"
                         f"\t{clean(g.get('gpu', ''))}")
        rows += [f"A\t{a['id']}\t{clean(a['name'])}\t{a['logo']}\t{a['active']}\t{a.get('pinned', 1)}" for a in self.app + self.entries_app_web()]
        rows += ["X\t" + "\t".join(clean(str(x)) for x in w) for w in self.widget_rows()]
        rows += [f"O\t{m['id']}\t{clean(m['name'])}\t{m['bright']}" for m in getattr(self, "monitors", [])[:4]]
        rows += v_rows
        c = self.casa_hub()
        if c:
            i, l, cent = c["ai"], c["ai"]["jobs"], lambda x: -1 if x is None else round(x * 100)
            everything = limits.join([self.limits.data] + [d["state"].get("limits") for d in c["devices"]])
            rows += [f"Q\t{clean(a)}\t{clean(b)}\t{r}\t{clean(n)}" for a, b, r, n in limits.rows(everything)[:3]]
            rows.append(f"I\t{cent(i['today']['cost'])}\t{i['today']['token'] // 1000}\t{cent(i['month']['cost'])}\t{i['month']['token'] // 1000}"
                         f"\t{l['ok']}\t{l.get('progress', 0)}\t{l.get('queue', 0)}\t{l.get('stopped', 0)}")
            rows += [f"M\t{clean(m['name'])}\t{m['requests']}\t{cent(m['cost'])}" for m in i["models"][:6]]
            rows += [f"J\t{clean(j['title'])}\t{clean(j['state'])}\t{clean(j['model'])}" for j in l.get("last", [])[:5]]
        rows += self.rows_pc(c)
        rows.append("END")
        blocks += self.emoji_per(rows, sent)
        return b"".join(blocks) + ("\n".join(rows) + "\n").encode()

    def emoji_per(self, rows, sent):
        """Emoji in texts: the box's fonts do not have them, they arrive as images (e<code>_<height>)."""
        if not images:
            return []
        found = {ch for r in rows for ch in r if 0x2600 <= ord(ch) < 0x2C00 or 0x1F000 <= ord(ch) < 0x1FB00}
        blocks = []
        for ch in found:
            for side in (18, 26):
                k = f"e{ord(ch):x}_{side}"
                if k in sent:
                    continue
                if k not in self.img:
                    im = images.emoji(ch, side)
                    if im is None:
                        continue
                    self.put_img(k, im)
                width, alt, fmt, px = self.img[k]
                blocks.append(f"IMG\t{k}\t{width}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                sent.add(k)
        return blocks

    def key_box(self):
        """Box key (32 bytes, hex): it travels only over the cable; without the cable the box proves it with the challenge.
        It is one for all deckds: the hub keeps it (align_box), a copy stays here."""
        if not re.fullmatch(r"[0-9a-f]{64}", self.c.get("box_key", "")):
            self.c["box_key"] = secrets.token_hex(32)
            save_config(self.c)
        return self.c["box_key"]

    def apply_timezone(self):
        """Time and dates of the box in its time zone, even if this PC (a Raspberry in UTC) has another."""
        if not self.c.get("timezone") and SCREEN:     # the PC with the desktop proposes its own
            try:
                self.c["timezone"] = win.timezone() if WIN else os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
            except IndexError:
                return
        f = self.c.get("timezone", "")
        if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", f) and Path("/usr/share/zoneinfo", f).exists() and os.environ.get("TZ") != f and hasattr(time, "tzset"):
            os.environ["TZ"] = f
            time.tzset()

    def background_fingerprint(self):
        p = CONF_DIR / "background.jpg"
        return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""

    def download_background(self, fingerprint):
        """The box background from the hub (empty: removed). Kept here, next to the configuration."""
        p = CONF_DIR / "background.jpg"
        if not fingerprint:
            p.unlink(missing_ok=True)
        else:
            try:
                e = self.hub.ask(t="background")
                data = base64.b64decode(e.get("v") or "")
            except (OSError, ValueError):
                return
            if not data.startswith(b"\xff\xd8"):
                return
            t = p.with_suffix(".tmp")
            t.write_bytes(data)
            t.replace(p)
        log("box background:", fingerprint or "removed")
        self.art_url = None          # redone at the next look
        self.poke()

    def update_background(self):
        """The background chosen in the hub (if turned on in Settings): it sits under all pages, even while something plays;
        the cover stays in the player. self.fixed: its images, which the cover does not delete."""
        p = CONF_DIR / "background.jpg"
        if not images or not self.c.get("background_si", True) or not p.exists():
            self.fixed = None
            return
        k = "background:" + self.background_fingerprint()
        if self.fixed and self.fixed["since"] == k:
            return
        data = p.read_bytes()
        try:
            sf, acc, glasses = images.background_home(data)
        except Exception as e:
            log("background:", e)
            self.fixed = None
            return
        c = "w" + images.key("", data)[:11]
        if self.fixed:
            for old in self.fixed["chiavi"]:
                self.img.pop(old, None)
        self.img["s" + c] = sf
        for n, v in glasses.items():
            self.img[n + c] = v
        self.fixed = {"since": k, "background": "s" + c, "glass": c, "accent": acc, "chiavi": {"s" + c} | {n + c for n in glasses}}

    def background_current(self):
        """Background, glass and accent for Home and Audio: the cover's if there is one (the art fades into it), otherwise the
        chosen background. The other pages always use the chosen background (background_fixed, glass_fixed)."""
        f = self.fixed
        if self.art["art"] or not f:
            return self.art["background"], self.art["glass"], self.art["accent"]
        return f["background"], f["glass"], f["accent"]

    def align_box(self, changed=False, only=None):
        """Box key and settings (BOX_COMMON) the same on every deckd: the hub keeps them.
        changed: ours were just changed from the box, they go to the hub; otherwise the hub wins.
        only: the only settings to send (those the hub does not have yet)."""
        send = only if only is not None else {k: self.c.get(k) for k in BOX_COMMON} if changed else None
        try:
            e = self.hub.ask(t="box", key=self.key_box(), imp=send)
        except OSError:
            return
        v = e.get("v") if isinstance(e, dict) else None
        if not isinstance(v, dict):
            return
        k, imp, new = v.get("key"), v.get("imp") or {}, False
        if isinstance(k, str) and re.fullmatch(r"[0-9a-f]{64}", k) and k != self.c["box_key"]:
            self.c["box_key"], new = k, True
            log("box key taken from the hub")
        sf = imp.get("background", "")
        if isinstance(sf, str) and sf != self.background_fingerprint():
            self.download_background(sf)
        missing = {x: self.c[x] for x in BOX_COMMON if x not in imp and self.c.get(x)}
        if missing and not changed and only is None:   # those the hub does not have yet: ours go, only those
            return self.align_box(only=missing)
        for x in BOX_COMMON:
            if x in imp and imp[x] != self.c.get(x) and type(imp[x]) is type(CONFIG_BASE[x]):
                self.c[x], new = imp[x], True
        if new:
            save_config(self.c)
            self.apply_timezone()
            self.poke()

    def addresses_own(self):
        """Where a box reaches this deckd's panel: the home IPv4s (no cable, Tailscale, Docker)."""
        if WIN:
            return win.addresses(self.c.get("port_box", PORT))
        rc, out = run(["ip", "-4", "-o", "addr", "show", "scope", "global"])
        tailscale, port = ipaddress.ip_network("100.64.0.0/10"), self.c.get("port_box", PORT)
        r = []
        for x in out.splitlines() if rc == 0 else []:
            name, ip = x.split()[1], x.split()[3].split("/")[0]
            if name.startswith(("docker", "br-", "veth", "tailscale")) or ip.startswith("192.168.7.") or ipaddress.ip_address(ip) in tailscale:
                continue
            r.append(f"{ip}:{port}")
        return r

    def addresses_box(self):
        """Where the box looks for a panel without the cable, in order: this PC, the hub's other deckds, the fallbacks."""
        r = self.addresses_own()
        for d in (self.casa_hub() or {}).get("devices", []):
            r += [x for x in (d.get("state") or {}).get("panel", []) if isinstance(x, str)]
        r += [str(x) for x in self.c.get("box_fallbacks", [])]
        return [x for i, x in enumerate(r) if x not in r[:i] and re.fullmatch(r"[0-9.]{7,15}:\d{1,5}", x)][:8]

    async def challenge(self, r, w, peer):
        """Whoever comes without the cable must prove the box key: HMAC-SHA256 of a never-used number."""
        n = secrets.token_hex(16)
        w.write(f"CHALLENGE\t{n}\n".encode())
        try:
            row = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip().split("\t")
        except (asyncio.TimeoutError, OSError):
            row = []
        expected = hmac.new(bytes.fromhex(self.key_box()), n.encode(), hashlib.sha256).hexdigest()
        if len(row) == 2 and row[0] == "REPLY" and hmac.compare_digest(row[1], expected):
            return True
        log("box rejected from", peer)
        return False

    async def client(self, r, w):
        peer, here_ip = w.get_extra_info("peername")[0], w.get_extra_info("sockname")[0]
        cable = (peer.startswith("192.168.7.") and here_ip == "192.168.7.1") or peer == "127.0.0.1"   # the cable is only this PC's USB
        if not cable and not await self.challenge(r, w, peer):
            w.close()
            return
        log("box connected from", peer)
        self.last_link = time.time()
        self.starts_failed = 0

        async def send_al_cable():   # key, addresses and network passwords only over the cable, never over the network
            where = await asyncio.to_thread(self.addresses_box)
            w.write(f"KEY\t{self.key_box()}\nDECKD\t{','.join(where)}\n".encode())
            networks = await asyncio.to_thread(self.wifi_network)
            w.write("".join(f"WIFI\t{clean(x['ssid'])}\t{clean(x['password'])}\n" for x in networks).encode())
        if cable and peer != "127.0.0.1":
            self.keep_networks = asyncio.create_task(send_al_cable())

        sent, here = set(), object()
        self.box_screen[here] = True
        poke = asyncio.Event()
        loop = asyncio.get_running_loop()
        wake = lambda: loop.call_soon_threadsafe(poke.set)
        self.wake.add(wake)
        write = lambda b: loop.call_soon_threadsafe(w.write, b)
        self.writes.add(write)
        opened = {"k": "", "ev": asyncio.Event()}
        code = {"quick": asyncio.Queue(), "slow": asyncio.Queue(), "server": asyncio.Queue()}   # a slow monitor must not stop the volume

        async def transmit():
            while True:
                poke.clear()
                await asyncio.sleep(0.05)      # bursts of changes (who is speaking) in one send
                w.write(await asyncio.to_thread(self.snapshot, sent))
                await w.drain()
                try:
                    await asyncio.wait_for(poke.wait(), 1)
                except asyncio.TimeoutError:
                    pass

        async def send_spectrum():
            alive = False
            while True:
                await asyncio.sleep(0.033)
                if (self.spectrum.proc or alive) and self.box_screen[here]:
                    w.write(self.spectrum.row())    # off: one last row of zeros, otherwise the box keeps the previous bars
                    alive = bool(self.spectrum.proc)
                    await w.drain()

        async def send_window():
            while True:
                k = opened["k"]
                opened["ev"].clear()
                if k:
                    try:
                        rows = await asyncio.to_thread(self.window, k)
                    except Exception as e:
                        log("window", k, repr(e))
                        rows = [("DE", "Data unavailable")]
                    if opened["k"] == k:
                        for ki in [x for x in getattr(self, "img_win", []) if x and x not in sent and x in self.img]:
                            width, alt, fmt, px = self.img[ki]       # covers before the rows: no placeholders
                            w.write(f"IMG\t{ki}\t{width}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                            sent.add(ki)
                        w.write(("\n".join("\t".join(clean(x) for x in t) for t in rows) + "\nDF\t" + k + "\n").encode())
                        await w.drain()
                live = k == "app:gta" and self.gta and self.gta.view
                until = time.monotonic() + 3
                while live and opened["k"] == k and not opened["ev"].is_set() and time.monotonic() < until:
                    row = self.gta.map_pos()
                    if row is None:
                        break
                    w.write(row.encode())
                    await w.drain()
                    try:
                        await asyncio.wait_for(opened["ev"].wait(), 0.2)
                    except asyncio.TimeoutError:
                        pass
                if live:
                    continue
                try:
                    await asyncio.wait_for(opened["ev"].wait(), 3 if k else None)
                except asyncio.TimeoutError:
                    pass

        async def run_queue(queue):
            while True:
                act, id_, val = await queue.get()
                if act in ("volume", "monitor_brightness", "box_brightness") and not queue.empty() and queue._queue[0][0] == act:
                    continue           # only the slider's last value counts
                try:
                    error = await asyncio.to_thread(self.command, act, id_, val)
                    if error:
                        log("failed:", act, id_, error)
                        w.write(f"N\t{clean(error)}\n".encode())
                    await asyncio.to_thread(self.update_after, act)
                    opened["ev"].set()
                except Exception as e:
                    log("command", act, "error:", repr(e))
                    w.write("N\tCommand failed\n".encode())
                poke.set()

        tasks = [asyncio.create_task(c) for c in (transmit(), send_spectrum(), send_window(), *(run_queue(q) for q in code.values()))]
        try:
            while True:
                row = await r.readline()
                if not row:
                    break
                p = row.decode(errors="replace").rstrip("\n").split("\t")
                if len(p) != 4 or p[0] != "C":
                    continue
                if p[1] == "screen":
                    self.box_screen[here] = p[3] == "1"
                    continue
                if p[1] in ("wifi_save", "wifi_forget"):   # before the command log: there is the password
                    asyncio.create_task(asyncio.to_thread(self.wifi_network, p[1][5:], p[2], p[3]))
                    continue
                if p[1] == "window":
                    opened["k"] = p[2]
                    opened["ev"].set()
                    continue
                if p[1].startswith("guest_"):
                    code["server"].put_nowait(p[1:])
                    continue
                slow = p[1] in ("monitor_brightness", "app_start", "app_close", "app_fn", "pc_fn", "light", "light_brightness", "lights_all")
                code["slow" if slow else "quick"].put_nowait(p[1:])
        except Exception as e:
            log("link:", e)
        finally:
            self.box_screen.pop(here, None)
            self.wake.discard(wake)
            for c in tasks:
                c.cancel()
            w.close()
            log("box disconnected")

    def wifi_network(self, act="", ssid="", pw=""):
        """The box's WiFi networks live in the hub; a copy stays here (config 600) for when the hub does not answer.
        Never in the logs. act: "" reads, "save" or "forget"."""
        try:
            e = self.hub.ask(t="wifi", act=act, ssid=ssid, password=pw)
            if e.get("e") is None and isinstance(e.get("v"), list):
                self.c["wifi"] = e["v"]
                save_config(self.c)
        except OSError as e:
            log("WiFi networks from the hub:", e)
            networks = [x for x in self.c.get("wifi", []) if x["ssid"] != ssid]
            if act == "save" and 8 <= len(pw) <= 63:
                networks.append({"ssid": ssid, "password": pw})
            if act:
                self.c["wifi"] = networks
                save_config(self.c)
        if act:
            log("WiFi network", act, ssid)
        return [x for x in self.c.get("wifi", []) if x.get("ssid")]

    def update_after(self, act):
        if act in ("volume", "mute", "output", "name_output"):
            self.audio()
        elif act in ("media", "player"):
            time.sleep(0.3 if act == "media" else 0)
            self.media()
        elif act.startswith("luc"):
            self.lights_collect()
        elif act.startswith("app"):
            time.sleep(1)
            self.app_state()
        elif act.startswith("guest"):
            self.server()

    async def listen_audio(self):
        """Reads volume and outputs when PipeWire signals a change, no longer every second."""
        if WIN:                          # WASAPI answers in a few milliseconds: re-reading is enough
            return await self.loop(self.audio, 2)
        while True:
            p = None
            try:
                await asyncio.to_thread(self.audio)
                p = await asyncio.create_subprocess_exec("pactl", "subscribe", stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))
                while row := await p.stdout.readline():
                    if b" on sink #" in row or b" on server" in row:
                        await asyncio.sleep(0.1)       # changes arrive in bursts
                        p.stdout._buffer.clear()
                        await asyncio.to_thread(self.audio)
            except Exception as e:
                log("audio error:", repr(e))
            finally:
                if p and p.returncode is None:
                    p.kill()
            await asyncio.sleep(3)

    async def desk(self):
        """User socket for the launcher: an entry ticket to the hub's page."""
        async def client(r, w):
            await r.readline()
            try:
                e = await asyncio.to_thread(self.hub.ask, t="ticket")
                ip = self.hub.w.get_extra_info("peername")[0]
                w.write((e["e"] or f"https://{ip}:8770{e['v']}").encode() + b"\n")
            except OSError:
                w.write("casa-hub is not connected\n".encode())
            w.close()
        if WIN:
            loop = asyncio.get_running_loop()
            await loop.start_serving_pipe(lambda: asyncio.StreamReaderProtocol(asyncio.StreamReader(), client), PIPE)
            return
        p = voice.path().with_name("deckd.sock")
        p.parent.mkdir(mode=0o700, exist_ok=True)
        p.unlink(missing_ok=True)
        srv = await asyncio.start_unix_server(client, str(p))
        p.chmod(0o600)
        await srv.serve_forever()

    async def loop(self, function, every):
        while True:
            try:
                await asyncio.to_thread(function)
            except Exception as e:
                log(function.__name__, "error:", e)
            await asyncio.sleep(every)

    # ---------------------------------------------------------------- loading the box in FEL
    def load_box(self):
        f = {n: str(DATA / n) for n in ("fw_jump.bin", "Image", "deck.dtb", "tramp.bin")}
        if not all(Path(p).exists() for p in f.values()):
            log("boot files missing in", DATA)
            return
        log("box in FEL: loading the system")
        # after an interrupted load the BROM has queued replies: attempts and reads alternate
        for _ in range(6):
            rc, out = run(["xfel", "ddr", "f133"], 30)
            if rc == 0:
                break
            try:
                log("FEL does not answer, read", fel.empty(), "queued replies")
            except OSError as e:
                log("FEL:", e)
        else:
            log("loading failed at ddr", out[-200:])
            return
        steps = [("write", "0x40000000", f["fw_jump.bin"]), ("write", "0x43e00000", f["deck.dtb"]),
                 ("write", "0x43f00000", f["tramp.bin"]), ("write", "0x40200000", f["Image"])]
        for p in steps:
            rc, out = run(["xfel", *p], 600)
            if rc != 0:
                log("loading failed at", p[0], out[-200:])
                return
        run(["xfel", "write32", "0x20500b4", "0x16aa0001"], 10)
        run(["xfel", "write32", "0x20500b8", "0x16aa00b1"], 10)  # watchdog 16 s: init feeds it
        run(["xfel", "exec", "0x43f00000"], 10)
        self.started_alle = time.time()
        log("box started")

    async def watch_fel(self):
        while True:
            if self.c.get("loading_automatic") and not self.loading:
                rc, out = await asyncio.to_thread(run, ["lsusb", "-d", "1f3a:efe8"], 3)
                if rc == 0 and out.strip() and self.started_alle and self.last_link < self.started_alle:
                    self.starts_failed += 1   # back in FEL without ever connecting after the last boot
                    log("boot without a link no.", self.starts_failed)
                    self.started_alle = 0.0
                if self.starts_failed >= 3:
                    if self.starts_failed == 3:
                        log("3 boots without a link: no more loading the box (it needs a physical power off)")
                        self.starts_failed += 1
                elif rc == 0 and out.strip():
                    self.loading = True
                    try:
                        await asyncio.to_thread(self.load_box)
                    finally:
                        self.loading = False
                    await asyncio.sleep(20)
            await asyncio.sleep(3)

    def touch_window(self, wid, val):
        """A touch from the box (x, y in the 1024x576 frame, phase 0/1/2) on the watched window: mapped to KWin's
        coordinates (the window is scaled with bands, video.py) and sent to casa-touch, which moves the pointer and clicks."""
        f = self.windows.find(wid) if SCREEN else None
        touch = video.program("casa-touch")
        if not f or f["minimized"] or not touch:
            return "Touches not available" if not touch else "The window is minimized" if f else "Window not found"
        try:
            bx, by, phase = (int(v) for v in val.split(","))
        except ValueError:
            return "Invalid touch"
        x0, y0, w, h = f["geo"]
        W, H = video.FULL
        s = min(W / w, H / h)
        gx = x0 + min(w - 1, max(0, (bx - (W - w * s) / 2) / s))
        gy = y0 + min(h - 1, max(0, (by - (H - h * s) / 2) / s))
        if WIN:
            return self.windows.touch(wid, gx, gy, phase)
        if phase == 0:
            self.windows.act(wid, "active")          # the click must not land on another window above it
        p = getattr(self, "proc_touch", None)
        if not p or p.poll() is not None:
            p = self.proc_touch = subprocess.Popen([touch], stdin=subprocess.PIPE, text=True, env=self.env(),
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.stdin.write(f"{gx:.1f} {gy:.1f} {phase}\n")
            p.stdin.flush()
        except OSError:
            self.proc_touch = None
            return "Touches not available"
        return None

    def watchable(self, wid):
        w = self.windows.find(wid)
        return bool(w) and not w["minimized"]

    async def client_video(self, r, w):
        if not w.get_extra_info("peername")[0].startswith(("192.168.7.", "127.0.0.1")):
            w.close()
            return
        try:
            row = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip()
        except (asyncio.TimeoutError, OSError):
            w.close()
            return
        if row.startswith("web:"):            # a web app (app_web.py): Linux and Windows, without KWin or PipeWire
            await self.app_web.serve(row.partition("\t")[0][4:], r, w, log)
            return
        if not SCREEN:
            w.write(struct.pack("<I", 0))
            return
        wid, _, full = row.partition("\t")
        f = self.windows.find(wid)
        before = await asyncio.to_thread(self.windows.fit, wid) if full == "1" and f and not f["pip"] else None   # "Watch on the deck"
        try:
            if WIN:
                if not f or f["minimized"]:
                    w.write(struct.pack("<I", 0))
                    return
                c = windows_win.Capture(wid, video.FULL if full == "1" else video.PLAYER, log)
                try:
                    await self.app_web.send(c, "window", r, w, log)
                finally:
                    c.close()
                return
            await video.serve(r, w, self.watchable, await asyncio.to_thread(self.env), lambda i: (self.windows.find(i) or {}).get("geo", []), log, row)
        finally:
            if before:
                await asyncio.to_thread(self.windows.restore, wid, before)

    async def start(self):
        common = [self.hub.run_loop(), self.loop(self.publish, 5), self.loop(self.limits.update, 60), self.loop(self.app_web.clean, 30), self.loop(self.widget_update, 300)]
        if not SCREEN:   # no desktop: the panel yes, with what comes from the hub; only over the network, with the challenge
            port = self.c.get("port_box", PORT)
            srv = await asyncio.start_server(self.client, "0.0.0.0", port)
            vid = await asyncio.start_server(self.client_video, "0.0.0.0", video.PORT)   # web apps here too
            log(f"deckd {VERSION} without a screen, panel on port {port}")
            await asyncio.gather(*common, srv.serve_forever(), vid.serve_forever(), self.loop(self.server, 10), self.loop(self.lights_collect, 5),
                                 self.loop(self.media, 2))
        port = self.c.get("port_box", PORT)
        srv = await asyncio.start_server(self.client, "0.0.0.0", port)
        log(f"deckd {VERSION} listening on port {port}")
        vid = await asyncio.start_server(self.client_video, "0.0.0.0", video.PORT)
        await asyncio.gather(*common, srv.serve_forever(), vid.serve_forever(), self.listen_audio(), self.voice.listen(), self.desk(), self.loop(self.media, 1),
                             self.loop(self.app_state, 3), self.loop(self.server, 10),
                             self.loop(self.lights_collect, 5), self.loop(self.monitor, 30),
                             *([] if WIN else [self.watch_fel()]))     # on Windows FEL wants a driver installed by an administrator: the box boots from the SD


def open_hub():
    """Opens the casa-hub page already logged in: asks the running deckd for a ticket (see casa-hub.desktop)."""
    if WIN:
        with open(PIPE, "r+b", buffering=0) as p:
            p.write(b"ticket\n")
            u = p.readline().decode().strip()
        return os.startfile(u) if u.startswith("https://") else win.notify("casa-hub", u or "deckd does not answer")

    async def f():
        r, w = await asyncio.open_unix_connection(str(voice.path().with_name("deckd.sock")))
        w.write(b"ticket\n")
        return (await r.readline()).decode().strip()
    u = asyncio.run(f())
    subprocess.run(["xdg-open", u] if u.startswith("https://") else ["notify-send", "casa-hub", u or "deckd does not answer"])


if __name__ == "__main__":
    if sys.argv[1:] == ["hub"]:
        open_hub()
    else:
        asyncio.run(Deck().start())
