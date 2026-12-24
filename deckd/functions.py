"""What can be done with an app: actions declared in its .desktop, recent Steam games, the volume of its audio."""
import configparser
import json
import re
import shlex
import subprocess
import time
from pathlib import Path

# the most common actions are not always translated in the .desktop files
ITA = {"New Window": "New window", "New Blank Window": "Empty window", "New Private Window": "Private window",
       "New Incognito Window": "Incognito window", "Open New Window": "New window", "Open New Tab": "New tab",
       "Open Profile Manager": "Profile manager", "Store": "Store", "Community": "Community", "Library": "Library",
       "Servers": "Server", "Screenshots": "Screenshots", "News": "News", "Settings": "Impostazioni", "Friends": "Friends"}


def actions_desktop(path):
    """[(text, command)] from the file's [Desktop Action] sections."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cp.read(path, encoding="utf-8")
        listing = cp["Desktop Entry"].get("Actions", "")
    except (configparser.Error, KeyError, OSError):
        return []
    out = []
    for a in filter(None, listing.split(";")):
        s = f"Desktop Action {a}"
        if s not in cp or not cp[s].get("Exec"):
            continue
        name = cp[s].get("Name[it]") or cp[s].get("Name", a)
        cmd = [x for x in shlex.split(cp[s]["Exec"]) if not re.fullmatch(r"%[a-zA-Z]|@@u?", x)]
        out.append((ITA.get(name, name), cmd))
    return out


_games = (0.0, [])


def games_steam(count=8, base=Path.home() / ".local/share/Steam/steamapps"):
    """[(name, appid)] of the last played, from all mounted libraries. Re-read at most every minute."""
    global _games
    if time.monotonic() - _games[0] < 60 and _games[0]:
        return _games[1]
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
    for f in base.glob("../userdata/[1-9]*/config/shortcuts.vdf"):           # added by hand: they start with the 64-bit id
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4}).*?\x01appname\x00([^\x00]+)\x00.*?\x02LastPlayTime\x00(.{4})", b, re.S | re.I):
            when = int.from_bytes(m[3], "little")
            if when:
                g[str(int.from_bytes(m[1], "little") << 32 | 0x02000000)] = (when, m[2].decode(errors="replace"))
    r = [(n, i) for i, (_, n) in sorted(g.items(), key=lambda x: -x[1][0])[:count]]
    _games = (time.monotonic(), r)
    return r


def steam_id(base=Path.home() / ".local/share/Steam"):
    """SteamID64 of the account used last on this PC, or ""."""
    f = max(base.glob("userdata/[1-9]*/config/localconfig.vdf"), key=lambda p: p.stat().st_mtime, default=None)
    return str(int(f.parts[-3]) + 76561197960265728) if f else ""


def shortcut(i, base):
    """(name, image) of a game added to Steam by hand, or None. shortcuts.vdf is binary: 02 key 00 int32, 01 key 00 text 00."""
    for f in base.glob("userdata/[1-9]*/config/shortcuts.vdf"):
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4})", b, re.S | re.I):
            if int.from_bytes(m[1], "little") != i:
                continue
            n = re.compile(rb"\x01appname\x00([^\x00]*)\x00", re.I).search(b, m.end())
            img = next((x for t in ("_hero", "", "p") for x in sorted(f.parent.glob(f"grid/{i}{t}.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            return (n[1].decode(errors="replace") if n else "", str(img or ""))
    return None


def descends(pid, since):
    """Is process pid `start` or one of its descendants?"""
    for _ in range(64):
        if pid == since:
            return True
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            return False
        if pid <= 1:
            return False
    return False


def game_in_progress(base=Path.home() / ".local/share/Steam"):
    """{id, name, start, minutes, image} of the Steam game running, or None. Minutes: total kept by Steam, without the current session."""
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            m = re.search(rb"SteamLaunch\0AppId=(\d+)", p.read_bytes())
            if not m:
                continue
            boot = int((p.parent / "stat").read_text().rsplit(")", 1)[1].split()[19]) / 100
        except (OSError, IndexError, ValueError):
            continue
        i = int(m.group(1))
        i = str(i >> 32 if i >> 32 else i)          # shortcuts may have a 64-bit id
        boot = next(int(r.split()[1]) for r in Path("/proc/stat").read_text().splitlines() if r.startswith("btime"))
        name, minutes = f"Game {i}", 0
        try:
            for d in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text()):
                f = Path(d, f"steamapps/appmanifest_{i}.acf")
                if f.exists():
                    name = re.search(r'"name"\s+"([^"]*)"', f.read_text(errors="replace")).group(1)
            for f in base.glob("userdata/[1-9]*/config/localconfig.vdf"):
                b = re.search(r'"%s"\s*\{([^{}]*)' % i, f.read_text(errors="replace"))
                t = b and re.search(r'"Playtime"\s+"(\d+)"', b.group(1))
                minutes = max(minutes, int(t.group(1)) if t else 0)
        except (OSError, AttributeError):
            pass
        c = base / "appcache/librarycache" / i
        img = next((x for n in ("library_hero.jpg", "library_600x900.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None
        try:
            s = shortcut(int(i), base) if name == f"Game {i}" else None
        except OSError:
            s = None
        if s:
            name, img = s[0] or name, s[1]
        else:                                       # the image chosen by hand in Steam wins over the official one
            img = next(base.glob(f"userdata/[1-9]*/config/grid/{i}_hero.[jpw]*"), img)
        # the logo (the title lettering, transparent): chosen by hand in the grid, or the official one in the cache
        logo = next(base.glob(f"userdata/*/config/grid/{i}_logo.png"), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
        return {"id": i, "pid": int(p.parent.name), "name": name, "since": int(boot + boot), "minutes": minutes, "image": str(img) if img else "",
                "logo": str(logo) if logo else ""}
    return None


def streams(app, pid):
    """[(index, mute)] of the app's audio streams."""
    try:
        t = json.loads(subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True, timeout=3).stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for s in t:
        p = s.get("properties", {})
        if (p.get("pipewire.access.portal.app_id") == app["id"] or p.get("application.process.binary") == app.get("process")
                or p.get("application.process.id") in pid):
            out.append((s["index"], bool(s.get("mute"))))
    return out


if __name__ == "__main__":
    for n in ("zen", "steam", "org.kde.konsole"):
        print(n, actions_desktop(f"/usr/share/applications/{n}.desktop"))
    print(games_steam())
