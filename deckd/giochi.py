"""La libreria di Steam per la pagina Giochi del box (Linux e Windows, come utente): giochi installati e scorciatoie,
ore giocate e ultima partita (localconfig.vdf), copertina verticale, logo, notizie (ISteamNews, senza chiave).
Gli obiettivi chiedono la chiave Steam, che sta sull'hub: li chiede deckd all'hub (vedi deckd.finestra_giochi)."""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ATTREZZI = re.compile(r"proton|steam linux runtime|steamworks|redistributable|steamvr|soundtrack", re.I)


def cartella_steam():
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
    """SteamID64 dell'account usato per ultimo su questo PC (Linux e Windows), o ""."""
    base = cartella_steam()
    f = max(base.glob("userdata/[1-9]*/config/localconfig.vdf"), key=lambda p: p.stat().st_mtime, default=None) if base else None
    return str(int(f.parts[-3]) + 76561197960265728) if f else ""


def _tempi(base):
    """{appid: (minuti, ultima volta)} da localconfig.vdf di ogni utente."""
    t = {}
    for f in base.glob("userdata/[1-9]*/config/localconfig.vdf"):
        try:
            testo = f.read_text(errors="replace")
        except OSError:
            continue
        # le voci dei giochi stanno a 5 tab, con sottosezioni annidate: il blocco va fino alla sua graffa a 5 tab
        for m in re.finditer(r'\n\t{5}"(\d+)"\n\t{5}\{(.*?)\n\t{5}\}', testo, re.S):
            p = re.search(r'\n\t{6}"Playtime"\s+"(\d+)"', m[2])
            u = re.search(r'\n\t{6}"LastPlayed"\s+"(\d+)"', m[2])
            if p or u:
                v = t.get(m[1], (0, 0))
                t[m[1]] = (max(v[0], int(p[1]) if p else 0), max(v[1], int(u[1]) if u else 0))
    return t


def arte(i):
    """(immagine larga, logo) di un gioco per il riquadro di Casa: quella scelta a mano nella griglia di Steam vince su quella ufficiale. "" se mancano."""
    base = cartella_steam()
    if not base:
        return "", ""
    c = base / "appcache/librarycache" / str(i)
    pesca = lambda g, *n: next((x for p in n for x in sorted(g.glob(p)) if x.suffix in (".jpg", ".png", ".webp")), None)
    gr = [f / "grid" for f in base.glob("userdata/[1-9]*/config")]
    largo = next((x for g in gr if (x := pesca(g, f"{i}_hero.*"))), None) or (next((x for n in ("library_hero.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None)
    logo = next((g / f"{i}_logo.png" for g in gr if (g / f"{i}_logo.png").exists()), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
    return str(largo or ""), str(logo or "")


def libreria():
    """[{id, nome, minuti, ultimo, poster, logo, scorciatoia}] dal piu' recente; poster e logo sono percorsi o ""."""
    base = cartella_steam()
    if not base:
        return []
    tempi, out, visti = _tempi(base), [], set()
    librerie = [base]
    try:
        librerie += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', (base / "steamapps/libraryfolders.vdf").read_text(errors="replace"))]
    except OSError:
        pass
    for lib in librerie:
        for m in lib.glob("steamapps/appmanifest_*.acf"):
            try:
                t = m.read_text(errors="replace")
                i, nome = re.search(r'"appid"\s+"(\d+)"', t)[1], re.search(r'"name"\s+"([^"]*)"', t)[1]
            except (OSError, TypeError):
                continue
            if i in visti or ATTREZZI.search(nome):
                continue
            visti.add(i)
            c = base / "appcache/librarycache" / i
            poster = next(base.glob(f"userdata/*/config/grid/{i}p.[jpw]*"), None) or (next(c.rglob("library_600x900.jpg"), None) if c.is_dir() else None)
            logo = next(base.glob(f"userdata/*/config/grid/{i}_logo.png"), None) or (next(c.rglob("logo.png"), None) if c.is_dir() else None)
            minuti, ultimo = tempi.get(i, (0, 0))
            largo = next(base.glob(f"userdata/*/config/grid/{i}_hero.[jpw]*"), None) or \
                (next((x for n in ("library_hero.jpg", "header.jpg") for x in c.rglob(n)), None) if c.is_dir() else None)
            out.append({"id": i, "nome": nome, "minuti": minuti, "ultimo": ultimo, "poster": str(poster or ""), "logo": str(logo or ""),
                        "largo": str(largo or ""), "scorciatoia": False})
    # i giochi aggiunti a mano (emulatori, altri negozi): shortcuts.vdf e le immagini scelte nella griglia
    for f in base.glob("userdata/[1-9]*/config/shortcuts.vdf"):
        b = f.read_bytes()
        for m in re.finditer(rb"\x02appid\x00(.{4})", b, re.S | re.I):
            i = str(int.from_bytes(m[1], "little"))
            n = re.compile(rb"\x01appname\x00([^\x00]*)\x00", re.I).search(b, m.end())
            nome = n[1].decode(errors="replace") if n else ""
            if i in visti or not nome or ATTREZZI.search(nome) or nome.lower() in ("protonplus",):
                continue
            visti.add(i)
            g = f.parent / "grid"
            poster = next((x for x in sorted(g.glob(f"{i}p.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            logo = g / f"{i}_logo.png"
            minuti, ultimo = tempi.get(str(int(i) << 32 | 0x02000000), (0, 0))   # le scorciatoie in localconfig hanno l'id a 64 bit
            largo = next((x for x in sorted(g.glob(f"{i}_hero.*")) if x.suffix in (".jpg", ".png", ".webp")), None)
            out.append({"id": i, "nome": nome, "minuti": minuti, "ultimo": ultimo, "poster": str(poster or ""),
                        "logo": str(logo) if logo.exists() else "", "largo": str(largo or ""), "scorciatoia": True})
    out.sort(key=lambda g: (-g["ultimo"], g["nome"].lower()))
    return out


def notizie(appid, n=6):
    """[(data, titolo)] dalle notizie pubbliche di Steam (nessuna chiave)."""
    url = f"https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={int(appid)}&count={n}&maxlength=1&format=json"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "casa-deck"}), timeout=8) as r:
        return [(x["date"], x["title"]) for x in json.load(r).get("appnews", {}).get("newsitems", [])]


def quando(t):
    if not t:
        return "mai"
    g = int((time.time() - t) // 86400)
    return "oggi" if g < 1 else "ieri" if g < 2 else f"{g} giorni fa" if g < 30 else time.strftime("%d/%m/%Y", time.localtime(t))


def ore(minuti):
    return f"{minuti // 60} h" if minuti >= 60 else f"{minuti} min"


if __name__ == "__main__":
    l = libreria()
    print(len(l), "giochi;", [(g["nome"], ore(g["minuti"]), quando(g["ultimo"]), bool(g["poster"]), bool(g["logo"])) for g in l[:8]])
