"""GTA VI (VODKA) per il deck: riquadro del gioco, prestazioni e secondo schermo, solo Windows.

Il secondo schermo e' la mod leonidual (ViceHook, nel processo del gioco): serve una pagina HTTP + WebSocket sul PC.
Qui deckd fa da cliente del suo WebSocket su 127.0.0.1 (nessuna regola del firewall, nessun diritto di amministratore):
legge lo stato (`j`: posizione, ricercato, interruttori, FPS; `w`: armi) e manda i comandi (`c` interruttori, `a` azioni).
Il box non ha bisogno di una pagina nuova: tutto passa per la finestra di dettaglio generica (DET/DM/DV...).
Se la mod non c'e', restano riquadro, avvio/chiusura e prestazioni di CPU e GPU.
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
import prestazioni

try:
    import psutil
except ImportError:
    psutil = None

NOME = "GTA VI"
# la pagina di leonidual (branch casa-deck) come app web del box, 1:1 (app_web.py); "?box" toglie la scheda Nero
APP_WEB = {"id": "leonidual", "nome": "GTA VI · leonidual", "url": "http://127.0.0.1:8780/?box", "processo": "vodka.exe"}
PROCESSO = "vodka.exe"
LANCIATORE = r"C:\Recomp Library\vodka\vodka-launcher.exe"
# (nome nella mod, testo, icona)
INTERRUTTORI = [("god", "Invincibile", "shield"), ("wanted", "Mai ricercato", "local_police"), ("police", "Polizia ti ignora", "visibility_off"),
                ("ammo", "Munizioni infinite", "all_inclusive"), ("reload", "Senza ricarica", "bolt"), ("noclip", "Noclip", "flight"),
                ("invisible", "Invisibile", "visibility_off"), ("ragdoll", "Senza ragdoll", "accessibility"), ("stamina", "Resistenza infinita", "directions_run")]
BIT = {"god": 1, "wanted": 2, "ammo": 4, "reload": 8, "noclip": 16, "invisible": 32, "police": 64, "ragdoll": 128, "stamina": 256}


def in_corso():
    """Il processo del gioco, o None."""
    if not psutil:
        return None
    for p in psutil.process_iter(["name", "create_time", "pid"]):
        if (p.info["name"] or "").lower() == PROCESSO:
            return p
    return None


class Gioco:
    def __init__(self, conf, log=print):
        self.c, self.log = conf, log
        self.j, self.w, self.vivo = {}, {}, 0.0      # ultimo stato, ultime armi, quando e' arrivato l'ultimo messaggio
        self.sock, self.lock = None, threading.Lock()
        self.proc, self.proc_letto = None, 0.0
        threading.Thread(target=self._gira, daemon=True).start()

    # ---------------------------------------------------------------- il gioco
    def processo(self):
        if time.monotonic() - self.proc_letto > 3:
            self.proc, self.proc_letto = in_corso(), time.monotonic()
        return self.proc

    def gioco(self):
        """Nel formato di funzioni.gioco_in_corso(): per il riquadro di Casa. None se non si gioca."""
        p = self.processo()
        if not p:
            return None
        # se e' una scorciatoia di Steam (GTA VI lo e'): il suo id, le ore e le immagini scelte in Steam (lette una volta ogni minuto)
        if time.monotonic() - getattr(self, "steam_letto", -99) > 60:
            import giochi
            s = next((x for x in giochi.libreria() if x.get("scorciatoia") and re.search(r"grand theft auto|gta", x["nome"], re.I)), None) if giochi.cartella_steam() else None
            self.steam, self.steam_letto = (s, *giochi.arte(s["id"])) if s else (None, "", ""), time.monotonic()
        s, img, logo = self.steam
        return {"nome": NOME, "id": s["id"] if s else "gta6", "da": int(p.info.get("create_time") or time.time()), "minuti": s["minuti"] if s else 0,
                "immagine": img, "logo": logo, "pid": p.pid}

    def avvia(self):
        exe = self.c.get("gta", {}).get("lanciatore") or LANCIATORE
        if not Path(exe).exists():
            return "Non trovo il lanciatore di VODKA"
        import subprocess
        subprocess.Popen([exe], cwd=str(Path(exe).parent), creationflags=0x00000008 | 0x00000200, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

    def chiudi(self):
        p = self.processo()
        if not p:
            return None
        try:
            p.terminate()
        except psutil.Error:
            return "Il gioco non si chiude"

    # ---------------------------------------------------------------- WebSocket verso la mod (cliente minimo, solo libreria standard)
    def _gira(self):
        porta = self.c.get("gta", {}).get("porta", 8780)
        while True:
            try:
                s = socket.create_connection(("127.0.0.1", porta), timeout=3)
                chiave = base64.b64encode(os.urandom(16)).decode()
                s.sendall(f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{porta}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {chiave}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
                testa = b""
                while b"\r\n\r\n" not in testa:
                    d = s.recv(1024)
                    if not d:
                        raise OSError("chiuso")
                    testa += d
                if b" 101 " not in testa.split(b"\r\n", 1)[0]:
                    raise OSError("non e' un WebSocket")
                resto = testa.split(b"\r\n\r\n", 1)[1]
                s.settimeout(4)
                self.sock = s
                self.log("gta: mod collegata sulla porta", porta)
                self._leggi(s, resto)
            except (OSError, ValueError):
                pass
            finally:
                if self.sock:
                    self.log("gta: mod scollegata")
                self.sock, self.j, self.w = None, {}, {}
            time.sleep(3)

    def _leggi(self, s, buf):
        while True:
            while len(buf) < 2:
                buf += self._prendi(s)
            op, n, i = buf[0] & 0x0F, buf[1] & 0x7F, 2
            if n == 126:
                while len(buf) < 4:
                    buf += self._prendi(s)
                n, i = struct.unpack(">H", buf[2:4])[0], 4
            elif n == 127:
                while len(buf) < 10:
                    buf += self._prendi(s)
                n, i = struct.unpack(">Q", buf[2:10])[0], 10
            while len(buf) < i + n:
                buf += self._prendi(s)
            dati, buf = buf[i:i + n], buf[i + n:]
            if op == 8:
                return
            if op == 9:
                self._manda(10, dati)
            elif op == 1:
                self._messaggio(dati.decode("utf-8", "replace"))

    def _prendi(self, s):
        # la mod chiude chi tace per 10 s: un ping ogni 4 s
        while True:
            try:
                d = s.recv(65536)
            except socket.timeout:
                d = None
            if time.monotonic() - getattr(self, "_ping", 0) > 4:     # la mod manda ogni 200 ms: il timeout da solo non scatta mai
                self._ping = time.monotonic()
                self._manda(9)
            if d is None:
                continue
            if not d:
                raise OSError("chiuso")
            return d

    def _messaggio(self, t):
        tipo, _, resto = t.partition(" ")
        try:
            if tipo == "j":
                self.j, self.vivo = json.loads(resto), time.monotonic()
            elif tipo == "w":
                self.w = json.loads(resto)
        except ValueError:
            pass

    def _manda(self, op, dati=b""):
        s = self.sock
        if not s:
            raise OSError("mod non collegata")
        m, n = os.urandom(4), len(dati)
        testa = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        with self.lock:
            s.sendall(testa + m + bytes(b ^ m[k % 4] for k, b in enumerate(dati)))

    def comanda(self, testo):
        try:
            self._manda(1, testo.encode())
        except OSError:
            return "La mod di GTA non è collegata"

    def collegata(self):
        return bool(self.sock) and time.monotonic() - self.vivo < 5 and self.j.get("hook") == "ok"

    # ---------------------------------------------------------------- azioni offerte dalla finestra
    def agisci(self, op, *d):
        if op == "avvia":
            return self.avvia()
        if op == "chiudi":
            return self.chiudi()
        if op == "interruttore":
            acceso = bool(int(self.j.get("on", 0)) & BIT[d[0]])
            return self.comanda(f"c {d[0]} {int(not acceso)}")
        if op == "azione":
            return self.comanda("a " + d[0])
        if op == "arma":
            return self.comanda(f"a equip {int(d[0])}")
        return "Azione non prevista"

    # ---------------------------------------------------------------- righe per la finestra (grammatica: deck/pag_finestra.c)
    def righe(self, chiave, voce, macchina):
        """voce(op, *dati) -> gettone da toccare. macchina: pc.Macchina (per CPU e memoria)."""
        p, mod = self.processo(), self.collegata()
        j = self.j if mod else {}
        stato, colore = ("In gioco", "34d399") if p else ("Chiuso", "94a3b8")
        r = [("DET", chiave, NOME, "", "", stato, colore)]
        if not p:
            return r + [("DT", "Gioco"), ("DV", "app_fn", voce("avvia"), "Avvia GTA VI", -1, 1, "play_arrow")]
        fps = int(j.get("fps") or 0) if mod else 0
        r += [x for x in prestazioni.righe(prestazioni.misure(macchina, fps)) if x[0] != "DN"]   # lo stesso pannello di ogni gioco
        if not mod:
            r += [("DN", "Per interruttori, armi e azioni serve la mod leonidual nel gioco: sembra non essere attiva.")]
        else:
            on = int(j.get("on", 0))
            r += [("DT", "Trainer"), ("DS", "Giocatore")]
            if j.get("wl") is not None:
                r.append(("DR", "Livello di ricercato", str(j["wl"])))
            r += [("DV", "app_fn", voce("interruttore", n), t, int(bool(on & BIT[n])), 1, ico) for n, t, ico in INTERRUTTORI]
            r += [("DS", "Azioni"), ("DV", "app_fn", voce("azione", "heal"), "Cura", -1, 1, "healing"),
                  ("DV", "app_fn", voce("azione", "clearwanted"), "Cancella ricercato", -1, 1, "local_police"),
                  ("DV", "app_fn", voce("azione", "fp"), "Prima persona", -1, 1, "visibility")]
            armi = (self.w or {}).get("list") or []
            if armi:
                r += [("DT", "Armi")]
                r += [("DV", "app_fn", voce("arma", a["h"]), f"{a['n']} · {a['a']}", int(a["h"] == self.w.get("cur")), 1, "my_location") for a in armi[:40]]
        r += [("DT", "Gioco"), ("DV", "app_fn", voce("chiudi"), "Chiudi GTA VI", -1, 1, "close", "Chiudere GTA VI?", "I dati non salvati verranno persi.")]
        return r
