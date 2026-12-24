"""App web sul box ("secondo schermo"): una pagina del PC, come quella di leonidual, uguale 1:1 sul box.

Il PC fa tutto il lavoro: apre la pagina in un browser senza finestra (Chromium/Chrome su Linux, Edge o Chrome su
Windows), come utente, con un profilo suo nella cache dell'utente; dal protocollo di debug del browser (CDP) prende i
fotogrammi della pagina e li manda al box sul canale video (video.py, porta 8766) come JPEG baseline 4:2:0, il formato
che il box decodifica. I tocchi del box tornano alla pagina come tocchi veri (Input.dispatchTouchEvent).
Niente porte aperte verso fuori: il debug del browser ascolta solo su 127.0.0.1.

Una app e' una voce di configurazione: {"id": "leonidual", "nome": "GTA VI", "url": "http://127.0.0.1:8780/",
"processo": "vodka.exe"}  ("processo", facoltativo: l'app compare solo mentre gira quel programma).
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

MISURA = (928, 592)          # accanto alla dock (1024 - 96) x (600 - 8); multipli di 16 per il JPEG del box
IN_VOLO = 2
CHIUDI_DOPO = 120            # secondi senza nessuno che guarda: il browser si chiude


def browser():
    """Il browser da usare, o None. Solo quelli dell'utente o di sistema: niente installazioni."""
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
    """RGB -> YCbCr BT.709 a gamma ridotta (16-235), cio' che lo strato video del box si aspetta (strato_video.h, come
    il PiP che esce da GStreamer). Pillow da solo userebbe BT.601 a gamma piena: neri schiacciati e tinte spostate."""
    from PIL import Image
    kr, kg, kb, y, cb, cr = 0.2126, 0.7152, 0.0722, 219 / 255, 224 / 255 / 1.8556, 224 / 255 / 1.5748
    return Image.merge("YCbCr", im.convert("RGB", (kr * y, kg * y, kb * y, 16, -kr * cb, -kg * cb, (1 - kb) * cb, 128,
                                                   (1 - kr) * cr, -kg * cr, -kb * cr, 128)).split())


def jpeg_box(dati, misura):
    """Un fotogramma (i byte del browser, o un'immagine RGB gia' aperta) nel formato del box: misura esatta, JPEG baseline 4:2:0 in BT.709."""
    from PIL import Image, ImageOps
    im = Image.open(io.BytesIO(dati)).convert("RGB") if isinstance(dati, bytes) else dati
    if im.size != tuple(misura):
        tela = Image.new("RGB", misura)
        im = ImageOps.contain(im, misura)          # anche ingrandita: un PiP e' piccolo
        tela.paste(im, ((misura[0] - im.width) // 2, (misura[1] - im.height) // 2))
        im = tela
    b = io.BytesIO()
    ycbcr709(im).save(b, "JPEG", quality=93, subsampling=2, progressive=False, optimize=False)   # YCbCr: Pillow non converte
    return b.getvalue()


class Sessione:
    """Un browser senza finestra con una pagina dentro, i suoi fotogrammi e i tocchi."""

    def __init__(self, app, cartella, log=print, misura=MISURA):
        self.app, self.misura, self.log = app, tuple(misura), log
        self.cartella = Path(cartella) / "app-web" / re.sub(r"[^a-z0-9_-]", "_", app["id"].lower())
        self.proc, self.ws, self.n_cdp = None, None, 0
        self.ultimo, self.n, self.vista = None, 0, time.monotonic()
        self.avvisi = []                   # chi aspetta un fotogramma nuovo: (ciclo asyncio, evento)
        self.errore = ""

    # ------------------------------------------------------------ avvio e chiusura
    def avvia(self):
        b = browser()
        if not b:
            self.errore = "Manca un browser (Chromium, Chrome o Edge)"
            return False
        self.cartella.mkdir(parents=True, exist_ok=True)
        w, h = self.misura
        self.proc = subprocess.Popen(
            [b, "--headless=new", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
             f"--user-data-dir={self.cartella}", f"--window-size={w},{h}", "--force-device-scale-factor=1",
             "--hide-scrollbars", "--mute-audio", "--no-first-run", "--no-default-browser-check",
             "--disable-background-timer-throttling", "--disable-renderer-backgrounding", self.app["url"]],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        porta, fine = None, time.monotonic() + 20
        while time.monotonic() < fine and porta is None:
            riga = self.proc.stderr.readline()
            if not riga and self.proc.poll() is not None:
                break
            if m := re.search(r"DevTools listening on ws://127\.0\.0\.1:(\d+)/", riga):
                porta = int(m.group(1))
        if porta is None:
            self.errore = "Il browser non e' partito"
            self.chiudi()
            return False
        threading.Thread(target=lambda: [None for _ in iter(self.proc.stderr.readline, "")], daemon=True).start()   # svuota
        pagina = None
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{porta}/json/list", timeout=2) as r:
                    pagina = next((t for t in json.loads(r.read()) if t.get("type") == "page"), None)
            except OSError:
                pass
            if pagina:
                break
            time.sleep(0.25)
        if not pagina:
            self.errore = "La pagina non si e' aperta"
            self.chiudi()
            return False
        self.ws = Ws("127.0.0.1", porta, "/devtools/page/" + pagina["id"])
        self.cdp("Page.enable")
        self.cdp("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
        self.cdp("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
        # PNG dal browser: nessuna perdita prima della nostra codifica (una sola compressione, non due)
        self.cdp("Page.startScreencast", format="png", maxWidth=w, maxHeight=h, everyNthFrame=1)
        threading.Thread(target=self._leggi, daemon=True).start()
        self.log(f"app {self.app['id']}: aperta ({self.app['url']}) nel browser senza finestra")
        return True

    def chiudi(self):
        if self.ws:
            try:
                self.cdp("Page.stopScreencast")
            except OSError:
                pass
            self.ws.chiudi()
            self.ws = None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def viva(self):
        return self.ws is not None and self.proc is not None and self.proc.poll() is None

    # ------------------------------------------------------------ protocollo di debug
    def cdp(self, metodo, **parametri):
        self.n_cdp += 1
        self.ws.testo(json.dumps({"id": self.n_cdp, "method": metodo, "params": parametri}))

    def _leggi(self):
        ws = self.ws
        try:
            while True:
                m = json.loads(ws.ricevi())
                if m.get("method") != "Page.screencastFrame":
                    continue
                p = m["params"]
                self.cdp("Page.screencastFrameAck", sessionId=p["sessionId"])   # senza, il browser smette dopo pochi
                try:
                    self.ultimo = jpeg_box(base64.b64decode(p["data"]), self.misura)
                except Exception as e:
                    self.log("app web: fotogramma illeggibile", repr(e))
                    continue
                self.n += 1
                for ciclo, ev in list(self.avvisi):
                    ciclo.call_soon_threadsafe(ev.set)
        except (OSError, ValueError):
            pass
        if self.ws is ws:
            self.log(f"app {self.app['id']}: collegamento col browser perso")
            self.ws = None

    def tocco(self, x, y, fase):
        """fase: 0 giu', 1 muove, 2 su. Coordinate nella pagina (misura)."""
        if not self.viva():
            return "L'app non e' aperta"
        tipo = ("touchStart", "touchMove", "touchEnd")[fase]
        punti = [] if fase == 2 else [{"x": max(0, min(self.misura[0] - 1, x)), "y": max(0, min(self.misura[1] - 1, y))}]
        self.cdp("Input.dispatchTouchEvent", type=tipo, touchPoints=punti)
        return None


class App:
    """Le app web configurate e le loro sessioni (al massimo una per app, aperta quando il box la guarda)."""

    def __init__(self, conf, cartella, log=print):
        self.conf, self.cartella, self.log = conf, cartella, log
        self.sessioni = {}
        self.lock = threading.Lock()

    def elenco(self):
        return [a for a in self.conf() if a.get("id") and a.get("url")]

    def trova(self, id_):
        return next((a for a in self.elenco() if a["id"] == id_), None)

    def sessione(self, id_):
        """Quella aperta, o una nuova; None (e il motivo nel log) se non parte."""
        with self.lock:
            s = self.sessioni.get(id_)
            if s and s.viva():
                return s
            app = self.trova(id_)
            if not app:
                return None
            s = Sessione(app, self.cartella, self.log)
            if not s.avvia():
                self.log(f"app {id_}: {s.errore}")
                return None
            self.sessioni[id_] = s
            return s

    def tocco(self, id_, val):
        s = self.sessioni.get(id_)
        try:
            x, y, fase = (int(v) for v in val.split(","))
        except ValueError:
            return "Tocco non valido"
        return s.tocco(x, y, fase) if s else "L'app non e' aperta"

    def pulisci(self):
        """Chiude i browser che nessuno guarda da un po'."""
        with self.lock:
            for id_, s in list(self.sessioni.items()):
                if not s.avvisi and time.monotonic() - s.vista > CHIUDI_DOPO:
                    s.chiudi()
                    del self.sessioni[id_]
                    self.log(f"app {id_}: chiusa (nessuno la guardava)")

    async def servi(self, id_, r, w, log=print):
        s = await asyncio.to_thread(self.sessione, id_)
        if not s:
            w.write(struct.pack("<I", 0))
            return
        await self.manda(s, f"app {id_}", r, w, log)

    @staticmethod
    async def manda(s, nome, r, w, log=print):
        """Il canale video del box per una sessione (qui, o finestre_win.Cattura): stessi messaggi di video.py (lunghezza + JPEG, un byte di conferma)."""
        ev, ciclo, volo, mandato = asyncio.Event(), asyncio.get_running_loop(), 0, -1
        s.avvisi.append((ciclo, ev))
        ev.set()

        async def conferme():
            nonlocal volo
            try:
                while b := await r.read(256):
                    volo -= len(b)
                    ev.set()
            except OSError:
                pass
            volo = -999
            ev.set()

        c = asyncio.create_task(conferme())
        log(f"{nome}: sul box")
        try:
            while volo > -999 and s.viva():
                await ev.wait()
                ev.clear()
                if s.ultimo and s.n != mandato and 0 <= volo < IN_VOLO:
                    mandato, f = s.n, s.ultimo
                    w.write(struct.pack("<I", len(f)) + f)
                    volo += 1
                    await w.drain()
            if not s.viva():
                w.write(struct.pack("<I", 0))
        except OSError:
            pass
        finally:
            c.cancel()
            s.avvisi.remove((ciclo, ev))
            s.vista = time.monotonic()
            log(f"{nome}: via dal box, {mandato + 1 if mandato >= 0 else 0} fotogrammi")


if __name__ == "__main__":      # prova: python3 app_web.py URL -> 3 fotogrammi in /tmp-like cartella corrente
    a = Sessione({"id": "prova", "url": sys.argv[1]}, Path.cwd() / "prova-cache")
    assert a.avvia(), a.errore
    t = time.monotonic()
    while a.n < 3 and time.monotonic() - t < 15:
        time.sleep(0.2)
    print("fotogrammi:", a.n, "ultimo:", len(a.ultimo or b""), "byte")
    if a.ultimo:
        Path("prova.jpg").write_bytes(a.ultimo)
    a.tocco(100, 100, 0)
    a.tocco(100, 100, 2)
    a.chiudi()
