"""The Steam library for the box's Games page (Linux and Windows, as the user): installed games and shortcuts,
hours played and last session (localconfig.vdf), vertical cover, logo, news (ISteamNews, no key).
Achievements need the Steam key, which is on the hub: deckd asks the hub for them (see deckd.window_games)."""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

TOOLS = re.compile(r"proton|steam linux runtime|steamworks|redistributable|steamvr|soundtrack", re.I)


def folder_steam():
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                return Path(winreg.QueryValueEx(k, "SteamPath")[0])
        except OSError:
            return None
    p = Path.home() / ".local/share/Steam"
    return p if p.exists() else None


def steam_id():
    """SteamID64 of the account used last on this PC (Linux and Windows), or ""."""
    base = folder_steam()
    f = max(base.glob("userdata/[1-9]*/config/localconfig.vdf"), key=lambda p: p.stat().st_mtime, default=None) if base else None
    return str(int(f.parts[-3]) + 76561197960265728) if f else ""


def _times(base):
    """{appid: (minutes, last time)} from every user's localconfig.vdf."""
    t = {}
    for f in base.glob("userdata/[1-9]*/config/localconfig.vdf"):
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        # the game entries sit at 5 tabs, with nested subsections: the block goes to its brace at 5 tabs
        for m in re.finditer(r'\n\t{5}"(\d+)"\n\t{5}\{(.*?)\n\t{5}\}', text, re.S):
            p = re.search(r'\n\t{6}"Playtime"\s+"(\d+)"', m[2])
            u = re.search(r'\n\t{6}"LastPlayed"\s+"(\d+)"', m[2])
            if p or u:
                v = t.get(m[1], (0, 0))
                t[m[1]] = (max(v[0], int(p[1]) if p else 0), max(v[1], int(u[1]) if u else 0))
    return t


def art(i):
    """(wide image, logo) of a game for the Home tile: the one chosen by hand in Steam's grid wins over the official one. "" if missing."""
    base = folder_steam()
    if not base:
        return "", ""
    c = base / "appcache/librarycache" / str(i)
    pick = lambda g, *n: next((x for p in n for x in sorted(g.glob(p)) if x.suffix in (".jpg", ".png", ".webp")), None)
    gr = [f / "grid" for f in base.glob("userdata/[1-9]*/config")]
    wide = next((x for g in gr if (x := pick(g, f"{i}_hero.*"))), None) or (next((x for n in ("library_hero.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None)
    logo = next((g / f"{i}_logo.png" for g in gr if (g / f"{i}_logo.png").exists()), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
    return str(wide or ""), str(logo or "")


def library():
    """[{id, name, minutes, last, poster, logo, shortcut}] most recent first; poster and logo are paths or ""."""
    base = folder_steam()
    if not base:
        return []
    times, out, seen = _times(base), [], set()
    libraries = [base]
    try:
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text(errors="replace"))]
    except OSError:
        pass
    for lib in libraries:
        for m in lib.glob("steamapps/appmanifest_*.acf"):
            try:
                t = m.read_text(errors="replace")
                i, name = re.search(r'"appid"\s+"(\d+)"', t)[1], re.search(r'"name"\s+"([^"]*)"', t)[1]
            except (OSError, TypeError):
                continue
            if i in seen or TOOLS.search(name):
                continue
            seen.add(i)
            c = base / "appcache/librarycache" / i
            poster = next(base.glob(f"userdata/*/config/grid/{i}p.[jpw]*"), None) or (next(c.rglob("library_600x900.jpg"), None) if c.is_dir() else None)
            logo = next(base.glob(f"userdata/*/config/grid/{i}_logo.png"), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
            minutes, last = times.get(i, (0, 0))
            wide = next(base.glob(f"userdata/*/config/grid/{i}_hero.[jpw]*"), None) or \
                (next((x for n in ("library_hero.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None)
            out.append({"id": i, "name": name, "minutes": minutes, "last": last, "poster": str(poster or ""), "logo": str(logo or ""),
                        "wide": str(wide or ""), "shortcut": False})
    # games added by hand (emulators, other stores): shortcuts.vdf and the images chosen in the grid
    for f in base.glob("userdata/[1-9]*/config/shortcuts.vdf"):
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4})", b, re.S | re.I):
            i = str(int.from_bytes(m[1], "little"))
            n = re.compile(rb"\x01appname\x00([^\x00]*)\x00", re.I).search(b, m.end())
            name = n[1].decode(errors="replace") if n else ""
            if i in seen or not name or TOOLS.search(name) or name.lower() in ("protonplus",):
                continue
            seen.add(i)
            g = f.parent / "grid"
            poster = next((x for x in sorted(g.glob(f"{i}p.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            logo = g / f"{i}_logo.png"
            minutes, last = times.get(str(int(i) << 32 | 0x02000000), (0, 0))   # shortcuts in localconfig have a 64-bit id
            wide = next((x for x in sorted(g.glob(f"{i}_hero.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            out.append({"id": i, "name": name, "minutes": minutes, "last": last, "poster": str(poster or ""),
                        "logo": str(logo) if logo.exists() else "", "wide": str(wide or ""), "shortcut": True})
    out.sort(key=lambda g: (-g["last"], g["name"].lower()))
    return out


def news(appid, n=6):
    """[(date, title)] from Steam's public news (no key)."""
    url = f"https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={int(appid)}&count={n}&maxlength=1&format=json"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "casa-deck"}), timeout=8) as r:
        return [(x["date"], x["title"]) for x in json.load(r).get("appnews", {}).get("newsitems", [])]


def when(t):
    if not t:
        return "mai"
    g = int((time.time() - t) // 86400)
    return "today" if g < 1 else "yesterday" if g < 2 else f"{g} days ago" if g < 30 else time.strftime("%d/%m/%Y", time.localtime(t))


def hours(minutes):
    return f"{minutes // 60} h" if minutes >= 60 else f"{minutes} min"


if __name__ == "__main__":
    l = library()
    print(len(l), "games;", [(g["name"], hours(g["minutes"]), when(g["last"]), bool(g["poster"]), bool(g["logo"])) for g in l[:8]])


CDN = "https://shared.cloudflare.steamstatic.com/store_item_assets/steam/apps/"


def from_hub(lib):
    """The library a PC published to the hub (the PC may be off): images from Steam's CDN, none for shortcuts."""
    out = []
    for g in lib:
        steam_ = not g.get("shortcut") and str(g.get("id", "")).isdigit()
        out.append({**g, "poster": f"{CDN}{g['id']}/library_600x900.jpg" if steam_ else "", "wide": f"{CDN}{g['id']}/library_hero.jpg" if steam_ else "",
                    "logo": f"{CDN}{g['id']}/logo.png" if steam_ else ""})
    return sorted(out, key=lambda g: -(g.get("last") or 0))

