"""What plays on the PC: MPRIS players (via Gio) and the audio output's spectrum. Logic taken from CEC-Over-LAN (tv_info.py)."""
import subprocess
import sys
import threading
import time

if sys.platform != "win32":     # on Windows only the spectrum math is needed: win.py reads the players
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib  # noqa: E402

PREF = "org.mpris.MediaPlayer2."
PLAYER = PREF + "Player"
OGG = "/org/mpris/MediaPlayer2"
BANDS = 48
NAMES = {"ShairportSync": "AirPlay"}
ROUND = {"None": "Playlist", "Playlist": "Track", "Track": "None"}




class Players:
    def __init__(self, keep=lambda: 600, system=False):
        """keep(): seconds a paused or stopped player stays in the panel; 0 = always.
        system: the system bus, where shairport-sync lives on a Raspberry or a server without a desktop."""
        self.keep = keep
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM if system else Gio.BusType.SESSION, None)
        self.chosen = None
        self.force = None        # the player chosen by hand on the box, as long as it is there
        self.clock = {}       # estimated position for the players that leave it at zero
        self.senza = set()       # (player, function) that the player accepts but does not run
        self.played = {}        # player -> when we last saw it playing

    def call(self, dest, ogg, iface, method, arg=None, kind=None, ms=800):
        return self.bus.call_sync(dest, ogg, iface, method, arg, kind, Gio.DBusCallFlags.NONE, ms, None)

    def remote(self):
        """Shairport passes commands to the iPhone only with its remote control (DACP). 0 only if shairport says it is missing;
        without its D-Bus interface (built without it) we cannot know: the buttons stay."""
        try:
            return int(bool(self.call("org.gnome.ShairportSync", "/org/gnome/ShairportSync", "org.freedesktop.DBus.Properties", "Get",
                                        GLib.Variant("(ss)", ("org.gnome.ShairportSync.RemoteControl", "Available")),
                                        GLib.VariantType("(v)")).unpack()[0]))
        except GLib.Error:
            return 1

    def detach_stopped(self, after_s):
        """The AirPlay session stopped for more than after_s seconds is closed: the iPhone frees the receiver. Only once."""
        n = PREF + "ShairportSync"
        if not after_s or n not in self.played or getattr(self, "detached", None) == self.played[n]:
            return
        if time.monotonic() - self.played[n] > after_s:
            self.detached = self.played[n]
            try:
                self.call("org.gnome.ShairportSync", "/org/gnome/ShairportSync", "org.gnome.ShairportSync", "DropSession", ms=3000)
                return True
            except GLib.Error:
                pass

    def ha_shairport(self):
        names = self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                           None, GLib.VariantType("(as)")).unpack()[0]
        return any(n.startswith(PREF + "ShairportSync") for n in names)

    def everything(self, dest, iface):
        return self.call(dest, OGG, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (iface,)),
                           GLib.VariantType("(a{sv})")).unpack()[0]

    def listing(self):
        names = self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                           None, GLib.VariantType("(as)")).unpack()[0]
        found = []
        for n in names:
            if not n.startswith(PREF) or n.endswith(".playerctld"):
                continue
            try:
                p, root = self.everything(n, PLAYER), self.everything(n, PREF[:-1])
            except GLib.Error:
                continue
            m, state = p.get("Metadata") or {}, p.get("PlaybackStatus", "")
            title = m.get("xesam:title") or ""
            now = time.monotonic()
            if state == "Playing" or n not in self.played:   # seen for the first time: the count starts now
                self.played[n] = now
            # paused or stopped (shairport, when you pause from the iPhone): it stays for the time chosen in Settings
            t = self.keep()
            since_little = not t or now - self.played[n] < t
            if state != "Playing" and not (title and state in ("Paused", "Stopped") and since_little):
                continue
            if not title and not m.get("xesam:url"):   # AirPlay session open but silent (the iPhone keeps the link): nothing to show
                continue
            short = n[len(PREF):].split(".")[0]
            artist = m.get("xesam:artist") or []
            found.append({
                "bus": n, "name": NAMES.get(short) or root.get("Identity") or short, "plays": int(state == "Playing"),
                "title": title, "artist": ", ".join(artist) if isinstance(artist, list) else str(artist),
                "album": m.get("xesam:album") or "", "art": m.get("mpris:artUrl") or "", "url": m.get("xesam:url") or "",
                "duration": int(m.get("mpris:length") or 0) // 1000, "pos": int(p.get("Position") or 0) // 1000,
                "mixed": -1 if p.get("Shuffle") is None or (n, "mixed") in self.senza else int(bool(p["Shuffle"])),
                "repeat": -1 if p.get("LoopStatus") is None or (n, "repeat") in self.senza
                else ("None", "Playlist", "Track").index(p["LoopStatus"]) if p["LoopStatus"] in ROUND else 0,
                "forward": int(bool(p.get("CanGoNext"))), "back": int(bool(p.get("CanGoPrevious"))),
                "seek": int(bool(p.get("CanSeek")) and bool(m.get("mpris:length"))), "track": str(m.get("mpris:trackid") or ""),
                "commands": 1})   # shairport 5.6 also drives AirPlay 2 via MPRIS, with RemoteControl.Available false
        # the same video shows up twice (Firefox and Plasma's integration): better whoever carries the image
        found.sort(key=lambda t: (-t["plays"], not t["art"], t["bus"] != self.chosen))
        return found

    def current(self):
        """The player to show: the one playing; on a tie the previous one stays. None if everything is silent."""
        t = self.listing()
        if not t:
            self.chosen = None
            return None
        a = next((x for x in t if x["bus"] == self.force), t[0])
        self.chosen = a["bus"]
        a["pos"] = self.position(a, time.monotonic())
        return a

    def seek(self, ms):
        """SetPosition when the track has an id, otherwise a relative Seek (MPRIS wants microseconds)."""
        a = next((x for x in self.listing() if x["bus"] == self.chosen), None)
        if not a or not a["seek"]:
            return "The source does not allow it"
        ms = max(0, min(ms, a["duration"]))
        try:
            if a["track"] and not a["track"].endswith("NoTrack"):
                self.call(self.chosen, OGG, PLAYER, "SetPosition", GLib.Variant("(ox)", (a["track"], ms * 1000)), ms=3000)
            else:
                self.call(self.chosen, OGG, PLAYER, "Seek", GLib.Variant("(x)", ((ms - max(a["pos"], 0)) * 1000,)), ms=3000)
        except GLib.Error as e:
            return "The player is not responding" if "Timeout" in e.message else "The player refused the command"
        o = self.clock.get(self.chosen)
        if o:                                   # the box shows the new time at once, not after the next reading
            o["ms"], o["t"] = float(ms), time.monotonic()
        return None

    def position(self, a, now):
        """Milliseconds. Shairport often leaves Position at zero: then we count from when the track changed;
        -1 if the track had already started when we saw it (a made-up time is worse than no time)."""
        track = (a["title"], a["artist"], a["duration"])
        o = self.clock.get(a["bus"])
        if o is None or o["track"] != track:
            o = self.clock[a["bus"]] = {"track": track, "ms": 0.0 if o else None, "t": now, "plays": a["plays"]}
        if o["ms"] is not None and o["plays"]:
            o["ms"] += (now - o["t"]) * 1000
        o["t"], o["plays"] = now, a["plays"]
        # shairport updates Position only when the sender reports progress (start, seek, resume): a value that has not
        # changed is old, and taking it again would pull the clock back (2, 3, 2, 5, 7, 9, 8 s on the Pi)
        if a["pos"] > 1000 and a["pos"] != o.get("raw"):
            o["ms"] = float(a["pos"])
        o["raw"] = a["pos"]
        if o["ms"] is None or not a["duration"]:
            return -1
        return min(int(o["ms"]), a["duration"])

    def command(self, what, val=""):
        """Runs on the chosen player. Returns an error text, or None. seek: val = the new position in milliseconds."""
        if not self.chosen:
            return "Nothing playing"
        if what == "seek":
            return self.seek(int(val))
        method = {"play_pause": "PlayPause", "previous": "Previous", "next": "Next", "precedente": "Previous", "successivo": "Next"}.get(what)
        try:
            if method:
                self.call(self.chosen, OGG, PLAYER, method, ms=3000)
                return None
            p = self.everything(self.chosen, PLAYER)
            prop, v = {"mixed": ("Shuffle", GLib.Variant("b", not p.get("Shuffle"))),
                       "repeat": ("LoopStatus", GLib.Variant("s", ROUND.get(p.get("LoopStatus"), "Playlist")))}[what]
            self.call(self.chosen, OGG, "org.freedesktop.DBus.Properties", "Set",
                        GLib.Variant("(ssv)", (PLAYER, prop, v)), ms=3000)
            time.sleep(0.8)
            if self.everything(self.chosen, PLAYER).get(prop) == p.get(prop):
                self.senza.add((self.chosen, what))
                return "The source does not allow it"
            return None
        except GLib.Error as e:
            return "The player is not responding" if "Timeout" in e.message else "The player refused the command"


def borders(rate=44100, n=2048, bands=BANDS, bottom=45.0, high=15000.0):
    """FFT edges of `bands` logarithmic bands, at least one bin each."""
    import numpy as np
    b = (np.geomspace(bottom, high, bands + 1) * n / rate).astype(int)
    for i in range(1, len(b)):
        b[i] = max(b[i], b[i - 1] + 1)
    return b


def levels(samples, b, before=None, drop=0.80):
    """0..1 per band from int16 samples; `before` makes the bars fall gently."""
    import numpy as np
    x = samples.astype(np.float32) / 32768.0
    mag = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / len(x)
    out = []
    for i in range(len(b) - 1):
        db = 20 * np.log10(float(mag[b[i]:b[i + 1]].max()) + 1e-9)
        out.append(min(1.0, max(0.0, (db + 78.0) / 60.0)))
    return [max(v, p * drop) for v, p in zip(out, before)] if before else out


class Spectrum:
    """pw-record on the output's monitor, only while someone needs it."""
    N, STEP = 2048, 1470        # 46 ms window every 33 ms: 30 a second

    def __init__(self):
        self.values = [0.0] * BANDS
        self.proc = None
        self.wanted = False
        self.lock = threading.Lock()

    def active(self, si):
        with self.lock:
            self.wanted = si
            if si and (self.proc is None or self.proc.poll() is not None):
                self.proc = subprocess.Popen(
                    ["pw-record", "-a", "-P", "stream.capture.sink=true", "--rate", "44100", "--channels", "1",
                     "--format", "s16", "--latency", "20ms", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()
            elif not si and self.proc:
                self.proc.terminate()
                self.proc.wait()
                self.proc = None
                self.values = [0.0] * BANDS

    def read(self, proc):
        import numpy as np
        b, window = borders(n=self.N), np.zeros(self.N, dtype="<i2")
        while True:
            raw = proc.stdout.read(self.STEP * 2)
            if len(raw) < self.STEP * 2:
                return
            window = np.concatenate([window[self.STEP:], np.frombuffer(raw, dtype="<i2")])
            self.values = levels(window, b, self.values)

    def row(self):
        return ("F\t" + "".join("%02x" % int(v * 255) for v in self.values) + "\n").encode()


if __name__ == "__main__":
    import numpy as np
    b = borders()
    assert len(b) == BANDS + 1 and all(b[i + 1] > b[i] for i in range(BANDS))
    t = np.arange(2048) / 44100
    v = levels((np.sin(2 * np.pi * 1000 * t) * 20000).astype("<i2"), b)
    k = int(1000 * 2048 / 44100)
    assert b[v.index(max(v))] <= k + 1 and b[v.index(max(v)) + 1] >= k - 1
    assert max(levels(np.zeros(2048, "<i2"), b)) == 0
    L = Players()
    a = {"bus": "x", "title": "A", "artist": "", "duration": 200000, "pos": 0, "plays": 1}
    assert L.position(a, 10.0) == -1                       # already started: unknown
    a["title"] = "B"
    assert L.position(a, 20.0) == 0 and L.position(a, 25.0) == 5000
    a["plays"] = 0
    assert L.position(a, 26.0) == 6000 and L.position(a, 60.0) == 6000
    a["pos"] = 90000
    assert L.position(a, 61.0) == 90000
    a["plays"] = 1
    assert L.position(a, 64.0) == 90000 and L.position(a, 67.0) == 93000   # the same Position again: old, the clock goes on
    a["pos"] = 50000
    assert L.position(a, 68.0) == 50000                     # a new Position (a seek): taken
    print("ok", L.current())
