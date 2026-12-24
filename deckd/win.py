"""deckd on Windows: same protocol, same hub, only the modules that talk to the system differ.

It ALWAYS runs as the user (never administrator, never a service): nothing in here asks for higher rights.
Dependencies (in the project's venv): psutil, pycaw, winsdk. Windows, capture and touches are in windows_win.py.

- media: SMTC (Windows' media controls) instead of MPRIS
- volume and mute: pycaw (WASAPI) instead of wpctl
- PC state: psutil, nvidia-smi for the GPU (via pc.gpu, which already calls it)
"""
import asyncio
import base64
import ctypes
import io
import os
import re
import platform
import socket
import struct
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.coinit_flags = 0         # multithreaded COM (MTA), to be stated before importing comtypes: deckd works with many threads

import functions              # noqa: E402
import games                # noqa: E402
import media                 # noqa: E402
import pc                    # noqa: E402

try:
    import psutil
except ImportError:
    psutil = None


def home():
    """Configuration and data folder: NEVER on the C drive. CASADECK_HOME changes it; by default next to the project, outside the repo."""
    env = os.environ.get("CASADECK_HOME")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / ".config" / "carplay-deck-win"


def protect(p):
    """On Windows chmod 600 does not exist: the file sits in the user's folder and that is it."""
    return p


# ------------------------------------------------------------------ volume
class Volume:
    """Default output via WASAPI (pycaw). Every call reopens the device: the default output can change."""

    def _ep(self):
        from pycaw.pycaw import AudioUtilities
        d = AudioUtilities.GetSpeakers()
        return getattr(d, "EndpointVolume", None) or self._legacy(d)

    @staticmethod
    def _legacy(d):
        from comtypes import CLSCTX_ALL
        from ctypes import POINTER, cast
        from pycaw.pycaw import IAudioEndpointVolume
        return cast(d.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))

    def read(self):
        """(volume 0-100, mute 0/1) or None."""
        try:
            e = self._ep()
            return round(e.GetMasterVolumeLevelScalar() * 100), int(bool(e.GetMute()))
        except Exception:
            return None

    def set_to(self, pct):
        self._ep().SetMasterVolumeLevelScalar(max(0, min(100, int(pct))) / 100, None)

    def mute(self):
        e = self._ep()
        e.SetMute(0 if e.GetMute() else 1, None)

    def outputs(self, hidden, names):
        """The connected outputs, like PipeWire's: [{id, name, type, active}]."""
        from pycaw.constants import DEVICE_STATE, EDataFlow
        from pycaw.pycaw import AudioUtilities as A
        pred, r = A.GetSpeakers().id, []
        for d in A.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value):
            n = d.FriendlyName or d.id
            if not any(n.startswith(x) for x in hidden):
                r.append({"id": d.id, "name": names.get(d.id) or name_output(n), "kind": "tv" if VIDEO.search(n) else "speakers", "active": int(d.id == pred)})
        return sorted(r, key=lambda u: (-u["active"], u["kind"] == "tv", u["name"]))[:16]

    def choose(self, id_):
        from pycaw.pycaw import AudioUtilities as A
        A.SetDefaultDevice(id_)              # Windows moves the programs that use the default output by itself

    @staticmethod
    def streams(app, pid):
        """[(process, mute)] of the app's audio streams: like functions.streams, but the index is the process."""
        from pycaw.pycaw import AudioUtilities as A
        r = []
        for x in A.GetAllSessions():
            if x.ProcessId and (str(x.ProcessId) in pid or app_di_process(x.ProcessId)[0] == app["id"]):
                r.append((x.ProcessId, bool(x.SimpleAudioVolume.GetMute())))
        return r

    @staticmethod
    def mute_flusso(pid, si):
        from pycaw.pycaw import AudioUtilities as A
        for x in A.GetAllSessions():
            if x.ProcessId == pid:
                x.SimpleAudioVolume.SetMute(int(si), None)


VIDEO = re.compile(r"High Definition Audio|HDMI|DisplayPort|Digital Audio", re.I)


def name_output(n):
    """"Speakers (6- Dell AC511 USB SoundBar)" -> the speaker; "27E40 (NVIDIA High Definition Audio)" -> the monitor."""
    m = re.fullmatch(r"(.+?) \((?:\d+- )?(.+)\)", n)
    return n if not m else m[1] if VIDEO.search(m[2]) and not re.match(r"altoparlanti|speakers", m[1], re.I) else m[2]


# ------------------------------------------------------------------ spectrum
class Spectrum(media.Spectrum):
    """The default output listened back in loopback (WASAPI), only while someone needs it."""

    def active(self, si):
        with self.lock:
            if si and not (self.proc and self.proc.is_alive()):
                self.wanted = True
                self.proc = threading.Thread(target=self.read, daemon=True)
                self.proc.start()
            elif not si and self.proc:
                self.wanted = False
                self.proc.join(2)
                self.proc, self.values = None, [0.0] * media.BANDS

    def read(self, proc=None):
        import comtypes
        import numpy as np
        from pycaw.api.audioclient import IAudioClient
        from pycaw.pycaw import AudioUtilities as A

        class Taken(comtypes.IUnknown):          # IAudioCaptureClient: pycaw does not have it
            _iid_ = comtypes.GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
            _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetBuffer", (["out"], ctypes.POINTER(ctypes.c_void_p)), (["out"], ctypes.POINTER(ctypes.c_uint32)),
                                            (["out"], ctypes.POINTER(ctypes.c_uint32)), (["out"], ctypes.POINTER(ctypes.c_uint64)), (["out"], ctypes.POINTER(ctypes.c_uint64))),
                         comtypes.COMMETHOD([], comtypes.HRESULT, "ReleaseBuffer", (["in"], ctypes.c_uint32)),
                         comtypes.COMMETHOD([], comtypes.HRESULT, "GetNextPacketSize", (["out"], ctypes.POINTER(ctypes.c_uint32)))]
        while self.wanted:                       # one round per output: if the default one changes, start again from there
            try:
                d = A.GetSpeakers()
                c = d._dev.Activate(IAudioClient._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioClient)
                f = c.GetMixFormat()
                channels, rate, bit = f.contents.nChannels, f.contents.nSamplesPerSec, f.contents.wBitsPerSample
                c.Initialize(0, 0x00020000, 2000000, 0, f, None)            # condiviso, loopback, 200 ms
                taken = c.GetService(Taken._iid_).QueryInterface(Taken)
                c.Start()
                b, win, control = media.borders(rate=rate, n=self.N), np.zeros(self.N, dtype="<i2"), time.monotonic()
                while self.wanted:
                    time.sleep(0.033)
                    pieces = []
                    while taken.GetNextPacketSize():
                        p, n, flag, _, _ = taken.GetBuffer()
                        if flag & 2:             # declared silence
                            pieces.append(np.zeros(n, np.float32))
                        else:
                            x = np.frombuffer(ctypes.string_at(p, n * channels * bit // 8), "<f4" if bit == 32 else "<i2")
                            pieces.append(x.reshape(-1, channels).mean(1) * (1 if bit == 32 else 1 / 32768))
                        taken.ReleaseBuffer(n)
                    new = np.concatenate(pieces) if pieces else np.zeros(rate // 30, np.float32)      # nothing playing: no packets
                    win = np.concatenate([win, (np.clip(new, -1, 1) * 32767).astype("<i2")])[-self.N:]
                    self.values = media.levels(win, b, self.values)
                    if time.monotonic() - control > 2:
                        control = time.monotonic()
                        if A.GetSpeakers().id != d.id:
                            break
                c.Stop()
            except Exception as e:
                print("spectrum:", repr(e), flush=True)
                time.sleep(3)


# ------------------------------------------------------------------ media (SMTC)
STATES = {4: "Playing", 5: "Paused", 3: "Stopped", 2: "Stopped", 1: "Stopped", 0: "Stopped"}
NAMES_APP = {"spotify": "Spotify", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "zen": "Zen Browser", "vlc": "VLC",
            "applemusic": "Apple Music", "itunes": "iTunes", "music.ui": "Groove", "mpv": "mpv", "brave": "Brave"}


def _name_app(aumid):
    a = next((a for a in app_installed() if a["appid"].lower() == aumid.lower()), None)
    if a:
        return a["name"]
    n = aumid.lower().replace(".exe", "")
    for k, v in NAMES_APP.items():
        if k in n:
            return v
    return aumid.split("!")[0].split(".")[-1][:24] or "Windows"


class Players:
    """Same interface as media.Players (MPRIS): list, current, command, ..."""

    def __init__(self, keep=lambda: 600, system=False):
        self.keep, self.chosen, self.force = keep, None, None
        self.clock, self.played = {}, {}
        self.senza, self.arts = set(), {}
        self.ok = True
        try:
            from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
            self._M = M
        except ImportError:
            self._M, self.ok = None, False

    def remote(self):
        return 1

    def detach_stopped(self, after_s):
        return None

    def ha_shairport(self):
        return False

    def _run(self, coro):
        return asyncio.run(asyncio.wait_for(coro, 4))

    async def _art(self, chi, props):
        """The cover as a data URL. Re-read for 5 seconds: new title and image do not always arrive together."""
        k = (chi, props.title, props.artist)
        t, url = self.arts.get(k, (time.monotonic(), ""))
        if props.thumbnail and (not url or time.monotonic() - t < 5):
            try:
                from winsdk.windows.storage.streams import Buffer, InputStreamOptions
                f = await props.thumbnail.open_read_async()
                b = Buffer(f.size)
                await f.read_async(b, f.size, InputStreamOptions.READ_AHEAD)
                url = "data:image/jpeg;base64," + base64.b64encode(bytes(b)).decode() if f.size else ""
            except Exception:
                pass
        if len(self.arts) > 20:
            self.arts.clear()
        self.arts[k] = (t, url)
        return url

    async def _sessions(self):
        mgr = await self._M.request_async()
        r = []
        for s in mgr.get_sessions():
            try:
                props = await s.try_get_media_properties_async()
                pb, tl = s.get_playback_info(), s.get_timeline_properties()
                r.append((s, props, pb, tl, await self._art(s.source_app_user_model_id, props)))
            except Exception:
                continue
        return r

    def listing(self):
        if not self.ok:
            return []
        try:
            sess = self._run(self._sessions())
        except Exception:
            return []
        now, found = time.monotonic(), []
        for s, props, pb, tl, art in sess:
            aumid = s.source_app_user_model_id or ""
            state = STATES.get(int(pb.playback_status), "Stopped")
            title = props.title or ""
            bus = aumid
            if state == "Playing" or bus not in self.played:
                self.played[bus] = now
            t = self.keep()
            if state != "Playing" and not (title and state == "Paused" and (not t or now - self.played[bus] < t)):
                continue
            c = pb.controls
            duration = int(tl.end_time.total_seconds() * 1000) - int(tl.start_time.total_seconds() * 1000)
            pos = int(tl.position.total_seconds() * 1000)
            if state == "Playing":      # SMTC rarely updates the position: estimated from when it was read
                try:
                    pos += int((now_utc() - tl.last_updated_time.timestamp()) * 1000) if tl.last_updated_time.timestamp() > 0 else 0
                except Exception:
                    pass
            pos = max(0, min(pos, duration)) if duration > 0 else -1
            repeat = {0: 0, 1: 2, 2: 1}.get(int(pb.auto_repeat_mode), 0) if pb.auto_repeat_mode is not None else -1
            found.append({
                "bus": bus, "name": _name_app(aumid), "plays": int(state == "Playing"), "title": title, "artist": props.artist or "",
                "album": props.album_title or "", "art": art, "url": "", "duration": max(0, duration), "pos": pos,
                "mixed": -1 if pb.is_shuffle_active is None else int(bool(pb.is_shuffle_active)), "repeat": repeat,
                "forward": int(bool(c.is_next_enabled)), "back": int(bool(c.is_previous_enabled)),
                "seek": int(bool(c.is_playback_position_enabled) and duration > 0), "commands": 1})
        found.sort(key=lambda t: (-t["plays"], t["bus"] != self.chosen))
        return found

    def current(self):
        t = self.listing()
        if not t:
            self.chosen = None
            return None
        a = next((x for x in t if x["bus"] == self.force), t[0])
        self.chosen = a["bus"]
        return a

    async def _command(self, what, val=""):
        mgr = await self._M.request_async()
        s = next((x for x in mgr.get_sessions() if x.source_app_user_model_id == self.chosen), None)
        if s is None:
            return "The player is not responding"
        if what == "play_pause":
            ok = await s.try_toggle_play_pause_async()
        elif what in ("previous", "precedente"):
            ok = await s.try_skip_previous_async()
        elif what in ("next", "successivo"):
            ok = await s.try_skip_next_async()
        elif what == "seek":        # SMTC counts in 100 ns ticks, from the timeline's start
            tl = s.get_timeline_properties()
            ok = await s.try_change_playback_position_async(int(tl.start_time.total_seconds() * 1e7) + int(val) * 10000)
        elif what == "mixed":
            ok = await s.try_change_shuffle_active_async(not s.get_playback_info().is_shuffle_active)
        elif what == "repeat":
            m = int(s.get_playback_info().auto_repeat_mode or 0)
            ok = await s.try_change_auto_repeat_mode_async({0: 1, 1: 2, 2: 0}[m])   # none -> track -> list
        else:
            return "Unknown action"
        return None if ok else "The source does not allow it"

    def command(self, what, val=""):
        if not self.chosen:
            return "Nothing playing"
        try:
            return self._run(self._command(what, val))
        except Exception:
            return "The player is not responding"


def now_utc():
    return time.time()


# ------------------------------------------------------------------ PC state
def _disks():
    r = []
    for p in psutil.disk_partitions(all=False) if psutil else []:
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        r.append((p.mountpoint.rstrip("\\") or p.device, round(u.percent), u.free >> 20))
    return r


pc.disks = _disks          # pc.window() calls the module's functions: here in place of /proc/mounts


def _system():
    return {"so": f"Windows {platform.release()}", "kernel": platform.version(), "arch": platform.machine(), "logo": "microsoft-windows",
            "name": socket.gethostname(), "core": os.cpu_count() or 1}


def game_steam():
    """The Steam game running on Windows, in the format of functions.game_in_progress(), or None: a process running from a
    steamapps/common/<game> folder of a Steam library (Steam's folder is in the user's registry)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            base = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None
    libraries = [base]
    try:
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text(errors="replace"))]
    except OSError:
        pass
    folders = {}
    for lib in libraries:
        for m in lib.glob("steamapps/appmanifest_*.acf"):
            try:
                t = m.read_text(errors="replace")
                d = re.search(r'"installdir"\s+"([^"]+)"', t).group(1)
                folders[str(lib / "steamapps/common" / d).lower()] = (re.search(r'"appid"\s+"(\d+)"', t).group(1),
                                                                       re.search(r'"name"\s+"([^"]*)"', t).group(1))
            except (OSError, AttributeError):
                continue
    for p in psutil.process_iter(["pid", "exe", "create_time"]):
        exe = (p.info["exe"] or "").lower()
        for c, (i, name) in folders.items():
            if exe.startswith(c + "\\") and "steamwebhelper" not in exe and "redist" not in exe:
                img, logo = games.art(i)
                return {"id": i, "name": name, "since": int(p.info["create_time"]), "minutes": 0, "image": img, "logo": logo, "pid": p.info["pid"]}
    return None


# ---------------------------------------------------------------- apps (the Start apps folder, like the .desktop files on Linux)
_app = {"read": 0, "listing": []}
_app_lock, _processes = threading.Lock(), {}
ITA = {k.lower(): v for k, v in functions.ITA.items()}
NOT_APP = re.compile(r"unins|disinstalla|read ?me|leggimi|release notes|documentation|manuals|website|reset preferences|support center|\bhelp$|^visit ", re.I)


def app_installed():
    """[{id, name, appid, exe, process, start}] by name: all the Start apps, Store ones included. Re-read every 10 minutes."""
    with _app_lock:
        if time.time() - _app["read"] > 600:
            import comtypes.client
            entries, seen, r = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items(), set(), []
            for i in range(entries.Count):
                x = entries.Item(i)
                name, appid, exe = x.Name, x.Path, x.ExtendedProperty("System.Link.TargetParsingPath") or ""
                if NOT_APP.search(name) or re.search(r"^https?:|\.(url|txt|chm|html?|pdf)$", exe, re.I):
                    continue
                id_ = base = re.sub(r"[^\w.-]+", "-", name.lower()).strip("-")       # no spaces: it ends up in the Home tiles
                n = 2
                while id_ in seen:
                    id_, n = f"{base}-{n}", n + 1
                seen.add(id_)
                r.append({"id": id_, "name": name, "appid": appid, "exe": exe, "process": Path(exe).name.lower() if exe.lower().endswith(".exe") else "",
                          "argomenti": x.ExtendedProperty("System.Link.Arguments") or "", "start": ["shell:AppsFolder\\" + appid]})
            _app["listing"], _app["read"] = sorted(r, key=lambda a: a["name"].lower()), time.time()
        return _app["listing"]


def app_since_id(i):
    return next((dict(a) for a in app_installed() if a["id"] == str(i).lower()), None)


def app_pinned():
    """The apps pinned on the taskbar, and Steam."""
    import comtypes.client
    d = Path(os.environ["APPDATA"], "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar")
    r, c = [], comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace(str(d)) if d.is_dir() else None
    for i in range(c.Items().Count if c else 0):
        x = c.Items().Item(i)
        appid, exe = x.ExtendedProperty("System.AppUserModel.ID") or "", (x.ExtendedProperty("System.Link.TargetParsingPath") or "").lower()
        a = next((a for a in app_installed() if a["appid"] == appid), None) or next((a for a in app_installed() if exe and a["exe"].lower() == exe), None)
        if a and a["id"] not in [y["id"] for y in r]:
            r.append(dict(a))
    st = app_since_id("steam")
    return r + ([st] if st and "steam" not in [y["id"] for y in r] else [])


def _find_app(appid, exe):
    """The app of a window: by AppUserModelID, by program, or by the program's folder (Discord and Steam use another .exe)."""
    e, l = exe.lower(), app_installed()
    a = next((a for a in l if appid and a["appid"].lower() == appid.lower()), None) \
        or next((a for a in l if e and a["exe"].lower() == e and not a["argomenti"]), None)
    if not a and e and "\\steamapps\\" not in e and "\\windows\\" not in e:
        su = [a for a in l if a["process"] and not a["argomenti"] and "\\windows\\" not in a["exe"].lower() and e.startswith(a["exe"].lower().rsplit("\\", 1)[0] + "\\")]
        a = max(su, key=lambda a: len(a["exe"].rsplit("\\", 1)[0]), default=None)
    return a["id"] if a else ""


def app_di_process(pid):
    """(app id, program name without .exe)."""
    try:
        p = psutil.Process(pid)
        k = (pid, p.create_time())
        if k not in _processes:
            exe, h, n, b = p.exe(), ctypes.windll.kernel32.OpenProcess(0x1000, False, pid), wintypes.UINT(200), ctypes.create_unicode_buffer(200)
            appid = b.value if h and ctypes.windll.kernel32.GetApplicationUserModelId(h, ctypes.byref(n), b) == 0 else ""      # Store apps only
            if h:
                ctypes.windll.kernel32.CloseHandle(h)
            if len(_processes) > 500:
                _processes.clear()
            _processes[k] = (_find_app(appid, exe), Path(exe).stem.lower())
        return _processes[k]
    except (psutil.Error, OSError):
        return "", ""


def app_di_window(h, pid):
    """Installed web apps (WhatsApp Web, ...) share the .exe with the browser: the window's AppUserModelID tells them apart."""
    import comtypes
    from pycaw.api.mmdeviceapi import PROPERTYKEY
    from pycaw.api.mmdeviceapi.depend import IPropertyStore
    app, prog = app_di_process(pid)
    try:
        s = ctypes.POINTER(IPropertyStore)()
        ctypes.oledll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(h), ctypes.byref(IPropertyStore._iid_), ctypes.byref(s))
        k = PROPERTYKEY()
        k.fmtid, k.pid = comtypes.GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5
        appid = s.GetValue(k).GetValue()
        if isinstance(appid, str) and appid:
            return next((a["id"] for a in app_installed() if a["appid"].lower() == appid.lower()), app), prog
    except (OSError, comtypes.COMError):
        pass
    return app, prog


def app_icon(a):
    """PNG of the app icon (the Start one, 96 pixels), cached; b"" if it does not work."""
    f = home() / "icons" / (re.sub(r"[^\w.-]", "_", a["id"]) + "-96.png")
    if not f.exists():
        try:
            im = _image_shell("shell:AppsFolder\\" + a["appid"], 96)
        except OSError:
            return b""
        f.parent.mkdir(parents=True, exist_ok=True)
        im.save(f)
    return f.read_bytes()


def _image_shell(path, side):
    import comtypes
    from PIL import Image

    class Factory(comtypes.IUnknown):            # IShellItemImageFactory
        _iid_ = comtypes.GUID("{BCC18B79-BA16-442F-80C4-8A59C30C463B}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetImage", (["in"], wintypes.SIZE), (["in"], ctypes.c_int), (["out"], ctypes.POINTER(wintypes.HBITMAP)))]
    p, g = ctypes.POINTER(Factory)(), ctypes.windll.gdi32
    ctypes.oledll.shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(path), None, ctypes.byref(Factory._iid_), ctypes.byref(p))
    h = wintypes.HBITMAP(p.GetImage(wintypes.SIZE(side, side), 4))        # only the icon, never the preview
    dc = wintypes.HDC(ctypes.windll.user32.GetDC(None))
    try:
        head, px = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, side, -side, 1, 32, 0, 0, 0, 0, 0, 0), 64), ctypes.create_string_buffer(side * side * 4)
        if not g.GetDIBits(dc, h, 0, side, px, head, 0):
            raise OSError("unreadable icon")
    finally:
        ctypes.windll.user32.ReleaseDC(None, dc)
        g.DeleteObject(h)
    return Image.frombuffer("RGBA", (side, side), px.raw, "raw", "BGRa", 0, 1).convert("RGBA")


def actions(a):
    """[(text, command)]: the tasks the app puts in the taskbar's right-click menu (jump list), like the .desktop actions."""
    import comtypes
    from comtypes.shelllink import IShellLinkW, ShellLink
    from pycaw.api.mmdeviceapi import PROPERTYKEY
    from pycaw.api.mmdeviceapi.depend import IPropertyStore

    class Flusso(comtypes.IUnknown):              # IPersistStream
        _iid_ = comtypes.GUID("{00000109-0000-0000-C000-000000000046}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetClassID", (["in"], ctypes.c_void_p)), comtypes.COMMETHOD([], comtypes.HRESULT, "IsDirty"),
                     comtypes.COMMETHOD([], comtypes.HRESULT, "Load", (["in"], ctypes.POINTER(comtypes.IUnknown)))]
    crc = 0xFFFFFFFFFFFFFFFF                     # the file name is the CRC-64 of the AppUserModelID
    for b in a["appid"].upper().encode("utf-16-le"):
        crc ^= b
        for _ in range(8):
            crc = crc >> 1 ^ (0x92C64265D32139A4 if crc & 1 else 0)
    try:
        data = Path(os.environ["APPDATA"], f"Microsoft/Windows/Recent/CustomDestinations/{crc:x}.customDestinations-ms").read_bytes()
    except OSError:
        return []
    r, LNK = [], bytes.fromhex("4c0000000114020000000000c000000000000046")
    for piece in data[12:].split(bytes.fromhex("abfbbfba")):
        if piece[:4] != b"\x02\0\0\0":           # 2 = tasks; the other categories are recent files
            continue
        i = piece.find(LNK)
        while i >= 0 and len(r) < 12:
            try:
                f = ctypes.windll.shlwapi.SHCreateMemStream
                f.restype = ctypes.POINTER(comtypes.IUnknown)
                l = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
                l.QueryInterface(Flusso).Load(f(piece[i:], len(piece) - i))
                k = PROPERTYKEY()
                k.fmtid, k.pid = comtypes.GUID("{F29F85E0-4FF9-1068-AB91-08002B27B3D9}"), 2
                title = l.QueryInterface(IPropertyStore).GetValue(k).GetValue()
                if isinstance(title, str) and title.startswith("@"):
                    b = ctypes.create_unicode_buffer(200)
                    title = b.value if ctypes.windll.shlwapi.SHLoadIndirectString(ctypes.c_wchar_p(title), b, 200, None) == 0 else ""
                exe = os.path.expandvars(l.GetPath(0))
                if isinstance(title, str) and title and exe:
                    r.append((ITA.get(title.lower(), title), [exe, l.GetArguments()]))
            except (OSError, comtypes.COMError, ValueError):
                pass
            i = piece.find(LNK, i + 4)
    return r


def launch(cmd):
    """cmd: [Start app], ["steam", uri] or [program, arguments]: always Windows' interpreter, never a shell."""
    if cmd[0] == "steam":
        return open(cmd[1])
    h = ctypes.windll.shell32.ShellExecuteW
    h.restype = ctypes.c_void_p
    if (h(None, "open", cmd[0], cmd[1] if len(cmd) > 1 else None, None, 1) or 0) <= 32:
        raise OSError(cmd[0])


def app_close(a):
    """Without windows (in the notification area): the processes are asked to end. With windows windows_win takes care of it, like the X."""
    if a["id"] == "steam":
        return close_steam()
    for p in psutil.process_iter(["pid", "name", "username"]):
        if app_di_process(p.info["pid"])[0] == a["id"] and (p.info["name"] or "").lower() not in PROTECTED_WIN:
            try:
                p.terminate()
            except psutil.Error:
                pass


def descends(pid, since):
    try:
        return pid == since or since in [p.pid for p in psutil.Process(pid).parents()]
    except psutil.Error:
        return False


def open(url):
    """Only steam:// (Steam handles the protocol): nothing else is launched from a URL."""
    if url.startswith("steam://"):
        os.startfile(url)


def close_steam():
    open("steam://exit")


def timezone():
    """Windows' time zone with its IANA name (Europe/Rome), or ""."""
    try:
        from winsdk.windows.globalization import Calendar
        return Calendar().get_time_zone()
    except Exception:
        return ""


def route(ip):
    """"LAN", "Tailscale" or "Offline" to reach ip (no packet leaves: only the route is asked)."""
    import ipaddress
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((ip, 9))
        return "Tailscale" if ipaddress.ip_address(s.getsockname()[0]) in ipaddress.ip_network("100.64.0.0/10") else "LAN"
    except (OSError, ValueError):
        return "Offline"
    finally:
        s.close()


# ---------------------------------------------------------------- notifications: ours, and the other apps' messages
def listen_messages(m):
    """The messages for widget.Messages: the notification center's notifications. The "unread" ones are those still there."""
    asyncio.run(_listen_messages(m))


async def _listen_messages(m):
    from winsdk.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winsdk.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus as State
    l, seen = UserNotificationListener.current, set()
    while True:
        try:
            if l.get_access_status() == State.ALLOWED:       # granted from Settings > Privacy > Notifications
                count, now = {}, set()
                for n in sorted(await l.get_notifications_async(NotificationKinds.TOAST), key=lambda n: n.creation_time):
                    try:
                        k = m.which(f"{n.app_info.display_info.display_name} {n.app_info.app_user_model_id}")
                    except OSError:                          # the app is gone
                        continue
                    if not k:
                        continue
                    count[k] = count.get(k, 0) + 1
                    now.add(n.id)
                    b = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                    t = [x.text for x in b.get_text_elements()] if b and n.id not in seen else []
                    if len(t) > 1:
                        m.arrived(k, n.creation_time.timestamp(), t[0], " ".join(t[1:]))
                seen = now
                with m.lock:
                    m.not_read = count
        except Exception as e:
            print("messages:", repr(e), flush=True)
        await asyncio.sleep(3)


def notify(title, text):
    """A Windows notification. shortcut: it shows PowerShell's name; our own name needs an AppUserModelID registered in the registry."""
    try:
        from winsdk.windows.data.xml.dom import XmlDocument
        from winsdk.windows.ui.notifications import ToastNotification, ToastNotificationManager
        from xml.sax.saxutils import escape
        x = XmlDocument()
        x.load_xml(f'<toast><visual><binding template="ToastGeneric"><text>{escape(title)}</text><text>{escape(text)}</text></binding></visual></toast>')
        ToastNotificationManager.create_toast_notifier("{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe").show(ToastNotification(x))
    except Exception as e:
        print("notify:", repr(e), flush=True)


# ---------------------------------------------------------------- podcast
class Player:
    """Instead of mpv: Windows' player. It understands the few commands podcast.py sends to mpv and looks like a process."""

    def __init__(self, url, since, volume=1.0):
        from datetime import timedelta
        from winsdk.windows.foundation import Uri
        from winsdk.windows.media.core import MediaSource
        from winsdk.windows.media.playback import MediaPlayer
        self.td, self.finished, self.m = timedelta, None, MediaPlayer()
        self.m.command_manager.is_enabled = False            # otherwise it would show up twice among the players
        self.m.volume = volume
        self.m.add_media_ended(lambda *_: self._end(0))
        self.m.add_media_failed(lambda *_: self._end(1))
        if since:
            self.m.add_media_opened(lambda *_: self.ipc("seek", since))
        self.m.source = MediaSource.create_from_uri(Uri(url))
        self.m.play()

    def _end(self, rc):
        self.finished = rc

    def poll(self):
        return self.finished

    def terminate(self):
        self.finished = 0
        self.m.close()

    def ipc(self, what, *d):
        s = self.m.playback_session
        if what == "get_property":
            return {"time-pos": lambda: s.position.total_seconds(), "duration": lambda: s.natural_duration.total_seconds(),
                    "pause": lambda: int(s.playback_state) == 4}[d[0]]()
        if what == "seek":
            s.position = self.td(seconds=max(0, s.position.total_seconds() + d[0]))
        elif what == "cycle":
            self.m.play() if int(s.playback_state) == 4 else self.m.pause()


# ---------------------------------------------------------------- "services": the user's scheduled tasks, and the failed Windows services
_read = {}


def _every(k, seconds, f):
    """f() at most every so many seconds: the PC card is redrawn every 3."""
    if time.monotonic() - _read.get(k, (-1e9, None))[0] > seconds:
        try:
            _read[k] = (time.monotonic(), f())
        except Exception as e:
            print(k, repr(e), flush=True)
            _read[k] = (time.monotonic(), [])
    return _read[k][1]


def _activity():
    import comtypes.client
    s = comtypes.client.CreateObject("Schedule.Service", dynamic=True)
    s.Connect()
    return s.GetFolder("\\")


def _services():
    r, t = [], _activity().GetTasks(0)
    for i in range(1, t.Count + 1):
        x = t.Item(i)
        n = x.Name
        if (x.Definition.Principal.UserId or "").rsplit("\\", 1)[-1].lower() != os.environ["USERNAME"].lower() or n.startswith(("casa-deck", "MicrosoftEdgeUpdate")) or not x.Enabled:
            continue
        r.append((n + ".service", "active" if x.State == 4 else "inactive", "", ""))      # the box removes ".service"
    return sorted(r, key=lambda x: (x[1] != "active", x[0]))


def _broken():
    import comtypes.client
    q = comtypes.client.CoGetObject("winmgmts:root\\cimv2", dynamic=True).ExecQuery(
        "SELECT DisplayName FROM Win32_Service WHERE StartMode='Auto' AND State='Stopped' AND ExitCode<>0 AND ExitCode<>1077")     # 1077: never started
    return [q.ItemIndex(i).DisplayName for i in range(q.Count)]


pc.services = lambda: _every("services", 5, _services)
pc.services_broken = lambda: _every("broken", 60, _broken)


class Machine(pc.Machine):
    def __init__(self):
        super().__init__()
        self.fixed = _system()

    def state(self):
        m, d = psutil.virtual_memory(), psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        b = psutil.sensors_battery()
        self.last = {**self.fixed, "batt": round(b.percent) if b else -1, "batt_state": ("charging" if b.power_plugged else "on battery") if b else "",
                       "cpu": round(psutil.cpu_percent(None)), "mem": round((m.total - m.available) / 1048576), "maxmem": round(m.total / 1048576),
                       "disk": round(d.percent), "temp": -1, "on_since": int(time.time() - psutil.boot_time())}
        return self.last

    def processes(self):
        """By program name (Chrome, Steam... have dozens of processes): [{pid, start, name, n, cpu, mem, mine, big}]."""
        mine, core, r = psutil.Process().username(), self.fixed["core"], {}
        for p in psutil.process_iter(["pid", "name", "create_time", "memory_info", "username"]):
            try:
                i = p.info
                n = (i["name"] or "?")
                if i["pid"] in (0, 4) or not i["memory_info"]:
                    continue
                g = r.setdefault(n.lower(), {"pid": i["pid"], "start": int(i["create_time"]), "name": n[:-4] if n.lower().endswith(".exe") else n,
                                             "n": 0, "cpu": 0.0, "mem": 0.0, "mine": i["username"] == mine, "grosso": (0, "")})
                mb = i["memory_info"].rss / 1048576
                g["n"] += 1
                g["mem"] += mb
                if (mb, n) > g["grosso"]:
                    g["grosso"], g["pid"], g["start"] = (mb, n), i["pid"], int(i["create_time"])
                g["cpu"] += p.cpu_percent(None) / core
            except (psutil.Error, OSError):
                continue
        return sorted(r.values(), key=lambda g: (-round(g["cpu"]), -g["mem"]))

    def finish(self, pid, start):
        try:
            p = psutil.Process(pid)
            if int(p.create_time()) != start:
                return "The process has already ended"
            if pid == os.getpid() or p.name().lower() in PROTECTED_WIN or p.username() != psutil.Process().username():
                return "This process cannot be closed"
            p.terminate()
        except psutil.NoSuchProcess:
            return "The process has already ended"
        except psutil.Error:
            return "This process cannot be closed"

    def restart_service(self, unit):
        if unit not in [x[0] for x in pc.services()]:
            return "Unknown service"      # only the user's tasks, never system services
        try:
            x = _activity().GetTask(unit[:-8])
            x.Stop(0)
            x.Run("")
        except Exception as e:
            return f"{unit[:-8]}: not restarted ({e.__class__.__name__})"

    def can(self):
        if self.energy is None:
            # suspend/restart/shut down without rights: they are granted to the logged-in user
            sleep = {"suspend": [sys.executable, "-c", "import ctypes; ctypes.windll.powrprof.SetSuspendState(0, 0, 0)"]}
            self.energy = {**(sleep if ctypes.windll.powrprof.IsPwrSuspendAllowed() else {}), "reboot": ["shutdown", "/r", "/t", "5"], "poweroff": ["shutdown", "/s", "/t", "5"]}
        return self.energy


PROTECTED_WIN = {"system", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "smss.exe", "svchost.exe", "explorer.exe",
                "dwm.exe", "fontdrvhost.exe", "python.exe", "pythonw.exe"}


# ------------------------------------------------------------------ network
def addresses(port):
    """This PC's home IPv4s, as "ip:port" (no loopback, no Tailscale, no 192.168.7.x cable, no virtual adapters)."""
    import ipaddress
    ts, r = ipaddress.ip_network("100.64.0.0/10"), []
    for name, lista in (psutil.net_if_addrs() if psutil else {}).items():
        if any(x in name.lower() for x in ("vethernet", "wsl", "docker", "tailscale", "virtualbox", "vmware", "loopback", "bluetooth")):
            continue
        for a in lista:
            if a.family != socket.AF_INET or a.address.startswith(("127.", "169.254.", "192.168.7.")):
                continue
            if ipaddress.ip_address(a.address) in ts:
                continue
            r.append(f"{a.address}:{port}")
    return r

