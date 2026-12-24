"""Open windows (from KWin) and the apps' global menu (com.canonical.dbusmenu). Plasma only; elsewhere they stay empty."""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

if sys.platform != "win32":     # on Windows only the common pieces are needed: windows_win.py redoes the rest
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib  # noqa: E402

NAME, OGG = "it.casadeck.Windows", "/Windows"
XML = f'<node><interface name="{NAME}"><method name="List"><arg type="s" direction="in"/></method><method name="Outcome"><arg type="s" direction="in"/></method></interface></node>'
MENU = "com.canonical.dbusmenu"
# KWin notifies at every change: no idle polling
SCRIPT = """
function isPip(w) { return /^(picture.in.picture|immagine (nell'|in )immagine)$/i.test(w.caption); }
function send() {
    var a = workspace.activeWindow, l = workspace.windowList(), out = [];
    for (var i = 0; i < l.length; i++) {
        var w = l[i];
        var pip = isPip(w), g = w.frameGeometry;
        if (pip || w.normalWindow && !w.skipTaskbar)
            out.push({ id: String(w.internalId), app: w.desktopFileName, class: String(w.resourceClass), pid: w.pid, title: w.caption, active: w === a,
                       pip: pip, minimized: w.minimized, screen: w.output ? w.output.name : "", geo: [g.x, g.y, g.width, g.height] });
    }
    callDBus("%s", "%s", "%s", "List", JSON.stringify({ screens: workspace.screens.length, windows: out }));
}
function follow(w) { w.captionChanged.connect(send); w.minimizedChanged.connect(send); w.outputChanged.connect(send);
    w.frameGeometryChanged.connect(function () { if (isPip(w)) send(); }); }
workspace.windowList().forEach(follow);
workspace.windowAdded.connect(follow);
workspace.windowActivated.connect(send);
workspace.windowAdded.connect(send);
workspace.windowRemoved.connect(send);
send();
""" % (NAME, OGG, NAME)


FRONT = "w.minimized = false; workspace.activeWindow = w; "
# the browsers: the Firefox family opens the PiP with Ctrl+Shift+]; the Chromium one has no shortcut
FIREFOX = r"zen|firefox|librewolf|waterfox|floorp|mullvad"
CHROMIUM = r"chrom|brave|vivaldi|edge|opera|thorium"
# the usable area of the window's screen (without panels)
AREA = "var a = workspace.clientArea(KWin.MaximizeArea, w.output || workspace.activeScreen, workspace.currentDesktop); "
GESTURES = {"active": FRONT, "show": "w.minimized = false;", "close": "w.closeWindow();", "minimize": "w.minimized = true;", "maximize": FRONT + "w.setMaximize(true, true);",
         "left": FRONT + "workspace.slotWindowQuickTileLeft();", "right": FRONT + "workspace.slotWindowQuickTileRight();",
         "screen": "var s = workspace.screens; workspace.sendClientToScreen(w, s[(s.indexOf(w.output) + 1) % s.length]);"}


def titles(windows, app):
    """Short, distinguishable titles: the app name at the end goes, duplicates get a number."""
    t = [re.sub(r"\s*[-–—|·]\s*%s\s*$" % re.escape(app), "", w["title"], flags=re.I).strip() or app for w in windows]
    return [x if t.count(x) == 1 else f"{t[:i + 1].count(x)}. {x}" for i, x in enumerate(t)]


def unit(pid):
    """Systemd unit of the process: ties an app to its D-Bus proxy when it is a Flatpak."""
    try:
        return Path(f"/proc/{pid}/cgroup").read_text().strip().rsplit("/", 1)[-1]
    except OSError:
        return ""


class Windows:
    def __init__(self, changed=lambda: None):
        self.listing, self.screens, self.changed, self.views = [], 1, changed, {}
        self.outcome, self.arrived, self.uno = "", threading.Event(), threading.Lock()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        nodo = Gio.DBusNodeInfo.new_for_xml(XML)
        self.bus.register_object(OGG, nodo.interfaces[0], self._receive, None, None)
        Gio.bus_own_name_on_connection(self.bus, NAME, Gio.BusNameOwnerFlags.REPLACE, None, None)
        # if KWin restarts, the script must be loaded again
        Gio.bus_watch_name_on_connection(self.bus, "org.kde.KWin", 0, lambda *_: self._load(), None)
        threading.Thread(target=GLib.MainLoop().run, daemon=True).start()

    def call(self, dest, ogg, iface, method, arg=None, kind=None, ms=1500):
        return self.bus.call_sync(dest, ogg, iface, method, arg, kind, Gio.DBusCallFlags.NONE, ms, None)

    def _receive(self, _c, _m, _o, _i, method, arg, inv):
        if method == "Outcome":
            self.outcome = arg.unpack()[0]
            inv.return_value(None)
            self.arrived.set()
            return
        try:
            d = json.loads(arg.unpack()[0])
            # always in the order they appeared: KWin gives them by stacking and the list would jump under the finger
            for w in d["windows"]:
                self.views.setdefault(w["id"], len(self.views))
            self.screens, self.listing = d["screens"], sorted(d["windows"], key=lambda w: self.views[w["id"]])
        except ValueError:
            pass
        inv.return_value(None)
        self.changed()

    def _run(self, name, text, resta=False):
        """A KWin script on the fly: to activate or close a window there is no other way on Wayland."""
        f = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "casa-deck" / f"{name}.js"
        f.parent.mkdir(mode=0o700, exist_ok=True)
        f.write_text(text)
        S = ("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
        self.call(*S, "unloadScript", GLib.Variant("(s)", (name,)))
        n = self.call(*S, "loadScript", GLib.Variant("(ss)", (str(f), name))).unpack()[0]
        self.call("org.kde.KWin", f"/Scripting/Script{n}", "org.kde.kwin.Script", "run")
        if not resta:
            self.call(*S, "unloadScript", GLib.Variant("(s)", (name,)))

    def _load(self):
        try:
            self._run("casadeck-listing", SCRIPT, True)
        except GLib.Error as e:
            print("windows:", e.message, flush=True)

    def di(self, app):
        """An app's windows: by .desktop id, or by class when the window does not declare it (Steam)."""
        a, short = app["id"].lower(), app.get("process", "").lower()
        return [w for w in self.listing if a in (w["app"].lower(), w["class"].lower())
                or (not w["app"] and w["class"].lower() in (short, a.rsplit(".", 1)[-1]))]

    def act(self, wid, what):
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid) or what not in GESTURES:
            return "Invalid window"
        try:
            self._run("casadeck-gesture", 'workspace.windowList().forEach(function (w) { if (String(w.internalId) === "%s") { %s } });' % (wid, GESTURES[what]))
        except GLib.Error:
            return "KWin is not responding"

    def find(self, wid):
        return next((w for w in self.listing if w["id"] == wid), None)

    def ask(self, wid, js):
        """Runs js on a window (w) and returns the JSON value of r, or None."""
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid):
            return None
        with self.uno:
            self.arrived.clear()
            try:
                self._run("casadeck-ask", 'var l = workspace.windowList(), w = l.filter(function (x) { return String(x.internalId) === "%s"; })[0], r = null;\n'
                             'if (w) { %s }\ncallDBus("%s", "%s", "%s", "Outcome", JSON.stringify(r));' % (wid, js, NAME, OGG, NAME))
            except GLib.Error:
                return None
            return json.loads(self.outcome) if self.arrived.wait(1) else None

    def del_video(self, title):
        """The browser window with the video: the one carrying its title, or the only open one if the title says nothing."""
        t = title.strip()
        b = [w for w in self.listing if not w["pip"] and re.search(FIREFOX + "|" + CHROMIUM, w["class"] + w["app"], re.I)]
        return next((w for w in b if t and t in w["title"]), b[0] if t and len(b) == 1 and b[0]["title"] in ("Zen Browser", "Mozilla Firefox") else None)

    def bring_back_pip(self):
        """The PiP off screen (the browser remembers where it was, maybe on a monitor that is gone): bottom right."""
        for p in [x for x in self.listing if x["pip"]]:
            self.ask(p["id"], AREA + "var g = w.frameGeometry;"
                        "if (g.x < a.x || g.y < a.y || g.x + g.width > a.x + a.width || g.y + g.height > a.y + a.height) {"
                        " var W = Math.min(g.width, Math.round(a.width / 3)), H = Math.round(W * g.height / g.width);"
                        " w.frameGeometry = { x: a.x + a.width - W - 24, y: a.y + a.height - H - 24, width: W, height: H }; r = 1; }")

    def fit(self, wid):
        """To watch it on the deck: the window with the box's proportions (1024x600), 1280x750 if it fits, in the center of its
        screen. Returns how it was before (x, y, width, height, maximized), to restore it."""
        return self.ask(wid, AREA + "var g = w.frameGeometry, max = g.width >= a.width && g.height >= a.height;"
                           "var W = Math.min(1280, a.width), H = Math.round(W * 600 / 1024);"
                           "if (H > a.height) { H = a.height; W = Math.round(H * 1024 / 600); }"
                           "r = [g.x, g.y, g.width, g.height, max];"
                           "if (max) w.setMaximize(false, false);"
                           "w.frameGeometry = { x: a.x + Math.round((a.width - W) / 2), y: a.y + Math.round((a.height - H) / 2), width: W, height: H };")

    def restore(self, wid, g):
        if g and len(g) == 5:
            self.ask(wid, "w.setMaximize(true, true);" if g[4] else
                        "w.frameGeometry = { x: %d, y: %d, width: %d, height: %d };" % tuple(int(x) for x in g[:4]))

    def open_pip(self, w, program, env):
        """The shortcut applies to the active window: bring the browser to the front for a moment, press, and restore whoever was there."""
        if not re.search(FIREFOX, w["class"] + w["app"], re.I):
            return "This browser has no PiP shortcut: open it from the video"
        before = next((x for x in self.listing if x["active"]), None)
        self.ask(w["id"], "w.minimized = false; workspace.activeWindow = w;")
        for _ in range(20):
            if (self.find(w["id"]) or {}).get("active"):
                break
            time.sleep(0.05)
        else:
            return "The video window does not come to the front"
        time.sleep(0.15)
        if not (self.find(w["id"]) or {}).get("active"):          # never press keys in another window
            return "The video window does not stay in front"
        if subprocess.run([program], env=env, timeout=5).returncode:
            return "KWin does not allow the shortcut"
        for _ in range(30):
            if any(x["pip"] for x in self.listing):
                break
            time.sleep(0.1)
        ok = any(x["pip"] for x in self.listing)
        if ok:
            self.bring_back_pip()
        if before and before["id"] != w["id"]:
            self.ask(before["id"], "workspace.activeWindow = w;")
        return None if ok else "Picture-in-picture needs the video tab in front"

    # ---------------------------------------------------------------- menu globale
    def menu_di(self, pid):
        """(service, object) of the menu of the app with that process, or None."""
        my = unit(pid)
        D = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
        for n in self.call(*D, "ListNames").unpack()[0]:
            if not n.startswith(":"):
                continue
            try:
                p = self.call(*D, "GetConnectionUnixProcessID", GLib.Variant("(s)", (n,)), ms=300).unpack()[0]
                if p != pid and not (my.startswith("app-flatpak-") and unit(p) == my):
                    continue
                x = self.call(n, "/MenuBar", "org.freedesktop.DBus.Introspectable", "Introspect", ms=400).unpack()[0]
            except GLib.Error:
                continue
            k = re.findall(r'<node name="(\d+)"', x)
            if k:
                return n, "/MenuBar/" + max(k, key=int)
        return None

    def menu(self, pid):
        """[(title, [(id, text, active, check, section)])]: one entry per tab, submenus flattened with their section."""
        where = self.menu_di(pid)
        if not where:
            return None, []
        n, o = where
        try:
            self.call(n, o, MENU, "AboutToShow", GLib.Variant("(i)", (0,)))
            _, (_, _, children) = self.call(n, o, MENU, "GetLayout", GLib.Variant("(iias)", (0, -1, [])),
                                           GLib.VariantType("(u(ia{sv}av))"), 3000).unpack()
        except GLib.Error:
            return None, []
        clean = lambda t: re.sub(r"_(.)", r"\1", t.replace("__", "\0")).replace("\0", "_").replace("&", "")

        def entries(nodes, section, prof=0):
            for i, p, f in nodes:
                if not p.get("visible", True) or p.get("type") == "separator" or not p.get("label"):
                    continue
                t = clean(p["label"])
                if f and prof < 3:
                    yield from entries(f, f"{section} › {t}" if section else t, prof + 1)
                elif not f and p.get("children-display") != "submenu":
                    yield i, t, bool(p.get("enabled", True)), int(p["toggle-state"] == 1) if p.get("toggle-type") else -1, section
        return where, [(clean(p.get("label", "")), list(entries(f, ""))) for _, p, f in children if p.get("label") and p.get("visible", True)]

    def press(self, where, voice):
        try:
            self.call(*where, MENU, "Event", GLib.Variant("(isvu)", (int(voice), "clicked", GLib.Variant("s", ""), 0)))
        except GLib.Error:
            return "The app did not answer"


if __name__ == "__main__":
    import time
    f = Windows()
    time.sleep(1.5)
    for w in f.listing:
        d, m = f.menu(w["pid"])
        print(w["app"] or w["class"], w["pid"], "ACTIVE" if w["active"] else "", "menu:", [(t, len(v)) for t, v in m])
    assert f.act("{x}", "active") == "Invalid window"
