"""Cosa si puo' fare con un'app: azioni dichiarate nel suo .desktop, giochi recenti di Steam, volume del suo audio."""
import configparser
import json
import re
import shlex
import subprocess
import time
from pathlib import Path

# le azioni piu' comuni non sempre sono tradotte nei .desktop
ITA = {"New Window": "Nuova finestra", "New Blank Window": "Finestra vuota", "New Private Window": "Finestra privata",
       "New Incognito Window": "Finestra in incognito", "Open New Window": "Nuova finestra", "Open New Tab": "Nuova scheda",
       "Open Profile Manager": "Gestione profili", "Store": "Negozio", "Community": "Comunità", "Library": "Libreria",
       "Servers": "Server", "Screenshots": "Schermate", "News": "Notizie", "Settings": "Impostazioni", "Friends": "Amici"}


def azioni_desktop(percorso):
    """[(testo, comando)] dalle [Desktop Action] del file."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read(percorso, encoding="utf-8")
        elenco = cp["Desktop Entry"].get("Actions", "")
    except (configparser.Error, KeyError, OSError):
        return []
    out = []
    for a in filter(None, elenco.split(";")):
        s = f"Desktop Action {a}"
        if s not in cp or not cp[s].get("Exec"):
            continue
        nome = cp[s].get("Name[it]") or cp[s].get("Name", a)
        cmd = [x for x in shlex.split(cp[s]["Exec"]) if not re.fullmatch(r"%[a-zA-Z]|@@u?", x)]
        out.append((ITA.get(nome, nome), cmd))
    return out


_giochi = (0.0, [])


def giochi_steam(quanti=8, base=Path.home() / ".local/share/Steam/steamapps"):
    """[(nome, appid)] degli ultimi giocati, da tutte le librerie montate. Riletto al massimo ogni minuto."""
    global _giochi
    if time.monotonic() - _giochi[0] < 60 and _giochi[0]:
        return _giochi[1]
    try:
        lib = re.findall(r'"path"\s+"([^"]+)"', (base / "libraryfolders.vdf").read_text())
    except OSError:
        lib = []
    g = {}
    for d in lib:
        for f in Path(d, "steamapps").glob("appmanifest_*.acf"):
            try:
                v = dict(re.findall(r'"(appid|name|LastPlayed)"\s+"([^"]*)"', f.read_text(errors="replace")))
            except OSError:
                continue
            if v.get("LastPlayed", "0") != "0" and not re.search(r"^Proton|Steam Linux Runtime|Steamworks", v.get("name", "")):
                g[v["appid"]] = (int(v["LastPlayed"]), v["name"])
    for f in base.glob("../userdata/[1-9]*/config/shortcuts.vdf"):           # aggiunti a mano: si avviano con l'id a 64 bit
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4}).*?\x01appname\x00([^\x00]+)\x00.*?\x02LastPlayTime\x00(.{4})", b, re.S | re.I):
            quando = int.from_bytes(m[3], "little")
            if quando:
                g[str(int.from_bytes(m[1], "little") << 32 | 0x02000000)] = (quando, m[2].decode(errors="replace"))
    r = [(n, i) for i, (_, n) in sorted(g.items(), key=lambda x: -x[1][0])[:quanti]]
    _giochi = (time.monotonic(), r)
    return r


def steam_id(base=Path.home() / ".local/share/Steam"):
    """SteamID64 dell'account usato per ultimo su questo PC, o ""."""
    f = max(base.glob("userdata/[1-9]*/config/localconfig.vdf"), key=lambda p: p.stat().st_mtime, default=None)
    return str(int(f.parts[-3]) + 76561197960265728) if f else ""


def scorciatoia(i, base):
    """(nome, immagine) di un gioco aggiunto a mano a Steam, o None. shortcuts.vdf e' binario: 02 chiave 00 int32, 01 chiave 00 testo 00."""
    for f in base.glob("userdata/[1-9]*/config/shortcuts.vdf"):
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4})", b, re.S | re.I):
            if int.from_bytes(m[1], "little") != i:
                continue
            n = re.compile(rb"\x01appname\x00([^\x00]*)\x00", re.I).search(b, m.end())
            img = next((x for t in ("_hero", "", "p") for x in sorted(f.parent.glob(f"grid/{i}{t}.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            return (n[1].decode(errors="replace") if n else "", str(img or ""))
    return None


def discende(pid, da):
    """Il processo pid e' `da` o un suo discendente?"""
    for _ in range(64):
        if pid == da:
            return True
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            return False
        if pid <= 1:
            return False
    return False


def gioco_in_corso(base=Path.home() / ".local/share/Steam"):
    """{id, nome, da, minuti, immagine} del gioco Steam avviato, o None. Minuti: totale tenuto da Steam, senza la partita di adesso."""
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            m = re.search(rb"SteamLaunch\0AppId=(\d+)", p.read_bytes())
            if not m:
                continue
            avvio = int((p.parent / "stat").read_text().rsplit(")", 1)[1].split()[19]) / 100
        except (OSError, IndexError, ValueError):
            continue
        i = int(m.group(1))
        i = str(i >> 32 if i >> 32 else i)          # le scorciatoie possono avere l'id a 64 bit
        boot = next(int(r.split()[1]) for r in Path("/proc/stat").read_text().splitlines() if r.startswith("btime"))
        nome, minuti = f"Gioco {i}", 0
        try:
            for d in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text()):
                f = Path(d, f"steamapps/appmanifest_{i}.acf")
                if f.exists():
                    nome = re.search(r'"name"\s+"([^"]*)"', f.read_text(errors="replace")).group(1)
            for f in base.glob("userdata/[1-9]*/config/localconfig.vdf"):
                b = re.search(r'"%s"\s*\{([^{}]*)' % i, f.read_text(errors="replace"))
                t = b and re.search(r'"Playtime"\s+"(\d+)"', b.group(1))
                minuti = max(minuti, int(t.group(1)) if t else 0)
        except (OSError, AttributeError):
            pass
        c = base / "appcache/librarycache" / i
        img = next((x for n in ("library_hero.jpg", "library_600x900.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None
        try:
            s = scorciatoia(int(i), base) if nome == f"Gioco {i}" else None
        except OSError:
            s = None
        if s:
            nome, img = s[0] or nome, s[1]
        else:                                       # l'immagine scelta a mano dentro Steam vince su quella ufficiale
            img = next(base.glob(f"userdata/[1-9]*/config/grid/{i}_hero.[jpw]*"), img)
        # il logo (la scritta del titolo, trasparente): scelto a mano nella griglia, o quello ufficiale nella cache
        logo = next(base.glob(f"userdata/*/config/grid/{i}_logo.png"), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
        return {"id": i, "pid": int(p.parent.name), "nome": nome, "da": int(boot + avvio), "minuti": minuti, "immagine": str(img) if img else "",
                "logo": str(logo) if logo else ""}
    return None


def flussi(app, pid):
    """[(indice, muto)] dei flussi audio dell'app."""
    try:
        t = json.loads(subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True, timeout=3).stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for s in t:
        p = s.get("properties", {})
        if (p.get("pipewire.access.portal.app_id") == app["id"] or p.get("application.process.binary") == app.get("processo")
                or p.get("application.process.id") in pid):
            out.append((s["index"], bool(s.get("mute"))))
    return out


if __name__ == "__main__":
    for n in ("zen", "steam", "org.kde.konsole"):
        print(n, azioni_desktop(f"/usr/share/applications/{n}.desktop"))
    print(giochi_steam())
