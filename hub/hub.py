#!/usr/bin/env python3
"""casa-hub: the meeting point of the home computers. 8771 = computers (JSON lines over TLS), 8770 = configuration page."""
import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shlex
import ssl
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent
CODE = Path(os.environ.get("HOME_CODE", HERE.parent / "deckd"))
sys.path.insert(0, str(CODE))
import link as col  # noqa: E402
import migrate  # noqa: E402
import ai  # noqa: E402
import steam  # noqa: E402
import widget  # noqa: E402
from home import Home, log  # noqa: E402

DATA = Path(os.environ.get("HOME_DATA", "/data"))
BASE = {"server": {"name": "Server", "ip": "", "nodo": "pve", "proxmenux_port": 8008, "token": "", "alerts": {}},
        "homebridge": {"url": "", "user": "", "password": ""},
        "jobs": "", "steam": {"key": ""}, "devices": {}, "wifi": [], "password": "",
        "calendars": {"icloud_user": "", "icloud_password": "", "link": ""},   # Apple app-specific password, Google's private iCal link
        "weather": ["Rossano", "Roma"]}
PERMISSIONS = {"server": "Start and stop VMs and containers", "lights": "Control the lights", "others": "Command the other computers",
            "controllable": "Be commanded by the others", "admin": "Open the hub's configuration"}


def write(p, text, mode=0o600):
    t = p.with_suffix(".tmp")
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    t.replace(p)


def scrypt(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)).decode()


def check_pw(pw, h):
    return bool(h) and hmac.compare_digest(scrypt(pw, base64.b64decode(h.split("$")[0])), h)


class Hub(Home):
    def __init__(self):
        DATA.mkdir(parents=True, exist_ok=True)
        f = DATA / "home.json"
        if migrate.file(f, DATA / "casa.json"):         # the hub's data from before the English rename
            log("configuration moved to English keys (casa.json.pre-en kept)")
        if (DATA / "sfondo.jpg").exists() and not (DATA / "background.jpg").exists():
            (DATA / "sfondo.jpg").rename(DATA / "background.jpg")
        self.c = json.loads(f.read_text()) if f.exists() else {}
        for k, v in BASE.items():
            self.c.setdefault(k, json.loads(json.dumps(v)))
        self.s, self.ca = {}, DATA / "pve-ca.pem"
        self.home_new()
        self.alive = {}                 # id -> {w, state, since}
        self.ai_rows = {}             # id -> AI usage rows sent by that PC
        self.jobs = {"ok": 0}
        self.friends, self.friends_msg = {}, ""
        self.expected, self.n = {}, 0
        self.sessions, self.tickets, self.errors_pw = {}, {}, []
        self.distros, self.tasks = {}, set()
        self.last = ""
        self.certificate()

    # -------------------------------------------------------------- configurazione
    def save(self):
        write(DATA / "home.json", json.dumps(self.c, indent=1, ensure_ascii=False))

    def detect_network(self):
        return self.c["server"]["ip"], "LAN"

    def certificate(self):
        crt, key = DATA / "hub.crt", DATA / "hub.key"
        if not key.exists():
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "7300",
                            "-subj", "/CN=casa-hub", "-keyout", key, "-out", crt], check=True, capture_output=True)
            key.chmod(0o600)
        ssh = DATA / "id_casa_hub"
        if not ssh.exists():
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "casa-hub", "-f", ssh], check=True)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(crt, key)
        self.fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(crt.read_text())).hexdigest()

    def keep(self, co):
        """asyncio does not keep fire-and-forget tasks alive."""
        t = asyncio.create_task(co)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    # -------------------------------------------------------------- computer
    def can(self, id_, what):
        d = self.c["devices"].get(id_, {})
        return bool(d.get("approved") and d.get("permissions", {}).get(what))

    async def computer(self, r, w):
        id_ = None
        try:
            async with asyncio.timeout(20):
                m = json.loads(await r.readline())
                id_ = m.get("id") if m.get("t") == "ciao" else None
                if not id_ or not re.fullmatch(r"[0-9a-f]{16}", id_):
                    return
                d = self.c["devices"].get(id_)
                if not d:
                    if sum(not x["approved"] for x in self.c["devices"].values()) >= 20:
                        return
                    w.write(col.row({"t": "record"}))
                    k = json.loads(await r.readline())
                    if not re.fullmatch(r"[0-9a-f]{64}", k.get("key", "")):
                        return
                    d = self.c["devices"][id_] = {"name": str(m.get("name", id_))[:40], "key": k["key"], "approved": False,
                                                      "permissions": {"lights": True, "controllable": True}, "order": len(self.c["devices"])}
                    self.save()
                    log("new computer waiting:", d["name"])
                n = secrets.token_hex(16)
                w.write(col.row({"t": "challenge", "n": n}))
                p = json.loads(await r.readline())
                if not hmac.compare_digest(str(p.get("h", "")), col.signature(d["key"], n)):
                    w.write(col.row({"t": "no", "e": "invalid key"}))
                    log("invalid key for", d["name"])
                    return
                if not d["approved"]:
                    w.write(col.row({"t": "waiting"}))
                    return
            w.write(col.row({"t": "ok"}))
            old = self.alive.get(id_)
            if old:
                old["w"].close()
            io_ = self.alive[id_] = {"w": w, "state": {}, "since": time.time(), "version": str(m.get("version", ""))[:20]}
            log("connected:", d["name"])
            w.write(col.row({"t": "home", "v": self.snapshot()}))
            while text := await asyncio.wait_for(r.readline(), 60):
                m = json.loads(text)
                if m["t"] == "state":
                    v = m["v"]
                    if "ai" in v:
                        self.ai_rows[id_] = v.pop("ai")
                    io_["state"] = v
                    d["last"] = int(time.time())
                    cal, lib = v.pop("calendar", None), v.pop("games", None)
                    old = d.get("fixed", {})
                    d["fixed"] = {**{k: v.get(k, "") for k in ("so", "logo", "panel", "podcast", "limits", "mac")},     # visible even when off
                                  "calendar": cal if cal is not None else old.get("calendar", []),
                                  "games": lib if lib is not None else old.get("games", [])}
                    if cal is not None or lib is not None:
                        self.save()
                elif m["t"] == "outcome" and m["n"] in self.expected:
                    f = self.expected.pop(m["n"])
                    if not f.done():
                        f.set_result(m)
                elif m["t"] in ("cmd", "window", "ticket", "wifi", "box", "background", "steam", "wake"):
                    self.keep(self.request(id_, m, w))
        except (OSError, ValueError, KeyError, TypeError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            pass
        finally:
            if self.alive.get(id_, {}).get("w") is w:
                del self.alive[id_]
                log("disconnected:", self.c["devices"].get(id_, {}).get("name", id_))
                self.save()
            w.close()

    async def request(self, since, m, w):
        r = {"t": "outcome", "n": m.get("n"), "e": None}
        try:
            if m["t"] == "ticket":
                r["e"] = None if self.can(since, "admin") else "This computer cannot configure the hub"
                if not r["e"]:
                    r["v"] = self.ticket()
            elif m["t"] == "background":   # the image, for the deckds that prepare it for the box
                p = DATA / "background.jpg"
                r["v"] = base64.b64encode(p.read_bytes()).decode() if p.exists() else ""
            elif m["t"] == "box":      # box key and settings, the same on every deckd
                k = str(m.get("key", ""))
                if not re.fullmatch(r"[0-9a-f]{64}", self.c.get("box_key", "")) and re.fullmatch(r"[0-9a-f]{64}", k):
                    self.c["box_key"] = k
                    self.save()
                    log("box key from", self.c["devices"][since]["name"])
                imp = m.get("imp")
                if isinstance(imp, dict):
                    b = self.c.setdefault("box", {})
                    b.update({x: imp[x] for x in ("box_brightness", "shutdown_s", "lang", "home", "timezone", "home_layout", "pause_s", "dock_hidden", "background_si", "clock", "airplay_s", "glass_mode") if x in imp})
                    self.save()
                r["v"] = {"key": self.c.get("box_key", ""), "imp": self.c.get("box", {})}
            elif m["t"] == "wifi":     # the box's networks: whoever hosts it reads them and adds the ones chosen on the deck
                s = str(m.get("ssid", ""))[:32]
                if m.get("act") in ("save", "forget") and s:
                    self.c["wifi"] = [x for x in self.c["wifi"] if x["ssid"] != s]
                    pw = str(m.get("password", ""))
                    if m["act"] == "save" and 8 <= len(pw) <= 63:
                        self.c["wifi"].append({"ssid": s, "password": pw})
                    self.save()
                    log("WiFi network", m["act"], s, "since", self.c["devices"][since]["name"])
                r["v"] = self.c["wifi"]
            elif m["t"] == "steam":    # achievements and the like: the Steam key stays here
                k = self.c["steam"]["key"]
                r["v"] = await asyncio.to_thread(steam.per_un_computer, k, str(m.get("m")), m.get("p") or {}) if k else None
                r["e"] = None if k else "The Steam key is missing in the hub"
            elif m["t"] == "wake":     # Wake-on-LAN: every deckd that is on sends the packet on its own network
                d = self.c["devices"].get(str(m.get("id")))
                mac = (d or {}).get("fixed", {}).get("mac", "")
                if not mac:
                    r["e"] = "This computer has not told its address yet"
                elif str(m.get("id")) in self.alive:
                    r["e"] = "It is already on"
                else:
                    for v in list(self.alive.values()):
                        v["w"].write(col.row({"t": "wake", "mac": mac}))
                    log("wake", d["name"], "asked by", self.c["devices"][since]["name"])
            elif m["t"] == "window" and str(m["k"]).startswith("pc:"):
                a = str(m["k"])[3:]
                v = self.alive.get(a)
                x = await self.run_a(v, 12, t="window", k=m["k"]) if v and self.can(a, "controllable") else None
                r["e"], r["v"] = (x["e"], x.get("v")) if x else ("That computer is not responding", None)
            elif m["t"] == "window":
                r["v"] = await asyncio.to_thread(self.window_guest, m["k"])
            else:
                r["e"] = await self.command(since, m.get("a"), str(m["act"]), str(m["id"]), str(m["val"]))
        except Exception as e:
            log("request", m.get("t"), repr(e))
            r["e"] = "Failed"
        w.write(col.row(r))

    async def run_a(self, v, sec, **m):
        """A request to a connected computer: its reply, or None if it does not arrive."""
        self.n += 1
        n, f = self.n, asyncio.get_running_loop().create_future()
        self.expected[n] = f
        v["w"].write(col.row({**m, "n": n}))
        try:
            return await asyncio.wait_for(f, sec)
        except asyncio.TimeoutError:
            return None
        finally:
            self.expected.pop(n, None)

    async def command(self, since, a, act, id_, val):
        """A command for the house (a = None) or for another computer, if the requester may."""
        name = self.c["devices"].get(since, {}).get("name", "page")
        if a:
            if since and not self.can(since, "others"):
                return "This computer cannot command the others"
            if not self.can(a, "controllable"):
                return "That computer does not accept commands"
            v = self.alive.get(a)
            if not v:
                return "That computer is off"
            log("command", name, "->", self.c["devices"][a]["name"], act, id_)
            m = await self.run_a(v, 30, t="cmd", act=act, id=id_, val=val)
            return m.get("e") if m else "That computer is not responding"
        if since and not self.can(since, "server" if act.startswith("guest_") else "lights"):
            return "This computer does not have the permission"
        log("command", name, act, id_, val)
        e = await asyncio.to_thread(self.command_home, act, id_, val)
        await asyncio.to_thread(self.server if act.startswith("guest_") else self.lights_collect)
        return e

    # -------------------------------------------------------------- snapshot of the house, the same for everyone
    def snapshot(self):
        disp = [{"id": i, "name": d["name"], "order": d.get("order", 0), "alive": i in self.alive, "last": d.get("last", 0),
                 "controllable": self.can(i, "controllable"), "state": self.alive.get(i, {}).get("state") or d.get("fixed", {})}
                for i, d in self.c["devices"].items() if d["approved"]]
        return {"s": {**self.s, "srv_name": self.c["server"]["name"]}, "guest": self.guest, "extra": self.extra, "lights": self.lights,
                "ai": {**ai.summary([r for v in self.ai_rows.values() for r in v]), "jobs": self.jobs}, "friends": self.friends,
                "events": self.all_events(), "games": self.all_games(), "weather": self.c.get("weather", BASE["weather"]),
                "devices": sorted(disp, key=lambda d: d["order"])}

    async def broadcast(self):
        last = 0
        while True:
            await asyncio.sleep(1)
            v = self.snapshot()
            t = json.dumps(v, sort_keys=True)
            if t == self.last and time.time() - last < 15:
                continue
            self.last, last = t, time.time()
            b = col.row({"t": "home", "v": v})
            for x in list(self.alive.values()):
                if x["w"].transport.get_write_buffer_size() < 1 << 20:      # whoever does not read must not swell the memory
                    x["w"].write(b)

    def read_jobs(self):
        """Jobs and models from agent-dashboard."""
        try:
            with urllib.request.urlopen(self.c["jobs"].rstrip("/") + "/api/jobs", timeout=10) as r:
                j = json.loads(r.read())
        except (OSError, ValueError):
            self.jobs = {"ok": 0}
            return
        g = sorted(j.get("jobs", []), key=lambda x: -(x.get("end") or x.get("start") or x.get("mtime") or 0))
        st = lambda x: {"fatto": "done", "fermo": "stuck", "in corso": "running", "in coda": "queued"}.get(x.get("state", ""), x.get("state", ""))   # agent-dashboard's own (Italian) states
        self.jobs = {"ok": 1, "progress": j.get("running", 0), "queue": j.get("queued", 0),
                     "stopped": sum(st(x) == "stuck" for x in g), "finished": sum(st(x) == "done" for x in g),
                     "last": [{"title": str(x.get("title", ""))[:80], "state": st(x), "model": x.get("last_model", "")} for x in g[:6]]}

    def all_games(self):
        """The Steam libraries the PCs published: one entry per game, the most recent session wins."""
        best = {}
        for d in self.c["devices"].values():
            for g in d.get("fixed", {}).get("games", []):
                if g.get("id") not in best or (g.get("last") or 0) > (best[g["id"]].get("last") or 0):
                    best[g.get("id")] = g
        return sorted(best.values(), key=lambda g: -(g.get("last") or 0))

    def all_events(self):
        """iCloud and Google read here, plus the calendars each PC published (kept while it is off): one copy per event."""
        out, seen = [], set()
        for e in [*getattr(self, "events", []), *(e for d in self.c["devices"].values() for e in d.get("fixed", {}).get("calendar", []))]:
            if (e[0], e[3]) not in seen:
                seen.add((e[0], e[3]))
                out.append(e)
        return sorted(out)

    def read_calendars(self):
        """iCloud (CalDAV) and Google (iCal link): the events of the month view's span, for the deckds (which add their own)."""
        c = self.c.setdefault("calendars", dict(BASE["calendars"]))
        locale = widget.datetime.now().astimezone().tzinfo
        since, a = widget.Calendar.span(locale)
        ev, msg = [], []
        if c.get("icloud_user") and c.get("icloud_password"):
            try:
                for name, ics in widget.caldav(c["icloud_user"], c["icloud_password"], since=since, a=a):
                    ev += widget.events_ics(ics, name, since, a, locale)
            except Exception as e:
                msg.append("iCloud: Apple ID or app-specific password not accepted" if getattr(e, "code", 0) in (401, 403)
                           else f"iCloud does not answer ({getattr(e, 'code', e.__class__.__name__)})")
        if c.get("link"):
            try:
                ev += widget.events_ics(widget.Calendar().read(c["link"]), "Google", since, a, locale)
            except Exception as e:
                msg.append(f"Google: {e.__class__.__name__}")
        self.events, self.cal_msg = widget.events_json(ev), " · ".join(msg)

    def read_friends(self):
        """The friends in game of the Steam account of the connected computers."""
        k = self.c["steam"]["key"]
        io_ = next((v["state"]["steam_id"] for v in list(self.alive.values()) if v["state"].get("steam_id")), "")
        if not k or not io_:
            self.friends, self.friends_msg = {}, "No computer with Steam connected" if k else ""
            return
        self.friends, e = steam.friends_in_game(k, io_)
        self.friends_msg = e or ""

    async def every(self, f, sec):
        while True:
            try:
                await asyncio.to_thread(f)
            except Exception as e:
                log(f.__name__, "error:", repr(e))
            await asyncio.sleep(sec)

    # -------------------------------------------------------------- deckd deployment
    def package(self):
        """tar.gz of deckd's code and its version."""
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as t:
            for f in col.modules(CODE):
                t.add(f, f.name)
        return b.getvalue(), col.version(CODE)

    async def ssh(self, dest, command, data=b"", waiting=60):
        p = await asyncio.create_subprocess_exec(
            "ssh", "-i", str(DATA / "id_casa_hub"), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={DATA / 'known_hosts'}", dest, "sh -c " + shlex.quote(command),      # the shell of whoever logs in may be fish
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(p.communicate(data), waiting)
        except asyncio.TimeoutError:
            p.kill()
            return 124, "time out"
        return p.returncode, out.decode(errors="replace").strip()

    async def deploy(self, dest):
        """Installs or updates deckd: check, copy, start, verify; if it does not reconnect it goes back to the previous version."""
        L = self.distros[dest] = {"rows": [], "end": None}
        di = lambda t: (L["rows"].append(t), log("deploy", dest, t))
        try:
            rc, out = await self.ssh(dest, "python3 -c 'import sys; print(sys.version_info[:2] >= (3, 10))'; systemctl --user is-system-running; "
                                           "cat ~/.config/carplay-deck/dispositivo.json 2>/dev/null")
            rows = out.splitlines()
            if rc == 255:
                raise RuntimeError("SSH failed: is the hub's key authorized on that machine?")
            if "True" not in rows[:1]:
                raise RuntimeError("Python 3.10 or newer is needed")
            if not any(x in ("running", "degraded") for x in rows[1:2]):
                raise RuntimeError("systemd user services are needed")
            di("Compatible machine")
            try:
                ident = json.loads(rows[-1])
                new = False
            except ValueError:
                ident, new = {"id": secrets.token_hex(8), "key": secrets.token_hex(32)}, True
            tar, ver = self.package()
            d = self.c["devices"].setdefault(ident["id"], {"name": dest.split("@")[-1], "key": ident["key"], "permissions":
                                                               {"lights": True, "controllable": True}, "order": len(self.c["devices"])})
            d["approved"], d["ssh"] = True, dest
            self.save()
            if new:
                conf = json.dumps({"hub": {"addresses": [x for x in os.environ.get("HUB_ADDRESSES", "").split(",") if x], "port": 8771, "fingerprint": self.fingerprint}})
                rc, out = await self.ssh(dest, "umask 077; mkdir -p ~/.config/carplay-deck; cd ~/.config/carplay-deck; IFS= read -r a; IFS= read -r b; "
                                               "printf %s \"$a\" > dispositivo.json; [ -e config.json ] || printf %s \"$b\" > config.json",
                                         (json.dumps(ident) + "\n" + conf + "\n").encode())
                if rc:
                    raise RuntimeError("Configuration not written: " + out[-200:])
            rc, out = await self.ssh(dest, "set -e; D=~/.local/share/casa-deck; mkdir -p $D; rm -rf $D/app.new; mkdir $D/app.new; "
                                           "tar xzf - -C $D/app.new; python3 -m py_compile $D/app.new/deckd.py; echo " + ver + " > $D/app.new/VERSION", tar)
            if rc:
                raise RuntimeError("Copy failed: " + out[-200:])
            di(f"Copied version {ver}")
            unit = (HERE / "casa-deckd.service").read_bytes()
            current_time = time.time()
            rc, out = await self.ssh(dest, "set -e; D=~/.local/share/casa-deck; U=~/.config/systemd/user; mkdir -p $U; cat > $U/casa-deckd.service; "
                                           "rm -rf $D/app.prev; [ ! -d $D/app ] || mv $D/app $D/app.prev; mv $D/app.new $D/app; "
                                           "systemctl --user disable --now carplay-deckd.service 2>/dev/null || true; "
                                           "systemctl --user daemon-reload; systemctl --user enable -q casa-deckd; systemctl --user restart casa-deckd; "
                                           # without a graphical session the user's services stop when SSH exits
                                           "systemctl --user -q is-active graphical-session.target || loginctl enable-linger || echo NO-LINGER", unit)
            if rc:
                raise RuntimeError("Start failed: " + out[-200:])
            if "NO-LINGER" in out:
                di("Warning: deckd will stop when SSH closes. That machine needs: sudo loginctl enable-linger")
            for _ in range(40):
                await asyncio.sleep(1)
                v = self.alive.get(ident["id"])
                if v and v["since"] > current_time and v["version"] == ver:
                    di("It connected with the new version")
                    L["end"] = "ok"
                    return
            _, reg = await self.ssh(dest, "journalctl --user -u casa-deckd -n 6 --no-pager -o cat")
            di("It did not connect. Last lines: " + reg[-400:])
            rc, _ = await self.ssh(dest, "D=~/.local/share/casa-deck; [ -d $D/app.prev ] && rm -rf $D/app && mv $D/app.prev $D/app && "
                                         "systemctl --user restart casa-deckd")
            raise RuntimeError("Previous version restored" if rc == 0 else "There was no previous version to restore")
        except Exception as e:
            di(str(e) if isinstance(e, RuntimeError) else repr(e))
            L["end"] = "error"

    # -------------------------------------------------------------- page
    def ticket(self):
        """Entry address valid only once for two minutes."""
        now = time.time()
        self.tickets = {k: t for k, t in self.tickets.items() if t > now}
        b = secrets.token_urlsafe(32)
        self.tickets[b] = now + 120
        return "/enter?b=" + b

    def open_session(self, reply):
        t = secrets.token_urlsafe(32)
        self.sessions[hashlib.sha256(t.encode()).hexdigest()] = time.time() + 30 * 86400
        reply.set_cookie("home", t, max_age=30 * 86400, httponly=True, secure=True, samesite="Strict")
        return reply

    @web.middleware
    async def guard(self, request, handler):
        req = request
        t = hashlib.sha256(req.cookies.get("home", "").encode()).hexdigest()
        inside = self.sessions.get(t, 0) > time.time()
        if req.path not in ("/", "/enter", "/api/enter", "/entry.js", "/style.css") and not inside:
            return web.json_response({"e": "Access expired"}, status=401)
        if req.method == "POST" and req.headers.get("Origin", "").split("://")[-1] != req.host:
            return web.json_response({"e": "Request from another site"}, status=403)
        req["inside"] = inside
        r = await handler(req)
        r.headers.update({"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                          "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'none'"})
        return r

    def app(self):
        a = web.Application(middlewares=[self.guard], client_max_size=1 << 21)   # the box background arrives already reduced (JPEG 1024x600)
        a.add_routes([web.get("/", self.w_page), web.get("/{f:page.js|entry.js|style.css}", self.w_file), web.get("/enter", self.w_ticket), web.get("/background.jpg", self.w_background), web.post("/api/enter", self.w_enter),
                      web.get("/api/state", self.w_state), web.post("/api/{what}", self.w_action)])
        return a

    async def w_page(self, req):
        return web.FileResponse(HERE / ("page.html" if req["inside"] else "entry.html"))

    async def w_file(self, req):
        return web.FileResponse(HERE / req.match_info["f"])

    async def w_ticket(self, req):
        if self.tickets.pop(req.query.get("b", ""), 0) < time.time():
            return web.Response(status=403, text="This link has expired: open a new one from the computer.")
        # a bridge page and not a redirect: with the Strict cookie the redirect would leave without a session
        return self.open_session(web.Response(content_type="text/html", text='<meta http-equiv="refresh" content="0;url=/">'))

    async def w_enter(self, req):
        now = time.time()
        self.errors_pw = [t for t in self.errors_pw if t > now - 300]
        if len(self.errors_pw) >= 8:
            return web.json_response({"e": "Too many attempts: try again in five minutes"}, status=429)
        d = await req.json()
        if not await asyncio.to_thread(check_pw, str(d.get("password", ""))[:200], self.c["password"]):
            self.errors_pw.append(now)
            return web.json_response({"e": "Wrong password" if self.c["password"] else "Password not chosen yet: log in from the computer"}, status=403)
        return self.open_session(web.json_response({}))

    async def w_state(self, req):
        f = self.snapshot()
        disp = [{"id": i, **{k: v for k, v in d.items() if k != "key"}, "alive": i in self.alive, "version": self.alive.get(i, {}).get("version", ""),
                 "state": self.alive.get(i, {}).get("state", {})} for i, d in self.c["devices"].items()]
        hb = self.c["homebridge"]
        return web.json_response({**f, "devices": sorted(disp, key=lambda d: d.get("order", 0)), "permissions": PERMISSIONS,
                                  "homebridge": {"url": hb["url"], "user": hb["user"], "ha_password": bool(hb["password"])},
                                  "steam": {"ha_key": bool(self.c["steam"]["key"]), "msg": self.friends_msg},
                                  "calendars": {"icloud_user": self.c.get("calendars", {}).get("icloud_user", ""),
                                                "ha_password": bool(self.c.get("calendars", {}).get("icloud_password")),
                                                "ha_link": bool(self.c.get("calendars", {}).get("link")),
                                                "msg": getattr(self, "cal_msg", ""), "n": len(getattr(self, "events", []))},
                                  "weather": self.c.get("weather", BASE["weather"]),
                                  "wifi": [w["ssid"] for w in self.c["wifi"]], "ha_password": bool(self.c["password"]),
                                  "background": self.c.get("box", {}).get("background", ""),
                                  "key_ssh": (DATA / "id_casa_hub.pub").read_text().strip(), "version": self.package()[1],
                                  "distros": self.distros})

    async def w_background(self, req):
        p = DATA / "background.jpg"
        return web.FileResponse(p, headers={"Cache-Control": "no-store"}) if p.exists() else web.Response(status=404)

    async def w_action(self, req):
        d, what = await req.json(), req.match_info["what"]
        text = lambda k, n=100: str(d.get(k, "")).strip()[:n]
        e = None
        if what == "dispositivo":
            x = self.c["devices"].get(text("id"))
            if not x:
                return web.json_response({"e": "Unknown computer"}, status=404)
            if d.get("action") == "elimina":
                v = self.alive.get(text("id"))
                if v:
                    v["w"].close()
                del self.c["devices"][text("id")]
                self.ai_rows.pop(text("id"), None)
            else:
                x["approved"] = bool(d.get("approved", x["approved"]))
                x["name"] = text("name", 40) or x["name"]
                if isinstance(d.get("permissions"), dict):
                    x["permissions"] = {k: bool(d["permissions"].get(k)) for k in PERMISSIONS}
                if d.get("move") in (-1, 1):
                    o = sorted(self.c["devices"], key=lambda k: self.c["devices"][k].get("order", 0))
                    i = o.index(text("id"))
                    j = max(0, min(len(o) - 1, i + d["move"]))
                    o[i], o[j] = o[j], o[i]
                    for n, k in enumerate(o):
                        self.c["devices"][k]["order"] = n
        elif what == "homebridge":
            h = self.c["homebridge"]
            if not re.match(r"https?://", text("url")):
                return web.json_response({"e": "The address must start with http://"}, status=400)
            h["url"], h["user"] = text("url"), text("user")
            if d.get("password"):
                h["password"] = str(d["password"])[:200]
            self.hb_token = None
            await asyncio.to_thread(self.lights_collect)
            e = None if self.s["lights_ok"] else self.s["lights_msg"]
        elif what == "steam":
            k = text("key")
            if k and not re.fullmatch(r"[0-9A-Fa-f]{32}", k):
                return web.json_response({"e": "The key has 32 characters, 0 to 9 and A to F"}, status=400)
            self.c["steam"]["key"] = k
            await asyncio.to_thread(self.read_friends)
            e = self.friends_msg or None
        elif what == "calendars":    # empty fields: the saved value stays; "remove" deletes them
            c = self.c.setdefault("calendars", dict(BASE["calendars"]))
            if d.get("action") == "remove":
                c.update(icloud_user="", icloud_password="", link="")
            else:
                c["icloud_user"] = text("user") or c.get("icloud_user", "")
                if text("password"):
                    c["icloud_password"] = text("password")
                if text("link", 400):
                    if not text("link", 400).startswith(("https://", "webcal://")):
                        return web.json_response({"e": "The link must start with https:// or webcal://"}, status=400)
                    c["link"] = text("link", 400)
            await asyncio.to_thread(self.read_calendars)
            e = self.cal_msg or None
        elif what == "weather":
            l = [x.strip()[:40] for x in text("places", 300).split(",") if x.strip()][:6]
            if not l:
                return web.json_response({"e": "Write at least one place"}, status=400)
            self.c["weather"] = l
        elif what == "background":     # the box background when idle: the page sends it already reduced to 1024x600
            p = DATA / "background.jpg"
            if d.get("action") == "remove":
                p.unlink(missing_ok=True)
                self.c.setdefault("box", {})["background"] = ""
            else:
                try:
                    data = base64.b64decode(str(d.get("data", "")), validate=True)
                except ValueError:
                    data = b""
                if not data.startswith(b"\xff\xd8") or len(data) > 1_500_000:
                    return web.json_response({"e": "A JPEG image up to 1.5 MB is needed"}, status=400)
                p.write_bytes(data)
                self.c.setdefault("box", {})["background"] = hashlib.sha256(data).hexdigest()[:12]
                log("new box background", self.c["box"]["background"])
        elif what == "wifi":
            s = text("ssid", 32)
            self.c["wifi"] = [w for w in self.c["wifi"] if w["ssid"] != s]
            if d.get("action") != "elimina":
                pw = str(d.get("password", ""))
                if not s or not (8 <= len(pw) <= 63):
                    return web.json_response({"e": "The network name and a password of 8 to 63 characters are needed"}, status=400)
                self.c["wifi"].append({"ssid": s, "password": pw})
        elif what == "password":
            pw = str(d.get("password", ""))
            if len(pw) < 10:
                return web.json_response({"e": "At least 10 characters"}, status=400)
            self.c["password"] = await asyncio.to_thread(scrypt, pw)
        elif what == "deploy":
            h = text("dest")
            if not re.fullmatch(r"[a-z_][a-z0-9_-]*@[A-Za-z0-9.-]+", h):
                return web.json_response({"e": "Write it as user@address"}, status=400)
            if self.distros.get(h, {}).get("end", "x") is None:
                return web.json_response({"e": "Already in progress"}, status=409)
            self.keep(self.deploy(h))
        else:
            return web.json_response({"e": "Unknown action"}, status=404)
        self.save()
        return web.json_response({"e": e} if e else {})

    async def start(self):
        r = web.AppRunner(self.app(), access_log=None)
        await r.setup()
        await web.TCPSite(r, "0.0.0.0", 8770, ssl_context=self.tls).start()
        srv = await asyncio.start_server(self.computer, "0.0.0.0", 8771, ssl=self.tls, limit=col.LIMIT)
        log("casa-hub listening, version", self.package()[1])
        await asyncio.gather(srv.serve_forever(), self.broadcast(), self.every(self.server, 10), self.every(self.lights_collect, 5),
                             self.every(self.read_jobs, 20), self.every(self.read_friends, 60), self.every(self.read_calendars, 300))


if __name__ == "__main__":
    asyncio.run(Hub().start())
