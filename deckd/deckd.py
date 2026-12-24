#!/usr/bin/env python3
"""deckd: servizio sul PC per il deck del box CarPlay F133.

Il box si collega via rete USB (192.168.7.2 -> 192.168.7.1:8765) e riceve lo stato
ogni secondo in un protocollo a righe separate da tabulazioni; manda comandi "C\tazione\tid\tvalore".
Il servizio raccoglie i dati da PipeWire, MPRIS (ShairportSync), DDC/CI, Proxmox via SSH e Homebridge,
e carica da solo il sistema sul box quando lo trova in modalità FEL.
Le immagini (copertine, sfondo, logo e icone) si preparano qui con Pillow: vedi immagini.py.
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

from casa import Casa, log
import collegamento
import ia
import limiti
import steam
import app_web
import prestazioni
import widget
import giochi
import schermi
import podcast
import video
import pc
# su una macchina senza schermo collegato (un Raspberry, un server) queste librerie possono mancare: resta il resto,
# pannello del box compreso (computer, server, luci e IA arrivano dall'hub)
WIN = sys.platform == "win32"
if WIN:
    import win          # il ramo Windows: media SMTC, audio WASAPI, app di Start, psutil. Gira come utente
    import finestre
    import finestre_win
    import funzioni
    import voce         # Discord: il plugin CasaDeck si collega a una named pipe
    try:
        import gta      # il gioco (facoltativo): riquadro, prestazioni, secondo schermo
    except ImportError:
        gta = None
    SCHERMO = True
else:
  try:
    import fel
    import finestre
    import funzioni
    import media
    import voce
    # un desktop vero ha anche l'audio di PipeWire: un Raspberry o un server le librerie possono averle, l'audio no
    SCHERMO = bool(shutil.which("wpctl") and shutil.which("pactl"))
  except (ImportError, ValueError):
    SCHERMO = False
try:
    import immagini          # Pillow: senza, il pannello va lo stesso, solo senza loghi
except ImportError:
    immagini = None


class SenzaDesktop:
    """Al posto di finestre, Discord, lettori e spettro dove non c'e' un desktop: tutto vuoto, ogni azione non fa nulla."""
    elenco, proc = [], None

    def __init__(self):
        self.stato = {"canale": None, "muto": False, "sordo": False, "persone": [], "arrivo": [], "uscite": [], "microfoni": []}

    def __getattr__(self, nome):
        return lambda *a, **k: None

VERSIONE = "2.0"
CONF_DIR = win.casa() if WIN else Path.home() / ".config" / "carplay-deck"
CONF = CONF_DIR / "config.json"
DATI = CONF_DIR / "dati" if WIN else Path.home() / ".local" / "share" / "carplay-deck"
PORTA = 8765
PIPE = r"\\.\pipe\casa-deck-deckd"     # Windows: lo sportello del lanciatore (deckd.py hub)
BOX_COMUNI = ("lum_box", "spegnimento_s", "lingua", "casa", "fuso", "casa_disp", "pausa_s", "dock_nascoste", "sfondo_si", "orologio", "airplay_s", "vetro_modo")
CASA_BASE = ["luci", "server", "app", "schermi", "pc", "audio", "ia", "opzioni"]   # i riquadri di Casa, a pagine da 4, 6 (2x3) o 8 (2x4)
CASA_MAX = 24   # impostazioni del box, non del PC: uguali su ogni deckd

CONFIG_BASE = {
    "meteo": ["Rossano", "Roma"],    # widget del meteo in Casa: un riquadro per luogo (nome di citta', Open-Meteo)
    "calendari": [],                 # oltre a quelli di KDE: [{"nome": "Google", "url": "https://.../basic.ics"}] (link privati: restano qui)
    "messaggi": {"telegram": {"nome": "Telegram", "cerca": ["telegram"], "colore": "38bdf8", "desktop": "org.telegram.desktop"},
                 "whatsapp": {"nome": "WhatsApp", "cerca": ["zapzap", "whatsapp", "whatsie"], "colore": "4ade80", "desktop": "com.rtosta.zapzap"}},
    "modo_rete": "auto",
    "spegnimento_s": 60,
    "lum_box": 80,
    "lingua": "it",                  # lingua del deck: "it" o "en"
    "fuso": "",                      # fuso orario del box (es. Europe/Rome): vuoto = quello di questo PC
    "casa": list(CASA_BASE),   # riquadri di Casa: pagine, app:id, luce:id, guest:tipo:id
    "casa_disp": "riga",
    "pausa_s": 600,                  # dopo quanto, in pausa, Casa torna all'orologio (0 = mai)
    "airplay_s": 900,
    "vetro_modo": "ovunque",         # vetro sfocato: "ovunque", "dock" (solo la dock), "no"                # dopo quanto, senza suonare, la sessione AirPlay di qui si chiude (0 = mai)
    "dock_nascoste": [],             # pagine tolte dalla dock da Opzioni (luci, server, ...)
    "sfondo_si": True,               # lo sfondo scelto nell'hub, quando non suona niente
    "orologio": "centro",            # Casa a griglia, a riposo: ora e data "centro" o "basso"             # Casa: riquadri in "riga" sotto al player, o in griglia "2x3" / "2x4" accanto
    "nome_pc": "",          # vuoto: il nome host del PC
    "server": {"nome": "Server", "lan": "", "tailscale": "",
               "utente": "root", "chiave": "~/.ssh/id_ed25519", "nodo": "pve", "proxmenux_porta": 8008,
               "token": "",         # API di Proxmox: utente@pve!nome=segreto (ruolo CasaDeck)
               "avvisi": {"100": "Ospita Docker, agent-dashboard e casa-hub: si fermano anche loro."}},
    "homebridge": {"url": "", "utente": "", "password": ""},
    "monitor": {"display": 1},
    "uscite_nascoste": ["raop_sink."],
    "nomi_uscite": {},              # nomi scelti dal box (Opzioni > Uscite audio): id di PipeWire -> nome
    "app": "auto",          # "auto": le app fissate nella dock di noctalia (o nella barra di Plasma)
    "hub": {"indirizzi": [], "porta": 8771, "impronta": ""},   # li scrive l'hub quando installa deckd
    "app_extra": [],        # altre app: {"id": ..., "nome": ..., "avvia": [...], "processo": ...}
    "caricamento_automatico": True,
}


def carica_config():
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    if not CONF.exists():
        CONF.write_text(json.dumps(CONFIG_BASE, indent=2, ensure_ascii=False))
        os.chmod(CONF, 0o600)
    c = json.loads(CONF.read_text())
    for k, v in CONFIG_BASE.items():
        c.setdefault(k, v)
    for k, v in CONFIG_BASE["server"].items():
        c["server"].setdefault(k, v)
    if isinstance(c["app"], list) and c.get("versione_config", 1) < 2:
        c["app"] = "auto"      # la 1.0 aveva una lista fissa scritta qui: ora le app vengono dalla dock
    c["versione_config"] = 2
    return c


def salva_config(c):
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, indent=2, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    tmp.replace(CONF)


def esegui(cmd, timeout=6, env=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout
    except Exception as e:  # comando assente o bloccato: lo stato resta quello precedente
        return 1, str(e)


def nome_sistema(d):
    """Il nome che PipeWire da' a un'uscita, senza il tipo di collegamento: "AC511 USB SoundBar Analog Stereo" -> "AC511 USB SoundBar"."""
    d = re.sub(r"\s+(Analog|Digital)\s+(Stereo|Surround[^()]*|Mono)\b", "", d)
    d = re.sub(r"\s*\((HDMI)[^)]*\)", " (HDMI)", d)
    return re.sub(r"\s{2,}", " ", d).strip()


def funzioni_processo(nome):
    """Gira un programma con quel nome? (psutil se c'e', se no /proc su Linux)."""
    nome = nome.lower()
    try:
        import psutil
        return any((p.info["name"] or "").lower() == nome for p in psutil.process_iter(["name"]))
    except ImportError:
        return any(Path(f"/proc/{p}/comm").read_text().strip().lower() == nome[:15]
                   for p in os.listdir("/proc") if p.isdigit() and Path(f"/proc/{p}/comm").exists())


def pulisci(v):
    # NFKC: le lettere "decorative" (𝓣𝓱𝓮, 𝐁𝐨𝐥𝐝, ｆｕｌｌ) tornano lettere normali, che i font del box hanno
    return unicodedata.normalize("NFKC", str(v)).translate(VIRGOLETTE).replace("\t", " ").replace("\n", " ").replace("\r", " ")


VIRGOLETTE = str.maketrans({**str.maketrans("❛❜❝❞❮❯", "‘’“”‹›"), 0xFE0F: None, 0xFE0E: None, 0x200D: None})   # e niente selettori di variante   # virgolette ornamentali: quelle normali i font le hanno


def id_unita(u):
    """app-flatpak-org.telegram.desktop-151.scope, app-discord\\x2dcanary-48.scope, app-zen@ab12.service -> id del .desktop"""
    u = re.sub(r"\.(scope|service)$", "", u)[4:]
    u = re.sub(r"^flatpak-", "", u)
    u = u.split("@")[0] if "@" in u else re.sub(r"-\d+$", "", u)
    return re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), u)


GIORNI = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]


class Deck(Casa):
    def __init__(self):
        self.c = carica_config()
        self.applica_fuso()
        self.s = {"volume": 0, "muto": 0, "play": 0, "titolo": "", "artista": "",
                  "album": "", "player": "", "lum_monitor": 50, "monitor_ok": 0}
        self.uscite, self.app = [], []
        self.ca = CONF_DIR / "pve-ca.pem"
        self.casa_nuova()
        self.img = {}              # chiave -> (larghezza, altezza, pixel BGRA)
        self.art_url = None
        self.art = {"arte": "", "sfondo": "", "vetro": "", "accento": 0}
        self.fisso = None          # lo sfondo scelto nell'hub, pronto per il box (aggiorna_sfondo)
        self.player = ""           # il lettore di qui come lo chiama MPRIS ("AirPlay", "Zen Browser"); nel box c'e' il nome lungo
        self.box_schermo = {}      # collegamento -> schermo acceso
        self.svegliare = set()     # per ogni box collegato: manda subito lo stato
        if WIN:
            self.lettori, self.spettro = win.Lettori(lambda: 0 if self.pip_aperto() else self.c.get("pausa_s", 600)), win.Spettro()
            self.finestre, self.volume_win = finestre_win.Finestre(self.novita, win.app_di_finestra), win.Volume()
            self.voce = voce.Discord(self.novita)
        elif SCHERMO:
            # con una finestra PiP aperta il player resta anche in pausa: se no rimarrebbe il video senza tasti
            self.lettori, self.spettro = media.Lettori(lambda: 0 if self.pip_aperto() else self.c.get("pausa_s", 600)), media.Spettro()
            self.finestre = finestre.Finestre(self.novita)
            self.voce = voce.Discord(self.novita)
        else:
            self.lettori = self.spettro = self.finestre = self.voce = SenzaDesktop()
            if "media" in globals():   # senza desktop ma con le librerie: il ricevitore AirPlay sul bus di sistema
                # di solito sul bus di sistema; se shairport gira come servizio dell'utente, su quello di sessione
                for sistema in (True, False):
                    try:
                        l = media.Lettori(lambda: self.c.get("pausa_s", 600), sistema=sistema)
                        if sistema or l.ha_shairport():
                            self.lettori = l
                        if l.ha_shairport():
                            break
                    except Exception as e:
                        log("AirPlay non leggibile sul bus", "di sistema" if sistema else "di sessione", repr(e))
        self.gta = gta.Gioco(self.c, log) if WIN and gta else None
        # app web ("secondo schermo" come leonidual): pagine del PC mostrate 1:1 sul box, su Linux e Windows
        self.app_web = app_web.App(lambda: self.c.get("app_web", []) + ([gta.APP_WEB] if self.gta else []), DATI, log)
        self.remoto = None         # id del computer la cui sessione AirPlay e' nel pannello, se in locale tace
        self.lettore_scelto = ""   # scelto a mano dalla lista del box: "loc:<bus>" o "pc:<id>"
        self.macchina, self.registri, self.ia_mandata = (win.Macchina() if WIN else pc.Macchina()), ia.Registri(), 0
        v = Path(__file__).with_name("VERSIONE")
        self.hub = collegamento.Collegamento(
            self.c["hub"], collegamento.identita(CONF_DIR),
            {"nome": self.c.get("nome_pc") or socket.gethostname(), "versione": v.read_text().strip() if v.exists() else collegamento.versione(v.parent)},
            self.da_un_altro, self.novita, lambda _: salva_config(self.c), log, self.finestra_pc)
        self.scaricando = set()
        self.limiti = limiti.Limiti(CONF_DIR, self.avvisa, log=log)
        for k, v in CONFIG_BASE["messaggi"].items():      # le voci nuove (desktop) anche nelle configurazioni di prima
            for kk, vv in v.items():
                self.c["messaggi"].setdefault(k, {}).setdefault(kk, vv)
        self.meteo, self.calendario = widget.Meteo(), widget.Calendario()
        self.messaggi = widget.Messaggi(self.c["messaggi"], CONF_DIR / "messaggi.json")
        self.loghi_wid, self.giochi_lib = {}, []
        self.podcast = podcast.Podcast(CONF_DIR / "podcast.json", log)
        self.scritture = set()     # per ogni box collegato: manda una riga
        self.gioco, self.gioco_letto = None, -9.0
        self.scelta = {}           # app -> finestra scelta dal deck
        self.offerte = {}          # gettone -> (cosa, dati): dal box si puo' chiedere solo cio' che gli si e' mostrato

        self.app_def = []
        self.caricamento = False
        self.ultimo_collegamento = 0.0
        self.avvii_falliti = 0
        self.avviato_alle = 0.0

    def novita(self):
        """Qualcosa e' cambiato: non aspettare il prossimo secondo. Chiamabile da qualsiasi thread."""
        for f in list(self.svegliare):
            f()

    def avvisa(self, titolo, testo):
        """Notifica sul PC e avviso sul deck."""
        log("avviso:", titolo, "-", testo)
        win.notifica(titolo, testo) if WIN else esegui(["notify-send", "-a", "casa-deck", titolo, testo], 5)
        for f in list(self.scritture):
            f(f"N\t{pulisci(titolo)} · {pulisci(testo)}\n".encode())

    # ---------------------------------------------------------------- casa-hub
    def casa_hub(self):
        """La fotografia della casa mandata dall'hub, o None: allora si fa da soli."""
        return self.hub.casa if self.hub.stato == "collegato" else None

    def pubblica(self):
        """Lo stato di questo computer, per l'hub e gli altri."""
        # solo la musica di qui: una sessione presa da un altro computer non si ripubblica
        audio = {k: self.s.get(k) for k in ("titolo", "artista", "play", "volume", "muto")}
        audio["player"] = self.player
        if self.remoto:
            audio.update(titolo="", artista="", play=0, player="")
        elif audio["player"] == "AirPlay" and audio["titolo"]:
            audio["arte"] = self.arte_piccola()
            # per il tempo di riproduzione altrove: posizione, durata e quando e' stata letta
            audio.update(pos=self.s.get("pos", -1), durata=self.s.get("durata", 0), letto=time.time(), comandi=self.s.get("comandi", 1))
        v = {**self.macchina.stato(), "schermo": SCHERMO, "audio": audio,
             "limiti": self.limiti.dati, "steam_id": giochi.steam_id() if SCHERMO else ""}
        if time.monotonic() - self.ia_mandata > 60 or not self.ia_mandata:
            self.registri.aggiorna()
            v["ia"] = self.registri.righe()
        v["pannello"] = self.indirizzi_propri()
        v["podcast"] = self.podcast.iscrizioni() if podcast.DB.exists() else ""   # per il deckd di Windows, che non ha GNOME Podcasts
        if self.hub.stato == "collegato":
            self.hub.ciclo.call_soon_threadsafe(self.hub.manda, v)
            if time.monotonic() - getattr(self, "box_allineato", -1e9) > 30:
                self.box_allineato = time.monotonic()
                self.allinea_box()
            if "ia" in v:
                self.ia_mandata = time.monotonic()
        else:
            self.ia_mandata = 0

    def da_un_altro(self, az, id_, val):
        """Comando arrivato da un altro computer tramite l'hub: solo queste azioni."""
        if az == "pc_fn":              # solo cio' che la sua scheda ha appena offerto
            return self.funzione(id_) if self.offerte.get(id_, ("",))[0] == "pc" else "Riapri la finestra e riprova"
        if az == "media" and not isinstance(self.lettori, SenzaDesktop):
            e = self.podcast.comando(id_) if self.s.get("player") == "Podcast" and self.podcast.attivo() else self.lettori.comando(id_)   # sempre il lettore di qui: mai rimbalzato a un terzo computer
            time.sleep(0.3)
            self.media()
            self.pubblica()                 # chi l'ha chiesto vede subito il nuovo stato
            return e
        if az not in ("volume", "muto") or not SCHERMO:
            return "Azione non permessa da lontano"
        return self.comando(az, id_, val)

    def server(self):
        c = self.casa_hub()
        if not c:
            return super().server()
        self.s.update({k: v for k, v in c["s"].items() if k.startswith("srv_") and k != "srv_nome"})
        self.guest, self.extra = c["guest"], c["extra"]

    def luci_raccogli(self):
        c = self.casa_hub()
        if not c:
            return super().luci_raccogli()
        self.s.update(luci_ok=c["s"]["luci_ok"], luci_conf=c["s"].get("luci_conf", c["s"]["luci_ok"]), luci_msg=c["s"]["luci_msg"])
        self.luci = c["luci"]

    def comando_casa(self, az, id_, val):
        if not self.casa_hub():
            return super().comando_casa(az, id_, val)
        try:
            return self.hub.chiedi(t="cmd", a=None, az=az, id=id_, val=val)["e"]
        except OSError:
            return "casa-hub non risponde"

    def finestra_guest(self, resto):
        if self.c["server"].get("token") or not self.casa_hub():
            return super().finestra_guest(resto)
        e = self.hub.chiedi(t="finestra", k=resto)
        return e["v"] if "v" in e else [("DE", e["e"])]

    # ---------------------------------------------------------------- raccolta dati
    def rileva_rete(self):
        t, r = getattr(self, "rete_letta", (0, None))
        if r and time.monotonic() - t < 5 and r[2] == self.c["modo_rete"]:
            return r[:2]
        ip, via = self.trova_rete()
        self.rete_letta = (time.monotonic(), (ip, via, self.c["modo_rete"]))
        return ip, via

    def trova_rete(self):
        srv = self.c["server"]
        ip = srv["tailscale"] if self.c["modo_rete"] == "tailscale" else srv["lan"]
        if WIN:
            via = win.rotta(ip)
        else:
            rc, out = esegui(["ip", "route", "get", ip], 3)
            via = "Tailscale" if "tailscale" in out else "LAN" if rc == 0 else "Offline"
        self.s["ts"] = self.tailscale()
        return ip, via

    def tailscale(self):
        """1 = collegato, 0 = installato ma non collegato, -1 = non c'e'."""
        if not shutil.which("tailscale"):
            return -1
        rc, out = esegui(["tailscale", "status", "--json", "--peers=false"], 3)
        try:
            d = json.loads(out)
            return int(d["BackendState"] == "Running" and bool(d["Self"]["Online"]))
        except (ValueError, KeyError, TypeError):
            return 0

    def audio(self):
        if WIN:
            v = self.volume_win.leggi()
            if v:
                self.s["volume"], self.s["muto"] = v
            self.uscite = self.volume_win.uscite(self.c["uscite_nascoste"], self.c["nomi_uscite"])
            return
        rc, out = esegui(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], 3)
        if rc == 0 and "Volume:" in out:
            self.s["volume"] = round(float(out.split()[1]) * 100)
            self.s["muto"] = 1 if "MUTED" in out else 0
        rc, out = esegui(["pactl", "-f", "json", "list", "sinks"], 4)
        _, pred = esegui(["pactl", "get-default-sink"], 3)
        if rc == 0:
            pred = pred.strip()
            uscite = []
            for k in json.loads(out):
                nome = k.get("name", "")
                if any(nome.startswith(x) for x in self.c["uscite_nascoste"]):
                    continue
                tipo = ("airplay" if nome.startswith("airplay_rx_") else "gruppo" if nome.startswith("airplay_mr_")
                        else "tv" if "hdmi" in nome else "casse")
                bello = self.c["nomi_uscite"].get(nome) or nome_sistema(k.get("description", "")) or nome
                if tipo == "airplay" and bello == nome:
                    bello = nome.replace("airplay_rx_", "").capitalize()
                if tipo == "gruppo" and bello == nome:
                    bello = " + ".join(p.capitalize() for p in nome.replace("airplay_mr_", "").split("_"))
                uscite.append({"id": nome, "nome": bello, "tipo": tipo, "attiva": int(nome == pred)})
            ordine = {"airplay": 0, "gruppo": 1, "casse": 2, "tv": 3}
            uscite.sort(key=lambda u: (-u["attiva"], ordine[u["tipo"]], u["nome"]))
            self.uscite = uscite[:16]

    def arte_piccola(self):
        """La copertina di cio' che suona qui, piccola, per gli altri computer (cambia solo col brano)."""
        url = (self.art_url or ("",))[0]
        if getattr(self, "arte_mandata", ("", ""))[0] != url:
            dati = immagini.leggi_url(url) if immagini and url else None
            self.arte_mandata = (url, immagini.miniatura_jpeg(dati) if dati else "")
        return self.arte_mandata[1]

    def pip_aperto(self):
        return any(w["pip"] and not w["ridotta"] for w in getattr(self, "finestre", SenzaDesktop()).elenco or [])

    def nome_lettore(self, nome):
        """Come lo vede il box: AirPlay dice anche dove suona."""
        return f"AirPlay su {self.nome_pc()}" if nome == "AirPlay" else nome

    def airplay_altrove(self, solo=None):
        """Se qui non suona niente: la sessione AirPlay che suona su un altro computer di casa (Raspberry, server).
        solo: quel computer, scelto a mano sul box; allora va bene anche in pausa (per poterla riprendere)."""
        mio = self.hub.io["id"] if self.hub.stato == "collegato" else None
        for d in (self.casa_hub() or {}).get("dispositivi", []):
            au = (d.get("stato") or {}).get("audio") or {}
            if solo and d["id"] != solo:
                continue
            if d["id"] != mio and d.get("vivo") and d.get("comandabile") and (au.get("play") or solo) \
                    and au.get("player") == "AirPlay" and au.get("titolo"):
                if getattr(self, "remoto_visto", None) != d["id"]:
                    self.remoto_visto = d["id"]
                    log("AirPlay altrove:", d["id"], d["nome"], d.get("so", ""), "ultimo", d.get("ultimo"), au.get("titolo"), au.get("play"))
                arte = f"data:image/jpeg;base64,{au['arte']}" if au.get("arte") else ""
                pos = au.get("pos", -1)
                if pos >= 0 and au.get("play"):    # avanza da quando l'altro computer l'ha letta
                    pos = min(au.get("durata", 0), pos + int((time.time() - au.get("letto", time.time())) * 1000))
                return d["id"], {"bus": "", "nome": f"AirPlay su {d['nome']}", "suona": int(bool(au.get("play"))), "titolo": au.get("titolo", ""),
                                 "artista": au.get("artista", ""), "album": "", "art": arte, "url": "", "durata": au.get("durata", 0), "pos": pos,
                                 "misto": -1, "ripeti": -1, "avanti": 1, "indietro": 1, "comandi": au.get("comandi", 1)}
        return None, None

    def lettori_casa(self):
        """Per la lista del box: i lettori di qui e le sessioni AirPlay che suonano sugli altri computer."""
        att = f"pc:{self.remoto}" if self.remoto else f"loc:{self.lettori.scelto}" if not isinstance(self.lettori, SenzaDesktop) else ""
        t = [] if isinstance(self.lettori, SenzaDesktop) else \
            [{"k": f"loc:{x['bus']}", "nome": self.nome_lettore(x["nome"]), "titolo": x["titolo"], "artista": x["artista"], "suona": x["suona"]}
             for x in self.lettori.elenco()]
        mio = self.hub.io["id"] if self.hub.stato == "collegato" else None
        for d in (self.casa_hub() or {}).get("dispositivi", []):
            au = (d.get("stato") or {}).get("audio") or {}
            if d["id"] != mio and d.get("vivo") and d.get("comandabile") and au.get("player") == "AirPlay" and au.get("titolo") \
                    and (au.get("play") or f"pc:{d['id']}" == att):
                t.append({"k": f"pc:{d['id']}", "nome": f"AirPlay su {d['nome']}", "titolo": au.get("titolo", ""),
                          "artista": au.get("artista", ""), "suona": int(bool(au.get("play")))})
        visti, unici = set(), []
        for x in t:   # lo stesso video da due parti (il browser e l'integrazione di Plasma): uno solo
            chiave = x["titolo"][:40]   # i due titoli dello stesso video differiscono in coda (" - YouTube", il nome del canale)
            if chiave not in visti or x["k"] == att:
                visti.add(chiave)
                unici.append(x)
        for x in unici:
            x["scelto"] = int(x["k"] == att)
        return unici[:8]

    def media(self):
        locale = not isinstance(self.lettori, SenzaDesktop)
        if locale and self.lettori.stacca_fermo(self.c.get("airplay_s", 900)):
            log("sessione AirPlay ferma da troppo: staccata")
        sc = self.lettore_scelto
        if locale:
            self.lettori.forza = sc[4:] if sc.startswith("loc:") else None
        a = self.lettori.attuale() if locale else None
        pod = self.podcast.stato() if locale else None      # la puntata in corso e' un lettore come gli altri
        if pod and (pod["suona"] or not (a and a["suona"])):
            a = pod
        self.remoto = None
        if sc.startswith("pc:"):   # scelto a mano sul box: quello, finche' c'e'
            altro, r = self.airplay_altrove(sc[3:])
            if r:
                self.remoto, a = altro, r
            else:
                self.lettore_scelto = ""
        elif sc.startswith("loc:") and not (a and a["bus"] == sc[4:]):
            self.lettore_scelto = ""
        # la scelta a mano vale finche' suona: se e' in pausa e altrove qualcosa suona, si torna alla scelta automatica
        ora = time.monotonic()
        if a and a["suona"]:
            self.scelto_suona = ora
        if self.lettore_scelto and not (a and a["suona"]) and ora - getattr(self, "scelto_suona", 0) > 20:
            qui = locale and any(x["suona"] for x in self.lettori.elenco())
            if qui or self.airplay_altrove()[1]:
                self.lettore_scelto = ""
                return self.media()
        # senza una scelta a mano: se qui tace o e' in pausa, vince una sessione AirPlay che suona altrove
        if not self.remoto and not self.lettore_scelto and not (a and a["suona"]):
            altro, r = self.airplay_altrove()
            if r:
                self.remoto, a = altro, r
        at = getattr(self, "remoto_atteso", None)   # comando appena mandato a un altro computer: il suo stato e' in viaggio
        if self.remoto and a and at and at[0] == self.remoto and time.monotonic() < at[2]:
            if a["suona"] == at[1]:
                self.remoto_atteso = None
            else:
                a["suona"] = at[1]
        if a:
            self.player = "" if self.remoto else a["nome"]
            self.s.update(comandi=a.get("comandi", 1), play=a["suona"], titolo=a["titolo"], artista=a["artista"], album=a["album"],
                          player=a["nome"] if self.remoto else self.nome_lettore(a["nome"]),
                          pos=a["pos"], durata=a["durata"], misto=a["misto"], ripeti=a["ripeti"],
                          avanti=a["avanti"], indietro=a["indietro"],
                          video=int(a["url"].startswith("http")))
        else:
            self.player = ""
            self.s.update(comandi=1, play=0, titolo="", artista="", album="", player="", pos=-1, durata=0, misto=-1, ripeti=-1,
                          avanti=0, indietro=0, video=0)
        # se non suona niente ma si gioca, il pannello di Casa e lo sfondo sono del gioco
        if SCHERMO and time.monotonic() - self.gioco_letto > 5:
            self.gioco, self.gioco_letto = ((self.gta.gioco() if self.gta else None) or win.gioco_steam()) if WIN else funzioni.gioco_in_corso(), time.monotonic()
            # il pannello del gioco: le misure e la riga di sintesi del riquadro (Linux e Windows)
            self.gioco_misure = prestazioni.misure(self.macchina, self.fps_gioco()) if self.gioco else None
            self.s["gioco_perf"] = prestazioni.sintesi(self.gioco_misure) if self.gioco_misure else ""
        g = self.gioco or {}
        self.s["gioco_logo"] = self.logo_gioco(g.get("logo", ""), (316, 130), "g")      # nel player: prima dei tasti del gioco
        self.s["gioco_logo_p"] = self.logo_gioco(g.get("logo", ""), (290, 64), "j")     # nella scheda del gioco
        self.s.update(gioco=g.get("nome", ""), gioco_id=g.get("id", ""), gioco_da=g.get("da", 0), gioco_min=g.get("minuti", 0),
                      gioco_amici=steam.elenco((self.casa_hub() or {}).get("amici", {}).get(g.get("id"), [])))
        self.aggiorna_sfondo()
        if a or g:
            self.copertina(a["art"] if a else g.get("immagine", ""), not a, a["url"] if a else "")
        else:
            self.copertina("")
        # lo spettro e' dell'uscita audio di qui: per una sessione di un altro computer sarebbe un'altra musica
        self.spettro.attiva(bool(a and a["suona"] and not self.remoto and any(self.box_schermo.values())))

    def copertina(self, url, gioco=False, pagina=""):
        """Prepara arte, sfondo e accento quando cambia l'immagine del brano."""
        if (url, pagina) == self.art_url or immagini is None:
            return
        self.art_url = (url, pagina)
        self.art = {"arte": "", "sfondo": "", "vetro": "", "accento": 0}
        dati = immagini.miniatura_youtube(pagina) or (immagini.leggi_url(url) if url else None)
        if not dati:
            return
        try:
            arte, sf, acc, vetri = immagini.copertina(dati, gioco)
        except Exception as e:
            log("copertina:", e)
            return
        k = immagini.chiave("", dati)
        tieni = self.fisso["chiavi"] if self.fisso else set()
        for vecchia in [x for x in self.img if x[0] in "hsvtqpo" and x not in tieni]:   # del brano di prima non serve piu' niente
            del self.img[vecchia]
        self.img["h" + k], self.img["s" + k] = arte, sf
        for n, v in vetri.items():
            self.img[n + k] = v
        self.art = {"arte": "h" + k, "sfondo": "s" + k, "vetro": k, "accento": acc}

    def metti_img(self, k, im):
        if k not in self.img:
            # al massimo 120 MB di immagini pronte (il servizio ha 350 di solito e 500 al massimo): via le piu' vecchie,
            # tranne copertina e sfondo di quello che suona ("h", "s")
            tot = sum(len(v[3]) for v in self.img.values())
            for vecchia in [x for x in self.img if x[0] not in "hs"]:
                if tot < 120 << 20:
                    break
                tot -= len(self.img.pop(vecchia)[3])
            self.img[k] = (im.width, im.height, "A", immagini.bgra(im))

    def monitor(self):
        """Tutti i monitor (deckd/schermi.py); lum_monitor e monitor_ok restano per i box di prima."""
        self.monitori = schermi.elenco()
        self.s["monitor_ok"] = int(bool(self.monitori))
        if self.monitori:
            self.s["lum_monitor"] = self.monitori[0]["lum"]

    def app_fissate(self):
        """Le app fissate nella dock di noctalia, o nella barra delle applicazioni di Plasma o di Windows."""
        if WIN:
            return win.app_fissate()
        nomi = []
        try:
            d = json.loads((Path.home() / ".config/noctalia/settings.json").read_text())
            nomi = d.get("dock", {}).get("pinnedApps") or d.get("appLauncher", {}).get("pinnedApps") or []
        except Exception:
            pass
        if not nomi:
            try:
                for riga in (Path.home() / ".config/plasma-org.kde.plasma.desktop-appletsrc").read_text().splitlines():
                    if riga.startswith("launchers="):
                        nomi = [x.split(":", 1)[1].rsplit("/", 1)[-1] for x in riga[10:].split(",") if ":" in x
                                and not x.startswith("preferred:")]
                        break
            except Exception:
                pass
        app, visti = [], set()
        for n in nomi:
            p = immagini.trova_desktop(n)
            d = immagini.leggi_desktop(p) if p else None
            if not d or d["id"] in visti:
                continue
            visti.add(d["id"])
            app.append(d)
        return app

    def app_stato(self):
        if not self.app_def or time.time() - getattr(self, "app_letto", 0) > 300:
            # le app scelte dal box (id dei .desktop); "auto": quelle fissate nella dock di noctalia o di Plasma
            defs = self.app_fissate() if self.c["app"] == "auto" else [x for x in map(self.app_da_id, self.c["app"]) if x]
            defs += self.c.get("app_extra", [])
            for d in defs:
                self.app_logo(d)
            self.app_def, self.app_letto = defs[:24], time.time()
        # aperta = ha una finestra (anche ridotta): un processo in background (Bazaar, i servizi) non conta
        app = []
        for a in self.app_def:
            w = self.finestre.di(a)
            app.append({"id": a["id"], "nome": a["nome"], "logo": a.get("logo", ""), "attiva": 2 if any(x["attiva"] for x in w) else int(bool(w)), "fissa": 1})
        # e quelle aperte che non sono nell'elenco: si vedono in "In esecuzione"
        for w in self.finestre.elenco:
            k = w["app"] or w["classe"]
            if not k or w["pip"] or any(x["id"].lower() in (w["app"].lower(), w["classe"].lower()) for x in app):
                continue
            a = self.app_da_id(k)
            if not a or any(x["id"] == a["id"] for x in app):
                continue
            self.app_logo(a)
            app.append({"id": a["id"], "nome": a["nome"], "logo": a["logo"], "attiva": 2 if w["attiva"] else 1, "fissa": 0})
        if any(w["pip"] for w in self.finestre.elenco) and video.cattura_presente():
            app.insert(0, {"id": "pip", "nome": "Video in PiP", "logo": self.logo_pip(), "attiva": 0})
        if WIN and self.gta:
            app.insert(0, {"id": "gta", "nome": gta.NOME, "logo": "", "attiva": 2 if self.gta.processo() else 0})
        self.app = app

    def app_da_id(self, x):
        """Un'app dal suo .desktop (id o voce di configurazione); in memoria: le finestre lo chiedono ogni 3 secondi."""
        if isinstance(x, dict):
            return x
        if WIN:
            return win.app_da_id(x)
        c = self.__dict__.setdefault("desktop_cache", {})
        if x not in c:
            p = immagini.trova_desktop(x) if immagini else None
            c[x] = immagini.leggi_desktop(p) if p else None
        return dict(c[x]) if c[x] else None

    def app_nota(self, id_):
        """Un'app dell'elenco del box, o una installata (quelle aperte ma non in elenco, quelle dei widget)."""
        return next((x for x in self.app_def if x["id"] == id_), None) or self.app_da_id(id_)

    def app_logo(self, d):
        d.setdefault("logo", "")
        if WIN and d.get("appid") and not d["logo"]:
            png = win.app_icona(d)
            if png:
                try:
                    k = "a" + immagini.chiave("", png)
                    self.metti_img(k, immagini.logo(png, 56))
                    d["logo"] = k
                except Exception:
                    pass
        elif d.get("icona") and not d["logo"]:
            png = immagini.png_icona(d["icona"])
            if png:
                try:
                    k = "a" + immagini.chiave("", png)
                    self.metti_img(k, immagini.logo(png, 56))
                    d["logo"] = k
                except Exception:
                    pass

    def app_installate(self):
        """Le app con un .desktop da mostrare (non NoDisplay), per nome: per aggiungerle dal box."""
        if WIN:
            return win.app_installate()
        visti, out = set(), []
        for c in immagini.CARTELLE_DESKTOP if immagini else []:
            for p in sorted(c.glob("*.desktop")):
                if p.stem in visti:
                    continue
                try:
                    t = p.read_text(errors="replace")
                except OSError:
                    continue
                if re.search(r"^(NoDisplay|Hidden)\s*=\s*true", t, re.M | re.I) or "[Desktop Entry]" not in t:
                    continue
                d = immagini.leggi_desktop(p)
                if d:
                    visti.add(p.stem)
                    out.append(d)
        return sorted(out, key=lambda d: d["nome"].lower())

    def logo_pip(self):
        if "apip" not in self.img:
            png = immagini.png_icona("video-x-generic")
            if not png:
                return ""
            self.metti_img("apip", immagini.logo(png, 56))
        return "apip"

    def guarda(self, wid):
        """Apre sul deck il video di una finestra."""
        for f in list(self.scritture):
            f(f"W\t{wid}\n".encode())

    # ---------------------------------------------------------------- comandi dal box
    def ambiente(self):
        env = dict(os.environ)
        if WIN:
            return env
        _, out = esegui(["systemctl", "--user", "show-environment"], 3)
        for riga in out.splitlines():
            if "=" in riga:
                k, v = riga.split("=", 1)
                env[k] = v
        return env

    def voci_app_web(self):
        """Le app web per la pagina App del box ("web:<id>"); con "processo", solo mentre quel programma gira."""
        voci = []
        for a in self.app_web.elenco():
            if a.get("processo") and not funzioni_processo(a["processo"]):
                continue
            voci.append({"id": "web:" + a["id"], "nome": a.get("nome") or a["id"], "logo": "", "attiva": 1})
        return voci

    def comando(self, az, id_, val):
        """Esegue un comando del box. Torna None, oppure il testo da mostrare se non e' riuscito."""
        if az == "app_tocco":                  # 30 al secondo mentre si trascina: niente log, subito al browser
            return self.app_web.tocco(id_, val)
        if az == "finestra_tocco":             # i tocchi sulla finestra guardata a tutto schermo ("Guarda sul deck")
            return self.tocco_finestra(id_, val)
        log("comando", az, id_, val)
        if WIN and az in ("volume", "muto"):
            try:
                self.volume_win.imposta(val) if az == "volume" else self.volume_win.muto()
            except Exception as e:
                return f"Volume non raggiungibile ({e.__class__.__name__})"
        elif az == "volume":
            esegui(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{max(0, min(100, int(val))) / 100:.2f}"])
        elif az == "muto":
            esegui(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
        elif az == "media" and id_ in ("play_pausa", "precedente", "successivo", "misto", "ripeti"):
            if self.remoto:   # la sessione e' su un altro computer: ci pensa lui, tramite l'hub
                e = self.hub.chiedi(t="cmd", a=self.remoto, az="media", id=id_, val="").get("e")
                if not e:   # comandato da qui: resta nel pannello anche in pausa
                    self.lettore_scelto, self.scelto_suona = f"pc:{self.remoto}", time.monotonic()
                if not e and id_ == "play_pausa":   # finche' il suo stato non torna dall'hub
                    self.remoto_atteso = (self.remoto, int(not self.s.get("play")), time.monotonic() + 8)
                return e
            if self.s.get("player") == "Podcast" and self.podcast.attivo():
                return self.podcast.comando(id_)
            return self.lettori.comando(id_)
        elif az == "podcast_play":
            self.podcast.suona(id_)
        elif az == "podcast_ferma":
            self.podcast.ferma()
        elif az == "lettore" and any(x["k"] == id_ for x in self.lettori_casa()):
            self.lettore_scelto, self.scelto_suona = id_, time.monotonic()   # 20 s per farlo partire prima che decada
        elif WIN and az == "uscita" and any(u["id"] == id_ for u in self.uscite):
            self.volume_win.scegli(id_)
        elif az == "uscita" and any(u["id"] == id_ for u in self.uscite):
            esegui(["pactl", "set-default-sink", id_])
            _, out = esegui(["pactl", "list", "short", "sink-inputs"])
            for riga in out.splitlines():
                esegui(["pactl", "move-sink-input", riga.split()[0], id_])
        elif az == "lum_monitor":         # id: un monitor; vuoto: tutti insieme
            ok = 0
            for m in getattr(self, "monitori", []):
                if id_ in ("", m["id"]):
                    try:
                        schermi.imposta(m["id"], val)
                        m["lum"], ok = int(val), ok + 1
                    except Exception as e:
                        log("monitor", m["id"], e)
            if not ok:
                return "Il monitor non risponde"
            self.s["lum_monitor"] = int(val)
        elif az in ("lum_box", "spegnimento", "modo_rete", "lingua", "casa_disp", "pausa_s", "dock", "sfondo_si", "orologio", "airplay_s", "vetro_modo"):
            if az == "orologio" and val in ("centro", "basso"):
                self.c["orologio"] = val
            elif az == "sfondo_si" and val in ("0", "1"):
                self.c["sfondo_si"] = val == "1"
                self.art_url = None
            elif az == "vetro_modo" and val in ("ovunque", "dock", "no"):
                self.c["vetro_modo"] = val
            elif az == "airplay_s" and val in ("300", "900", "1800", "0"):
                self.c["airplay_s"] = int(val)
            elif az == "pausa_s" and val in ("60", "300", "900", "0"):
                self.c["pausa_s"] = int(val)
            elif az == "dock" and id_ in ("audio", "luci", "server", "pc", "app", "ia", "schermi"):
                n = [x for x in self.c.get("dock_nascoste", []) if x != id_]
                self.c["dock_nascoste"] = n + ([id_] if val == "0" else [])
            elif az == "lingua" and val in ("it", "en"):
                self.c["lingua"] = val
            elif az == "casa_disp" and val in ("riga", "2x3", "2x4"):
                self.c["casa_disp"] = val
            elif az == "modo_rete" and val in ("auto", "lan", "tailscale"):
                self.c["modo_rete"] = val
            elif az == "lum_box":
                self.c["lum_box"] = max(5, min(100, int(val)))
            elif az == "spegnimento":
                self.c["spegnimento_s"] = max(0, int(val))
            salva_config(self.c)
            if az != "modo_rete":
                self.allinea_box(True)
        elif az.startswith("guest_") or az in ("luce", "luce_lum", "luci_tutte"):
            return self.comando_casa(az, id_, val)
        elif az == "nome_uscita":      # il nome di un'uscita audio, scelto dal box; vuoto = quello del sistema
            if not re.fullmatch(r"[^\t\n|]{0,40}", val):
                return "Nome non valido"
            if val.strip():
                self.c["nomi_uscite"][id_] = val.strip()
            else:
                self.c["nomi_uscite"].pop(id_, None)
            salva_config(self.c)
        elif az == "casa":             # un riquadro di Casa: quale (0-23) e cosa mostra; "" = vuoto (il box mostra +)
            if not id_.isdigit() or int(id_) >= CASA_MAX or not re.fullmatch(r"[^\s|]{0,90}", val):
                return "Riquadro non valido"
            l, i = list(self.c["casa"]), int(id_)
            l += [""] * (i + 1 - len(l))
            l[i] = val
            while l and not l[-1]:
                l.pop()
            self.c["casa"] = l
            salva_config(self.c)
            self.allinea_box(True)
        elif az == "pip" and not WIN:
            w = next((x for x in self.finestre.elenco if x["pip"]), None)
            if val == "chiudi":
                return self.finestre.agisci(w["id"], "chiudi") if w else None
            b = self.finestre.del_video(self.s["titolo"])
            return None if w else self.finestre.apri_pip(b, video.programma("casa-pip"), self.ambiente()) if b else "La scheda del video non è aperta davanti"
        elif WIN and self.gta and az == "gioco" and not self.gioco:
            return self.gta.agisci("avvia") if val != "chiudi" else None
        elif WIN and self.gta and az == "gioco" and val == "chiudi" and self.gioco["nome"] == gta.NOME:
            return self.gta.agisci("chiudi")
        elif WIN and self.gta and az in ("app_avvia", "app_chiudi") and id_ == "gta":
            return self.gta.agisci("avvia" if az == "app_avvia" else "chiudi") if (az == "app_chiudi") == bool(self.gioco) else None
        elif az in ("app_togli", "app_metti"):     # l'elenco delle app lo sceglie il box
            if self.c["app"] == "auto":
                self.c["app"] = [a["id"] for a in self.app_def if not a.get("web")]
            l = [x if isinstance(x, str) else x.get("id", "") for x in self.c["app"]]
            l = [x for x in l if x != id_]
            if az == "app_metti":
                if not self.app_da_id(id_):
                    return "App non trovata"
                l.append(id_)
            self.c["app"] = l[:24]
            salva_config(self.c)
            self.app_def = []                     # si rilegge al prossimo giro
        elif az == "gioco_chiudi":       # il pulsante della pagina del gioco manda sempre "1"
            return self.comando("gioco", id_, "chiudi")
        elif az == "gioco" and self.gioco:
            w = [x for x in self.finestre.elenco if x["classe"] == f"steam_app_{self.gioco['id']}" or x["titolo"].strip() == self.gioco["nome"]
                 or (win if WIN else funzioni).discende(x["pid"], self.gioco["pid"])]
            if not w:
                return "Il gioco non ha ancora una finestra"
            return self.finestre.agisci(w[0]["id"], "chiudi" if val == "chiudi" else "attiva")
        elif az == "voce":
            return self.voce.comando(id_, val)
        elif az == "pc_fn":
            a, _, k = id_.partition(":")
            return self.funzione(k) if a == self.hub.io["id"] else self.hub.chiedi(t="cmd", a=a, az="pc_fn", id=k, val="1").get("e")
        elif az == "app_fn":
            return self.funzione(id_)
        elif az == "gioco_avvia" and id_.isdigit():   # dalla pagina Giochi: lo avvia Steam (le scorciatoie hanno l'id a 64 bit)
            g = next((x for x in self.giochi_lib if x["id"] == id_), None)
            if not g:
                return "Gioco non trovato"
            uri = f"steam://rungameid/{(int(id_) << 32) | 0x02000000 if g['scorciatoia'] else id_}"
            if WIN:
                os.startfile(uri)
            else:
                subprocess.Popen(["steam", "-silent", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        elif az == "app_avvia" and id_ == "pip":
            w = next((x for x in self.finestre.elenco if x["pip"]), None)
            if w and w["ridotta"]:
                self.finestre.agisci(w["id"], "mostra")
                time.sleep(0.4)
                self.novita()
            for f in list(self.scritture) if w else []:
                f(b"WP\n")
            return None if w else "Il video in PiP è stato chiuso"
        elif az in ("app_avvia", "app_chiudi"):
            a = self.app_nota(id_)
            if a:
                if az == "app_avvia":
                    cmd = a.get("avvia") or ["gtk-launch", Path(a["desktop"]).name]
                    return self.lancia(a["nome"], cmd)
                else:
                    w = self.finestre.di(a)
                    if w and not a.get("chiudi"):       # come la X della finestra: l'app puo' chiedere di salvare
                        for x in w:
                            self.finestre.agisci(x["id"], "chiudi")
                    elif WIN:
                        win.app_chiudi(a)
                    else:
                        esegui(a.get("chiudi") or ["pkill", "-TERM", "-x", a.get("processo", a["id"])[:15]])

    def scarica_img(self, k, url, lavora):
        """Chiave dell'immagine, "" finche' non e' pronta: la scarica un altro thread, lo stato non aspetta la rete."""
        if k in self.img:
            return k
        if url and k not in self.scaricando:
            self.scaricando.add(k)

            def scarica():
                dati = immagini.leggi_url(url)
                try:
                    if dati:
                        self.metti_img(k, lavora(dati))
                        self.scaricando.discard(k)
                        self.novita()
                except Exception as e:
                    log("immagine:", url, e)
            threading.Thread(target=scarica, daemon=True).start()
        return ""

    def faccia(self, url, lato):
        if not immagini:          # senza Pillow niente immagini
            return ""
        if not url.startswith("https://cdn.discordapp.com/"):
            return ""
        return self.scarica_img(f"f{lato}" + immagini.chiave("", url.encode()), url, lambda d: immagini.tondo(d, lato))   # "f": non "v", che e' il vetro (il box ne tiene solo due)

    def logo(self, url):
        if not immagini:          # senza Pillow niente immagini
            return ""
        return self.scarica_img("l" + immagini.chiave("", url.encode()), url, lambda d: immagini.logo(d, 28)) if url.startswith("https://") else ""

    def marchio(self, stato, lato=40):
        """Logo della distribuzione di un computer, dal suo stato."""
        if not immagini:          # senza Pillow niente immagini
            return ""
        nome = stato.get("logo") or pc.logo_da(stato.get("so"))
        if not re.fullmatch(r"[a-z0-9-]{2,40}", nome or ""):
            return ""
        url = f"https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/{nome}.png"
        return self.scarica_img(f"l{lato}" + immagini.chiave("", url.encode()), url, lambda d: immagini.marchio(d, lato))

    # ---------------------------------------------------------------- finestre di dettaglio
    def fps_gioco(self):
        """Fotogrammi al secondo del gioco, se qualcuno li da' (0 se no): la mod leonidual per GTA, MangoHud su Linux."""
        if WIN:
            return int((self.gta.j or {}).get("fps") or 0) if self.gta and self.gta.collegata() else 0
        return prestazioni.fps_mangohud()

    # ---------------------------------------------------------------- widget di Casa (deckd/widget.py)
    def widget_aggiorna(self):
        """Ogni 5 minuti il calendario, ogni 15 il meteo."""
        hub = self.casa_hub() or {}           # l'hub: i luoghi scelti nella sua pagina, e iCloud e Google gia' letti
        if time.time() - getattr(self, "meteo_t", 0) > 880 or hub.get("meteo", self.c["meteo"]) != getattr(self, "meteo_luoghi", None):
            self.meteo_luoghi = hub.get("meteo", self.c["meteo"])
            self.meteo.aggiorna(self.meteo_luoghi)
            self.meteo_t = time.time()
        self.calendario.aggiorna(widget.fonti_kde() + [(x["nome"], x["url"]) for x in self.c["calendari"]], hub.get("eventi", []))

    def logo_gioco(self, percorso, lato, pre):
        """Il logo di Steam del gioco (la scritta del titolo), gia' alla misura in cui il box lo mostra (lato: larghezza e
        altezza massime): il box non ridimensiona. pre distingue le misure (player, scheda)."""
        if not percorso or not immagini:
            return ""
        try:
            chiave = pre + immagini.chiave("", Path(percorso).read_bytes())
            if chiave not in self.img:
                from PIL import Image
                im = Image.open(percorso).convert("RGBA")
                im = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))
                im.thumbnail(lato, Image.LANCZOS)
                self.metti_img(chiave, im)
            return chiave
        except Exception as e:
            log("logo del gioco:", e)
            return ""

    def app_messaggi(self, k):
        """L'app di un widget di messaggi: su Linux il suo .desktop, su Windows il programma del menu Start che ha uno dei suoi nomi ("cerca")."""
        c = self.c["messaggi"][k]
        if WIN:
            return next((dict(a) for a in win.app_installate() if any(x.lower() in a["nome"].lower() for x in c.get("cerca", []))), None)
        p = immagini.trova_desktop(c.get("desktop", "")) if immagini else None
        return immagini.leggi_desktop(p) if p else None

    def logo_wid(self, k):
        """Il logo vero dell'app di messaggi (dal suo .desktop), come le app della dock. "" se non c'e'."""
        if k in self.loghi_wid and self.loghi_wid[k] in self.img:
            return self.loghi_wid[k]
        self.loghi_wid[k] = ""
        try:
            d = self.app_messaggi(k)
            png = win.app_icona(d) if WIN and d else immagini.png_icona(d["icona"]) if d and d.get("icona") else None
            if png:
                self.loghi_wid[k] = "a" + immagini.chiave("", png)
                self.metti_img(self.loghi_wid[k], immagini.logo(png, 40))
        except Exception as e:
            log("logo del widget", k, e)
        return self.loghi_wid[k]

    def widget_righe(self):
        """(id, icona, valore, nome, sotto, colore, logo) per le righe X del box."""
        r = [(k, *self.meteo.riga(n), "") for k, n in self.meteo.ids().items()]
        r.append(("calendario", *self.calendario.riga(), ""))
        presenti = [f"{a['id']} {a['nome']}" for a in self.app]
        r += [(k, *self.messaggi.riga(k), self.logo_wid(k)) for k in self.messaggi.ids(presenti)]
        return r

    def finestra_widget(self, chiave, resto):
        if resto.startswith("meteo-") and resto in self.meteo.ids():
            return self.meteo.finestra(chiave, self.meteo.ids()[resto])
        if resto == "calendario":
            return self.calendario.finestra(chiave)
        if resto in self.c["messaggi"]:
            r = self.messaggi.finestra(chiave, resto)
            r[0] = (*r[0], self.logo_wid(resto))
            p = self.app_messaggi(resto)
            if p:
                r.append(("DB", "app_avvia", p["id"], f"Apri {self.c['messaggi'][resto]['nome']}", self.logo_wid(resto) or "apps", self.c["messaggi"][resto].get("colore", "60a5fa"), 1, "", ""))
            return r
        return [("DE", "Widget non disponibile")]

    # ---------------------------------------------------------------- pagina Giochi (deckd/giochi.py)
    def poster(self, g):
        """La copertina verticale di Steam a 132x198, gia' a misura per la griglia del box. Se manca: l'immagine larga
        sfocata e scurita col logo in mezzo. "" se non c'e' niente."""
        if not immagini or not (g["poster"] or (g["logo"] and g["largo"])):
            return ""
        try:
            fonti = [g["poster"]] if g["poster"] else [g["largo"], g["logo"]]
            k = "k" + immagini.chiave("", b"".join(Path(p).read_bytes() for p in fonti))
            if k not in self.img:
                from PIL import Image, ImageOps, ImageFilter, ImageEnhance
                if g["poster"]:
                    im = ImageOps.fit(Image.open(g["poster"]).convert("RGBA"), (132, 198), Image.LANCZOS)
                else:
                    im = ImageOps.fit(Image.open(g["largo"]).convert("RGBA"), (132, 198), Image.LANCZOS, centering=(1, 0.5))
                    im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(4))).enhance(0.55)
                    lg = Image.open(g["logo"]).convert("RGBA")
                    lg = lg.crop(lg.getchannel("A").getbbox() or (0, 0, *lg.size))
                    lg.thumbnail((116, 120), Image.LANCZOS)
                    im.alpha_composite(lg, ((132 - lg.width) // 2, (198 - lg.height) // 2))
                self.metti_img(k, im)
            return k
        except Exception as e:
            log("copertina del gioco:", e)
            return ""

    def finestra_giochi(self, chiave, resto):
        if time.monotonic() - getattr(self, "giochi_letti", -1e9) > 60:
            self.giochi_lib, self.giochi_letti = giochi.libreria(), time.monotonic()
        corre = (self.gioco or {}).get("id")
        if chiave == "giochi:":
            lib = self.giochi_lib[:30]          # le immagini costano memoria sul box: i 30 giocati per ultimi
            self.img_fin = [self.poster(g) for g in lib]
            r = [("DET", chiave, "Giochi", "", "", f"{len(self.giochi_lib)} giochi", "94a3b8")]
            for g, k in zip(lib, self.img_fin):
                sotto = "In gioco" if g["id"] == corre else f"{giochi.ore(g['minuti'])} · {giochi.quando(g['ultimo'])}" if g["minuti"] else "Mai giocato"
                r.append(("DP", "apri", f"gioco_lib:{g['id']}", k, g["nome"], sotto))
            return r
        g = next((x for x in self.giochi_lib if x["id"] == resto), None)
        if not g:
            return [("DE", "Gioco non trovato")]
        fascia = self.fascia_gioco(g)
        self.img_fin = [fascia]
        in_corso = g["id"] == corre
        r = [("DET", chiave, g["nome"], "", "", "In gioco" if in_corso else f"Ultima volta {giochi.quando(g['ultimo'])}",
              "34d399" if in_corso else "94a3b8")]
        if fascia:
            r.append(("DW", fascia))
        r += [("DK", "sports_esports", "Ore giocate", giochi.ore(g["minuti"])), ("DK", "event", "Ultima partita", giochi.quando(g["ultimo"]))]
        amici = (self.casa_hub() or {}).get("amici", {}).get(g["id"], [])
        r.append(("DK", "chat", "Amici in gioco", steam.elenco(amici) if amici else "nessuno"))
        if not g["scorciatoia"]:
            ob = self.obiettivi(g["id"])
            if ob:
                fatti = [x for x in ob if x.get("achieved")]
                r.append(("DK", "check_circle", "Obiettivi", f"{len(fatti)} su {len(ob)}"))
                fatti.sort(key=lambda x: -x.get("unlocktime", 0))
                if fatti:
                    r.append(("DS", "Ultimi obiettivi"))
                    r += [("DR", x.get("name") or x.get("apiname", ""), giochi.quando(x.get("unlocktime"))) for x in fatti[:6]]
            c = self.__dict__.setdefault("notizie_cache", {})
            if g["id"] not in c or time.time() - c[g["id"]][0] > 600:     # la pagina si rilegge ogni 3 s
                try:
                    c[g["id"]] = (time.time(), giochi.notizie(g["id"]))
                except Exception:
                    c[g["id"]] = (time.time(), [])
            nz = c[g["id"]][1]
            if nz:
                r.append(("DS", "Notizie"))
                r += [("DR", time.strftime("%d/%m/%Y", time.localtime(t)), titolo) for t, titolo in nz]
        if in_corso:
            r += [("DB", "gioco", g["id"], "Vai al gioco", "sports_esports", "60a5fa", 1, "", ""),
                  ("DB", "gioco_chiudi", g["id"], "Chiudi", "close", "f87171", 1, f"Chiudere {g['nome']}?", "I dati non salvati verranno persi.")]
        else:
            r.append(("DB", "gioco_avvia", g["id"], "Gioca", "play_arrow", "34d399", 1, "", ""))
        return r

    def fascia_gioco(self, g):
        """La testata del dettaglio: l'immagine larga (tenuta a destra, dove stanno i personaggi) sfumata a sinistra,
        col logo grande sopra; 852x220, gia' a misura. "" se manca l'immagine."""
        if not immagini or not g["largo"]:
            return ""
        try:
            fonti = [g["largo"]] + ([g["logo"]] if g["logo"] else [])
            k = "b" + immagini.chiave("", b"".join(Path(p).read_bytes() for p in fonti))
            if k not in self.img:
                import numpy as np
                from PIL import Image, ImageOps
                im = ImageOps.fit(Image.open(g["largo"]).convert("RGBA"), (852, 220), Image.LANCZOS, centering=(1, 0.4))
                a = np.asarray(im).astype(np.float32)
                a[..., :3] *= np.interp(np.arange(852), [0, 380, 852], [0.25, 0.75, 1])[None, :, None]   # a sinistra scura: li' va il logo
                im = Image.fromarray(a.astype(np.uint8), "RGBA")
                if g["logo"]:
                    lg = Image.open(g["logo"]).convert("RGBA")
                    lg = lg.crop(lg.getchannel("A").getbbox() or (0, 0, *lg.size))
                    lg.thumbnail((340, 170), Image.LANCZOS)
                    im.alpha_composite(lg, (28, (220 - lg.height) // 2))
                self.metti_img(k, im)
            return k
        except Exception as e:
            log("fascia del gioco:", e)
            return ""

    def img_url(self, url, lato, pre):
        """Un'immagine da un indirizzo (copertina di un podcast), quadrata e gia' a misura; in memoria per indirizzo."""
        if not url or not immagini:
            return ""
        k = pre + hashlib.sha1(f"{url}{lato}".encode()).hexdigest()[:12]
        if k not in self.img:
            try:
                from PIL import Image, ImageOps
                import io
                f = (DATI / "img" if WIN else Path.home() / ".cache/casa-deck/img") / (k + ".png")      # sopravvive ai riavvii: niente da riscaricare
                if f.exists():
                    self.metti_img(k, Image.open(f).convert("RGBA"))
                    return k
                dati = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "casa-deck"}), timeout=10).read()
                im = ImageOps.fit(Image.open(io.BytesIO(dati)).convert("RGBA"), (lato, lato), Image.LANCZOS)
                f.parent.mkdir(parents=True, exist_ok=True)
                im.save(f)
                self.metti_img(k, im)
            except Exception as e:
                log("immagine:", e)
                return ""
        return k

    def finestra_podcast(self, chiave, resto):
        """podcast: le iscrizioni (e cosa si sta ascoltando, e le puntate iniziate); pod:<id>: le puntate di un podcast."""
        if not podcast.DB.exists():              # Windows: le iscrizioni pubblicate dal deckd di Linux, conservate dall'hub
            self.podcast.esterne = next((x["stato"]["podcast"] for x in (self.casa_hub() or {}).get("dispositivi", [])
                                         if isinstance(x.get("stato", {}).get("podcast"), list)), [])
        show = self.podcast.iscrizioni()
        durata = lambda s: f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min"
        if chiave == "podcast:":
            r = [("DET", chiave, "Podcast", "", "", f"{len(show)} podcast", "94a3b8")]
            ora = self.podcast.ora if self.podcast.attivo() else None
            if ora:
                r += [("DS", "In ascolto"), ("DL", "podcast_ferma", "", ora["titolo"], ora["show"], "close")]
            iniziate = [p for s in show for p in self.podcast.puntate(s) if p["url"] in self.podcast.punti and (not ora or p["url"] != ora["url"])]
            if iniziate:
                r.append(("DS", "Da riprendere"))
                r += [("DL", "podcast_play", p["k"], p["titolo"], f"{p['show']} · {durata(max(0, p['durata'] - self.podcast.punti[p['url']]))} rimasti",
                       "replay") for p in iniziate[:5]]
            r.append(("DS", "Iscrizioni"))
            self.img_fin = [self.img_url(s["immagine"], 132, "n") for s in show]
            for s, k in zip(show, self.img_fin):
                l = self.podcast.puntate(s)
                r.append(("DP", "apri", f"pod:{s['id']}", k, s["titolo"], f"ultima {giochi.quando(l[0]['data'])}" if l else ""))
            return r
        s = next((x for x in show if x["id"] == resto), None)
        if not s:
            return [("DE", "Podcast non trovato")]
        self.img_fin = [self.img_url(s["immagine"], 64, "n")]
        r = [("DET", chiave, s["titolo"], "", "", "", "94a3b8", self.img_fin[0]), ("DS", "Puntate")]
        for p in self.podcast.puntate(s):
            fatto = self.podcast.punti.get(p["url"])
            sotto = " · ".join(x for x in (time.strftime("%d/%m/%Y", time.localtime(p["data"])) if p["data"] else "",
                                            durata(p["durata"]) if p["durata"] else "",
                                            f"da riprendere, {durata(max(0, p['durata'] - fatto))} rimasti" if fatto and p["durata"] else "") if x)
            r.append(("DL", "podcast_play", p["k"], p["titolo"], sotto, "replay" if fatto else "play_arrow"))
        return r

    def obiettivi(self, appid):
        """Gli obiettivi Steam dell'account di questo PC, chiesti all'hub (che ha la chiave); in memoria 10 minuti."""
        c = getattr(self, "ob_cache", {})
        self.ob_cache = c
        if appid in c and time.time() - c[appid][0] < 600:
            return c[appid][1]
        sid = giochi.steam_id() if SCHERMO else ""
        if not sid or not self.casa_hub():
            return []
        try:
            e = self.hub.chiedi(t="steam", m="ISteamUserStats/GetPlayerAchievements/v1/", p={"appid": appid, "steamid": sid, "l": "italian"})
            ob = ((e.get("v") or {}).get("playerstats") or {}).get("achievements") or []
        except OSError:
            ob = []
        c[appid] = (time.time(), ob)
        return ob

    def finestra(self, chiave):
        """Contenuto della finestra aperta sul box: tuple DET, DT, DM, DR, DS, DI, DN, DB (vedi deck/pag_finestra.c)."""
        cosa, _, resto = chiave.partition(":")
        if cosa in ("giochi", "gioco_lib"):
            return self.finestra_giochi(chiave, resto)
        if cosa in ("podcast", "pod"):
            return self.finestra_podcast(chiave, resto)
        if cosa == "app_aggiungi":              # le app installate, per aggiungerle all'elenco del box
            mie = {a["id"] for a in self.app_def}
            r = [("DET", chiave, "Aggiungi un'app", "", "", "", "94a3b8"), ("DT", "Installate")]
            r += [("DV", "app_metti", a["id"], a["nome"], -1, 1, "add", "", "") for a in self.app_installate() if a["id"] not in mie][:120]
            return r
        if cosa == "wid":
            return self.finestra_widget(chiave, resto)
        if cosa == "gioco":                    # il pannello del gioco in corso (Linux e Windows)
            g = self.gioco
            if not g:
                return [("DET", chiave, "Gioco", "", "", "Nessun gioco in corso", "94a3b8")]
            m = prestazioni.misure(self.macchina, self.fps_gioco())
            ore = int(time.time() - g.get("da", time.time())) // 60
            r = [("DET", chiave, g["nome"], "", "", "In gioco", "34d399"), *prestazioni.righe(m), ("DT", "Partita"),
                 ("DR", "Da quanto", f"{ore // 60} h {ore % 60} min" if ore >= 60 else f"{ore} min")]
            if g.get("minuti"):
                r.append(("DR", "In tutto", f"{g['minuti'] // 60} ore"))
            if self.s.get("gioco_amici"):
                r.append(("DR", "Amici nel gioco", self.s["gioco_amici"]))
            return r
        if cosa == "guest":
            g = next((g for g in self.guest if f"{g['tipo']}:{g['id']}" == resto), {})
            return [(*x, self.marchio(g)) if x[0] == "DET" else x for x in self.finestra_guest(resto)]
        if cosa == "voce":
            v = self.voce.stato
            return [("DET", chiave, "Audio di Discord", "", "", "In chiamata" if v["canale"] else "Fuori chiamata", "34d399" if v["canale"] else "94a3b8"),
                    ("DT", "Dispositivi"), *self.righe_audio_discord()]
        if cosa == "pc":
            return self.finestra_pc(chiave)
        if cosa == "app":
            return self.finestra_app(resto)
        raise ValueError(chiave)

    def finestra_pc(self, chiave):
        """La scheda di un computer. Di un altro la chiede all'hub, che la chiede a lui; i comandi portano il suo identificativo."""
        mio = self.hub.io["id"]
        a = chiave[3:]
        if a != mio:
            m = self.hub.chiedi(t="finestra", k=chiave)
            d = next((d for d in (self.casa_hub() or {}).get("dispositivi", []) if d["id"] == a), None)
            suo = next((x[2] for x in m.get("v") or [] if x[0] == "DET"), "")
            for x in m.get("v") or []:
                if x[0] == "DB" and d and suo:
                    x[7] = x[7].replace(suo, d["nome"])
                if x[0] == "DET" and d:        # il nome dato sulla pagina dell'hub, e il logo
                    x[2:] = [d["nome"], *x[3:7], self.marchio(d["stato"])]
            return [tuple(x) for x in m["v"]] if m.get("v") else [("DE", m.get("e") or "Quel computer non risponde")]
        righe = self.macchina.finestra(chiave, self.nome_pc(), lambda op, *d: f"{mio}:{self.offri('pc', op, *d)}", bool(self.svegliare))
        if SCHERMO:
            righe[0] += (self.marchio(self.macchina.fisso),)
        return righe

    def nome_pc(self):
        return self.c.get("nome_pc") or socket.gethostname()

    def pc_azione(self, op, *d):
        if op == "finisci":
            return self.macchina.finisci(*d)
        if op == "servizio":
            return self.macchina.riavvia_servizio(d[0])
        if op == "energia":
            return self.macchina.alimentazione(d[0])

    def righe_pc(self, c):
        """I computer per la pagina PC: quelli dell'hub, o solo questo se l'hub manca."""
        mio, ora = self.hub.io["id"], time.time()
        D = c["dispositivi"] if c else [{"id": mio, "nome": self.nome_pc(), "vivo": True, "ultimo": ora, "stato": self.macchina.ultimo}]
        r = []
        for d in D:
            s = self.macchina.ultimo if d["id"] == mio else d["stato"]
            q = limiti.quando(d["ultimo"], ora) if d["ultimo"] and not d["vivo"] else ""
            quando = "oggi " + q if q.startswith("alle") else q
            r.append(f"K\t{d['id']}\t{pulisci(d['nome'])}\t{pulisci(s.get('so', ''))}\t{int(d['vivo'])}\t{quando}\t{int(d['id'] == mio)}\t{s.get('cpu', 0)}"
                     f"\t{s.get('mem', 0)}\t{s.get('maxmem', 0)}\t{s.get('disco', 0)}\t{s.get('temp', -1)}\t{s.get('acceso_da', 0)}\t{s.get('batt', -1)}\t{self.marchio(s)}")
        return r

    def offri(self, cosa, *dati):
        if len(self.offerte) > 2000:
            self.offerte.clear()
        k = hashlib.sha1(repr((cosa, dati)).encode()).hexdigest()[:12]
        self.offerte[k] = (cosa, dati)
        return k

    def righe_audio_discord(self):
        """Uscita e microfono solo per Discord: la musica resta dov'e'."""
        r = []
        for titolo, k, cmd, ico in (("Uscita", "uscite", "uscita", "speaker"), ("Microfono", "microfoni", "microfono", "mic")):
            if self.voce.stato[k]:
                r += [("DS", titolo)] + [("DV", "app_fn", self.offri("voce", cmd, x["id"]), x["nome"], int(x["scelto"]), 1, ico) for x in self.voce.stato[k]]
        return r or [("DN", "Discord non è collegato.")]

    def finestra_app(self, id_):
        if id_ == "gta" and self.gta:
            return self.gta.righe(f"app:{id_}", lambda op, *d: self.offri("gta", op, *d), self.macchina)
        a = self.app_nota(id_)
        if not a:
            raise ValueError(id_)
        w = self.finestre.di(a)
        davanti = any(x["attiva"] for x in w)
        su = next((x["attiva"] for x in self.app if x["id"] == id_), 0)
        r = [("DET", f"app:{id_}", a["nome"], f"{len(w)} finestre" if len(w) > 1 else "", "",
              "In primo piano" if davanti else "Aperta" if su else "Chiusa", "34d399" if su else "94a3b8"), ("DT", "Funzioni")]
        voce = lambda testo, icona, cosa, *d: ("DV", "app_fn", self.offri(cosa, *d), testo, -1, 1, icona)
        if id_.startswith("discord") or id_.startswith("com.discordapp"):
            v = self.voce.stato
            if v["canale"]:
                r += [("DS", f"In {v['canale']['nome']}"),
                      ("DV", "app_fn", self.offri("voce", "muto"), "Microfono", int(not v["muto"]), 1, "mic_off" if v["muto"] else "mic"),
                      ("DV", "app_fn", self.offri("voce", "sordo"), "Cuffie", int(not v["sordo"]), 1, "headset_off" if v["sordo"] else "headphones"),
                      voce("Esci dalla chiamata", "call_end", "voce", "esci")]
            if v["uscite"]:
                r += self.righe_audio_discord()
        # la finestra a cui si riferiscono comandi e menu: quella scelta dal deck, se no quella attiva
        q = next((x for x in w if x["id"] == self.scelta.get(id_)), None) or next((x for x in w if x["attiva"]), w[0] if w else None)
        nomi = finestre.titoli(w, a["nome"])
        if len(w) > 1:
            r += [("DS", "Finestre")] + [("DV", "app_fn", self.offri("finestra", id_, x["id"], "attiva"), n, int(x is q), 1,
                                          "bedtime" if x["ridotta"] else "desktop_windows") for x, n in list(zip(w, nomi))[:12]]
        if q:
            f = lambda testo, icona, cosa: voce(testo, icona, "finestra", id_, q["id"], cosa)
            r += [("DS", nomi[w.index(q)] if len(w) > 1 else "Finestra"),
                  f("Riporta su", "open_in_new", "attiva") if q["ridotta"] else f("Riduci", "expand_more", "riduci"), f("Ingrandisci", "desktop_windows", "ingrandisci"),
                  f("Metà sinistra", "arrow_back", "sinistra"), f("Metà destra", "chevron_right", "destra")]
            if video.cattura_presente() and not q["ridotta"]:
                r.append(voce("Guarda sul deck", "play_arrow", "guarda", q["id"]))
            if self.finestre.schermi > 1:
                r.append(f("Altro schermo", "monitor", "schermo"))
            if len(w) > 1:
                r.append(f("Chiudi solo questa", "close", "chiudi"))
        if id_ == "steam" and (g := self.giochi_recenti()):
            r += [("DS", "Giocati di recente")] + [voce(n, "sports_esports", "esegui", n, ("steam", f"steam://rungameid/{i}")) for n, i in g]
        az = win.azioni(a) if WIN else funzioni.azioni_desktop(a["desktop"]) if a.get("desktop") else []
        if az:
            r += [("DS", "Azioni")] + [voce(t, "open_in_new", "esegui", a["nome"], tuple(c)) for t, c in az]
        fl = (self.volume_win if WIN else funzioni).flussi(a, {str(x["pid"]) for x in w})
        if fl:
            muto = all(m for _, m in fl)
            r += [("DS", "Audio"), ("DV", "app_fn", self.offri("muto", tuple(i for i, _ in fl), not muto), "Suono dell'app", int(not muto), 1,
                                    "volume_off" if muto else "volume_up")]
        if len(r) == 2:
            r.append(("DN", "Questa app non offre altre funzioni."))
        if w:
            dove, menu = self.finestre.menu(q["pid"])
            for titolo, voci in menu:
                if not voci:
                    continue
                r.append(("DT", titolo))
                sez = ""
                for i, t, on, spunta, s in voci[:40]:
                    if s != sez:
                        r.append(("DS", s or titolo))
                        sez = s
                    r.append(("DV", "app_fn", self.offri("menu", q["id"], dove, i, t), t, spunta, int(on), ""))
        r += [("DB", "app_fn", self.offri("davanti", id_), "Primo piano" if su else "Apri", "open_in_new", "60a5fa", int(not davanti), "", ""),
              ("DB", "app_chiudi", id_, "Chiudi tutte" if len(w) > 1 else "Chiudi", "close", "f87171", int(bool(su)), f"Chiudere tutte le {len(w)} finestre di {a['nome']}?" if len(w) > 1 else f"Chiudere {a['nome']}?", "")]
        return r

    def giochi_recenti(self):
        """[(nome, id per steam://rungameid)] degli ultimi giocati; le scorciatoie hanno l'id a 64 bit."""
        if not WIN:
            return funzioni.giochi_steam()
        return [(g["nome"], int(g["id"]) << 32 | 0x02000000 if g["scorciatoia"] else g["id"]) for g in giochi.libreria()[:8] if g["ultimo"]]

    def funzione(self, k):
        cosa, d = self.offerte.get(k, (None, ()))
        if cosa == "voce":
            return self.voce.comando(*d)
        if cosa == "pc":
            return self.pc_azione(*d)
        if cosa == "gta" and self.gta:
            return self.gta.agisci(*d)
        if cosa == "finestra":
            app, wid, gesto = d
            self.scelta[app] = wid
            return self.finestre.agisci(wid, gesto)
        if cosa == "guarda":
            return self.guarda(d[0])
        if cosa == "esegui":
            return self.lancia(d[0], list(d[1]))
        if cosa == "muto":
            for i in d[0]:
                self.volume_win.muto_flusso(i, d[1]) if WIN else esegui(["pactl", "set-sink-input-mute", str(i), "1" if d[1] else "0"], 3)
            return None
        if cosa == "menu":
            self.finestre.agisci(d[0], "attiva")     # molte voci agiscono sulla finestra attiva
            return self.finestre.premi(d[1], d[2])
        if cosa == "davanti":
            a = self.app_nota(d[0])
            w = self.finestre.di(a)
            q = next((x for x in w if x["id"] == self.scelta.get(d[0])), w[0] if w else None)
            return self.finestre.agisci(q["id"], "attiva") if q else self.comando("app_avvia", d[0], "1")
        return "Riapri la finestra e riprova"

    def lancia(self, nome, cmd):
        try:
            if WIN:
                return win.lancia(cmd)
            # in uno scope proprio: dentro il servizio di deckd le app morirebbero a ogni suo riavvio
            if shutil.which("systemd-run"):
                cmd = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", *cmd]
            p = subprocess.Popen(cmd, env=self.ambiente(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if p.wait(3) != 0:
                return f"{nome}: non riuscito"
        except subprocess.TimeoutExpired:
            pass                       # il programma e' partito e resta in vita
        except OSError:
            return f"{nome}: programma non trovato"

    # ---------------------------------------------------------------- protocollo
    def istantanea(self, inviate):
        """Lo stato in righe di testo; prima, in blocchi IMG, le immagini che il box non ha ancora."""
        ora = time.localtime()
        sf, vetro, accento = self.sfondo_attuale()
        _, via = self.rileva_rete()
        attiva = next((u["nome"] for u in self.uscite if u["attiva"]), "")
        s = dict(self.s, rete=via, ora=time.strftime("%H:%M"), epoch=int(time.time()),
                 tz=-time.timezone + (3600 if ora.tm_isdst > 0 else 0),
                 data=f"{GIORNI[ora.tm_wday]} {ora.tm_mday} {MESI[ora.tm_mon - 1]}",
                 lum_box=self.c["lum_box"], modo_rete=self.c["modo_rete"], lingua=self.c.get("lingua", "it"),
                 spegnimento=self.c["spegnimento_s"], versione=VERSIONE,
                 pc_nome=self.nome_pc(), srv_nome=self.c["server"]["nome"],
                 pip=next((w["id"] for w in self.finestre.elenco if w["pip"] and not w["ridotta"]), "")
                 if video.cattura_presente() and not self.remoto and self.player != "AirPlay" else "",
                 ia_conf=int(bool(self.c["hub"].get("impronta"))),
                 pip_si=int(bool(self.s.get("video") and video.programma("casa-pip") and self.finestre.del_video(self.s["titolo"]))),
                 uscita=attiva, arte=self.art["arte"], sfondo=sf, vetro=vetro, sfondo_fisso=(self.fisso or {}).get("sfondo", ""),
                 vetro_fisso=(self.fisso or {}).get("vetro", ""), casa="|".join(self.c["casa"][:CASA_MAX]), casa_disp={"2x2": "2x4"}.get(self.c.get("casa_disp"), self.c.get("casa_disp", "riga")), pausa_s=self.c.get("pausa_s", 600), airplay_s=self.c.get("airplay_s", 900), vetro_modo=self.c.get("vetro_modo", "ovunque"), sfondo_si=int(bool(self.c.get("sfondo_si", True))), desktop=int(SCHERMO), orologio=self.c.get("orologio", "centro"), dock_nascoste=",".join(self.c.get("dock_nascoste", [])), accento=f"{accento:06x}")
        v = self.voce.stato
        v_righe = []
        if v["canale"]:
            c = v["canale"]
            v_righe.append(f"V\t{pulisci(c['nome'])}\t{pulisci(c['luogo'])}\t{int(v['muto'])}\t{int(v['sordo'])}\t{c['da']}")
            v_righe += [f"P\t{pulisci(p['nome'])}\t{self.faccia(p['avatar'], 64)}\t{int(p['parla'])}\t{int(p['muto'] or p['sordo'])}"
                        for p in v["persone"]]
        v_righe += [f"R\t{pulisci(a['id'])}\t{pulisci(a['nome'])}\t{self.faccia(a['avatar'], 128)}\t{int(a['gruppo'])}" for a in v["arrivo"]]
        griglia = self.c.get("casa_disp", "riga") != "riga"        # il vetro dei riquadri: solo la zona che serve
        fv = (self.fisso or {}).get("vetro", "")
        servono = ([n + vetro for n in ("v", "p", "o", "q" if griglia else "t") if n + vetro in self.img] if vetro else []) + ([n + fv for n in "vp"] if fv else [])
        servono += [(self.fisso or {}).get("sfondo", "")] + [self.art["arte"], sf] + [a["logo"] for a in self.app] + list(self.loghi_wid.values()) + [self.s.get("gioco_logo", ""), self.s.get("gioco_logo_p", "")] + getattr(self, "img_fin", [])
        servono += [self.marchio(d["stato"]) for d in (self.casa_hub() or {"dispositivi": []})["dispositivi"]] + [self.marchio(self.macchina.fisso)]
        servono += [self.marchio(g, n) for g in self.guest for n in (28, 40)]
        servono += [self.logo(x["url"]) for g in self.guest for x in g["app"]]
        servono += [self.faccia(p["avatar"], 64) for p in v["persone"]] + [self.faccia(a["avatar"], 128) for a in v["arrivo"]]
        blocchi = []
        for k in servono:
            if k and k not in inviate and k in self.img:
                larg, alt, fmt, px = self.img[k]
                blocchi.append(f"IMG\t{k}\t{larg}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                inviate.add(k)
        righe = ["BEGIN"]
        righe += [f"S\t{k}\t{pulisci(v)}" for k, v in s.items()]
        righe += [f"Y\t{pulisci(x['k'])}\t{pulisci(x['nome'])}\t{pulisci(x['titolo'])}\t{pulisci(x['artista'])}\t{x['suona']}\t{x['scelto']}"
                  for x in self.lettori_casa()]
        righe += [f"U\t{pulisci(u['id'])}\t{pulisci(u['nome'])}\t{u['tipo']}\t{u['attiva']}" for u in self.uscite]
        righe += [f"L\t{pulisci(l['id'])}\t{pulisci(l['nome'])}\t{pulisci(l['stanza'])}\t{l['acceso']}\t{l['lum']}\t{l['dimmer']}"
                  for l in self.luci]
        for g in self.guest:
            app = ",".join(f"{pulisci(a['nome']).replace(',', ' ')}|{self.logo(a['url'])}|{a['agg']}" for a in g["app"])
            righe.append(f"G\t{g['id']}\t{pulisci(g['nome'])}\t{g['tipo']}\t{g['stato']}\t{g['ip']}\t{g['cpu']}\t{g['ncpu']}"
                         f"\t{g['mem']}\t{g['maxmem']}\t{g['disco']}\t{g['uptime']}\t{pulisci(g['tag'])}\t{app}\t{self.marchio(g, 28)}\t{self.marchio(g)}"
                         f"\t{pulisci(g.get('gpu', ''))}")
        righe += [f"A\t{a['id']}\t{pulisci(a['nome'])}\t{a['logo']}\t{a['attiva']}\t{a.get('fissa', 1)}" for a in self.app + self.voci_app_web()]
        righe += ["X\t" + "\t".join(pulisci(str(x)) for x in w) for w in self.widget_righe()]
        righe += [f"O\t{m['id']}\t{pulisci(m['nome'])}\t{m['lum']}" for m in getattr(self, "monitori", [])[:4]]
        righe += v_righe
        c = self.casa_hub()
        if c:
            i, l, cent = c["ia"], c["ia"]["lavori"], lambda x: -1 if x is None else round(x * 100)
            tutti = limiti.unisci([self.limiti.dati] + [d["stato"].get("limiti") for d in c["dispositivi"]])
            righe += [f"Q\t{pulisci(a)}\t{pulisci(b)}\t{r}\t{pulisci(n)}" for a, b, r, n in limiti.righe(tutti)[:3]]
            righe.append(f"I\t{cent(i['oggi']['costo'])}\t{i['oggi']['token'] // 1000}\t{cent(i['mese']['costo'])}\t{i['mese']['token'] // 1000}"
                         f"\t{l['ok']}\t{l.get('corso', 0)}\t{l.get('coda', 0)}\t{l.get('fermi', 0)}")
            righe += [f"M\t{pulisci(m['nome'])}\t{m['richieste']}\t{cent(m['costo'])}" for m in i["modelli"][:6]]
            righe += [f"J\t{pulisci(j['titolo'])}\t{pulisci(j['stato'])}\t{pulisci(j['modello'])}" for j in l.get("ultimi", [])[:5]]
        righe += self.righe_pc(c)
        righe.append("END")
        blocchi += self.emoji_per(righe, inviate)
        return b"".join(blocchi) + ("\n".join(righe) + "\n").encode()

    def emoji_per(self, righe, inviate):
        """Le emoji nei testi: i font del box non le hanno, gli arrivano come immagini (e<codice>_<altezza>)."""
        if not immagini:
            return []
        trovate = {ch for r in righe for ch in r if 0x2600 <= ord(ch) < 0x2C00 or 0x1F000 <= ord(ch) < 0x1FB00}
        blocchi = []
        for ch in trovate:
            for lato in (18, 26):
                k = f"e{ord(ch):x}_{lato}"
                if k in inviate:
                    continue
                if k not in self.img:
                    im = immagini.emoji(ch, lato)
                    if im is None:
                        continue
                    self.metti_img(k, im)
                larg, alt, fmt, px = self.img[k]
                blocchi.append(f"IMG\t{k}\t{larg}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                inviate.add(k)
        return blocchi

    def chiave_box(self):
        """Chiave del box (32 byte, esadecimale): passa solo sul cavo; senza cavo il box la dimostra con la sfida.
        E' una sola per tutti i deckd: la tiene l'hub (allinea_box), qui ne resta la copia."""
        if not re.fullmatch(r"[0-9a-f]{64}", self.c.get("box_chiave", "")):
            self.c["box_chiave"] = secrets.token_hex(32)
            salva_config(self.c)
        return self.c["box_chiave"]

    def applica_fuso(self):
        """Ora e date del box nel suo fuso, anche se questo PC (un Raspberry in UTC) ne ha un altro."""
        if not self.c.get("fuso") and SCHERMO:     # il PC col desktop propone il suo
            try:
                self.c["fuso"] = win.fuso() if WIN else os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
            except IndexError:
                return
        f = self.c.get("fuso", "")
        if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", f) and Path("/usr/share/zoneinfo", f).exists() and os.environ.get("TZ") != f and hasattr(time, "tzset"):
            os.environ["TZ"] = f
            time.tzset()

    def sfondo_impronta(self):
        p = CONF_DIR / "sfondo.jpg"
        return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""

    def scarica_sfondo(self, impronta):
        """Lo sfondo del box dall'hub (vuoto: tolto). Si tiene qui, accanto alla configurazione."""
        p = CONF_DIR / "sfondo.jpg"
        if not impronta:
            p.unlink(missing_ok=True)
        else:
            try:
                e = self.hub.chiedi(t="sfondo")
                dati = base64.b64decode(e.get("v") or "")
            except (OSError, ValueError):
                return
            if not dati.startswith(b"\xff\xd8"):
                return
            t = p.with_suffix(".tmp")
            t.write_bytes(dati)
            t.replace(p)
        log("sfondo del box:", impronta or "tolto")
        self.art_url = None          # si rifa' alla prossima occhiata
        self.novita()

    def aggiorna_sfondo(self):
        """Lo sfondo scelto nell'hub (se acceso da Opzioni): sta sotto a tutte le pagine, anche mentre suona qualcosa;
        la copertina resta nel player. self.fisso: le sue immagini, che la copertina non cancella."""
        p = CONF_DIR / "sfondo.jpg"
        if not immagini or not self.c.get("sfondo_si", True) or not p.exists():
            self.fisso = None
            return
        k = "sfondo:" + self.sfondo_impronta()
        if self.fisso and self.fisso["da"] == k:
            return
        dati = p.read_bytes()
        try:
            sf, acc, vetri = immagini.sfondo_casa(dati)
        except Exception as e:
            log("sfondo:", e)
            self.fisso = None
            return
        c = "w" + immagini.chiave("", dati)[:11]
        if self.fisso:
            for vecchia in self.fisso["chiavi"]:
                self.img.pop(vecchia, None)
        self.img["s" + c] = sf
        for n, v in vetri.items():
            self.img[n + c] = v
        self.fisso = {"da": k, "sfondo": "s" + c, "vetro": c, "accento": acc, "chiavi": {"s" + c} | {n + c for n in vetri}}

    def sfondo_attuale(self):
        """Sfondo, vetro e accento per Casa e Audio: quelli della copertina se c'e' (l'arte ci sfuma dentro), se no lo
        sfondo scelto. Le altre pagine usano sempre lo sfondo scelto (sfondo_fisso, vetro_fisso)."""
        f = self.fisso
        if self.art["arte"] or not f:
            return self.art["sfondo"], self.art["vetro"], self.art["accento"]
        return f["sfondo"], f["vetro"], f["accento"]

    def allinea_box(self, cambiate=False, solo=None):
        """Chiave e impostazioni del box (BOX_COMUNI) uguali su ogni deckd: le tiene l'hub.
        cambiate: le nostre sono appena cambiate dal box, vanno all'hub; altrimenti vince l'hub.
        solo: le sole impostazioni da mandare (quelle che l'hub non ha ancora)."""
        manda = solo if solo is not None else {k: self.c.get(k) for k in BOX_COMUNI} if cambiate else None
        try:
            e = self.hub.chiedi(t="box", chiave=self.chiave_box(), imp=manda)
        except OSError:
            return
        v = e.get("v") if isinstance(e, dict) else None
        if not isinstance(v, dict):
            return
        k, imp, nuove = v.get("chiave"), v.get("imp") or {}, False
        if isinstance(k, str) and re.fullmatch(r"[0-9a-f]{64}", k) and k != self.c["box_chiave"]:
            self.c["box_chiave"], nuove = k, True
            log("chiave del box presa dall'hub")
        sf = imp.get("sfondo", "")
        if isinstance(sf, str) and sf != self.sfondo_impronta():
            self.scarica_sfondo(sf)
        mancano = {x: self.c[x] for x in BOX_COMUNI if x not in imp and self.c.get(x)}
        if mancano and not cambiate and solo is None:   # quelle che l'hub non ha ancora: partono le nostre, solo quelle
            return self.allinea_box(solo=mancano)
        for x in BOX_COMUNI:
            if x in imp and imp[x] != self.c.get(x) and type(imp[x]) is type(CONFIG_BASE[x]):
                self.c[x], nuove = imp[x], True
        if nuove:
            salva_config(self.c)
            self.applica_fuso()
            self.novita()

    def indirizzi_propri(self):
        """Dove un box raggiunge il pannello di questo deckd: gli IPv4 di casa (no cavo, Tailscale, Docker)."""
        if WIN:
            return win.indirizzi(self.c.get("porta_box", PORTA))
        rc, out = esegui(["ip", "-4", "-o", "addr", "show", "scope", "global"])
        tailscale, porta = ipaddress.ip_network("100.64.0.0/10"), self.c.get("porta_box", PORTA)
        r = []
        for x in out.splitlines() if rc == 0 else []:
            nome, ip = x.split()[1], x.split()[3].split("/")[0]
            if nome.startswith(("docker", "br-", "veth", "tailscale")) or ip.startswith("192.168.7.") or ipaddress.ip_address(ip) in tailscale:
                continue
            r.append(f"{ip}:{porta}")
        return r

    def indirizzi_box(self):
        """Dove il box cerca un pannello senza cavo, in ordine: questo PC, gli altri deckd dell'hub, i ripieghi."""
        r = self.indirizzi_propri()
        for d in (self.casa_hub() or {}).get("dispositivi", []):
            r += [x for x in (d.get("stato") or {}).get("pannello", []) if isinstance(x, str)]
        r += [str(x) for x in self.c.get("box_ripieghi", [])]
        return [x for i, x in enumerate(r) if x not in r[:i] and re.fullmatch(r"[0-9.]{7,15}:\d{1,5}", x)][:8]

    async def sfida(self, r, w, peer):
        """Chi arriva senza cavo deve dimostrare la chiave del box: HMAC-SHA256 di un numero mai usato."""
        n = secrets.token_hex(16)
        w.write(f"SFIDA\t{n}\n".encode())
        try:
            riga = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip().split("\t")
        except (asyncio.TimeoutError, OSError):
            riga = []
        atteso = hmac.new(bytes.fromhex(self.chiave_box()), n.encode(), hashlib.sha256).hexdigest()
        if len(riga) == 2 and riga[0] == "RISPOSTA" and hmac.compare_digest(riga[1], atteso):
            return True
        log("box rifiutato da", peer)
        return False

    async def cliente(self, r, w):
        peer, qui_ip = w.get_extra_info("peername")[0], w.get_extra_info("sockname")[0]
        cavo = (peer.startswith("192.168.7.") and qui_ip == "192.168.7.1") or peer == "127.0.0.1"   # il cavo e' solo la USB di questo PC
        if not cavo and not await self.sfida(r, w, peer):
            w.close()
            return
        log("box collegato da", peer)
        self.ultimo_collegamento = time.time()
        self.avvii_falliti = 0

        async def manda_al_cavo():   # chiave, indirizzi e password delle reti solo sul cavo, mai in rete
            dove = await asyncio.to_thread(self.indirizzi_box)
            w.write(f"CHIAVE\t{self.chiave_box()}\nDECKD\t{','.join(dove)}\n".encode())
            reti = await asyncio.to_thread(self.wifi_rete)
            w.write("".join(f"WIFI\t{pulisci(x['ssid'])}\t{pulisci(x['password'])}\n" for x in reti).encode())
        if cavo and peer != "127.0.0.1":
            self.tieni_reti = asyncio.create_task(manda_al_cavo())

        inviate, qui = set(), object()
        self.box_schermo[qui] = True
        novita = asyncio.Event()
        ciclo = asyncio.get_running_loop()
        sveglia = lambda: ciclo.call_soon_threadsafe(novita.set)
        self.svegliare.add(sveglia)
        scrivi = lambda b: ciclo.call_soon_threadsafe(w.write, b)
        self.scritture.add(scrivi)
        aperta = {"k": "", "ev": asyncio.Event()}
        code = {"svelta": asyncio.Queue(), "lenta": asyncio.Queue(), "server": asyncio.Queue()}   # un monitor lento non deve fermare il volume

        async def invia():
            while True:
                novita.clear()
                await asyncio.sleep(0.05)      # raffiche di cambiamenti (chi parla) in un invio solo
                w.write(await asyncio.to_thread(self.istantanea, inviate))
                await w.drain()
                try:
                    await asyncio.wait_for(novita.wait(), 1)
                except asyncio.TimeoutError:
                    pass

        async def invia_spettro():
            vivo = False
            while True:
                await asyncio.sleep(0.033)
                if (self.spettro.proc or vivo) and self.box_schermo[qui]:
                    w.write(self.spettro.riga())    # spento: un'ultima riga di zeri, se no il box tiene le barre di prima
                    vivo = bool(self.spettro.proc)
                    await w.drain()

        async def invia_finestra():
            while True:
                k = aperta["k"]
                aperta["ev"].clear()
                if k:
                    try:
                        righe = await asyncio.to_thread(self.finestra, k)
                    except Exception as e:
                        log("finestra", k, repr(e))
                        righe = [("DE", "Dati non disponibili")]
                    if aperta["k"] == k:
                        for ki in [x for x in getattr(self, "img_fin", []) if x and x not in inviate and x in self.img]:
                            larg, alt, fmt, px = self.img[ki]       # le copertine prima delle righe: niente segnaposto
                            w.write(f"IMG\t{ki}\t{larg}\t{alt}\t{len(px)}\t{fmt}\n".encode() + px)
                            inviate.add(ki)
                        w.write(("\n".join("\t".join(pulisci(x) for x in t) for t in righe) + "\nDF\t" + k + "\n").encode())
                        await w.drain()
                try:
                    await asyncio.wait_for(aperta["ev"].wait(), 3 if k else None)
                except asyncio.TimeoutError:
                    pass

        async def esegui_coda(coda):
            while True:
                az, id_, val = await coda.get()
                if az in ("volume", "lum_monitor", "lum_box") and not coda.empty() and coda._queue[0][0] == az:
                    continue           # conta solo l'ultimo valore del cursore
                try:
                    errore = await asyncio.to_thread(self.comando, az, id_, val)
                    if errore:
                        log("non riuscito:", az, id_, errore)
                        w.write(f"N\t{pulisci(errore)}\n".encode())
                    await asyncio.to_thread(self.aggiorna_dopo, az)
                    aperta["ev"].set()
                except Exception as e:
                    log("comando", az, "errore:", repr(e))
                    w.write("N\tComando non riuscito\n".encode())
                novita.set()

        compiti = [asyncio.create_task(c) for c in (invia(), invia_spettro(), invia_finestra(), *(esegui_coda(q) for q in code.values()))]
        try:
            while True:
                riga = await r.readline()
                if not riga:
                    break
                p = riga.decode(errors="replace").rstrip("\n").split("\t")
                if len(p) != 4 or p[0] != "C":
                    continue
                if p[1] == "schermo":
                    self.box_schermo[qui] = p[3] == "1"
                    continue
                if p[1] in ("wifi_salva", "wifi_dimentica"):   # prima del log dei comandi: c'e' la password
                    asyncio.create_task(asyncio.to_thread(self.wifi_rete, p[1][5:], p[2], p[3]))
                    continue
                if p[1] == "finestra":
                    aperta["k"] = p[2]
                    aperta["ev"].set()
                    continue
                if p[1].startswith("guest_"):
                    code["server"].put_nowait(p[1:])
                    continue
                lento = p[1] in ("lum_monitor", "app_avvia", "app_chiudi", "app_fn", "pc_fn", "luce", "luce_lum", "luci_tutte")
                code["lenta" if lento else "svelta"].put_nowait(p[1:])
        except Exception as e:
            log("collegamento:", e)
        finally:
            self.box_schermo.pop(qui, None)
            self.svegliare.discard(sveglia)
            for c in compiti:
                c.cancel()
            w.close()
            log("box scollegato")

    def wifi_rete(self, az="", ssid="", pw=""):
        """Le reti WiFi del box stanno nell'hub; qui ne resta una copia (config 600) per quando l'hub non risponde.
        Mai nei log. az: "" legge, "salva" o "dimentica"."""
        try:
            e = self.hub.chiedi(t="wifi", az=az, ssid=ssid, password=pw)
            if e.get("e") is None and isinstance(e.get("v"), list):
                self.c["wifi"] = e["v"]
                salva_config(self.c)
        except OSError as e:
            log("reti WiFi dall'hub:", e)
            reti = [x for x in self.c.get("wifi", []) if x["ssid"] != ssid]
            if az == "salva" and 8 <= len(pw) <= 63:
                reti.append({"ssid": ssid, "password": pw})
            if az:
                self.c["wifi"] = reti
                salva_config(self.c)
        if az:
            log("rete WiFi", az, ssid)
        return [x for x in self.c.get("wifi", []) if x.get("ssid")]

    def aggiorna_dopo(self, az):
        if az in ("volume", "muto", "uscita", "nome_uscita"):
            self.audio()
        elif az in ("media", "lettore"):
            time.sleep(0.3 if az == "media" else 0)
            self.media()
        elif az.startswith("luc"):
            self.luci_raccogli()
        elif az.startswith("app"):
            time.sleep(1)
            self.app_stato()
        elif az.startswith("guest"):
            self.server()

    async def ascolta_audio(self):
        """Legge volume e uscite quando PipeWire segnala un cambiamento, non piu' ogni secondo."""
        if WIN:                          # WASAPI risponde in pochi millisecondi: basta rileggere
            return await self.ciclo(self.audio, 2)
        while True:
            p = None
            try:
                await asyncio.to_thread(self.audio)
                p = await asyncio.create_subprocess_exec("pactl", "subscribe", stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))
                while riga := await p.stdout.readline():
                    if b" on sink #" in riga or b" on server" in riga:
                        await asyncio.sleep(0.1)       # i cambiamenti arrivano a raffica
                        p.stdout._buffer.clear()
                        await asyncio.to_thread(self.audio)
            except Exception as e:
                log("audio errore:", repr(e))
            finally:
                if p and p.returncode is None:
                    p.kill()
            await asyncio.sleep(3)

    async def sportello(self):
        """Socket dell'utente per il lanciatore: un biglietto d'ingresso alla pagina dell'hub."""
        async def cliente(r, w):
            await r.readline()
            try:
                e = await asyncio.to_thread(self.hub.chiedi, t="biglietto")
                ip = self.hub.w.get_extra_info("peername")[0]
                w.write((e["e"] or f"https://{ip}:8770{e['v']}").encode() + b"\n")
            except OSError:
                w.write("casa-hub non è collegato\n".encode())
            w.close()
        if WIN:
            ciclo = asyncio.get_running_loop()
            await ciclo.start_serving_pipe(lambda: asyncio.StreamReaderProtocol(asyncio.StreamReader(), cliente), PIPE)
            return
        p = voce.percorso().with_name("deckd.sock")
        p.parent.mkdir(mode=0o700, exist_ok=True)
        p.unlink(missing_ok=True)
        srv = await asyncio.start_unix_server(cliente, str(p))
        p.chmod(0o600)
        await srv.serve_forever()

    async def ciclo(self, funzione, ogni):
        while True:
            try:
                await asyncio.to_thread(funzione)
            except Exception as e:
                log(funzione.__name__, "errore:", e)
            await asyncio.sleep(ogni)

    # ---------------------------------------------------------------- caricamento del box in FEL
    def carica_box(self):
        f = {n: str(DATI / n) for n in ("fw_jump.bin", "Image", "deck.dtb", "tramp.bin")}
        if not all(Path(p).exists() for p in f.values()):
            log("file di avvio mancanti in", DATI)
            return
        log("box in FEL: carico il sistema")
        # dopo un caricamento interrotto il BROM ha risposte in coda: si alternano tentativo e lettura
        for _ in range(6):
            rc, out = esegui(["xfel", "ddr", "f133"], 30)
            if rc == 0:
                break
            try:
                log("FEL non risponde, lette", fel.svuota(), "risposte in coda")
            except OSError as e:
                log("FEL:", e)
        else:
            log("caricamento fallito a ddr", out[-200:])
            return
        passi = [("write", "0x40000000", f["fw_jump.bin"]), ("write", "0x43e00000", f["deck.dtb"]),
                 ("write", "0x43f00000", f["tramp.bin"]), ("write", "0x40200000", f["Image"])]
        for p in passi:
            rc, out = esegui(["xfel", *p], 600)
            if rc != 0:
                log("caricamento fallito a", p[0], out[-200:])
                return
        esegui(["xfel", "write32", "0x20500b4", "0x16aa0001"], 10)
        esegui(["xfel", "write32", "0x20500b8", "0x16aa00b1"], 10)  # watchdog 16 s: init lo accarezza
        esegui(["xfel", "exec", "0x43f00000"], 10)
        self.avviato_alle = time.time()
        log("box avviato")

    async def sorveglia_fel(self):
        while True:
            if self.c.get("caricamento_automatico") and not self.caricamento:
                rc, out = await asyncio.to_thread(esegui, ["lsusb", "-d", "1f3a:efe8"], 3)
                if rc == 0 and out.strip() and self.avviato_alle and self.ultimo_collegamento < self.avviato_alle:
                    self.avvii_falliti += 1   # tornato in FEL senza mai collegarsi dopo l'ultimo avvio
                    log("avvio senza collegamento n.", self.avvii_falliti)
                    self.avviato_alle = 0.0
                if self.avvii_falliti >= 3:
                    if self.avvii_falliti == 3:
                        log("3 avvii senza collegamento: smetto di ricaricare il box (serve uno spegnimento fisico)")
                        self.avvii_falliti += 1
                elif rc == 0 and out.strip():
                    self.caricamento = True
                    try:
                        await asyncio.to_thread(self.carica_box)
                    finally:
                        self.caricamento = False
                    await asyncio.sleep(20)
            await asyncio.sleep(3)

    def tocco_finestra(self, wid, val):
        """Un tocco del box (x, y nel fotogramma 1024x576, fase 0/1/2) sulla finestra guardata: riportato nelle coordinate
        di KWin (la finestra e' ridotta con le bande, video.py) e mandato a casa-tocco, che muove il puntatore e clicca."""
        f = self.finestre.trova(wid) if SCHERMO else None
        tocco = video.programma("casa-tocco")
        if not f or f["ridotta"] or not tocco:
            return "Tocchi non disponibili" if not tocco else "La finestra e' ridotta a icona" if f else "Finestra non trovata"
        try:
            bx, by, fase = (int(v) for v in val.split(","))
        except ValueError:
            return "Tocco non valido"
        x0, y0, w, h = f["geo"]
        W, H = video.PIENO
        s = min(W / w, H / h)
        gx = x0 + min(w - 1, max(0, (bx - (W - w * s) / 2) / s))
        gy = y0 + min(h - 1, max(0, (by - (H - h * s) / 2) / s))
        if WIN:
            return self.finestre.tocco(wid, gx, gy, fase)
        if fase == 0:
            self.finestre.agisci(wid, "attiva")          # il clic non deve finire su un'altra finestra sopra di lei
        p = getattr(self, "proc_tocco", None)
        if not p or p.poll() is not None:
            p = self.proc_tocco = subprocess.Popen([tocco], stdin=subprocess.PIPE, text=True, env=self.ambiente(),
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.stdin.write(f"{gx:.1f} {gy:.1f} {fase}\n")
            p.stdin.flush()
        except OSError:
            self.proc_tocco = None
            return "Tocchi non disponibili"
        return None

    def guardabile(self, wid):
        w = self.finestre.trova(wid)
        return bool(w) and not w["ridotta"]

    async def cliente_video(self, r, w):
        if not w.get_extra_info("peername")[0].startswith(("192.168.7.", "127.0.0.1")):
            w.close()
            return
        try:
            riga = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip()
        except (asyncio.TimeoutError, OSError):
            w.close()
            return
        if riga.startswith("web:"):            # un'app web (app_web.py): Linux e Windows, senza KWin ne' PipeWire
            await self.app_web.servi(riga.partition("\t")[0][4:], r, w, log)
            return
        if not SCHERMO:
            w.write(struct.pack("<I", 0))
            return
        wid, _, pieno = riga.partition("\t")
        f = self.finestre.trova(wid)
        prima = await asyncio.to_thread(self.finestre.adatta, wid) if pieno == "1" and f and not f["pip"] else None   # "Guarda sul deck"
        try:
            if WIN:
                if not f or f["ridotta"]:
                    w.write(struct.pack("<I", 0))
                    return
                c = finestre_win.Cattura(wid, video.PIENO if pieno == "1" else video.PLAYER, log)
                try:
                    await self.app_web.manda(c, "finestra", r, w, log)
                finally:
                    c.chiudi()
                return
            await video.servi(r, w, self.guardabile, await asyncio.to_thread(self.ambiente), lambda i: (self.finestre.trova(i) or {}).get("geo", []), log, riga)
        finally:
            if prima:
                await asyncio.to_thread(self.finestre.rimetti, wid, prima)

    async def avvia(self):
        comuni = [self.hub.gira(), self.ciclo(self.pubblica, 5), self.ciclo(self.limiti.aggiorna, 60), self.ciclo(self.app_web.pulisci, 30), self.ciclo(self.widget_aggiorna, 300)]
        if not SCHERMO:   # niente desktop: il pannello si', con cio' che arriva dall'hub; solo da rete, con la sfida
            porta = self.c.get("porta_box", PORTA)
            srv = await asyncio.start_server(self.cliente, "0.0.0.0", porta)
            vid = await asyncio.start_server(self.cliente_video, "0.0.0.0", video.PORTA)   # le app web anche qui
            log(f"deckd {VERSIONE} senza schermo, pannello sulla porta {porta}")
            await asyncio.gather(*comuni, srv.serve_forever(), vid.serve_forever(), self.ciclo(self.server, 10), self.ciclo(self.luci_raccogli, 5),
                                 self.ciclo(self.media, 2))
        porta = self.c.get("porta_box", PORTA)
        srv = await asyncio.start_server(self.cliente, "0.0.0.0", porta)
        log(f"deckd {VERSIONE} in ascolto sulla porta {porta}")
        vid = await asyncio.start_server(self.cliente_video, "0.0.0.0", video.PORTA)
        await asyncio.gather(*comuni, srv.serve_forever(), vid.serve_forever(), self.ascolta_audio(), self.voce.ascolta(), self.sportello(), self.ciclo(self.media, 1),
                             self.ciclo(self.app_stato, 3), self.ciclo(self.server, 10),
                             self.ciclo(self.luci_raccogli, 5), self.ciclo(self.monitor, 30),
                             *([] if WIN else [self.sorveglia_fel()]))     # su Windows il FEL vuole un driver messo da amministratore: il box parte dalla SD


def apri_hub():
    """Apre la pagina di casa-hub già entrati: chiede un biglietto al deckd che gira (vedi casa-hub.desktop)."""
    if WIN:
        with open(PIPE, "r+b", buffering=0) as p:
            p.write(b"biglietto\n")
            u = p.readline().decode().strip()
        return os.startfile(u) if u.startswith("https://") else win.notifica("casa-hub", u or "deckd non risponde")

    async def f():
        r, w = await asyncio.open_unix_connection(str(voce.percorso().with_name("deckd.sock")))
        w.write(b"biglietto\n")
        return (await r.readline()).decode().strip()
    u = asyncio.run(f())
    subprocess.run(["xdg-open", u] if u.startswith("https://") else ["notify-send", "casa-hub", u or "deckd non risponde"])


if __name__ == "__main__":
    if sys.argv[1:] == ["hub"]:
        apri_hub()
    else:
        asyncio.run(Deck().avvia())
