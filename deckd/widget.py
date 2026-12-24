"""Home widgets: weather (Open-Meteo, no key), calendar (ICS files: KDE's and those in the configuration, GNOME's)
and messages (Telegram, WhatsApp/ZapZap: unread and latest from the notifications).

Each widget gives the box an X row (id, icon, value, name, below, color) and a detail window "wid:<id>".
Linux and Windows, all as the user; the data stays in memory."""
import html
import json
import os
import re
import zlib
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
except ImportError:          # Python without tzdata (Windows): times with a time zone become local
    ZoneInfo = None
try:
    from dateutil.rrule import rrulestr
except ImportError:          # without dateutil repeating events count only the first time
    rrulestr = None

UA = {"User-Agent": "casa-deck"}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
# Open-Meteo WMO codes: text and icon (Material Symbols, deck/genfont.py)
WMO = [((0,), "Clear", "sunny"), ((1, 2), "Partly cloudy", "partly_cloudy_day"), ((3,), "Cloudy", "cloud"),
       ((45, 48), "Fog", "foggy"), ((51, 53, 55, 56, 57), "Drizzle", "rainy"), ((61, 63, 65, 66, 67, 80, 81, 82), "Rain", "rainy"),
       ((71, 73, 75, 77, 85, 86), "Snow", "weather_snowy"), ((95, 96, 99), "Thunderstorm", "thunderstorm")]


def _json(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.load(r)


def wmo(c, day=True):
    for codes, t, ico in WMO:
        if c in codes:
            return t, ("clear_night" if ico == "sunny" and not day else ico)
    return "", "cloud"


def now(s):
    return s[11:16] if s and len(s) >= 16 else ""


# ------------------------------------------------------------------------------------------------ weather
class Weather:
    def __init__(self):
        self.places = {}      # name -> (lat, lon, shown name)
        self.data = {}        # name -> Open-Meteo reply (+ "aqi")

    def update(self, names):
        for n in names:
            if n not in self.places:
                q = urllib.parse.urlencode({"name": n, "count": 1, "language": "it"})
                r = (_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results") or [None])[0]
                if not r:
                    continue
                self.places[n] = (r["latitude"], r["longitude"], r.get("name", n))
            lat, lon, _ = self.places[n]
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
            self.data[n] = d
        for n in list(self.data):
            if n not in names:
                del self.data[n]

    def ids(self):
        return {f"weather-{i}": n for i, n in enumerate(self.data)}

    def row(self, n):
        d = self.data[n]
        c, g = d["current"], d["daily"]
        t, ico = wmo(c["weather_code"], c.get("is_day", 1))
        return (ico, f"{round(c['temperature_2m'])}°", self.places[n][2],
                f"{t} · {round(g['temperature_2m_max'][0])}° / {round(g['temperature_2m_min'][0])}°", "fbbf24")

    def window(self, key, n):
        """Like Google's weather: now, the next hours, the 7 days with the bar, the details (DC, DO, DG, DK entries)."""
        d = self.data[n]
        c, g, h = d["current"], d["daily"], d.get("hourly", {})
        t, ico = wmo(c["weather_code"], c.get("is_day", 1))
        r = [("DET", key, self.places[n][2], "", "", f"Updated at {now(c.get('time', ''))}", "94a3b8"),
             ("DC", ico, f"{round(c['temperature_2m'])}°", t,
              f"Max {round(g['temperature_2m_max'][0])}° · Min {round(g['temperature_2m_min'][0])}° · Feels like {round(c['apparent_temperature'])}°", ""),
             ("DS", "Next hours")]
        current_time = c.get("time", "")[:13]
        times = h.get("time", [])
        i0 = next((i for i, x in enumerate(times) if x[:13] >= current_time), 0)
        for i in range(i0, min(i0 + 24, len(times))):
            p = h["precipitation_probability"][i] or 0
            r.append(("DO", "Now" if i == i0 else times[i][11:13], wmo(h["weather_code"][i], h["is_day"][i])[1],
                      f"{round(h['temperature_2m'][i])}°", f"{p}%" if p >= 10 else ""))
        r.append(("DS", "Next 7 days"))
        a, b = round(min(g["temperature_2m_min"])), round(max(g["temperature_2m_max"]))
        for i, day in enumerate(g["time"]):
            gd = date.fromisoformat(day)
            p = g["precipitation_probability_max"][i] or 0
            r.append(("DG", "Today" if i == 0 else f"{DAYS[gd.weekday()]} {gd.day}", wmo(g["weather_code"][i])[1],
                      round(g["temperature_2m_max"][i]), round(g["temperature_2m_min"][i]), f"{p}%" if p >= 10 else "", a, b))
        r.append(("DS", "Dettagli"))
        aqi = d.get("aqi")
        r += [("DK", "thermostat", "Feels like", f"{round(c['apparent_temperature'])}°"),
              ("DK", "humidity_percentage", "Humidity", f"{c['relative_humidity_2m']}%"),
              ("DK", "air", "Wind", f"{round(c['wind_speed_10m'])} km/h"),
              ("DK", "umbrella", "Rain", f"{g['precipitation_probability_max'][0] or 0}%"),
              ("DK", "light_mode", "Indice UV", f"{round(g['uv_index_max'][0] or 0)}"),
              ("DK", "wb_twilight", "Sunrise", now(g["sunrise"][0])),
              ("DK", "wb_twilight", "Sunset", now(g["sunset"][0])),
              ("DK", "eco", "Air quality", "–" if aqi is None else f"{round(aqi)} · {'good' if aqi <= 40 else 'fair' if aqi <= 60 else 'poor'}")]
        return r


# ------------------------------------------------------------------------------------------------ calendar
def _rows_ics(text):
    """Logical lines: continuations (space or tab at the start of a line) are joined to the previous one."""
    out = []
    for l in text.replace("\r\n", "\n").split("\n"):
        if l[:1] in (" ", "\t") and out:
            out[-1] += l[1:]
        elif l:
            out.append(l)
    return out


def _when(name_param, value, locale):
    """DTSTART;TZID=Europe/Rome:20261224T150000 -> local datetime; VALUE=DATE -> date (all day)."""
    p = dict(x.split("=", 1) for x in name_param.split(";")[1:] if "=" in x)
    v = value.strip()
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


def _text(v):
    return v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def events_ics(text, source, since, a, locale):
    """The events between since and until (datetimes with a time zone): (start, end, all_day, title, place, source)."""
    out, ev = [], None
    for l in _rows_ics(text):
        if l == "BEGIN:VEVENT":
            ev = {}
        elif l == "END:VEVENT" and ev is not None:
            if "DTSTART" in ev:
                i = ev["DTSTART"]
                day = not isinstance(i, datetime)
                if day:
                    i = datetime(i.year, i.month, i.day, tzinfo=locale)
                f = ev.get("DTEND")
                if f is not None and not isinstance(f, datetime):
                    f = datetime(f.year, f.month, f.day, tzinfo=locale)
                duration = (f - i) if f else timedelta(days=1 if day else 0, hours=0 if day else 1)
                starts = [i]
                skip = {x if isinstance(x, datetime) else datetime(x.year, x.month, x.day, tzinfo=locale) for x in ev.get("EXDATE", [])}
                if "RRULE" in ev and rrulestr:
                    try:
                        starts = rrulestr(ev["RRULE"], dtstart=i).between(since - duration, a, inc=True)
                    except Exception:
                        pass
                for x in starts:
                    if x < a and x + duration > since and x not in skip:
                        out.append((x, x + duration, day, ev.get("SUMMARY", ""), ev.get("LOCATION", ""), source))
            ev = None
        elif ev is not None and ":" in l:
            k, v = l.split(":", 1)
            name = k.split(";")[0].upper()
            if name in ("DTSTART", "DTEND"):
                try:
                    ev[name] = _when(k, v, locale)
                except ValueError:
                    pass
            elif name in ("SUMMARY", "LOCATION"):
                ev[name] = _text(v)
            elif name == "RRULE":
                ev[name] = v
            elif name == "EXDATE":
                for x in v.split(","):
                    try:
                        ev.setdefault("EXDATE", []).append(_when(k, x, locale))
                    except ValueError:
                        pass
    return out


def sources_kde():
    """KDE's calendars (Akonadi, iCal resources): local files and addresses. [(name, path or url)]"""
    out = []
    for f in sorted(Path.home().glob(".config/akonadi_ical_resource_*rc")):
        name, p = "", ""
        for l in f.read_text(errors="replace").splitlines():
            if l.startswith("DisplayName="):
                name = l.split("=", 1)[1]
            elif l.startswith("Path"):
                p = os.path.expandvars(l.split("=", 1)[1])
        if p:
            out.append((name or Path(p).stem, p))
    return out


# GNOME's calendars (evolution-data-server): GNOME Online Accounts (iCloud, Google), holidays, birthdays
def evolution_calendars(skip=()):
    """[{uid, name, color, url, ics}] for each enabled calendar that GNOME shows and that has events. url has no user
    name (host and path only). Slow (about 30 s with 11 calendars): call it off the event loop."""
    import gi
    gi.require_version("ECal", "2.0")
    gi.require_version("EDataServer", "1.2")
    from gi.repository import ECal, EDataServer
    out = []
    for s in EDataServer.SourceRegistry.new_sync(None).list_sources(EDataServer.SOURCE_EXTENSION_CALENDAR):
        ext = s.get_extension(EDataServer.SOURCE_EXTENSION_CALENDAR)
        if not s.get_enabled() or not ext.get_selected() or s.get_display_name() in skip:
            continue
        try:
            c = ECal.Client.connect_sync(s, ECal.ClientSourceType.EVENTS, 15, None)
            comps = c.get_object_list_as_comps_sync("#t", None)[1]
        except Exception:
            continue                       # an account offline: the others still count
        if not comps:
            continue
        body = [x.get_as_string() for x in comps]
        zones = []
        for z in sorted(set(re.findall(r"TZID=([^:;\r\n]+)", "".join(body)))):
            try:
                zones.append(c.get_timezone_sync(z, None)[1].get_component().as_ical_string())
            except Exception:
                pass
        url = ""
        if s.has_extension(EDataServer.SOURCE_EXTENSION_WEBDAV_BACKEND):
            u = s.get_extension(EDataServer.SOURCE_EXTENSION_WEBDAV_BACKEND).dup_uri()
            url = f"{u.get_host()}{u.get_path()}" if u else ""
        out.append({"uid": s.get_uid(), "name": s.get_display_name(), "color": ext.get_color() or "", "url": url,
                    "ics": "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//casa-deck//EN\r\n" + "".join(zones) + "".join(body) + "END:VCALENDAR\r\n"})
    return out


def _bus(*a):
    r = subprocess.run(["busctl", "--user", "--json=short", "call", *a], capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise OSError(r.stderr.strip())
    return json.loads(r.stdout or "{}").get("data", [None])[0] if r.stdout.strip() else None


class KdeMirror:
    """GNOME's calendars in KDE too (Merkuro, Plasma's calendar): one read-only Akonadi iCal resource per calendar, on a
    file deckd rewrites when the calendar changes. Each resource is created once: if it is removed in KDE, it stays removed."""

    def __init__(self, folder):
        self.dir, self.state_file = Path(folder), Path(folder) / "kde.json"
        try:
            self.state = json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            self.state = {}                # calendar uid -> Akonadi resource id

    @staticmethod
    def _norm(u):
        return re.sub(r"^\w+://", "", u).lower().rstrip("/")

    def update(self, cals):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.dir.chmod(0o700)
        in_kde = {self._norm(p) for _, p in sources_kde() if not p.startswith(str(self.dir))}
        for c in cals:
            if c["uid"] not in self.state and c["url"] and self._norm(c["url"]) in in_kde:
                continue                   # KDE reads it on its own already (F1, WRC, WEC)
            f = self.dir / f"{c['uid']}.ics"
            if not f.exists() or f.read_text(errors="replace") != c["ics"]:
                t = f.with_suffix(".tmp")
                t.write_text(c["ics"])
                t.chmod(0o600)
                t.replace(f)
            if c["uid"] not in self.state:
                self.state[c["uid"]] = self._create(c["name"], f)
                self.state_file.write_text(json.dumps(self.state))
                self.state_file.chmod(0o600)

    @staticmethod
    def _create(name, path):
        ag = _bus("org.freedesktop.Akonadi.Control", "/AgentManager", "org.freedesktop.Akonadi.AgentManager", "createAgentInstance", "s", "akonadi_ical_resource")
        svc, st = f"org.freedesktop.Akonadi.Resource.{ag}", "org.kde.Akonadi.ICal.Settings"
        for _ in range(40):                # the new resource takes a moment to appear on the bus
            try:
                _bus(svc, "/Settings", st, "setPath", "s", str(path))
                break
            except OSError:
                time.sleep(0.25)
        for m, sig, v in (("setDisplayName", "s", name), ("setReadOnly", "b", "true"), ("setMonitorFile", "b", "true")):
            _bus(svc, "/Settings", st, m, sig, v)
        _bus(svc, "/Settings", st, "save")
        _bus(f"org.freedesktop.Akonadi.Agent.{ag}", "/", "org.freedesktop.Akonadi.Agent.Control", "reconfigure")
        _bus("org.freedesktop.Akonadi.Control", "/AgentManager", "org.freedesktop.Akonadi.AgentManager", "setAgentInstanceName", "ss", ag, name)
        _bus(svc, "/", "org.freedesktop.Akonadi.Resource", "synchronize")     # otherwise it stays empty until the next login
        return ag


def _dav(url, method, body, user, password, depth="0"):
    """A CalDAV request (PROPFIND, REPORT) with basic authentication, over HTTPS: the XML reply."""
    import base64
    r = urllib.request.Request(url, data=body.encode(), method=method, headers={
        "Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode(),
        "Depth": depth, "Content-Type": "application/xml; charset=utf-8", "User-Agent": "casa-deck"})
    with urllib.request.urlopen(r, timeout=15) as x:
        return x.read().decode("utf-8", "replace")


def _href(xml, tag):
    """The first <href> inside <tag> (any namespace prefix)."""
    m = re.search(r"<[\w:]*" + tag + r"[^>]*>\s*<[\w:]*href[^>]*>([^<]+)<", xml)
    return m[1].strip() if m else ""


def caldav(user, password, server="https://caldav.icloud.com", since=None, a=None):
    """[(calendar name, ICS text)] from a CalDAV server (iCloud: the password is an app-specific password).
    Only the events between since and until (datetimes with a time zone)."""
    pf = '<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>{}</d:prop></d:propfind>'
    pr = _href(_dav(server + "/", "PROPFIND", pf.format("<d:current-user-principal/>"), user, password), "current-user-principal")
    home = _href(_dav(urllib.parse.urljoin(server, pr), "PROPFIND", pf.format("<c:calendar-home-set/>"), user, password), "calendar-home-set")
    home = urllib.parse.urljoin(server, home)
    listing = _dav(home, "PROPFIND", pf.format("<d:displayname/><d:resourcetype/>"), user, password, "1")
    out = []
    z = lambda t: t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    q = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop>'
         '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range start="{}" end="{}"/></c:comp-filter>'
         '</c:comp-filter></c:filter></c:calendar-query>').format(z(since), z(a))
    for r in re.findall(r"<[\w:]*response[^>]*>(.*?)</[\w:]*response>", listing, re.S):
        if not re.search(r"<[\w:]*calendar[\s/>]", r.split("resourcetype", 1)[-1][:300]):
            continue
        href = re.search(r"<[\w:]*href[^>]*>([^<]+)<", r)
        name = re.search(r"<[\w:]*displayname[^>]*>([^<]*)<", r)
        if not href:
            continue
        reply = _dav(urllib.parse.urljoin(home, href[1].strip()), "REPORT", q, user, password, "1")
        ics = "\n".join(html.unescape(x) for x in re.findall(r"<[\w:]*calendar-data[^>]*>(.*?)</[\w:]*calendar-data>", reply, re.S))
        out.append(((name[1] if name else "") or "iCloud", ics))
    return out


def events_json(ev):
    """Events in a form that goes through the hub (JSON): [start, end, all day, title, place, source]."""
    return [[e[0].timestamp(), e[1].timestamp(), e[2], e[3], e[4], e[5]] for e in ev]


def events_since_json(l, locale):
    return [(datetime.fromtimestamp(a, locale), datetime.fromtimestamp(b, locale), g, t, lu, f) for a, b, g, t, lu, f in l]


PALETTE = ("60a5fa", "34d399", "f472b6", "fbbf24", "a78bfa", "f87171", "22d3ee", "fb923c")


class Calendar:
    def __init__(self):
        self.cache = {}       # source -> (when, text)
        self.own = []
        self.events = []
        self.colors = {}      # calendar name -> RRGGBB (Evolution's); the others get one from the palette

    def colour(self, name):
        c = self.colors.get(name, "")
        m = re.fullmatch(r"rgba?\((\d+),\s*(\d+),\s*(\d+).*\)", c)        # Evolution gives "#rrggbb" or "rgb(r,g,b)"
        if m:
            return "%02x%02x%02x" % tuple(int(x) for x in m.groups())
        return c.lstrip("#")[:6] if re.fullmatch(r"#?[0-9a-fA-F]{6}", c) else PALETTE[zlib.crc32(name.encode()) % len(PALETTE)]

    def read(self, origin):
        if origin.startswith("BEGIN:VCALENDAR"):      # already the text (evolution_calendars)
            return origin
        if not origin.startswith(("http://", "https://", "webcal://")):
            return Path(origin).read_text(errors="replace") if Path(origin).exists() else ""
        t, text = self.cache.get(origin, (0, ""))
        if time.time() - t > 290:
            try:
                req = urllib.request.Request(origin.replace("webcal://", "https://", 1), headers=UA)
                with urllib.request.urlopen(req, timeout=10) as r:
                    text = r.read().decode("utf-8", "replace")
                self.cache[origin] = (time.time(), text)
            except Exception:
                pass          # the last good copy stays
        return text

    @staticmethod
    def span(locale):
        """From the first day of the previous month to a year ahead: enough for the month view."""
        today = datetime.now(locale).replace(hour=0, minute=0, second=0, microsecond=0)
        since = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        return since, since + timedelta(days=430)

    def update(self, sources, others=()):
        """sources: [(name, ICS file or address)]; others: events already read elsewhere (the hub: iCloud, Google, the
        other PCs), as JSON. self.own: only this computer's, to publish."""
        locale = datetime.now().astimezone().tzinfo
        since, a = self.span(locale)
        def unique(l):
            out, seen = [], set()
            for e in l:
                if (e[0], e[3]) not in seen:
                    seen.add((e[0], e[3]))
                    out.append(e)
            return sorted(out, key=lambda e: (e[0], not e[2]))
        self.own = unique([e for name, s in sources for e in events_ics(self.read(s), name, since, a, locale)])
        self.events = unique(self.own + events_since_json(others, locale))

    @staticmethod
    def when(e, today):
        g = e[0].date()
        day = "Today" if g == today else "Tomorrow" if g == today + timedelta(days=1) else f"{DAYS[g.weekday()]} {g.day}"
        return day, ("all day" if e[2] else e[0].strftime("%H:%M"))

    def row(self):
        now_ = datetime.now().astimezone()
        today = now_.date()
        n = sum(1 for e in self.events if e[0].date() == today)
        upcoming = next((e for e in self.events if e[1] > now_), None)
        if not upcoming:
            return ("calendar_month", str(n), "Calendar", "Nothing planned", "f87171")
        g, h = self.when(upcoming, today)
        return ("calendar_month", str(n), "Calendar", f"{g} · {upcoming[3]}" if upcoming[2] else f"{g} {h} · {upcoming[3]}", "f87171")

    def window(self, key, view=None):
        """The month (DY grid, days with events marked), the chosen day's events, then the next ones.
        view: (year, month, day) chosen on the box; None = today."""
        import calendar
        now_ = datetime.now().astimezone()
        today = now_.date()
        y, m, d = view or (today.year, today.month, today.day)
        first, nd = calendar.monthrange(y, m)
        counts, per_day = [0] * nd, [[] for _ in range(nd)]
        for e in self.events:
            g, end = e[0].date(), (e[1] - timedelta(seconds=1)).date()
            while g <= end:
                if g.year == y and g.month == m:
                    counts[g.day - 1] += 1
                    per_day[g.day - 1].append(e)
                g += timedelta(days=1)
                if g.year * 12 + g.month > y * 12 + m:
                    break
        # in each day's box, like a desktop calendar: all-day first, then by time; at most 3 (the box shows +N)
        cut = lambda s: re.sub(r"[|~]", " ", s)[:28]
        chips = "~".join(f"{i + 1}|{int(e[2])}|{'' if e[2] else e[0].strftime('%H:%M')}|{self.colour(e[5] or '')}|{cut(e[3])}"
                         for i, l in enumerate(per_day) for e in sorted(l, key=lambda e: (not e[2], e[0]))[:3])
        soon = sum(1 for e in self.events if now_ < e[1] and e[0].date() <= today + timedelta(days=14))
        r = [("DET", key, "Calendar", "", "", f"{soon} events in the next 14 days", "f87171"),
             ("DY", y, m, first, nd, ",".join(map(str, counts)), today.day if (today.year, today.month) == (y, m) else 0, d if d <= nd else 0, chips)]
        chosen = date(y, m, min(d, nd))
        day = [e for e in self.events if e[0].date() <= chosen <= (e[1] - timedelta(seconds=1)).date()]
        r.append(("DS", "Today" if chosen == today else "Tomorrow" if chosen == today + timedelta(days=1) else f"{DAYS[chosen.weekday()]} {chosen.day}"))
        r += [("DR", "all day" if e[2] else e[0].strftime("%H:%M"), f"{e[3]} · {e[5]}" if e[5] else e[3]) for e in day] or [("DN", "Nothing planned")]
        nxt = [e for e in self.events if e[1] > now_ and e[0].date() > chosen][:8]
        if nxt:
            r.append(("DS", "Coming up"))
            for e in nxt:
                g, h = self.when(e, today)
                r.append(("DR", f"{g} {h}" if not e[2] else g, f"{e[3]} · {e[5]}" if e[5] else e[3]))
        return r


# ------------------------------------------------------------------------------------------------ messages
class Messages:
    """Listens to the session bus with dbus-monitor (as the user): the Notify of messaging apps and the
    com.canonical.Unity.LauncherEntry counters. On Windows win.listen_messages reads the notifications."""

    def __init__(self, app, file=None):
        self.app = app        # {"telegram": {"name": "Telegram", "search": ["telegram"]}, ...}
        self.file = file      # the last messages survive restarts (user only: 600)
        self.not_read = {}   # id -> number
        self.last = {}      # id -> [(time, who, text)]
        try:
            self.last = {k: [tuple(x) for x in v] for k, v in json.loads(Path(file).read_text()).items()} if file else {}
        except (OSError, ValueError):
            pass
        self.seen = set()
        self.lock = threading.Lock()
        if sys.platform.startswith("linux"):
            threading.Thread(target=self.listen, daemon=True).start()
        elif sys.platform == "win32":
            import win
            threading.Thread(target=win.listen_messages, args=(self,), daemon=True).start()

    def which(self, name):
        n = name.lower()
        return next((k for k, a in self.app.items() if any(c in n for c in a["search"])), None)

    def listen(self):
        filters = ["type='method_call',interface='org.freedesktop.Notifications',member='Notify'",
                  "type='signal',interface='com.canonical.Unity.LauncherEntry',member='Update'"]
        while True:
            try:
                p = subprocess.Popen(["dbus-monitor", "--session", *filters], stdout=subprocess.PIPE, text=True, errors="replace")
                lock = []
                for l in p.stdout:
                    if l.startswith(("method call", "signal")):
                        self.read(lock)
                        lock = [l]
                    elif lock:
                        lock.append(l)
            except FileNotFoundError:
                return        # no dbus-monitor: no messages
            except Exception:
                pass
            time.sleep(10)

    def read(self, b):
        if not b:
            return
        head, body = b[0], "".join(b[1:])
        strings = re.findall(r'string "((?:[^"\\]|\\.)*)"', body, re.S)
        if "member=Notify" in head and len(strings) >= 4:
            k = self.which(strings[0])
            if k and strings[2]:
                self.arrived(k, time.time(), strings[2], strings[3])
        elif "member=Update" in head and strings:
            k = self.which(strings[0])
            m = re.search(r'string "count"\s+variant\s+\w+ (\d+)', body)
            vis = re.search(r'string "count-visible"\s+variant\s+boolean (\w+)', body)
            if k and (m or vis):
                with self.lock:
                    self.seen.add(k)
                    if m:
                        self.not_read[k] = int(m.group(1))
                    if vis and vis.group(1) == "false":
                        self.not_read[k] = 0

    def arrived(self, k, when, chi, text):
        m = (when, chi[:60], " ".join(text.split())[:120])
        with self.lock:
            self.seen.add(k)
            l = self.last.setdefault(k, [])
            if m not in l:                    # Windows gives back the notifications still in the center after a deckd restart
                l.insert(0, m)
                del l[8:]
                self.save()

    def save(self):
        if not self.file:
            return
        try:
            t = Path(str(self.file) + ".tmp")
            t.write_text(json.dumps(self.last, ensure_ascii=False))
            os.chmod(t, 0o600)
            os.replace(t, self.file)
        except OSError:
            pass

    def ids(self, present):
        """The apps seen on the bus or installed (present: names and ids of the PC's apps)."""
        p = " ".join(present).lower()
        return [k for k, a in self.app.items() if k in self.seen or any(c in p for c in a["search"])]

    def row(self, k):
        with self.lock:
            n, u = self.not_read.get(k, 0), (self.last.get(k) or [None])[0]
        sub = f"{u[1]}: {u[2]}" if u else ("unread" if n else "no messages")
        return ("chat", str(n) if n else "", self.app[k]["name"], sub, self.app[k].get("color", "60a5fa"))

    def window(self, key, k):
        with self.lock:
            n, l = self.not_read.get(k, 0), list(self.last.get(k, []))
        r = [("DET", key, self.app[k]["name"], "", "", f"{n} unread" if n else "All read", self.app[k].get("color", "60a5fa")),
             ("DT", "Latest messages")]
        for t, chi, text in l:
            r.append(("DR", f"{time.strftime('%H:%M', time.localtime(t))} · {chi}", text))
        if not l:
            r.append(("DN", f"{n} unread: the text arrives with the next notifications" if n else "No messages"))
        return r


# ------------------------------------------------------------------------------------------------ test
if __name__ == "__main__":
    loc = timezone(timedelta(hours=1))
    ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261224T140000Z\r\nDTEND:20261224T160000Z\r\nSUMMARY:Race\\, F1\r\n"
           " final\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261225\r\nSUMMARY:Christmas\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    e = events_ics(ics, "F1", datetime(2026, 12, 24, tzinfo=loc), datetime(2026, 12, 31, tzinfo=loc), loc)
    assert [(x[0].hour, x[2], x[3]) for x in e] == [(15, False, "Race, F1final"), (0, True, "Christmas")], e
    m = Messages({"telegram": {"name": "Telegram", "search": ["telegram"]}})
    m.read(["method call time=1 sender=:1.5 -> destination=org.freedesktop.Notifications member=Notify\n",
             '   string "Telegram Desktop"\n', "   uint32 0\n", '   string ""\n', '   string "Mario"\n', '   string "you there?"\n'])
    m.read(["signal time=1 sender=:1.9 -> destination=(null) interface=com.canonical.Unity.LauncherEntry; member=Update\n",
             '   string "application://org.telegram.desktop.desktop"\n', '   array [\n      dict entry(\n         string "count"\n'
             '         variant             int64 3\n      )\n   ]\n'])
    assert m.row("telegram")[1:4] == ("3", "Telegram", "Mario: you there?"), m.row("telegram")
    assert _href('<d:multistatus xmlns:d="DAV:"><d:current-user-principal><d:href>/123/principal/</d:href>', "current-user-principal") == "/123/principal/"
    assert events_since_json(events_json(e), loc)[0][3] == "Race, F1final"
    print("widget: ok")
