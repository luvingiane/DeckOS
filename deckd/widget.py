"""Widget di Casa: meteo (Open-Meteo, senza chiave), calendario (file ICS: quelli di KDE e quelli in configurazione)
e messaggi (Telegram, WhatsApp/ZapZap: non letti e ultimi arrivati dalle notifiche, solo Linux per ora).

Ogni widget da' al box una riga X (id, icona, valore, nome, sotto, colore) e una finestra di dettaglio "wid:<id>".
Linux e Windows, tutto come utente; i dati restano in memoria."""
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:          # Python senza tzdata (Windows): gli orari con fuso diventano locali
    ZoneInfo = None
try:
    from dateutil.rrule import rrulestr
except ImportError:          # senza dateutil gli eventi ripetuti valgono solo la prima volta
    rrulestr = None

UA = {"User-Agent": "casa-deck"}
GIORNI = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"]
# codici WMO di Open-Meteo: testo e icona (Material Symbols, deck/genfont.py)
WMO = [((0,), "Sereno", "sunny"), ((1, 2), "Poco nuvoloso", "partly_cloudy_day"), ((3,), "Nuvoloso", "cloud"),
       ((45, 48), "Nebbia", "foggy"), ((51, 53, 55, 56, 57), "Pioviggine", "rainy"), ((61, 63, 65, 66, 67, 80, 81, 82), "Pioggia", "rainy"),
       ((71, 73, 75, 77, 85, 86), "Neve", "weather_snowy"), ((95, 96, 99), "Temporale", "thunderstorm")]


def _json(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def wmo(c, giorno=True):
    for codici, t, ico in WMO:
        if c in codici:
            return t, ("clear_night" if ico == "sunny" and not giorno else ico)
    return "", "cloud"


def ora(s):
    return s[11:16] if s and len(s) >= 16 else ""


# ------------------------------------------------------------------------------------------------ meteo
class Meteo:
    def __init__(self):
        self.luoghi = {}      # nome -> (lat, lon, nome mostrato)
        self.dati = {}        # nome -> risposta di Open-Meteo (+ "aqi")

    def aggiorna(self, nomi):
        for n in nomi:
            if n not in self.luoghi:
                q = urllib.parse.urlencode({"name": n, "count": 1, "language": "it"})
                r = (_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results") or [None])[0]
                if not r:
                    continue
                self.luoghi[n] = (r["latitude"], r["longitude"], r.get("name", n))
            lat, lon, _ = self.luoghi[n]
            q = urllib.parse.urlencode({
                "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 7,
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day,precipitation",
                "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,uv_index_max"})
            d = _json(f"https://api.open-meteo.com/v1/forecast?{q}")
            try:
                d["aqi"] = _json(f"https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}&current=european_aqi")["current"]["european_aqi"]
            except Exception:
                d["aqi"] = None
            self.dati[n] = d
        for n in list(self.dati):
            if n not in nomi:
                del self.dati[n]

    def ids(self):
        return {f"meteo-{i}": n for i, n in enumerate(self.dati)}

    def riga(self, n):
        d = self.dati[n]
        c, g = d["current"], d["daily"]
        t, ico = wmo(c["weather_code"], c.get("is_day", 1))
        return (ico, f"{round(c['temperature_2m'])}°", self.luoghi[n][2],
                f"{t} · {round(g['temperature_2m_max'][0])}° / {round(g['temperature_2m_min'][0])}°", "fbbf24")

    def finestra(self, chiave, n):
        """Come il meteo di Google: adesso, le prossime ore, i 7 giorni con la barra, i dettagli (voci DC, DO, DG, DK)."""
        d = self.dati[n]
        c, g, h = d["current"], d["daily"], d.get("hourly", {})
        t, ico = wmo(c["weather_code"], c.get("is_day", 1))
        r = [("DET", chiave, self.luoghi[n][2], "", "", f"Aggiornato alle {ora(c.get('time', ''))}", "94a3b8"),
             ("DC", ico, f"{round(c['temperature_2m'])}°", t,
              f"Max {round(g['temperature_2m_max'][0])}° · Min {round(g['temperature_2m_min'][0])}° · Percepita {round(c['apparent_temperature'])}°", ""),
             ("DS", "Prossime ore")]
        adesso = c.get("time", "")[:13]
        tempi = h.get("time", [])
        i0 = next((i for i, x in enumerate(tempi) if x[:13] >= adesso), 0)
        for i in range(i0, min(i0 + 24, len(tempi))):
            p = h["precipitation_probability"][i] or 0
            r.append(("DO", "Ora" if i == i0 else tempi[i][11:13], wmo(h["weather_code"][i], h["is_day"][i])[1],
                      f"{round(h['temperature_2m'][i])}°", f"{p}%" if p >= 10 else ""))
        r.append(("DS", "Prossimi 7 giorni"))
        a, b = round(min(g["temperature_2m_min"])), round(max(g["temperature_2m_max"]))
        for i, giorno in enumerate(g["time"]):
            gd = date.fromisoformat(giorno)
            p = g["precipitation_probability_max"][i] or 0
            r.append(("DG", "Oggi" if i == 0 else f"{GIORNI[gd.weekday()]} {gd.day}", wmo(g["weather_code"][i])[1],
                      round(g["temperature_2m_max"][i]), round(g["temperature_2m_min"][i]), f"{p}%" if p >= 10 else "", a, b))
        r.append(("DS", "Dettagli"))
        aqi = d.get("aqi")
        r += [("DK", "thermostat", "Percepita", f"{round(c['apparent_temperature'])}°"),
              ("DK", "humidity_percentage", "Umidità", f"{c['relative_humidity_2m']}%"),
              ("DK", "air", "Vento", f"{round(c['wind_speed_10m'])} km/h"),
              ("DK", "umbrella", "Pioggia", f"{g['precipitation_probability_max'][0] or 0}%"),
              ("DK", "light_mode", "Indice UV", f"{round(g['uv_index_max'][0] or 0)}"),
              ("DK", "wb_twilight", "Alba", ora(g["sunrise"][0])),
              ("DK", "wb_twilight", "Tramonto", ora(g["sunset"][0])),
              ("DK", "eco", "Qualità dell'aria", "–" if aqi is None else f"{round(aqi)} · {'buona' if aqi <= 40 else 'discreta' if aqi <= 60 else 'scarsa'}")]
        return r


# ------------------------------------------------------------------------------------------------ calendario
def _righe_ics(testo):
    """Righe logiche: le continuazioni (spazio o tab a inizio riga) si attaccano alla precedente."""
    out = []
    for l in testo.replace("\r\n", "\n").split("\n"):
        if l[:1] in (" ", "\t") and out:
            out[-1] += l[1:]
        elif l:
            out.append(l)
    return out


def _quando(nome_param, valore, locale):
    """DTSTART;TZID=Europe/Rome:20261224T150000 -> datetime locale; VALUE=DATE -> date (tutto il giorno)."""
    p = dict(x.split("=", 1) for x in nome_param.split(";")[1:] if "=" in x)
    v = valore.strip()
    if len(v) == 8:
        return date(int(v[:4]), int(v[4:6]), int(v[6:8]))
    dt = datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    if v.endswith("Z"):
        return dt.replace(tzinfo=timezone.utc).astimezone(locale)
    if "TZID" in p and ZoneInfo:
        try:
            return dt.replace(tzinfo=ZoneInfo(p["TZID"])).astimezone(locale)
        except Exception:
            pass
    return dt.replace(tzinfo=locale)


def _testo(v):
    return v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def eventi_ics(testo, fonte, da, a, locale):
    """Gli eventi tra da e a (datetime con fuso): (inizio, fine, tutto_il_giorno, titolo, luogo, fonte)."""
    out, ev = [], None
    for l in _righe_ics(testo):
        if l == "BEGIN:VEVENT":
            ev = {}
        elif l == "END:VEVENT" and ev is not None:
            if "DTSTART" in ev:
                i = ev["DTSTART"]
                giorno = not isinstance(i, datetime)
                if giorno:
                    i = datetime(i.year, i.month, i.day, tzinfo=locale)
                f = ev.get("DTEND")
                if f is not None and not isinstance(f, datetime):
                    f = datetime(f.year, f.month, f.day, tzinfo=locale)
                durata = (f - i) if f else timedelta(days=1 if giorno else 0, hours=0 if giorno else 1)
                inizi = [i]
                if "RRULE" in ev and rrulestr:
                    try:
                        inizi = rrulestr(ev["RRULE"], dtstart=i).between(da - durata, a, inc=True)
                    except Exception:
                        pass
                for x in inizi:
                    if x < a and x + durata > da:
                        out.append((x, x + durata, giorno, ev.get("SUMMARY", ""), ev.get("LOCATION", ""), fonte))
            ev = None
        elif ev is not None and ":" in l:
            k, v = l.split(":", 1)
            nome = k.split(";")[0].upper()
            if nome in ("DTSTART", "DTEND"):
                try:
                    ev[nome] = _quando(k, v, locale)
                except ValueError:
                    pass
            elif nome in ("SUMMARY", "LOCATION"):
                ev[nome] = _testo(v)
            elif nome == "RRULE":
                ev[nome] = v
    return out


def fonti_kde():
    """I calendari di KDE (Akonadi, risorse iCal): file locali e indirizzi. [(nome, percorso o url)]"""
    out = []
    for f in sorted(Path.home().glob(".config/akonadi_ical_resource_*rc")):
        nome, p = "", ""
        for l in f.read_text(errors="replace").splitlines():
            if l.startswith("DisplayName="):
                nome = l.split("=", 1)[1]
            elif l.startswith("Path"):
                p = os.path.expandvars(l.split("=", 1)[1])
        if p:
            out.append((nome or Path(p).stem, p))
    return out


def _dav(url, metodo, corpo, utente, password, profondita="0"):
    """Una richiesta CalDAV (PROPFIND, REPORT) con autenticazione di base, su HTTPS: la risposta XML."""
    import base64
    r = urllib.request.Request(url, data=corpo.encode(), method=metodo, headers={
        "Authorization": "Basic " + base64.b64encode(f"{utente}:{password}".encode()).decode(),
        "Depth": profondita, "Content-Type": "application/xml; charset=utf-8", "User-Agent": "casa-deck"})
    with urllib.request.urlopen(r, timeout=15) as x:
        return x.read().decode("utf-8", "replace")


def _href(xml, tag):
    """Il primo <href> dentro <tag> (qualunque prefisso di spazio dei nomi)."""
    m = re.search(r"<[\w:]*" + tag + r"[^>]*>\s*<[\w:]*href[^>]*>([^<]+)<", xml)
    return m[1].strip() if m else ""


def caldav(utente, password, server="https://caldav.icloud.com", da=None, a=None):
    """[(nome del calendario, testo ICS)] da un server CalDAV (iCloud: la password e' una password per le app).
    Solo gli eventi tra da e a (datetime con fuso)."""
    pf = '<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>{}</d:prop></d:propfind>'
    pr = _href(_dav(server + "/", "PROPFIND", pf.format("<d:current-user-principal/>"), utente, password), "current-user-principal")
    casa = _href(_dav(urllib.parse.urljoin(server, pr), "PROPFIND", pf.format("<c:calendar-home-set/>"), utente, password), "calendar-home-set")
    casa = urllib.parse.urljoin(server, casa)
    elenco = _dav(casa, "PROPFIND", pf.format("<d:displayname/><d:resourcetype/>"), utente, password, "1")
    out = []
    z = lambda t: t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    q = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop>'
         '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range start="{}" end="{}"/></c:comp-filter>'
         '</c:comp-filter></c:filter></c:calendar-query>').format(z(da), z(a))
    for r in re.findall(r"<[\w:]*response[^>]*>(.*?)</[\w:]*response>", elenco, re.S):
        if not re.search(r"<[\w:]*calendar[\s/>]", r.split("resourcetype", 1)[-1][:300]):
            continue
        href = re.search(r"<[\w:]*href[^>]*>([^<]+)<", r)
        nome = re.search(r"<[\w:]*displayname[^>]*>([^<]*)<", r)
        if not href:
            continue
        risposta = _dav(urllib.parse.urljoin(casa, href[1].strip()), "REPORT", q, utente, password, "1")
        ics = "\n".join(html.unescape(x) for x in re.findall(r"<[\w:]*calendar-data[^>]*>(.*?)</[\w:]*calendar-data>", risposta, re.S))
        out.append(((nome[1] if nome else "") or "iCloud", ics))
    return out


def eventi_json(ev):
    """Gli eventi in una forma che passa per l'hub (JSON): [inizio, fine, tutto il giorno, titolo, luogo, fonte]."""
    return [[e[0].timestamp(), e[1].timestamp(), e[2], e[3], e[4], e[5]] for e in ev]


def eventi_da_json(l, locale):
    return [(datetime.fromtimestamp(a, locale), datetime.fromtimestamp(b, locale), g, t, lu, f) for a, b, g, t, lu, f in l]


class Calendario:
    def __init__(self):
        self.cache = {}       # sorgente -> (quando, testo)
        self.eventi = []

    def leggi(self, sorgente):
        if not sorgente.startswith(("http://", "https://", "webcal://")):
            return Path(sorgente).read_text(errors="replace") if Path(sorgente).exists() else ""
        t, testo = self.cache.get(sorgente, (0, ""))
        if time.time() - t > 290:
            try:
                req = urllib.request.Request(sorgente.replace("webcal://", "https://", 1), headers=UA)
                with urllib.request.urlopen(req, timeout=10) as r:
                    testo = r.read().decode("utf-8", "replace")
                self.cache[sorgente] = (time.time(), testo)
            except Exception:
                pass          # resta l'ultima copia buona
        return testo

    def aggiorna(self, fonti, altri=()):
        """fonti: [(nome, file o indirizzo ICS)]; altri: eventi gia' letti altrove (l'hub: iCloud, Google), in forma JSON."""
        locale = datetime.now().astimezone().tzinfo
        da = datetime.now(locale).replace(hour=0, minute=0, second=0, microsecond=0)
        a = da + timedelta(days=14)
        ev, visti = [], set()
        tutti = [e for nome, s in fonti for e in eventi_ics(self.leggi(s), nome, da, a, locale)] + eventi_da_json(altri, locale)
        for e in tutti:
            if (e[0], e[3]) not in visti:
                visti.add((e[0], e[3]))
                ev.append(e)
        self.eventi = sorted(ev, key=lambda e: (e[0], not e[2]))

    @staticmethod
    def quando(e, oggi):
        g = e[0].date()
        giorno = "Oggi" if g == oggi else "Domani" if g == oggi + timedelta(days=1) else f"{GIORNI[g.weekday()]} {g.day}"
        return giorno, ("tutto il giorno" if e[2] else e[0].strftime("%H:%M"))

    def riga(self):
        ora_ = datetime.now().astimezone()
        oggi = ora_.date()
        n = sum(1 for e in self.eventi if e[0].date() == oggi)
        pross = next((e for e in self.eventi if e[1] > ora_), None)
        if not pross:
            return ("calendar_month", str(n), "Calendario", "Niente in programma", "f87171")
        g, h = self.quando(pross, oggi)
        return ("calendar_month", str(n), "Calendario", f"{g} {h} · {pross[3]}", "f87171")

    def finestra(self, chiave):
        ora_ = datetime.now().astimezone()
        oggi = ora_.date()
        r = [("DET", chiave, "Calendario", "", "", f"{len(self.eventi)} eventi in 14 giorni", "f87171"), ("DT", "Prossimi")]
        giorno_prima = None
        for e in [e for e in self.eventi if e[1] > ora_][:60]:
            g, h = self.quando(e, oggi)
            if g != giorno_prima:
                r.append(("DS", g))
                giorno_prima = g
            r.append(("DR", h, f"{e[3]} · {e[5]}" if e[5] else e[3]))
        if giorno_prima is None:
            r.append(("DN", "Niente in programma nei prossimi 14 giorni"))
        return r


# ------------------------------------------------------------------------------------------------ messaggi
class Messaggi:
    """Ascolta il bus di sessione con dbus-monitor (come utente): i Notify delle app di messaggi e i contatori
    com.canonical.Unity.LauncherEntry. Su Windows le notifiche le legge win.ascolta_messaggi."""

    def __init__(self, app, file=None):
        self.app = app        # {"telegram": {"nome": "Telegram", "cerca": ["telegram"]}, ...}
        self.file = file      # gli ultimi messaggi sopravvivono ai riavvii (solo per l'utente: 600)
        self.non_letti = {}   # id -> numero
        self.ultimi = {}      # id -> [(ora, chi, testo)]
        try:
            self.ultimi = {k: [tuple(x) for x in v] for k, v in json.loads(Path(file).read_text()).items()} if file else {}
        except (OSError, ValueError):
            pass
        self.visti = set()
        self.blocco = threading.Lock()
        if sys.platform.startswith("linux"):
            threading.Thread(target=self.ascolta, daemon=True).start()
        elif sys.platform == "win32":
            import win
            threading.Thread(target=win.ascolta_messaggi, args=(self,), daemon=True).start()

    def quale(self, nome):
        n = nome.lower()
        return next((k for k, a in self.app.items() if any(c in n for c in a["cerca"])), None)

    def ascolta(self):
        filtri = ["type='method_call',interface='org.freedesktop.Notifications',member='Notify'",
                  "type='signal',interface='com.canonical.Unity.LauncherEntry',member='Update'"]
        while True:
            try:
                p = subprocess.Popen(["dbus-monitor", "--session", *filtri], stdout=subprocess.PIPE, text=True, errors="replace")
                blocco = []
                for l in p.stdout:
                    if l.startswith(("method call", "signal")):
                        self.leggi(blocco)
                        blocco = [l]
                    elif blocco:
                        blocco.append(l)
            except FileNotFoundError:
                return        # niente dbus-monitor: niente messaggi
            except Exception:
                pass
            time.sleep(10)

    def leggi(self, b):
        if not b:
            return
        testa, corpo = b[0], "".join(b[1:])
        stringhe = re.findall(r'string "((?:[^"\\]|\\.)*)"', corpo, re.S)
        if "member=Notify" in testa and len(stringhe) >= 4:
            k = self.quale(stringhe[0])
            if k and stringhe[2]:
                self.arrivato(k, time.time(), stringhe[2], stringhe[3])
        elif "member=Update" in testa and stringhe:
            k = self.quale(stringhe[0])
            m = re.search(r'string "count"\s+variant\s+\w+ (\d+)', corpo)
            vis = re.search(r'string "count-visible"\s+variant\s+boolean (\w+)', corpo)
            if k and (m or vis):
                with self.blocco:
                    self.visti.add(k)
                    if m:
                        self.non_letti[k] = int(m.group(1))
                    if vis and vis.group(1) == "false":
                        self.non_letti[k] = 0

    def arrivato(self, k, quando, chi, testo):
        m = (quando, chi[:60], " ".join(testo.split())[:120])
        with self.blocco:
            self.visti.add(k)
            l = self.ultimi.setdefault(k, [])
            if m not in l:                    # Windows rida' le notifiche ancora nel centro dopo un riavvio di deckd
                l.insert(0, m)
                del l[8:]
                self.salva()

    def salva(self):
        if not self.file:
            return
        try:
            t = Path(str(self.file) + ".tmp")
            t.write_text(json.dumps(self.ultimi, ensure_ascii=False))
            os.chmod(t, 0o600)
            os.replace(t, self.file)
        except OSError:
            pass

    def ids(self, presenti):
        """Le app viste sul bus o installate (presenti: nomi e id delle app del PC)."""
        p = " ".join(presenti).lower()
        return [k for k, a in self.app.items() if k in self.visti or any(c in p for c in a["cerca"])]

    def riga(self, k):
        with self.blocco:
            n, u = self.non_letti.get(k, 0), (self.ultimi.get(k) or [None])[0]
        sub = f"{u[1]}: {u[2]}" if u else ("da leggere" if n else "nessun messaggio")
        return ("chat", str(n) if n else "", self.app[k]["nome"], sub, self.app[k].get("colore", "60a5fa"))

    def finestra(self, chiave, k):
        with self.blocco:
            n, l = self.non_letti.get(k, 0), list(self.ultimi.get(k, []))
        r = [("DET", chiave, self.app[k]["nome"], "", "", f"{n} da leggere" if n else "Tutto letto", self.app[k].get("colore", "60a5fa")),
             ("DT", "Ultimi messaggi")]
        for t, chi, testo in l:
            r.append(("DR", f"{time.strftime('%H:%M', time.localtime(t))} · {chi}", testo))
        if not l:
            r.append(("DN", f"{n} da leggere: il testo arriva con le prossime notifiche" if n else "Nessun messaggio"))
        return r


# ------------------------------------------------------------------------------------------------ prova
if __name__ == "__main__":
    loc = timezone(timedelta(hours=1))
    ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261224T140000Z\r\nDTEND:20261224T160000Z\r\nSUMMARY:Gara\\, F1\r\n"
           " finale\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261225\r\nSUMMARY:Natale\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    e = eventi_ics(ics, "F1", datetime(2026, 12, 24, tzinfo=loc), datetime(2026, 12, 31, tzinfo=loc), loc)
    assert [(x[0].hour, x[2], x[3]) for x in e] == [(15, False, "Gara, F1finale"), (0, True, "Natale")], e
    m = Messaggi({"telegram": {"nome": "Telegram", "cerca": ["telegram"]}})
    m.leggi(["method call time=1 sender=:1.5 -> destination=org.freedesktop.Notifications member=Notify\n",
             '   string "Telegram Desktop"\n', "   uint32 0\n", '   string ""\n', '   string "Mario"\n', '   string "ci sei?"\n'])
    m.leggi(["signal time=1 sender=:1.9 -> destination=(null) interface=com.canonical.Unity.LauncherEntry; member=Update\n",
             '   string "application://org.telegram.desktop.desktop"\n', '   array [\n      dict entry(\n         string "count"\n'
             '         variant             int64 3\n      )\n   ]\n'])
    assert m.riga("telegram")[1:4] == ("3", "Telegram", "Mario: ci sei?"), m.riga("telegram")
    assert _href('<d:multistatus xmlns:d="DAV:"><d:current-user-principal><d:href>/123/principal/</d:href>', "current-user-principal") == "/123/principal/"
    assert eventi_da_json(eventi_json(e), loc)[0][3] == "Gara, F1finale"
    print("widget: ok")
