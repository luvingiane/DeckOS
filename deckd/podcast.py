"""Podcast per il box: le iscrizioni di GNOME Podcasts (lette, mai scritte), le puntate dai feed RSS, la riproduzione con
mpv come utente (esce dall'uscita audio scelta, AirPlay compreso) e il punto di ascolto, per riprendere.
Linux e Windows (serve mpv nel PATH; su Windows il socket e' una pipe e le iscrizioni arrivano dall'hub, che le
conserva da quando le ha pubblicate il deckd di Linux). Su Windows non ancora provato."""
import email.utils
import hashlib
import shutil
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DB = Path.home() / ".var/app/org.gnome.Podcasts/data/gnome-podcasts/podcasts.db"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def _durata(t):
    """'1:02:03', '45:10' o secondi -> secondi."""
    try:
        p = [int(x) for x in str(t).split(":")]
    except ValueError:
        return 0
    s = 0
    for x in p:
        s = s * 60 + x
    return s


def chiave(url):
    return hashlib.sha1(url.encode()).hexdigest()[:12]


class Podcast:
    def __init__(self, file_punti, log=print):
        self.file, self.log = Path(file_punti), log
        self.feed = {}        # show id -> (quando, [puntate])
        self.mappa = {}       # chiave della puntata -> puntata
        self.proc, self.ora = None, None
        self.sock = r"\\.\pipe\casa-podcast" if sys.platform == "win32" else str(Path(file_punti).with_suffix(".sock"))
        self.esterne = []     # Windows: le iscrizioni arrivano dall'hub
        self.blocco = threading.Lock()
        try:
            self.punti = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.punti = {}

    # ------------------------------------------------------------ iscrizioni e puntate
    def iscrizioni(self):
        """[{id, titolo, immagine, feed}] da GNOME Podcasts."""
        if not DB.exists():
            return list(self.esterne)
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            return [{"id": str(i), "titolo": t, "immagine": im or "", "feed": u}
                    for i, t, im, u in c.execute("select shows.id, title, image_uri, source.uri from shows join source on source.id = shows.source_id order by title")]
        finally:
            c.close()

    def puntate(self, show):
        """[{k, titolo, url, data, durata, show, immagine}] dalla piu' recente: dal feed (ogni ora), se no dal database."""
        t, l = self.feed.get(show["id"], (0, None))
        if l is None or time.time() - t > 3600:
            try:
                l = self._da_feed(show)
            except Exception as e:
                self.log("podcast: feed", show["titolo"], e)
                l = l or self._da_db(show)
            self.feed[show["id"]] = (time.time(), l)
        for p in l:
            self.mappa[p["k"]] = p
        return l

    def _da_feed(self, show):
        with urllib.request.urlopen(urllib.request.Request(show["feed"], headers={"User-Agent": "casa-deck"}), timeout=15) as r:
            radice = ET.fromstring(r.read())
        out = []
        for it in radice.iter("item"):
            enc = it.find("enclosure")
            if enc is None or not enc.get("url"):
                continue
            try:
                data = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").timestamp()
            except (TypeError, ValueError):
                data = 0
            img = it.find(ITUNES + "image")
            out.append({"k": chiave(enc.get("url")), "titolo": (it.findtext("title") or "").strip(), "url": enc.get("url"), "data": data,
                        "durata": _durata(it.findtext(ITUNES + "duration") or 0), "show": show["titolo"],
                        "immagine": img.get("href") if img is not None and img.get("href") else show["immagine"]})
            if len(out) >= 40:
                break
        return out

    def _da_db(self, show):
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            return [{"k": chiave(u), "titolo": t, "url": u, "data": e or 0, "durata": d or 0, "show": show["titolo"], "immagine": im or show["immagine"]}
                    for t, u, e, d, im in c.execute("select title, uri, epoch, duration, image_uri from episodes where show_id = ? and uri is not null "
                                                    "order by epoch desc limit 40", (show["id"],))]
        finally:
            c.close()

    # ------------------------------------------------------------ riproduzione
    def _ipc(self, *cmd):
        if sys.platform == "win32":          # mpv su Windows: una pipe con nome, si legge come un file
            with open(self.sock, "r+b", buffering=0) as f:
                f.write(json.dumps({"command": list(cmd)}).encode() + b"\n")
                while True:
                    m = json.loads(f.readline() or b"{}")
                    if "error" in m or not m:
                        return m.get("data")
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(1)
        try:
            s.connect(self.sock)
            s.sendall(json.dumps({"command": list(cmd)}).encode() + b"\n")
            dati = b""
            while not dati.endswith(b"\n"):
                dati += s.recv(4096)
            for riga in dati.decode().splitlines():
                m = json.loads(riga)
                if "error" in m:
                    return m.get("data")
        finally:
            s.close()

    def suona(self, k):
        p = self.mappa.get(k)
        if not p:
            raise ValueError("puntata non trovata")
        self.ferma()
        if not shutil.which("mpv"):
            raise OSError("Serve mpv")
        da = int(self.punti.get(p["url"], 0))
        self.proc = subprocess.Popen(["mpv", "--no-video", "--no-terminal", "--idle=no", f"--input-ipc-server={self.sock}",
                                      f"--start={da}", f"--force-media-title={p['titolo']}", p["url"]],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.ora, self.in_pausa = p, False

    def ferma(self):
        if self.proc and self.proc.poll() is None:
            self.salva_punto()
            self.proc.terminate()
        self.proc, self.ora = None, None

    def attivo(self):
        if self.proc and self.proc.poll() is not None:     # finita da sola: si riparte da capo la prossima volta
            if self.ora:
                self.punti.pop(self.ora["url"], None)
                self._scrivi()
            self.proc, self.ora = None, None
        return self.ora is not None

    def salva_punto(self):
        try:
            t = self._ipc("get_property", "time-pos")
        except OSError:
            return
        if t and self.ora:
            self.punti[self.ora["url"]] = int(t)
            self._scrivi()

    def _scrivi(self):
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.punti))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.file)
        except OSError:
            pass

    def stato(self):
        """Come un lettore di media.py, per il player di Casa; None se non c'e' una puntata."""
        if not self.attivo():
            return None
        try:
            pos, dur, pausa = (self._ipc("get_property", x) for x in ("time-pos", "duration", "pause"))
        except OSError:
            return None
        p = self.ora
        if pos and int(time.time()) % 10 == 0:
            self.punti[p["url"]] = int(pos)
            self._scrivi()
        return {"bus": "podcast", "nome": "Podcast", "suona": int(not pausa), "titolo": p["titolo"], "artista": p["show"], "album": "",
                "art": p["immagine"], "url": "", "durata": int((dur or p["durata"] or 0) * 1000), "pos": int((pos or 0) * 1000),
                "misto": -1, "ripeti": -1, "avanti": 1, "indietro": 1, "comandi": 1}

    def comando(self, c):
        """play_pausa; precedente e successivo: 15 s indietro e 30 avanti, come le app dei podcast."""
        if c == "play_pausa":
            self._ipc("cycle", "pause")
        elif c == "precedente":
            self._ipc("seek", -15)
        elif c == "successivo":
            self._ipc("seek", 30)
        self.salva_punto()


if __name__ == "__main__":
    p = Podcast("/tmp/podcast-prova.json")
    s = p.iscrizioni()
    print([x["titolo"] for x in s])
    if s:
        l = p.puntate(s[0])
        print(len(l), l[:2])
