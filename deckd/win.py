"""deckd su Windows: stesso protocollo, stesso hub, solo i moduli che parlano col sistema sono diversi.

Gira SEMPRE come utente (mai amministratore, mai servizio): niente che qui dentro chieda diritti piu' alti.
Dipendenze (nel venv del progetto): psutil, pycaw, winsdk. Finestre, cattura e tocchi stanno in finestre_win.py.

- media: SMTC (i controlli multimediali di Windows) al posto di MPRIS
- volume e muto: pycaw (WASAPI) al posto di wpctl
- stato del PC: psutil, nvidia-smi per la GPU (via pc.gpu, che lo chiama gia')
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

sys.coinit_flags = 0         # COM a piu' thread (MTA), da dire prima di importare comtypes: deckd lavora con molti thread

import funzioni              # noqa: E402
import giochi                # noqa: E402
import media                 # noqa: E402
import pc                    # noqa: E402

try:
    import psutil
except ImportError:
    psutil = None


def casa():
    """Cartella di configurazione e dati: MAI sul disco C. CASADECK_HOME la cambia; di base accanto al progetto, fuori dal repo."""
    env = os.environ.get("CASADECK_HOME")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / ".config" / "carplay-deck-win"


def proteggi(p):
    """Su Windows chmod 600 non esiste: il file sta nella cartella dell'utente e basta."""
    return p


# ------------------------------------------------------------------ volume
class Volume:
    """Uscita predefinita via WASAPI (pycaw). Ogni chiamata riapre il dispositivo: l'uscita predefinita puo' cambiare."""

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

    def leggi(self):
        """(volume 0-100, muto 0/1) o None."""
        try:
            e = self._ep()
            return round(e.GetMasterVolumeLevelScalar() * 100), int(bool(e.GetMute()))
        except Exception:
            return None

    def imposta(self, pct):
        self._ep().SetMasterVolumeLevelScalar(max(0, min(100, int(pct))) / 100, None)

    def muto(self):
        e = self._ep()
        e.SetMute(0 if e.GetMute() else 1, None)

    def uscite(self, nascoste, nomi):
        """Le uscite collegate, come quelle di PipeWire: [{id, nome, tipo, attiva}]."""
        from pycaw.constants import DEVICE_STATE, EDataFlow
        from pycaw.pycaw import AudioUtilities as A
        pred, r = A.GetSpeakers().id, []
        for d in A.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value):
            n = d.FriendlyName or d.id
            if not any(n.startswith(x) for x in nascoste):
                r.append({"id": d.id, "nome": nomi.get(d.id) or nome_uscita(n), "tipo": "tv" if VIDEO.search(n) else "casse", "attiva": int(d.id == pred)})
        return sorted(r, key=lambda u: (-u["attiva"], u["tipo"] == "tv", u["nome"]))[:16]

    def scegli(self, id_):
        from pycaw.pycaw import AudioUtilities as A
        A.SetDefaultDevice(id_)              # Windows sposta da solo i programmi che usano l'uscita predefinita

    @staticmethod
    def flussi(app, pid):
        """[(processo, muto)] dei flussi audio dell'app: come funzioni.flussi, ma l'indice e' il processo."""
        from pycaw.pycaw import AudioUtilities as A
        r = []
        for x in A.GetAllSessions():
            if x.ProcessId and (str(x.ProcessId) in pid or app_di_processo(x.ProcessId)[0] == app["id"]):
                r.append((x.ProcessId, bool(x.SimpleAudioVolume.GetMute())))
        return r

    @staticmethod
    def muto_flusso(pid, si):
        from pycaw.pycaw import AudioUtilities as A
        for x in A.GetAllSessions():
            if x.ProcessId == pid:
                x.SimpleAudioVolume.SetMute(int(si), None)


VIDEO = re.compile(r"High Definition Audio|HDMI|DisplayPort|Digital Audio", re.I)


def nome_uscita(n):
    """"Altoparlanti (6- Dell AC511 USB SoundBar)" -> la cassa; "27E40 (NVIDIA High Definition Audio)" -> il monitor."""
    m = re.fullmatch(r"(.+?) \((?:\d+- )?(.+)\)", n)
    return n if not m else m[1] if VIDEO.search(m[2]) and not re.match(r"altoparlanti|speakers", m[1], re.I) else m[2]


# ------------------------------------------------------------------ spettro
class Spettro(media.Spettro):
    """L'uscita predefinita riascoltata in loopback (WASAPI), solo finche' serve a qualcuno."""

    def attiva(self, si):
        with self.lock:
            if si and not (self.proc and self.proc.is_alive()):
                self.voluto = True
                self.proc = threading.Thread(target=self.leggi, daemon=True)
                self.proc.start()
            elif not si and self.proc:
                self.voluto = False
                self.proc.join(2)
                self.proc, self.valori = None, [0.0] * media.BANDE

    def leggi(self, proc=None):
        import comtypes
        import numpy as np
        from pycaw.api.audioclient import IAudioClient
        from pycaw.pycaw import AudioUtilities as A

        class Preso(comtypes.IUnknown):          # IAudioCaptureClient: pycaw non ce l'ha
            _iid_ = comtypes.GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
            _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetBuffer", (["out"], ctypes.POINTER(ctypes.c_void_p)), (["out"], ctypes.POINTER(ctypes.c_uint32)),
                                            (["out"], ctypes.POINTER(ctypes.c_uint32)), (["out"], ctypes.POINTER(ctypes.c_uint64)), (["out"], ctypes.POINTER(ctypes.c_uint64))),
                         comtypes.COMMETHOD([], comtypes.HRESULT, "ReleaseBuffer", (["in"], ctypes.c_uint32)),
                         comtypes.COMMETHOD([], comtypes.HRESULT, "GetNextPacketSize", (["out"], ctypes.POINTER(ctypes.c_uint32)))]
        while self.voluto:                       # un giro per ogni uscita: se cambia quella predefinita si riparte da li'
            try:
                d = A.GetSpeakers()
                c = d._dev.Activate(IAudioClient._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioClient)
                f = c.GetMixFormat()
                canali, rate, bit = f.contents.nChannels, f.contents.nSamplesPerSec, f.contents.wBitsPerSample
                c.Initialize(0, 0x00020000, 2000000, 0, f, None)            # condiviso, loopback, 200 ms
                preso = c.GetService(Preso._iid_).QueryInterface(Preso)
                c.Start()
                b, fin, controllo = media.bordi(rate=rate, n=self.N), np.zeros(self.N, dtype="<i2"), time.monotonic()
                while self.voluto:
                    time.sleep(0.033)
                    pezzi = []
                    while preso.GetNextPacketSize():
                        p, n, flag, _, _ = preso.GetBuffer()
                        if flag & 2:             # silenzio dichiarato
                            pezzi.append(np.zeros(n, np.float32))
                        else:
                            x = np.frombuffer(ctypes.string_at(p, n * canali * bit // 8), "<f4" if bit == 32 else "<i2")
                            pezzi.append(x.reshape(-1, canali).mean(1) * (1 if bit == 32 else 1 / 32768))
                        preso.ReleaseBuffer(n)
                    nuovi = np.concatenate(pezzi) if pezzi else np.zeros(rate // 30, np.float32)      # niente suona: niente pacchetti
                    fin = np.concatenate([fin, (np.clip(nuovi, -1, 1) * 32767).astype("<i2")])[-self.N:]
                    self.valori = media.livelli(fin, b, self.valori)
                    if time.monotonic() - controllo > 2:
                        controllo = time.monotonic()
                        if A.GetSpeakers().id != d.id:
                            break
                c.Stop()
            except Exception as e:
                print("spettro:", repr(e), flush=True)
                time.sleep(3)


# ------------------------------------------------------------------ media (SMTC)
STATI = {4: "Playing", 5: "Paused", 3: "Stopped", 2: "Stopped", 1: "Stopped", 0: "Stopped"}
NOMI_APP = {"spotify": "Spotify", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "zen": "Zen Browser", "vlc": "VLC",
            "applemusic": "Apple Music", "itunes": "iTunes", "music.ui": "Groove", "mpv": "mpv", "brave": "Brave"}


def _nome_app(aumid):
    a = next((a for a in app_installate() if a["appid"].lower() == aumid.lower()), None)
    if a:
        return a["nome"]
    n = aumid.lower().replace(".exe", "")
    for k, v in NOMI_APP.items():
        if k in n:
            return v
    return aumid.split("!")[0].split(".")[-1][:24] or "Windows"


class Lettori:
    """Stessa interfaccia di media.Lettori (MPRIS): elenco, attuale, comando, ..."""

    def __init__(self, tieni=lambda: 600, sistema=False):
        self.tieni, self.scelto, self.forza = tieni, None, None
        self.orologio, self.suonava = {}, {}
        self.senza, self.arti = set(), {}
        self.ok = True
        try:
            from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
            self._M = M
        except ImportError:
            self._M, self.ok = None, False

    def telecomando(self):
        return 1

    def stacca_fermo(self, dopo_s):
        return None

    def ha_shairport(self):
        return False

    def _corri(self, coro):
        return asyncio.run(asyncio.wait_for(coro, 4))

    async def _arte(self, chi, props):
        """La copertina come data URL. Si rilegge per 5 secondi: titolo e immagine nuovi non arrivano sempre insieme."""
        k = (chi, props.title, props.artist)
        t, url = self.arti.get(k, (time.monotonic(), ""))
        if props.thumbnail and (not url or time.monotonic() - t < 5):
            try:
                from winsdk.windows.storage.streams import Buffer, InputStreamOptions
                f = await props.thumbnail.open_read_async()
                b = Buffer(f.size)
                await f.read_async(b, f.size, InputStreamOptions.READ_AHEAD)
                url = "data:image/jpeg;base64," + base64.b64encode(bytes(b)).decode() if f.size else ""
            except Exception:
                pass
        if len(self.arti) > 20:
            self.arti.clear()
        self.arti[k] = (t, url)
        return url

    async def _sessioni(self):
        mgr = await self._M.request_async()
        r = []
        for s in mgr.get_sessions():
            try:
                props = await s.try_get_media_properties_async()
                pb, tl = s.get_playback_info(), s.get_timeline_properties()
                r.append((s, props, pb, tl, await self._arte(s.source_app_user_model_id, props)))
            except Exception:
                continue
        return r

    def elenco(self):
        if not self.ok:
            return []
        try:
            sess = self._corri(self._sessioni())
        except Exception:
            return []
        ora, trovati = time.monotonic(), []
        for s, props, pb, tl, arte in sess:
            aumid = s.source_app_user_model_id or ""
            stato = STATI.get(int(pb.playback_status), "Stopped")
            titolo = props.title or ""
            bus = aumid
            if stato == "Playing" or bus not in self.suonava:
                self.suonava[bus] = ora
            t = self.tieni()
            if stato != "Playing" and not (titolo and stato == "Paused" and (not t or ora - self.suonava[bus] < t)):
                continue
            c = pb.controls
            durata = int(tl.end_time.total_seconds() * 1000) - int(tl.start_time.total_seconds() * 1000)
            pos = int(tl.position.total_seconds() * 1000)
            if stato == "Playing":      # SMTC aggiorna la posizione di rado: si stima da quando e' stata letta
                try:
                    pos += int((ora_utc() - tl.last_updated_time.timestamp()) * 1000) if tl.last_updated_time.timestamp() > 0 else 0
                except Exception:
                    pass
            pos = max(0, min(pos, durata)) if durata > 0 else -1
            ripeti = {0: 0, 1: 2, 2: 1}.get(int(pb.auto_repeat_mode), 0) if pb.auto_repeat_mode is not None else -1
            trovati.append({
                "bus": bus, "nome": _nome_app(aumid), "suona": int(stato == "Playing"), "titolo": titolo, "artista": props.artist or "",
                "album": props.album_title or "", "art": arte, "url": "", "durata": max(0, durata), "pos": pos,
                "misto": -1 if pb.is_shuffle_active is None else int(bool(pb.is_shuffle_active)), "ripeti": ripeti,
                "avanti": int(bool(c.is_next_enabled)), "indietro": int(bool(c.is_previous_enabled)), "comandi": 1})
        trovati.sort(key=lambda t: (-t["suona"], t["bus"] != self.scelto))
        return trovati

    def attuale(self):
        t = self.elenco()
        if not t:
            self.scelto = None
            return None
        a = next((x for x in t if x["bus"] == self.forza), t[0])
        self.scelto = a["bus"]
        return a

    async def _comanda(self, cosa):
        mgr = await self._M.request_async()
        s = next((x for x in mgr.get_sessions() if x.source_app_user_model_id == self.scelto), None)
        if s is None:
            return "Il lettore non risponde"
        if cosa == "play_pausa":
            ok = await s.try_toggle_play_pause_async()
        elif cosa == "precedente":
            ok = await s.try_skip_previous_async()
        elif cosa == "successivo":
            ok = await s.try_skip_next_async()
        elif cosa == "misto":
            ok = await s.try_change_shuffle_active_async(not s.get_playback_info().is_shuffle_active)
        elif cosa == "ripeti":
            m = int(s.get_playback_info().auto_repeat_mode or 0)
            ok = await s.try_change_auto_repeat_mode_async({0: 1, 1: 2, 2: 0}[m])   # nessuno -> brano -> lista
        else:
            return "Azione non prevista"
        return None if ok else "La sorgente non lo permette"

    def comando(self, cosa):
        if not self.scelto:
            return "Nessun lettore attivo"
        try:
            return self._corri(self._comanda(cosa))
        except Exception:
            return "Il lettore non risponde"


def ora_utc():
    return time.time()


# ------------------------------------------------------------------ stato del PC
def _dischi():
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


pc.dischi = _dischi          # pc.finestra() chiama le funzioni del modulo: qui al posto di /proc/mounts


def _sistema():
    return {"so": f"Windows {platform.release()}", "kernel": platform.version(), "arch": platform.machine(), "logo": "microsoft-windows",
            "nome": socket.gethostname(), "core": os.cpu_count() or 1}


def gioco_steam():
    """Il gioco Steam in corso su Windows, nel formato di funzioni.gioco_in_corso(), o None: un processo che gira da una
    cartella steamapps/common/<gioco> di una libreria di Steam (la cartella di Steam e' nel registro dell'utente)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            base = Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        return None
    librerie = [base]
    try:
        librerie += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text(errors="replace"))]
    except OSError:
        pass
    cartelle = {}
    for lib in librerie:
        for m in lib.glob("steamapps/appmanifest_*.acf"):
            try:
                t = m.read_text(errors="replace")
                d = re.search(r'"installdir"\s+"([^"]+)"', t).group(1)
                cartelle[str(lib / "steamapps/common" / d).lower()] = (re.search(r'"appid"\s+"(\d+)"', t).group(1),
                                                                       re.search(r'"name"\s+"([^"]*)"', t).group(1))
            except (OSError, AttributeError):
                continue
    for p in psutil.process_iter(["pid", "exe", "create_time"]):
        exe = (p.info["exe"] or "").lower()
        for c, (i, nome) in cartelle.items():
            if exe.startswith(c + "\\") and "steamwebhelper" not in exe and "redist" not in exe:
                img, logo = giochi.arte(i)
                return {"id": i, "nome": nome, "da": int(p.info["create_time"]), "minuti": 0, "immagine": img, "logo": logo, "pid": p.info["pid"]}
    return None


# ---------------------------------------------------------------- app (la cartella delle app di Start, come i .desktop su Linux)
_app = {"letto": 0, "elenco": []}
_app_blocco, _processi = threading.Lock(), {}
ITA = {k.lower(): v for k, v in funzioni.ITA.items()}
NON_APP = re.compile(r"unins|disinstalla|read ?me|leggimi|release notes|documentation|manuals|website|reset preferences|support center|\bhelp$|^visit ", re.I)


def app_installate():
    """[{id, nome, appid, exe, processo, avvia}] per nome: tutte le app di Start, anche quelle dello Store. Riletto ogni 10 minuti."""
    with _app_blocco:
        if time.time() - _app["letto"] > 600:
            import comtypes.client
            voci, visti, r = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items(), set(), []
            for i in range(voci.Count):
                x = voci.Item(i)
                nome, appid, exe = x.Name, x.Path, x.ExtendedProperty("System.Link.TargetParsingPath") or ""
                if NON_APP.search(nome) or re.search(r"^https?:|\.(url|txt|chm|html?|pdf)$", exe, re.I):
                    continue
                id_ = base = re.sub(r"[^\w.-]+", "-", nome.lower()).strip("-")       # senza spazi: finisce nei riquadri di Casa
                n = 2
                while id_ in visti:
                    id_, n = f"{base}-{n}", n + 1
                visti.add(id_)
                r.append({"id": id_, "nome": nome, "appid": appid, "exe": exe, "processo": Path(exe).name.lower() if exe.lower().endswith(".exe") else "",
                          "argomenti": x.ExtendedProperty("System.Link.Arguments") or "", "avvia": ["shell:AppsFolder\\" + appid]})
            _app["elenco"], _app["letto"] = sorted(r, key=lambda a: a["nome"].lower()), time.time()
        return _app["elenco"]


def app_da_id(i):
    return next((dict(a) for a in app_installate() if a["id"] == str(i).lower()), None)


def app_fissate():
    """Le app fissate sulla barra delle applicazioni, e Steam."""
    import comtypes.client
    d = Path(os.environ["APPDATA"], "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar")
    r, c = [], comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace(str(d)) if d.is_dir() else None
    for i in range(c.Items().Count if c else 0):
        x = c.Items().Item(i)
        appid, exe = x.ExtendedProperty("System.AppUserModel.ID") or "", (x.ExtendedProperty("System.Link.TargetParsingPath") or "").lower()
        a = next((a for a in app_installate() if a["appid"] == appid), None) or next((a for a in app_installate() if exe and a["exe"].lower() == exe), None)
        if a and a["id"] not in [y["id"] for y in r]:
            r.append(dict(a))
    st = app_da_id("steam")
    return r + ([st] if st and "steam" not in [y["id"] for y in r] else [])


def _trova_app(appid, exe):
    """L'app di una finestra: per AppUserModelID, per programma, o per la cartella del programma (Discord e Steam usano un altro .exe)."""
    e, l = exe.lower(), app_installate()
    a = next((a for a in l if appid and a["appid"].lower() == appid.lower()), None) \
        or next((a for a in l if e and a["exe"].lower() == e and not a["argomenti"]), None)
    if not a and e and "\\steamapps\\" not in e and "\\windows\\" not in e:
        su = [a for a in l if a["processo"] and not a["argomenti"] and "\\windows\\" not in a["exe"].lower() and e.startswith(a["exe"].lower().rsplit("\\", 1)[0] + "\\")]
        a = max(su, key=lambda a: len(a["exe"].rsplit("\\", 1)[0]), default=None)
    return a["id"] if a else ""


def app_di_processo(pid):
    """(id dell'app, nome del programma senza .exe)."""
    try:
        p = psutil.Process(pid)
        k = (pid, p.create_time())
        if k not in _processi:
            exe, h, n, b = p.exe(), ctypes.windll.kernel32.OpenProcess(0x1000, False, pid), wintypes.UINT(200), ctypes.create_unicode_buffer(200)
            appid = b.value if h and ctypes.windll.kernel32.GetApplicationUserModelId(h, ctypes.byref(n), b) == 0 else ""      # solo le app dello Store
            if h:
                ctypes.windll.kernel32.CloseHandle(h)
            if len(_processi) > 500:
                _processi.clear()
            _processi[k] = (_trova_app(appid, exe), Path(exe).stem.lower())
        return _processi[k]
    except (psutil.Error, OSError):
        return "", ""


def app_di_finestra(h, pid):
    """Le app web installate (WhatsApp Web, ...) condividono il .exe col browser: le distingue l'AppUserModelID della finestra."""
    import comtypes
    from pycaw.api.mmdeviceapi import PROPERTYKEY
    from pycaw.api.mmdeviceapi.depend import IPropertyStore
    app, prog = app_di_processo(pid)
    try:
        s = ctypes.POINTER(IPropertyStore)()
        ctypes.oledll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(h), ctypes.byref(IPropertyStore._iid_), ctypes.byref(s))
        k = PROPERTYKEY()
        k.fmtid, k.pid = comtypes.GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5
        appid = s.GetValue(k).GetValue()
        if isinstance(appid, str) and appid:
            return next((a["id"] for a in app_installate() if a["appid"].lower() == appid.lower()), app), prog
    except (OSError, comtypes.COMError):
        pass
    return app, prog


def app_icona(a):
    """PNG dell'icona dell'app (quella di Start, 96 pixel), tenuto in cache; b"" se non si riesce."""
    f = casa() / "icone" / (re.sub(r"[^\w.-]", "_", a["id"]) + "-96.png")
    if not f.exists():
        try:
            im = _immagine_shell("shell:AppsFolder\\" + a["appid"], 96)
        except OSError:
            return b""
        f.parent.mkdir(parents=True, exist_ok=True)
        im.save(f)
    return f.read_bytes()


def _immagine_shell(percorso, lato):
    import comtypes
    from PIL import Image

    class Fabbrica(comtypes.IUnknown):            # IShellItemImageFactory
        _iid_ = comtypes.GUID("{BCC18B79-BA16-442F-80C4-8A59C30C463B}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetImage", (["in"], wintypes.SIZE), (["in"], ctypes.c_int), (["out"], ctypes.POINTER(wintypes.HBITMAP)))]
    p, g = ctypes.POINTER(Fabbrica)(), ctypes.windll.gdi32
    ctypes.oledll.shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(percorso), None, ctypes.byref(Fabbrica._iid_), ctypes.byref(p))
    h = wintypes.HBITMAP(p.GetImage(wintypes.SIZE(lato, lato), 4))        # solo l'icona, mai l'anteprima
    dc = wintypes.HDC(ctypes.windll.user32.GetDC(None))
    try:
        testa, px = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, lato, -lato, 1, 32, 0, 0, 0, 0, 0, 0), 64), ctypes.create_string_buffer(lato * lato * 4)
        if not g.GetDIBits(dc, h, 0, lato, px, testa, 0):
            raise OSError("icona illeggibile")
    finally:
        ctypes.windll.user32.ReleaseDC(None, dc)
        g.DeleteObject(h)
    return Image.frombuffer("RGBA", (lato, lato), px.raw, "raw", "BGRa", 0, 1).convert("RGBA")


def azioni(a):
    """[(testo, comando)]: le attivita' che l'app mette nel menu del tasto destro sulla barra (jump list), come le azioni dei .desktop."""
    import comtypes
    from comtypes.shelllink import IShellLinkW, ShellLink
    from pycaw.api.mmdeviceapi import PROPERTYKEY
    from pycaw.api.mmdeviceapi.depend import IPropertyStore

    class Flusso(comtypes.IUnknown):              # IPersistStream
        _iid_ = comtypes.GUID("{00000109-0000-0000-C000-000000000046}")
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "GetClassID", (["in"], ctypes.c_void_p)), comtypes.COMMETHOD([], comtypes.HRESULT, "IsDirty"),
                     comtypes.COMMETHOD([], comtypes.HRESULT, "Load", (["in"], ctypes.POINTER(comtypes.IUnknown)))]
    crc = 0xFFFFFFFFFFFFFFFF                     # il nome del file e' il CRC-64 dell'AppUserModelID
    for b in a["appid"].upper().encode("utf-16-le"):
        crc ^= b
        for _ in range(8):
            crc = crc >> 1 ^ (0x92C64265D32139A4 if crc & 1 else 0)
    try:
        dati = Path(os.environ["APPDATA"], f"Microsoft/Windows/Recent/CustomDestinations/{crc:x}.customDestinations-ms").read_bytes()
    except OSError:
        return []
    r, LNK = [], bytes.fromhex("4c0000000114020000000000c000000000000046")
    for pezzo in dati[12:].split(bytes.fromhex("abfbbfba")):
        if pezzo[:4] != b"\x02\0\0\0":           # 2 = attivita'; le altre categorie sono file recenti
            continue
        i = pezzo.find(LNK)
        while i >= 0 and len(r) < 12:
            try:
                f = ctypes.windll.shlwapi.SHCreateMemStream
                f.restype = ctypes.POINTER(comtypes.IUnknown)
                l = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
                l.QueryInterface(Flusso).Load(f(pezzo[i:], len(pezzo) - i))
                k = PROPERTYKEY()
                k.fmtid, k.pid = comtypes.GUID("{F29F85E0-4FF9-1068-AB91-08002B27B3D9}"), 2
                titolo = l.QueryInterface(IPropertyStore).GetValue(k).GetValue()
                if isinstance(titolo, str) and titolo.startswith("@"):
                    b = ctypes.create_unicode_buffer(200)
                    titolo = b.value if ctypes.windll.shlwapi.SHLoadIndirectString(ctypes.c_wchar_p(titolo), b, 200, None) == 0 else ""
                exe = os.path.expandvars(l.GetPath(0))
                if isinstance(titolo, str) and titolo and exe:
                    r.append((ITA.get(titolo.lower(), titolo), [exe, l.GetArguments()]))
            except (OSError, comtypes.COMError, ValueError):
                pass
            i = pezzo.find(LNK, i + 4)
    return r


def lancia(cmd):
    """cmd: [app di Start], ["steam", uri] o [programma, argomenti]: sempre l'interprete di Windows, mai una shell."""
    if cmd[0] == "steam":
        return apri(cmd[1])
    h = ctypes.windll.shell32.ShellExecuteW
    h.restype = ctypes.c_void_p
    if (h(None, "open", cmd[0], cmd[1] if len(cmd) > 1 else None, None, 1) or 0) <= 32:
        raise OSError(cmd[0])


def app_chiudi(a):
    """Senza finestre (nell'area di notifica): si chiede ai processi di finire. Con le finestre ci pensa finestre_win, come la X."""
    if a["id"] == "steam":
        return chiudi_steam()
    for p in psutil.process_iter(["pid", "name", "username"]):
        if app_di_processo(p.info["pid"])[0] == a["id"] and (p.info["name"] or "").lower() not in PROTETTI_WIN:
            try:
                p.terminate()
            except psutil.Error:
                pass


def discende(pid, da):
    try:
        return pid == da or da in [p.pid for p in psutil.Process(pid).parents()]
    except psutil.Error:
        return False


def apri(url):
    """Solo steam:// (il protocollo lo gestisce Steam): niente altro si lancia da un URL."""
    if url.startswith("steam://"):
        os.startfile(url)


def chiudi_steam():
    apri("steam://exit")


def fuso():
    """Il fuso di Windows col nome IANA (Europe/Rome), o ""."""
    try:
        from winsdk.windows.globalization import Calendar
        return Calendar().get_time_zone()
    except Exception:
        return ""


def rotta(ip):
    """"LAN", "Tailscale" o "Offline" per arrivare a ip (nessun pacchetto parte: si chiede solo la strada)."""
    import ipaddress
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((ip, 9))
        return "Tailscale" if ipaddress.ip_address(s.getsockname()[0]) in ipaddress.ip_network("100.64.0.0/10") else "LAN"
    except (OSError, ValueError):
        return "Offline"
    finally:
        s.close()


# ---------------------------------------------------------------- notifiche: le nostre, e i messaggi delle altre app
def ascolta_messaggi(m):
    """I messaggi per widget.Messaggi: le notifiche del centro notifiche. I "da leggere" sono quelle ancora li'."""
    asyncio.run(_ascolta_messaggi(m))


async def _ascolta_messaggi(m):
    from winsdk.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winsdk.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus as Stato
    l, visti = UserNotificationListener.current, set()
    while True:
        try:
            if l.get_access_status() == Stato.ALLOWED:       # si concede da Impostazioni > Privacy > Notifiche
                conta, ora = {}, set()
                for n in sorted(await l.get_notifications_async(NotificationKinds.TOAST), key=lambda n: n.creation_time):
                    try:
                        k = m.quale(f"{n.app_info.display_info.display_name} {n.app_info.app_user_model_id}")
                    except OSError:                          # l'app non c'e' piu'
                        continue
                    if not k:
                        continue
                    conta[k] = conta.get(k, 0) + 1
                    ora.add(n.id)
                    b = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                    t = [x.text for x in b.get_text_elements()] if b and n.id not in visti else []
                    if len(t) > 1:
                        m.arrivato(k, n.creation_time.timestamp(), t[0], " ".join(t[1:]))
                visti = ora
                with m.blocco:
                    m.non_letti = conta
        except Exception as e:
            print("messaggi:", repr(e), flush=True)
        await asyncio.sleep(3)


def notifica(titolo, testo):
    """Un avviso di Windows. shortcut: esce col nome di PowerShell; per il nome nostro serve registrare un AppUserModelID nel registro."""
    try:
        from winsdk.windows.data.xml.dom import XmlDocument
        from winsdk.windows.ui.notifications import ToastNotification, ToastNotificationManager
        from xml.sax.saxutils import escape
        x = XmlDocument()
        x.load_xml(f'<toast><visual><binding template="ToastGeneric"><text>{escape(titolo)}</text><text>{escape(testo)}</text></binding></visual></toast>')
        ToastNotificationManager.create_toast_notifier("{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe").show(ToastNotification(x))
    except Exception as e:
        print("notifica:", repr(e), flush=True)


# ---------------------------------------------------------------- podcast
class Riproduttore:
    """Al posto di mpv: il lettore di Windows. Capisce i pochi comandi che podcast.py manda a mpv e si presenta come un processo."""

    def __init__(self, url, da, volume=1.0):
        from datetime import timedelta
        from winsdk.windows.foundation import Uri
        from winsdk.windows.media.core import MediaSource
        from winsdk.windows.media.playback import MediaPlayer
        self.td, self.finito, self.m = timedelta, None, MediaPlayer()
        self.m.command_manager.is_enabled = False            # se no comparirebbe due volte tra i lettori
        self.m.volume = volume
        self.m.add_media_ended(lambda *_: self._fine(0))
        self.m.add_media_failed(lambda *_: self._fine(1))
        if da:
            self.m.add_media_opened(lambda *_: self.ipc("seek", da))
        self.m.source = MediaSource.create_from_uri(Uri(url))
        self.m.play()

    def _fine(self, rc):
        self.finito = rc

    def poll(self):
        return self.finito

    def terminate(self):
        self.finito = 0
        self.m.close()

    def ipc(self, cosa, *d):
        s = self.m.playback_session
        if cosa == "get_property":
            return {"time-pos": lambda: s.position.total_seconds(), "duration": lambda: s.natural_duration.total_seconds(),
                    "pause": lambda: int(s.playback_state) == 4}[d[0]]()
        if cosa == "seek":
            s.position = self.td(seconds=max(0, s.position.total_seconds() + d[0]))
        elif cosa == "cycle":
            self.m.play() if int(s.playback_state) == 4 else self.m.pause()


# ---------------------------------------------------------------- "servizi": le attivita' pianificate dell'utente, e i servizi di Windows in errore
_letti = {}


def _ogni(k, secondi, f):
    """f() al massimo ogni tot secondi: la scheda del PC si ridisegna ogni 3."""
    if time.monotonic() - _letti.get(k, (-1e9, None))[0] > secondi:
        try:
            _letti[k] = (time.monotonic(), f())
        except Exception as e:
            print(k, repr(e), flush=True)
            _letti[k] = (time.monotonic(), [])
    return _letti[k][1]


def _attivita():
    import comtypes.client
    s = comtypes.client.CreateObject("Schedule.Service", dynamic=True)
    s.Connect()
    return s.GetFolder("\\")


def _servizi():
    r, t = [], _attivita().GetTasks(0)
    for i in range(1, t.Count + 1):
        x = t.Item(i)
        n = x.Name
        if (x.Definition.Principal.UserId or "").rsplit("\\", 1)[-1].lower() != os.environ["USERNAME"].lower() or n.startswith(("casa-deck", "MicrosoftEdgeUpdate")) or not x.Enabled:
            continue
        r.append((n + ".service", "active" if x.State == 4 else "inactive", "", ""))      # il box toglie ".service"
    return sorted(r, key=lambda x: (x[1] != "active", x[0]))


def _rotti():
    import comtypes.client
    q = comtypes.client.CoGetObject("winmgmts:root\\cimv2", dynamic=True).ExecQuery(
        "SELECT DisplayName FROM Win32_Service WHERE StartMode='Auto' AND State='Stopped' AND ExitCode<>0 AND ExitCode<>1077")     # 1077: mai avviato
    return [q.ItemIndex(i).DisplayName for i in range(q.Count)]


pc.servizi = lambda: _ogni("servizi", 5, _servizi)
pc.servizi_rotti = lambda: _ogni("rotti", 60, _rotti)


class Macchina(pc.Macchina):
    def __init__(self):
        super().__init__()
        self.fisso = _sistema()

    def stato(self):
        m, d = psutil.virtual_memory(), psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        b = psutil.sensors_battery()
        self.ultimo = {**self.fisso, "batt": round(b.percent) if b else -1, "batt_stato": ("in carica" if b.power_plugged else "a batteria") if b else "",
                       "cpu": round(psutil.cpu_percent(None)), "mem": round((m.total - m.available) / 1048576), "maxmem": round(m.total / 1048576),
                       "disco": round(d.percent), "temp": -1, "acceso_da": int(time.time() - psutil.boot_time())}
        return self.ultimo

    def processi(self):
        """Per nome del programma (Chrome, Steam... hanno decine di processi): [{pid, inizio, nome, n, cpu, mem, mio, grosso}]."""
        mio, core, r = psutil.Process().username(), self.fisso["core"], {}
        for p in psutil.process_iter(["pid", "name", "create_time", "memory_info", "username"]):
            try:
                i = p.info
                n = (i["name"] or "?")
                if i["pid"] in (0, 4) or not i["memory_info"]:
                    continue
                g = r.setdefault(n.lower(), {"pid": i["pid"], "inizio": int(i["create_time"]), "nome": n[:-4] if n.lower().endswith(".exe") else n,
                                             "n": 0, "cpu": 0.0, "mem": 0.0, "mio": i["username"] == mio, "grosso": (0, "")})
                mb = i["memory_info"].rss / 1048576
                g["n"] += 1
                g["mem"] += mb
                if (mb, n) > g["grosso"]:
                    g["grosso"], g["pid"], g["inizio"] = (mb, n), i["pid"], int(i["create_time"])
                g["cpu"] += p.cpu_percent(None) / core
            except (psutil.Error, OSError):
                continue
        return sorted(r.values(), key=lambda g: (-round(g["cpu"]), -g["mem"]))

    def finisci(self, pid, inizio):
        try:
            p = psutil.Process(pid)
            if int(p.create_time()) != inizio:
                return "Il processo è già finito"
            if pid == os.getpid() or p.name().lower() in PROTETTI_WIN or p.username() != psutil.Process().username():
                return "Questo processo non si può chiudere"
            p.terminate()
        except psutil.NoSuchProcess:
            return "Il processo è già finito"
        except psutil.Error:
            return "Questo processo non si può chiudere"

    def riavvia_servizio(self, unita):
        if unita not in [x[0] for x in pc.servizi()]:
            return "Servizio sconosciuto"      # solo le attivita' dell'utente, mai i servizi di sistema
        try:
            x = _attivita().GetTask(unita[:-8])
            x.Stop(0)
            x.Run("")
        except Exception as e:
            return f"{unita[:-8]}: non riavviato ({e.__class__.__name__})"

    def puo(self):
        if self.energia is None:
            # sospendi/riavvia/spegni senza diritti: sono concessi all'utente connesso
            dormi = {"suspend": [sys.executable, "-c", "import ctypes; ctypes.windll.powrprof.SetSuspendState(0, 0, 0)"]}
            self.energia = {**(dormi if ctypes.windll.powrprof.IsPwrSuspendAllowed() else {}), "reboot": ["shutdown", "/r", "/t", "5"], "poweroff": ["shutdown", "/s", "/t", "5"]}
        return self.energia


PROTETTI_WIN = {"system", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "smss.exe", "svchost.exe", "explorer.exe",
                "dwm.exe", "fontdrvhost.exe", "python.exe", "pythonw.exe"}


# ------------------------------------------------------------------ rete
def indirizzi(porta):
    """IPv4 di casa di questo PC, come "ip:porta" (no loopback, no Tailscale, no cavo 192.168.7.x, no schede virtuali)."""
    import ipaddress
    ts, r = ipaddress.ip_network("100.64.0.0/10"), []
    for nome, lista in (psutil.net_if_addrs() if psutil else {}).items():
        if any(x in nome.lower() for x in ("vethernet", "wsl", "docker", "tailscale", "virtualbox", "vmware", "loopback", "bluetooth")):
            continue
        for a in lista:
            if a.family != socket.AF_INET or a.address.startswith(("127.", "169.254.", "192.168.7.")):
                continue
            if ipaddress.ip_address(a.address) in ts:
                continue
            r.append(f"{a.address}:{porta}")
    return r

