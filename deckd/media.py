"""Cosa suona sul PC: lettori MPRIS (via Gio) e spettro dell'uscita audio. Logica presa da CEC-Over-LAN (tv_info.py)."""
import subprocess
import sys
import threading
import time

if sys.platform != "win32":     # su Windows servono solo i conti dello spettro: i lettori li legge win.py
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib  # noqa: E402

PREF = "org.mpris.MediaPlayer2."
PLAYER = PREF + "Player"
OGG = "/org/mpris/MediaPlayer2"
BANDE = 48
NOMI = {"ShairportSync": "AirPlay"}
GIRO = {"None": "Playlist", "Playlist": "Track", "Track": "None"}




class Lettori:
    def __init__(self, tieni=lambda: 600, sistema=False):
        """tieni(): secondi in cui un lettore in pausa o fermo resta nel pannello; 0 = sempre.
        sistema: il bus di sistema, dove sta shairport-sync su un Raspberry o un server senza desktop."""
        self.tieni = tieni
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM if sistema else Gio.BusType.SESSION, None)
        self.scelto = None
        self.forza = None        # il lettore scelto a mano sul box, finche' c'e'
        self.orologio = {}       # posizione stimata per i lettori che la lasciano a zero
        self.senza = set()       # (lettore, funzione) che il lettore accetta ma non esegue
        self.suonava = {}        # lettore -> quando l'abbiamo visto suonare l'ultima volta

    def chiama(self, dest, ogg, iface, metodo, arg=None, tipo=None, ms=800):
        return self.bus.call_sync(dest, ogg, iface, metodo, arg, tipo, Gio.DBusCallFlags.NONE, ms, None)

    def telecomando(self):
        """Shairport passa i comandi all'iPhone solo col suo telecomando (DACP). 0 solo se shairport dice che non c'e';
        senza la sua interfaccia D-Bus (compilato senza) non si sa: i tasti restano."""
        try:
            return int(bool(self.chiama("org.gnome.ShairportSync", "/org/gnome/ShairportSync", "org.freedesktop.DBus.Properties", "Get",
                                        GLib.Variant("(ss)", ("org.gnome.ShairportSync.RemoteControl", "Available")),
                                        GLib.VariantType("(v)")).unpack()[0]))
        except GLib.Error:
            return 1

    def stacca_fermo(self, dopo_s):
        """La sessione AirPlay ferma da piu' di dopo_s secondi si chiude: l'iPhone libera il ricevitore. Una volta sola."""
        n = PREF + "ShairportSync"
        if not dopo_s or n not in self.suonava or getattr(self, "staccato", None) == self.suonava[n]:
            return
        if time.monotonic() - self.suonava[n] > dopo_s:
            self.staccato = self.suonava[n]
            try:
                self.chiama("org.gnome.ShairportSync", "/org/gnome/ShairportSync", "org.gnome.ShairportSync", "DropSession", ms=3000)
                return True
            except GLib.Error:
                pass

    def ha_shairport(self):
        nomi = self.chiama("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                           None, GLib.VariantType("(as)")).unpack()[0]
        return any(n.startswith(PREF + "ShairportSync") for n in nomi)

    def tutte(self, dest, iface):
        return self.chiama(dest, OGG, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (iface,)),
                           GLib.VariantType("(a{sv})")).unpack()[0]

    def elenco(self):
        nomi = self.chiama("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                           None, GLib.VariantType("(as)")).unpack()[0]
        trovati = []
        for n in nomi:
            if not n.startswith(PREF) or n.endswith(".playerctld"):
                continue
            try:
                p, radice = self.tutte(n, PLAYER), self.tutte(n, PREF[:-1])
            except GLib.Error:
                continue
            m, stato = p.get("Metadata") or {}, p.get("PlaybackStatus", "")
            titolo = m.get("xesam:title") or ""
            ora = time.monotonic()
            if stato == "Playing" or n not in self.suonava:   # visto per la prima volta: il conto parte adesso
                self.suonava[n] = ora
            # in pausa o fermo (shairport, quando metti pausa dall'iPhone): resta per il tempo scelto in Opzioni
            t = self.tieni()
            da_poco = not t or ora - self.suonava[n] < t
            if stato != "Playing" and not (titolo and stato in ("Paused", "Stopped") and da_poco):
                continue
            if not titolo and not m.get("xesam:url"):   # sessione AirPlay aperta ma muta (l'iPhone tiene il collegamento): niente da mostrare
                continue
            corto = n[len(PREF):].split(".")[0]
            artista = m.get("xesam:artist") or []
            trovati.append({
                "bus": n, "nome": NOMI.get(corto) or radice.get("Identity") or corto, "suona": int(stato == "Playing"),
                "titolo": titolo, "artista": ", ".join(artista) if isinstance(artista, list) else str(artista),
                "album": m.get("xesam:album") or "", "art": m.get("mpris:artUrl") or "", "url": m.get("xesam:url") or "",
                "durata": int(m.get("mpris:length") or 0) // 1000, "pos": int(p.get("Position") or 0) // 1000,
                "misto": -1 if p.get("Shuffle") is None or (n, "misto") in self.senza else int(bool(p["Shuffle"])),
                "ripeti": -1 if p.get("LoopStatus") is None or (n, "ripeti") in self.senza
                else ("None", "Playlist", "Track").index(p["LoopStatus"]) if p["LoopStatus"] in GIRO else 0,
                "avanti": int(bool(p.get("CanGoNext"))), "indietro": int(bool(p.get("CanGoPrevious"))),
                "comandi": 1})   # shairport 5.6 comanda anche AirPlay 2 via MPRIS, con RemoteControl.Available falso
        # lo stesso video compare due volte (Firefox e l'integrazione di Plasma): meglio chi porta l'immagine
        trovati.sort(key=lambda t: (-t["suona"], not t["art"], t["bus"] != self.scelto))
        return trovati

    def attuale(self):
        """Il lettore da mostrare: quello che suona; a parita' resta quello di prima. None se tutto tace."""
        t = self.elenco()
        if not t:
            self.scelto = None
            return None
        a = next((x for x in t if x["bus"] == self.forza), t[0])
        self.scelto = a["bus"]
        a["pos"] = self.posizione(a, time.monotonic())
        return a

    def posizione(self, a, ora):
        """Millisecondi. Shairport spesso lascia Position a zero: allora si conta da quando il brano e' cambiato;
        -1 se il brano era gia' iniziato quando l'abbiamo visto (un tempo inventato e' peggio di nessun tempo)."""
        brano = (a["titolo"], a["artista"], a["durata"])
        o = self.orologio.get(a["bus"])
        if o is None or o["brano"] != brano:
            o = self.orologio[a["bus"]] = {"brano": brano, "ms": 0.0 if o else None, "t": ora, "suona": a["suona"]}
        if o["ms"] is not None and o["suona"]:
            o["ms"] += (ora - o["t"]) * 1000
        o["t"], o["suona"] = ora, a["suona"]
        if a["pos"] > 1000:
            o["ms"] = float(a["pos"])
        if o["ms"] is None or not a["durata"]:
            return -1
        return min(int(o["ms"]), a["durata"])

    def comando(self, cosa):
        """Esegue sul lettore scelto. Torna un testo d'errore, o None."""
        if not self.scelto:
            return "Nessun lettore attivo"
        metodo = {"play_pausa": "PlayPause", "precedente": "Previous", "successivo": "Next"}.get(cosa)
        try:
            if metodo:
                self.chiama(self.scelto, OGG, PLAYER, metodo, ms=3000)
                return None
            p = self.tutte(self.scelto, PLAYER)
            prop, v = {"misto": ("Shuffle", GLib.Variant("b", not p.get("Shuffle"))),
                       "ripeti": ("LoopStatus", GLib.Variant("s", GIRO.get(p.get("LoopStatus"), "Playlist")))}[cosa]
            self.chiama(self.scelto, OGG, "org.freedesktop.DBus.Properties", "Set",
                        GLib.Variant("(ssv)", (PLAYER, prop, v)), ms=3000)
            time.sleep(0.8)
            if self.tutte(self.scelto, PLAYER).get(prop) == p.get(prop):
                self.senza.add((self.scelto, cosa))
                return "La sorgente non lo permette"
            return None
        except GLib.Error as e:
            return "Il lettore non risponde" if "Timeout" in e.message else "Comando rifiutato dal lettore"


def bordi(rate=44100, n=2048, bande=BANDE, basso=45.0, alto=15000.0):
    """Confini FFT di `bande` bande logaritmiche, almeno un bin ciascuna."""
    import numpy as np
    b = (np.geomspace(basso, alto, bande + 1) * n / rate).astype(int)
    for i in range(1, len(b)):
        b[i] = max(b[i], b[i - 1] + 1)
    return b


def livelli(campioni, b, prima=None, caduta=0.80):
    """0..1 per banda da campioni int16; `prima` fa scendere le barre con dolcezza."""
    import numpy as np
    x = campioni.astype(np.float32) / 32768.0
    mag = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / len(x)
    out = []
    for i in range(len(b) - 1):
        db = 20 * np.log10(float(mag[b[i]:b[i + 1]].max()) + 1e-9)
        out.append(min(1.0, max(0.0, (db + 78.0) / 60.0)))
    return [max(v, p * caduta) for v, p in zip(out, prima)] if prima else out


class Spettro:
    """pw-record sul monitor dell'uscita, solo finche' serve a qualcuno."""
    N, PASSO = 2048, 1470        # finestra 46 ms ogni 33 ms: 30 al secondo

    def __init__(self):
        self.valori = [0.0] * BANDE
        self.proc = None
        self.voluto = False
        self.lock = threading.Lock()

    def attiva(self, si):
        with self.lock:
            self.voluto = si
            if si and (self.proc is None or self.proc.poll() is not None):
                self.proc = subprocess.Popen(
                    ["pw-record", "-a", "-P", "stream.capture.sink=true", "--rate", "44100", "--channels", "1",
                     "--format", "s16", "--latency", "20ms", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                threading.Thread(target=self.leggi, args=(self.proc,), daemon=True).start()
            elif not si and self.proc:
                self.proc.terminate()
                self.proc.wait()
                self.proc = None
                self.valori = [0.0] * BANDE

    def leggi(self, proc):
        import numpy as np
        b, finestra = bordi(n=self.N), np.zeros(self.N, dtype="<i2")
        while True:
            grezzi = proc.stdout.read(self.PASSO * 2)
            if len(grezzi) < self.PASSO * 2:
                return
            finestra = np.concatenate([finestra[self.PASSO:], np.frombuffer(grezzi, dtype="<i2")])
            self.valori = livelli(finestra, b, self.valori)

    def riga(self):
        return ("F\t" + "".join("%02x" % int(v * 255) for v in self.valori) + "\n").encode()


if __name__ == "__main__":
    import numpy as np
    b = bordi()
    assert len(b) == BANDE + 1 and all(b[i + 1] > b[i] for i in range(BANDE))
    t = np.arange(2048) / 44100
    v = livelli((np.sin(2 * np.pi * 1000 * t) * 20000).astype("<i2"), b)
    k = int(1000 * 2048 / 44100)
    assert b[v.index(max(v))] <= k + 1 and b[v.index(max(v)) + 1] >= k - 1
    assert max(livelli(np.zeros(2048, "<i2"), b)) == 0
    L = Lettori()
    a = {"bus": "x", "titolo": "A", "artista": "", "durata": 200000, "pos": 0, "suona": 1}
    assert L.posizione(a, 10.0) == -1                       # gia' iniziato: non si sa
    a["titolo"] = "B"
    assert L.posizione(a, 20.0) == 0 and L.posizione(a, 25.0) == 5000
    a["suona"] = 0
    assert L.posizione(a, 26.0) == 6000 and L.posizione(a, 60.0) == 6000
    a["pos"] = 90000
    assert L.posizione(a, 61.0) == 90000
    print("ok", L.attuale())
