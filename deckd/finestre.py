"""Finestre aperte (da KWin) e menu globale delle app (com.canonical.dbusmenu). Solo Plasma; altrove restano vuoti."""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

if sys.platform != "win32":     # su Windows servono solo i pezzi comuni: il resto lo rifa' finestre_win.py
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib  # noqa: E402

NOME, OGG = "it.casadeck.Finestre", "/Finestre"
XML = f'<node><interface name="{NOME}"><method name="Elenco"><arg type="s" direction="in"/></method><method name="Esito"><arg type="s" direction="in"/></method></interface></node>'
MENU = "com.canonical.dbusmenu"
# KWin avvisa a ogni cambiamento: niente interrogazioni a vuoto
SCRIPT = """
function ePip(w) { return /^(picture.in.picture|immagine (nell'|in )immagine)$/i.test(w.caption); }
function manda() {
    var a = workspace.activeWindow, l = workspace.windowList(), out = [];
    for (var i = 0; i < l.length; i++) {
        var w = l[i];
        var pip = ePip(w), g = w.frameGeometry;
        if (pip || w.normalWindow && !w.skipTaskbar)
            out.push({ id: String(w.internalId), app: w.desktopFileName, classe: String(w.resourceClass), pid: w.pid, titolo: w.caption, attiva: w === a,
                       pip: pip, ridotta: w.minimized, schermo: w.output ? w.output.name : "", geo: [g.x, g.y, g.width, g.height] });
    }
    callDBus("%s", "%s", "%s", "Elenco", JSON.stringify({ schermi: workspace.screens.length, finestre: out }));
}
function segui(w) { w.captionChanged.connect(manda); w.minimizedChanged.connect(manda); w.outputChanged.connect(manda);
    w.frameGeometryChanged.connect(function () { if (ePip(w)) manda(); }); }
workspace.windowList().forEach(segui);
workspace.windowAdded.connect(segui);
workspace.windowActivated.connect(manda);
workspace.windowAdded.connect(manda);
workspace.windowRemoved.connect(manda);
manda();
""" % (NOME, OGG, NOME)


DAVANTI = "w.minimized = false; workspace.activeWindow = w; "
# i browser: la famiglia di Firefox apre il PiP con Ctrl+Maiusc+]; quella di Chromium non ha una scorciatoia
FIREFOX = r"zen|firefox|librewolf|waterfox|floorp|mullvad"
CHROMIUM = r"chrom|brave|vivaldi|edge|opera|thorium"
# l'area utile dello schermo della finestra (senza pannelli)
AREA = "var a = workspace.clientArea(KWin.MaximizeArea, w.output || workspace.activeScreen, workspace.currentDesktop); "
GESTI = {"attiva": DAVANTI, "mostra": "w.minimized = false;", "chiudi": "w.closeWindow();", "riduci": "w.minimized = true;", "ingrandisci": DAVANTI + "w.setMaximize(true, true);",
         "sinistra": DAVANTI + "workspace.slotWindowQuickTileLeft();", "destra": DAVANTI + "workspace.slotWindowQuickTileRight();",
         "schermo": "var s = workspace.screens; workspace.sendClientToScreen(w, s[(s.indexOf(w.output) + 1) % s.length]);"}


def titoli(finestre, app):
    """Titoli brevi e distinguibili: via il nome dell'app in coda, un numero ai doppioni."""
    t = [re.sub(r"\s*[-–—|·]\s*%s\s*$" % re.escape(app), "", w["titolo"], flags=re.I).strip() or app for w in finestre]
    return [x if t.count(x) == 1 else f"{t[:i + 1].count(x)}. {x}" for i, x in enumerate(t)]


def unita(pid):
    """Unita' systemd del processo: lega un'app al suo proxy D-Bus quando e' un Flatpak."""
    try:
        return Path(f"/proc/{pid}/cgroup").read_text().strip().rsplit("/", 1)[-1]
    except OSError:
        return ""


class Finestre:
    def __init__(self, cambiato=lambda: None):
        self.elenco, self.schermi, self.cambiato, self.viste = [], 1, cambiato, {}
        self.esito, self.arrivato, self.uno = "", threading.Event(), threading.Lock()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        nodo = Gio.DBusNodeInfo.new_for_xml(XML)
        self.bus.register_object(OGG, nodo.interfaces[0], self._ricevi, None, None)
        Gio.bus_own_name_on_connection(self.bus, NOME, Gio.BusNameOwnerFlags.REPLACE, None, None)
        # se KWin riparte, lo script va ricaricato
        Gio.bus_watch_name_on_connection(self.bus, "org.kde.KWin", 0, lambda *_: self._carica(), None)
        threading.Thread(target=GLib.MainLoop().run, daemon=True).start()

    def chiama(self, dest, ogg, iface, metodo, arg=None, tipo=None, ms=1500):
        return self.bus.call_sync(dest, ogg, iface, metodo, arg, tipo, Gio.DBusCallFlags.NONE, ms, None)

    def _ricevi(self, _c, _m, _o, _i, metodo, arg, inv):
        if metodo == "Esito":
            self.esito = arg.unpack()[0]
            inv.return_value(None)
            self.arrivato.set()
            return
        try:
            d = json.loads(arg.unpack()[0])
            # sempre nell'ordine in cui sono comparse: KWin le da' per sovrapposizione e la lista ballerebbe sotto il dito
            for w in d["finestre"]:
                self.viste.setdefault(w["id"], len(self.viste))
            self.schermi, self.elenco = d["schermi"], sorted(d["finestre"], key=lambda w: self.viste[w["id"]])
        except ValueError:
            pass
        inv.return_value(None)
        self.cambiato()

    def _esegui(self, nome, testo, resta=False):
        """Uno script KWin al volo: per attivare o chiudere una finestra non c'e' altra via su Wayland."""
        f = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "casa-deck" / f"{nome}.js"
        f.parent.mkdir(mode=0o700, exist_ok=True)
        f.write_text(testo)
        S = ("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
        self.chiama(*S, "unloadScript", GLib.Variant("(s)", (nome,)))
        n = self.chiama(*S, "loadScript", GLib.Variant("(ss)", (str(f), nome))).unpack()[0]
        self.chiama("org.kde.KWin", f"/Scripting/Script{n}", "org.kde.kwin.Script", "run")
        if not resta:
            self.chiama(*S, "unloadScript", GLib.Variant("(s)", (nome,)))

    def _carica(self):
        try:
            self._esegui("casadeck-elenco", SCRIPT, True)
        except GLib.Error as e:
            print("finestre:", e.message, flush=True)

    def di(self, app):
        """Finestre di un'app: per id del .desktop, o per classe quando la finestra non lo dichiara (Steam)."""
        a, corto = app["id"].lower(), app.get("processo", "").lower()
        return [w for w in self.elenco if a in (w["app"].lower(), w["classe"].lower())
                or (not w["app"] and w["classe"].lower() in (corto, a.rsplit(".", 1)[-1]))]

    def agisci(self, wid, cosa):
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid) or cosa not in GESTI:
            return "Finestra non valida"
        try:
            self._esegui("casadeck-gesto", 'workspace.windowList().forEach(function (w) { if (String(w.internalId) === "%s") { %s } });' % (wid, GESTI[cosa]))
        except GLib.Error:
            return "KWin non risponde"

    def trova(self, wid):
        return next((w for w in self.elenco if w["id"] == wid), None)

    def chiedi(self, wid, js):
        """Esegue js su una finestra (w) e restituisce il valore JSON di r, o None."""
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid):
            return None
        with self.uno:
            self.arrivato.clear()
            try:
                self._esegui("casadeck-chiedi", 'var l = workspace.windowList(), w = l.filter(function (x) { return String(x.internalId) === "%s"; })[0], r = null;\n'
                             'if (w) { %s }\ncallDBus("%s", "%s", "%s", "Esito", JSON.stringify(r));' % (wid, js, NOME, OGG, NOME))
            except GLib.Error:
                return None
            return json.loads(self.esito) if self.arrivato.wait(1) else None

    def del_video(self, titolo):
        """La finestra del browser col video: quella che ne porta il titolo, o l'unica aperta se nel titolo non dice niente."""
        t = titolo.strip()
        b = [w for w in self.elenco if not w["pip"] and re.search(FIREFOX + "|" + CHROMIUM, w["classe"] + w["app"], re.I)]
        return next((w for w in b if t and t in w["titolo"]), b[0] if t and len(b) == 1 and b[0]["titolo"] in ("Zen Browser", "Mozilla Firefox") else None)

    def riporta_pip(self):
        """Il PiP fuori dallo schermo (il browser ricorda dov'era, magari su un monitor che non c'e' piu'): in basso a destra."""
        for p in [x for x in self.elenco if x["pip"]]:
            self.chiedi(p["id"], AREA + "var g = w.frameGeometry;"
                        "if (g.x < a.x || g.y < a.y || g.x + g.width > a.x + a.width || g.y + g.height > a.y + a.height) {"
                        " var W = Math.min(g.width, Math.round(a.width / 3)), H = Math.round(W * g.height / g.width);"
                        " w.frameGeometry = { x: a.x + a.width - W - 24, y: a.y + a.height - H - 24, width: W, height: H }; r = 1; }")

    def adatta(self, wid):
        """Per guardarla sul deck: la finestra con le proporzioni del box (1024x600), 1280x750 se ci sta, al centro del suo
        schermo. Torna come era prima (x, y, larghezza, altezza, ingrandita), per rimetterla."""
        return self.chiedi(wid, AREA + "var g = w.frameGeometry, max = g.width >= a.width && g.height >= a.height;"
                           "var W = Math.min(1280, a.width), H = Math.round(W * 600 / 1024);"
                           "if (H > a.height) { H = a.height; W = Math.round(H * 1024 / 600); }"
                           "r = [g.x, g.y, g.width, g.height, max];"
                           "if (max) w.setMaximize(false, false);"
                           "w.frameGeometry = { x: a.x + Math.round((a.width - W) / 2), y: a.y + Math.round((a.height - H) / 2), width: W, height: H };")

    def rimetti(self, wid, g):
        if g and len(g) == 5:
            self.chiedi(wid, "w.setMaximize(true, true);" if g[4] else
                        "w.frameGeometry = { x: %d, y: %d, width: %d, height: %d };" % tuple(int(x) for x in g[:4]))

    def apri_pip(self, w, programma, ambiente):
        """La scorciatoia vale per la finestra attiva: si porta davanti il browser un attimo, si preme, e si rimette chi c'era."""
        if not re.search(FIREFOX, w["classe"] + w["app"], re.I):
            return "Questo browser non ha una scorciatoia per il PiP: aprilo dal video"
        prima = next((x for x in self.elenco if x["attiva"]), None)
        self.chiedi(w["id"], "w.minimized = false; workspace.activeWindow = w;")
        for _ in range(20):
            if (self.trova(w["id"]) or {}).get("attiva"):
                break
            time.sleep(0.05)
        else:
            return "La finestra del video non viene in primo piano"
        time.sleep(0.15)
        if not (self.trova(w["id"]) or {}).get("attiva"):          # mai premere tasti in un'altra finestra
            return "La finestra del video non resta in primo piano"
        if subprocess.run([programma], env=ambiente, timeout=5).returncode:
            return "KWin non concede la scorciatoia"
        for _ in range(30):
            if any(x["pip"] for x in self.elenco):
                break
            time.sleep(0.1)
        ok = any(x["pip"] for x in self.elenco)
        if ok:
            self.riporta_pip()
        if prima and prima["id"] != w["id"]:
            self.chiedi(prima["id"], "workspace.activeWindow = w;")
        return None if ok else "Il PiP non si apre: serve la scheda del video davanti"

    # ---------------------------------------------------------------- menu globale
    def menu_di(self, pid):
        """(servizio, oggetto) del menu dell'app con quel processo, o None."""
        mia = unita(pid)
        D = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
        for n in self.chiama(*D, "ListNames").unpack()[0]:
            if not n.startswith(":"):
                continue
            try:
                p = self.chiama(*D, "GetConnectionUnixProcessID", GLib.Variant("(s)", (n,)), ms=300).unpack()[0]
                if p != pid and not (mia.startswith("app-flatpak-") and unita(p) == mia):
                    continue
                x = self.chiama(n, "/MenuBar", "org.freedesktop.DBus.Introspectable", "Introspect", ms=400).unpack()[0]
            except GLib.Error:
                continue
            k = re.findall(r'<node name="(\d+)"', x)
            if k:
                return n, "/MenuBar/" + max(k, key=int)
        return None

    def menu(self, pid):
        """[(titolo, [(id, testo, attivo, spunta, sezione)])]: una voce per scheda, i sottomenu appiattiti con la loro sezione."""
        dove = self.menu_di(pid)
        if not dove:
            return None, []
        n, o = dove
        try:
            self.chiama(n, o, MENU, "AboutToShow", GLib.Variant("(i)", (0,)))
            _, (_, _, figli) = self.chiama(n, o, MENU, "GetLayout", GLib.Variant("(iias)", (0, -1, [])),
                                           GLib.VariantType("(u(ia{sv}av))"), 3000).unpack()
        except GLib.Error:
            return None, []
        pulito = lambda t: re.sub(r"_(.)", r"\1", t.replace("__", "\0")).replace("\0", "_").replace("&", "")

        def voci(nodi, sezione, prof=0):
            for i, p, f in nodi:
                if not p.get("visible", True) or p.get("type") == "separator" or not p.get("label"):
                    continue
                t = pulito(p["label"])
                if f and prof < 3:
                    yield from voci(f, f"{sezione} › {t}" if sezione else t, prof + 1)
                elif not f and p.get("children-display") != "submenu":
                    yield i, t, bool(p.get("enabled", True)), int(p["toggle-state"] == 1) if p.get("toggle-type") else -1, sezione
        return dove, [(pulito(p.get("label", "")), list(voci(f, ""))) for _, p, f in figli if p.get("label") and p.get("visible", True)]

    def premi(self, dove, voce):
        try:
            self.chiama(*dove, MENU, "Event", GLib.Variant("(isvu)", (int(voce), "clicked", GLib.Variant("s", ""), 0)))
        except GLib.Error:
            return "L'app non ha risposto"


if __name__ == "__main__":
    import time
    f = Finestre()
    time.sleep(1.5)
    for w in f.elenco:
        d, m = f.menu(w["pid"])
        print(w["app"] or w["classe"], w["pid"], "ATTIVA" if w["attiva"] else "", "menu:", [(t, len(v)) for t, v in m])
    assert f.agisci("{x}", "attiva") == "Finestra non valida"
