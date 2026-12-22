"""deckd su Windows: stesso protocollo, stesso hub, solo i moduli che parlano col sistema sono diversi.

Gira SEMPRE come utente (mai amministratore, mai servizio): niente che qui dentro chieda diritti piu' alti.
Dipendenze (nel venv del progetto): psutil, pycaw, winsdk. Se mancano, quella parte resta vuota e il resto va avanti.

- media: SMTC (i controlli multimediali di Windows) al posto di MPRIS
- volume e muto: pycaw (WASAPI) al posto di wpctl
- stato del PC: psutil, nvidia-smi per la GPU (via pc.gpu, che lo chiama gia')
"""
import asyncio
import ctypes
import os
import re
import platform
import socket
import subprocess
import sys
import time
from pathlib import Path

import pc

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


# ------------------------------------------------------------------ media (SMTC)
STATI = {4: "Playing", 5: "Paused", 3: "Stopped", 2: "Stopped", 1: "Stopped", 0: "Stopped"}
NOMI_APP = {"spotify": "Spotify", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "zen": "Zen Browser", "vlc": "VLC",
            "applemusic": "Apple Music", "itunes": "iTunes", "music.ui": "Groove", "mpv": "mpv", "brave": "Brave"}


def _nome_app(aumid):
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
        self.senza = set()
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

    async def _sessioni(self):
        mgr = await self._M.request_async()
        r = []
        for s in mgr.get_sessions():
            try:
                props = await s.try_get_media_properties_async()
                pb, tl = s.get_playback_info(), s.get_timeline_properties()
                r.append((s, props, pb, tl))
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
        for s, props, pb, tl in sess:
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
                "album": props.album_title or "", "art": "", "url": "", "durata": max(0, durata), "pos": pos,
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
                return {"id": i, "nome": nome, "da": int(p.info["create_time"]), "minuti": 0, "immagine": "", "pid": p.info["pid"]}
    return None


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
        return "Servizio sconosciuto"          # niente servizi di sistema: solo l'utente

    def puo(self):
        if self.energia is None:
            # sospendi/riavvia/spegni senza diritti: shutdown /r e /s sono concessi all'utente connesso
            self.energia = {"reboot": ["shutdown", "/r", "/t", "5"], "poweroff": ["shutdown", "/s", "/t", "5"]}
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


def notifica(titolo, testo):
    """Un avviso a schermo senza librerie: la barra delle notifiche non e' raggiungibile da un processo senza finestra, quindi solo log."""
    return None
