#!/usr/bin/env python3
"""casa-hub: il punto d'incontro dei computer di casa. 8771 = computer (righe JSON su TLS), 8770 = pagina di configurazione."""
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

QUI = Path(__file__).resolve().parent
CODICE = Path(os.environ.get("CASA_CODICE", QUI.parent / "deckd"))
sys.path.insert(0, str(CODICE))
import collegamento as col  # noqa: E402
import ia  # noqa: E402
import steam  # noqa: E402
import widget  # noqa: E402
from casa import Casa, log  # noqa: E402

DATI = Path(os.environ.get("CASA_DATI", "/data"))
BASE = {"server": {"nome": "Server", "ip": "", "nodo": "pve", "proxmenux_porta": 8008, "token": "", "avvisi": {}},
        "homebridge": {"url": "", "utente": "", "password": ""},
        "lavori": "", "steam": {"chiave": ""}, "dispositivi": {}, "wifi": [], "password": "",
        "calendari": {"icloud_utente": "", "icloud_password": "", "link": ""},   # password per le app di Apple, link iCal privato di Google
        "meteo": ["Rossano", "Roma"]}
PERMESSI = {"server": "Accendere e spegnere VM e container", "luci": "Comandare le luci", "altri": "Comandare gli altri computer",
            "comandabile": "Farsi comandare dagli altri", "admin": "Aprire la configurazione dell'hub"}


def scrivi(p, testo, modo=0o600):
    t = p.with_suffix(".tmp")
    fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)
    with os.fdopen(fd, "w") as f:
        f.write(testo)
    t.replace(p)


def scrypt(pw, sale=None):
    sale = sale or secrets.token_bytes(16)
    return base64.b64encode(sale).decode() + "$" + base64.b64encode(hashlib.scrypt(pw.encode(), salt=sale, n=2 ** 14, r=8, p=1)).decode()


def controlla_pw(pw, h):
    return bool(h) and hmac.compare_digest(scrypt(pw, base64.b64decode(h.split("$")[0])), h)


class Hub(Casa):
    def __init__(self):
        DATI.mkdir(parents=True, exist_ok=True)
        f = DATI / "casa.json"
        self.c = json.loads(f.read_text()) if f.exists() else {}
        for k, v in BASE.items():
            self.c.setdefault(k, json.loads(json.dumps(v)))
        self.s, self.ca = {}, DATI / "pve-ca.pem"
        self.casa_nuova()
        self.vivi = {}                 # id -> {w, stato, da}
        self.ia_righe = {}             # id -> righe di uso IA mandate da quel PC
        self.lavori = {"ok": 0}
        self.amici, self.amici_msg = {}, ""
        self.attese, self.n = {}, 0
        self.sessioni, self.biglietti, self.errori_pw = {}, {}, []
        self.distribuzioni, self.compiti = {}, set()
        self.ultima = ""
        self.certificato()

    # -------------------------------------------------------------- configurazione
    def salva(self):
        scrivi(DATI / "casa.json", json.dumps(self.c, indent=1, ensure_ascii=False))

    def rileva_rete(self):
        return self.c["server"]["ip"], "LAN"

    def certificato(self):
        crt, key = DATI / "hub.crt", DATI / "hub.key"
        if not key.exists():
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "7300",
                            "-subj", "/CN=casa-hub", "-keyout", key, "-out", crt], check=True, capture_output=True)
            key.chmod(0o600)
        ssh = DATI / "id_casa_hub"
        if not ssh.exists():
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "casa-hub", "-f", ssh], check=True)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(crt, key)
        self.impronta = hashlib.sha256(ssl.PEM_cert_to_DER_cert(crt.read_text())).hexdigest()

    def tieni(self, co):
        """asyncio non tiene in vita i compiti lanciati e dimenticati."""
        t = asyncio.create_task(co)
        self.compiti.add(t)
        t.add_done_callback(self.compiti.discard)

    # -------------------------------------------------------------- computer
    def puo(self, id_, cosa):
        d = self.c["dispositivi"].get(id_, {})
        return bool(d.get("approvato") and d.get("permessi", {}).get(cosa))

    async def computer(self, r, w):
        id_ = None
        try:
            async with asyncio.timeout(20):
                m = json.loads(await r.readline())
                id_ = m.get("id") if m.get("t") == "ciao" else None
                if not id_ or not re.fullmatch(r"[0-9a-f]{16}", id_):
                    return
                d = self.c["dispositivi"].get(id_)
                if not d:
                    if sum(not x["approvato"] for x in self.c["dispositivi"].values()) >= 20:
                        return
                    w.write(col.riga({"t": "registra"}))
                    k = json.loads(await r.readline())
                    if not re.fullmatch(r"[0-9a-f]{64}", k.get("chiave", "")):
                        return
                    d = self.c["dispositivi"][id_] = {"nome": str(m.get("nome", id_))[:40], "chiave": k["chiave"], "approvato": False,
                                                      "permessi": {"luci": True, "comandabile": True}, "ordine": len(self.c["dispositivi"])}
                    self.salva()
                    log("nuovo computer in attesa:", d["nome"])
                n = secrets.token_hex(16)
                w.write(col.riga({"t": "sfida", "n": n}))
                p = json.loads(await r.readline())
                if not hmac.compare_digest(str(p.get("h", "")), col.firma(d["chiave"], n)):
                    w.write(col.riga({"t": "no", "e": "chiave non valida"}))
                    log("chiave non valida per", d["nome"])
                    return
                if not d["approvato"]:
                    w.write(col.riga({"t": "attesa"}))
                    return
            w.write(col.riga({"t": "ok"}))
            vecchio = self.vivi.get(id_)
            if vecchio:
                vecchio["w"].close()
            io_ = self.vivi[id_] = {"w": w, "stato": {}, "da": time.time(), "versione": str(m.get("versione", ""))[:20]}
            log("collegato:", d["nome"])
            w.write(col.riga({"t": "casa", "v": self.fotografia()}))
            while testo := await asyncio.wait_for(r.readline(), 60):
                m = json.loads(testo)
                if m["t"] == "stato":
                    v = m["v"]
                    if "ia" in v:
                        self.ia_righe[id_] = v.pop("ia")
                    io_["stato"] = v
                    d["ultimo"] = int(time.time())
                    d["fisso"] = {k: v.get(k, "") for k in ("so", "logo", "pannello", "podcast")}   # si vedono anche da spento
                elif m["t"] == "esito" and m["n"] in self.attese:
                    f = self.attese.pop(m["n"])
                    if not f.done():
                        f.set_result(m)
                elif m["t"] in ("cmd", "finestra", "biglietto", "wifi", "box", "sfondo", "steam"):
                    self.tieni(self.richiesta(id_, m, w))
        except (OSError, ValueError, KeyError, TypeError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            pass
        finally:
            if self.vivi.get(id_, {}).get("w") is w:
                del self.vivi[id_]
                log("scollegato:", self.c["dispositivi"].get(id_, {}).get("nome", id_))
                self.salva()
            w.close()

    async def richiesta(self, da, m, w):
        r = {"t": "esito", "n": m.get("n"), "e": None}
        try:
            if m["t"] == "biglietto":
                r["e"] = None if self.puo(da, "admin") else "Questo computer non può configurare l'hub"
                if not r["e"]:
                    r["v"] = self.biglietto()
            elif m["t"] == "sfondo":   # l'immagine, per i deckd che la preparano per il box
                p = DATI / "sfondo.jpg"
                r["v"] = base64.b64encode(p.read_bytes()).decode() if p.exists() else ""
            elif m["t"] == "box":      # chiave e impostazioni del box, uguali su ogni deckd
                k = str(m.get("chiave", ""))
                if not re.fullmatch(r"[0-9a-f]{64}", self.c.get("box_chiave", "")) and re.fullmatch(r"[0-9a-f]{64}", k):
                    self.c["box_chiave"] = k
                    self.salva()
                    log("chiave del box da", self.c["dispositivi"][da]["nome"])
                imp = m.get("imp")
                if isinstance(imp, dict):
                    b = self.c.setdefault("box", {})
                    b.update({x: imp[x] for x in ("lum_box", "spegnimento_s", "lingua", "casa", "fuso", "casa_disp", "pausa_s", "dock_nascoste", "sfondo_si", "orologio", "airplay_s", "vetro_modo") if x in imp})
                    self.salva()
                r["v"] = {"chiave": self.c.get("box_chiave", ""), "imp": self.c.get("box", {})}
            elif m["t"] == "wifi":     # le reti del box: chi lo ospita le legge e aggiunge quelle scelte sul deck
                s = str(m.get("ssid", ""))[:32]
                if m.get("az") in ("salva", "dimentica") and s:
                    self.c["wifi"] = [x for x in self.c["wifi"] if x["ssid"] != s]
                    pw = str(m.get("password", ""))
                    if m["az"] == "salva" and 8 <= len(pw) <= 63:
                        self.c["wifi"].append({"ssid": s, "password": pw})
                    self.salva()
                    log("rete WiFi", m["az"], s, "da", self.c["dispositivi"][da]["nome"])
                r["v"] = self.c["wifi"]
            elif m["t"] == "steam":    # obiettivi e simili: la chiave Steam resta qui
                k = self.c["steam"]["chiave"]
                r["v"] = await asyncio.to_thread(steam.per_un_computer, k, str(m.get("m")), m.get("p") or {}) if k else None
                r["e"] = None if k else "Manca la chiave Steam nell'hub"
            elif m["t"] == "finestra" and str(m["k"]).startswith("pc:"):
                a = str(m["k"])[3:]
                v = self.vivi.get(a)
                x = await self.gira_a(v, 12, t="finestra", k=m["k"]) if v and self.puo(a, "comandabile") else None
                r["e"], r["v"] = (x["e"], x.get("v")) if x else ("Quel computer non risponde", None)
            elif m["t"] == "finestra":
                r["v"] = await asyncio.to_thread(self.finestra_guest, m["k"])
            else:
                r["e"] = await self.comando(da, m.get("a"), str(m["az"]), str(m["id"]), str(m["val"]))
        except Exception as e:
            log("richiesta", m.get("t"), repr(e))
            r["e"] = "Non riuscito"
        w.write(col.riga(r))

    async def gira_a(self, v, sec, **m):
        """Una richiesta a un computer collegato: la sua risposta, o None se non arriva."""
        self.n += 1
        n, f = self.n, asyncio.get_running_loop().create_future()
        self.attese[n] = f
        v["w"].write(col.riga({**m, "n": n}))
        try:
            return await asyncio.wait_for(f, sec)
        except asyncio.TimeoutError:
            return None
        finally:
            self.attese.pop(n, None)

    async def comando(self, da, a, az, id_, val):
        """Un comando per la casa (a = None) o per un altro computer, se chi lo chiede puo'."""
        nome = self.c["dispositivi"].get(da, {}).get("nome", "pagina")
        if a:
            if da and not self.puo(da, "altri"):
                return "Questo computer non può comandare gli altri"
            if not self.puo(a, "comandabile"):
                return "Quel computer non accetta comandi"
            v = self.vivi.get(a)
            if not v:
                return "Quel computer è spento"
            log("comando", nome, "->", self.c["dispositivi"][a]["nome"], az, id_)
            m = await self.gira_a(v, 30, t="cmd", az=az, id=id_, val=val)
            return m.get("e") if m else "Quel computer non risponde"
        if da and not self.puo(da, "server" if az.startswith("guest_") else "luci"):
            return "Questo computer non ha il permesso"
        log("comando", nome, az, id_, val)
        e = await asyncio.to_thread(self.comando_casa, az, id_, val)
        await asyncio.to_thread(self.server if az.startswith("guest_") else self.luci_raccogli)
        return e

    # -------------------------------------------------------------- fotografia della casa, uguale per tutti
    def fotografia(self):
        disp = [{"id": i, "nome": d["nome"], "ordine": d.get("ordine", 0), "vivo": i in self.vivi, "ultimo": d.get("ultimo", 0),
                 "comandabile": self.puo(i, "comandabile"), "stato": self.vivi.get(i, {}).get("stato") or d.get("fisso", {})}
                for i, d in self.c["dispositivi"].items() if d["approvato"]]
        return {"s": {**self.s, "srv_nome": self.c["server"]["nome"]}, "guest": self.guest, "extra": self.extra, "luci": self.luci,
                "ia": {**ia.riassunto([r for v in self.ia_righe.values() for r in v]), "lavori": self.lavori}, "amici": self.amici,
                "eventi": getattr(self, "eventi", []), "meteo": self.c.get("meteo", BASE["meteo"]),
                "dispositivi": sorted(disp, key=lambda d: d["ordine"])}

    async def diffondi(self):
        ultimo = 0
        while True:
            await asyncio.sleep(1)
            v = self.fotografia()
            t = json.dumps(v, sort_keys=True)
            if t == self.ultima and time.time() - ultimo < 15:
                continue
            self.ultima, ultimo = t, time.time()
            b = col.riga({"t": "casa", "v": v})
            for x in list(self.vivi.values()):
                if x["w"].transport.get_write_buffer_size() < 1 << 20:      # chi non legge non deve gonfiare la memoria
                    x["w"].write(b)

    def leggi_lavori(self):
        """Compiti e modelli da agent-dashboard."""
        try:
            with urllib.request.urlopen(self.c["lavori"].rstrip("/") + "/api/jobs", timeout=10) as r:
                j = json.loads(r.read())
        except (OSError, ValueError):
            self.lavori = {"ok": 0}
            return
        g = sorted(j.get("jobs", []), key=lambda x: -(x.get("end") or x.get("start") or x.get("mtime") or 0))
        self.lavori = {"ok": 1, "corso": j.get("running", 0), "coda": j.get("queued", 0),
                       "fermi": sum(x.get("state") == "fermo" for x in g), "fatti": sum(x.get("state") == "fatto" for x in g),
                       "ultimi": [{"titolo": str(x.get("title", ""))[:80], "stato": x.get("state", ""), "modello": x.get("last_model", "")} for x in g[:6]]}

    def leggi_calendari(self):
        """iCloud (CalDAV) e Google (link iCal): gli eventi dei prossimi 14 giorni, per i deckd (che aggiungono quelli di KDE)."""
        c = self.c.setdefault("calendari", dict(BASE["calendari"]))
        locale = widget.datetime.now().astimezone().tzinfo
        da = widget.datetime.now(locale).replace(hour=0, minute=0, second=0, microsecond=0)
        a = da + widget.timedelta(days=14)
        ev, msg = [], []
        if c.get("icloud_utente") and c.get("icloud_password"):
            try:
                for nome, ics in widget.caldav(c["icloud_utente"], c["icloud_password"], da=da, a=a):
                    ev += widget.eventi_ics(ics, nome, da, a, locale)
            except Exception as e:
                msg.append("iCloud: Apple ID o password per le app non accettati" if getattr(e, "code", 0) in (401, 403)
                           else f"iCloud non risponde ({getattr(e, 'code', e.__class__.__name__)})")
        if c.get("link"):
            try:
                ev += widget.eventi_ics(widget.Calendario().leggi(c["link"]), "Google", da, a, locale)
            except Exception as e:
                msg.append(f"Google: {e.__class__.__name__}")
        self.eventi, self.cal_msg = widget.eventi_json(ev), " · ".join(msg)

    def leggi_amici(self):
        """Gli amici in gioco dell'account Steam dei computer collegati."""
        k = self.c["steam"]["chiave"]
        io_ = next((v["stato"]["steam_id"] for v in list(self.vivi.values()) if v["stato"].get("steam_id")), "")
        if not k or not io_:
            self.amici, self.amici_msg = {}, "Nessun computer con Steam collegato" if k else ""
            return
        self.amici, e = steam.amici_in_gioco(k, io_)
        self.amici_msg = e or ""

    async def ogni(self, f, sec):
        while True:
            try:
                await asyncio.to_thread(f)
            except Exception as e:
                log(f.__name__, "errore:", repr(e))
            await asyncio.sleep(sec)

    # -------------------------------------------------------------- distribuzione di deckd
    def pacchetto(self):
        """tar.gz del codice di deckd e la sua versione."""
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as t:
            for f in col.moduli(CODICE):
                t.add(f, f.name)
        return b.getvalue(), col.versione(CODICE)

    async def ssh(self, dest, comando, dati=b"", attesa=60):
        p = await asyncio.create_subprocess_exec(
            "ssh", "-i", str(DATI / "id_casa_hub"), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={DATI / 'known_hosts'}", dest, "sh -c " + shlex.quote(comando),      # la shell di chi entra puo' essere fish
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(p.communicate(dati), attesa)
        except asyncio.TimeoutError:
            p.kill()
            return 124, "tempo scaduto"
        return p.returncode, out.decode(errors="replace").strip()

    async def distribuisci(self, dest):
        """Installa o aggiorna deckd: controllo, copia, avvio, verifica; se non si ricollega torna alla versione di prima."""
        L = self.distribuzioni[dest] = {"righe": [], "fine": None}
        di = lambda t: (L["righe"].append(t), log("distribuzione", dest, t))
        try:
            rc, out = await self.ssh(dest, "python3 -c 'import sys; print(sys.version_info[:2] >= (3, 10))'; systemctl --user is-system-running; "
                                           "cat ~/.config/carplay-deck/dispositivo.json 2>/dev/null")
            righe = out.splitlines()
            if rc == 255:
                raise RuntimeError("SSH non riuscito: la chiave dell'hub è autorizzata su quella macchina?")
            if "True" not in righe[:1]:
                raise RuntimeError("Serve Python 3.10 o più recente")
            if not any(x in ("running", "degraded") for x in righe[1:2]):
                raise RuntimeError("Servono i servizi utente di systemd")
            di("Macchina compatibile")
            try:
                ident = json.loads(righe[-1])
                nuovo = False
            except ValueError:
                ident, nuovo = {"id": secrets.token_hex(8), "chiave": secrets.token_hex(32)}, True
            tar, ver = self.pacchetto()
            d = self.c["dispositivi"].setdefault(ident["id"], {"nome": dest.split("@")[-1], "chiave": ident["chiave"], "permessi":
                                                               {"luci": True, "comandabile": True}, "ordine": len(self.c["dispositivi"])})
            d["approvato"], d["ssh"] = True, dest
            self.salva()
            if nuovo:
                conf = json.dumps({"hub": {"indirizzi": [x for x in os.environ.get("HUB_INDIRIZZI", "").split(",") if x], "porta": 8771, "impronta": self.impronta}})
                rc, out = await self.ssh(dest, "umask 077; mkdir -p ~/.config/carplay-deck; cd ~/.config/carplay-deck; IFS= read -r a; IFS= read -r b; "
                                               "printf %s \"$a\" > dispositivo.json; [ -e config.json ] || printf %s \"$b\" > config.json",
                                         (json.dumps(ident) + "\n" + conf + "\n").encode())
                if rc:
                    raise RuntimeError("Configurazione non scritta: " + out[-200:])
            rc, out = await self.ssh(dest, "set -e; D=~/.local/share/casa-deck; mkdir -p $D; rm -rf $D/app.nuovo; mkdir $D/app.nuovo; "
                                           "tar xzf - -C $D/app.nuovo; python3 -m py_compile $D/app.nuovo/deckd.py; echo " + ver + " > $D/app.nuovo/VERSIONE", tar)
            if rc:
                raise RuntimeError("Copia non riuscita: " + out[-200:])
            di(f"Copiata la versione {ver}")
            unita = (QUI / "casa-deckd.service").read_bytes()
            adesso = time.time()
            rc, out = await self.ssh(dest, "set -e; D=~/.local/share/casa-deck; U=~/.config/systemd/user; mkdir -p $U; cat > $U/casa-deckd.service; "
                                           "rm -rf $D/app.prec; [ ! -d $D/app ] || mv $D/app $D/app.prec; mv $D/app.nuovo $D/app; "
                                           "systemctl --user disable --now carplay-deckd.service 2>/dev/null || true; "
                                           "systemctl --user daemon-reload; systemctl --user enable -q casa-deckd; systemctl --user restart casa-deckd; "
                                           # senza una sessione grafica i servizi dell'utente si fermano quando si esce da SSH
                                           "systemctl --user -q is-active graphical-session.target || loginctl enable-linger || echo SENZA-LINGER", unita)
            if rc:
                raise RuntimeError("Avvio non riuscito: " + out[-200:])
            if "SENZA-LINGER" in out:
                di("Attenzione: deckd si fermerà alla chiusura di SSH. Su quella macchina serve: sudo loginctl enable-linger")
            for _ in range(40):
                await asyncio.sleep(1)
                v = self.vivi.get(ident["id"])
                if v and v["da"] > adesso and v["versione"] == ver:
                    di("Si è collegato con la versione nuova")
                    L["fine"] = "ok"
                    return
            _, reg = await self.ssh(dest, "journalctl --user -u casa-deckd -n 6 --no-pager -o cat")
            di("Non si è collegato. Ultime righe: " + reg[-400:])
            rc, _ = await self.ssh(dest, "D=~/.local/share/casa-deck; [ -d $D/app.prec ] && rm -rf $D/app && mv $D/app.prec $D/app && "
                                         "systemctl --user restart casa-deckd")
            raise RuntimeError("Rimessa la versione di prima" if rc == 0 else "Non c'era una versione precedente da rimettere")
        except Exception as e:
            di(str(e) if isinstance(e, RuntimeError) else repr(e))
            L["fine"] = "errore"

    # -------------------------------------------------------------- pagina
    def biglietto(self):
        """Indirizzo d'ingresso valido una volta sola per due minuti."""
        ora = time.time()
        self.biglietti = {k: t for k, t in self.biglietti.items() if t > ora}
        b = secrets.token_urlsafe(32)
        self.biglietti[b] = ora + 120
        return "/entra?b=" + b

    def apri_sessione(self, risposta):
        t = secrets.token_urlsafe(32)
        self.sessioni[hashlib.sha256(t.encode()).hexdigest()] = time.time() + 30 * 86400
        risposta.set_cookie("casa", t, max_age=30 * 86400, httponly=True, secure=True, samesite="Strict")
        return risposta

    @web.middleware
    async def guardia(self, request, handler):
        req = request
        t = hashlib.sha256(req.cookies.get("casa", "").encode()).hexdigest()
        dentro = self.sessioni.get(t, 0) > time.time()
        if req.path not in ("/", "/entra", "/api/entra", "/ingresso.js", "/stile.css") and not dentro:
            return web.json_response({"e": "Accesso scaduto"}, status=401)
        if req.method == "POST" and req.headers.get("Origin", "").split("://")[-1] != req.host:
            return web.json_response({"e": "Richiesta da un altro sito"}, status=403)
        req["dentro"] = dentro
        r = await handler(req)
        r.headers.update({"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                          "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; form-action 'none'"})
        return r

    def app(self):
        a = web.Application(middlewares=[self.guardia], client_max_size=1 << 21)   # lo sfondo del box arriva gia' ridotto (JPEG 1024x600)
        a.add_routes([web.get("/", self.w_pagina), web.get("/{f:pagina.js|ingresso.js|stile.css}", self.w_file), web.get("/entra", self.w_biglietto), web.get("/sfondo.jpg", self.w_sfondo), web.post("/api/entra", self.w_entra),
                      web.get("/api/stato", self.w_stato), web.post("/api/{cosa}", self.w_azione)])
        return a

    async def w_pagina(self, req):
        return web.FileResponse(QUI / ("pagina.html" if req["dentro"] else "ingresso.html"))

    async def w_file(self, req):
        return web.FileResponse(QUI / req.match_info["f"])

    async def w_biglietto(self, req):
        if self.biglietti.pop(req.query.get("b", ""), 0) < time.time():
            return web.Response(status=403, text="Questo collegamento è scaduto: aprine uno nuovo dal computer.")
        # una pagina ponte e non un rinvio: col cookie Strict il rinvio partirebbe senza sessione
        return self.apri_sessione(web.Response(content_type="text/html", text='<meta http-equiv="refresh" content="0;url=/">'))

    async def w_entra(self, req):
        ora = time.time()
        self.errori_pw = [t for t in self.errori_pw if t > ora - 300]
        if len(self.errori_pw) >= 8:
            return web.json_response({"e": "Troppi tentativi: riprova tra cinque minuti"}, status=429)
        d = await req.json()
        if not await asyncio.to_thread(controlla_pw, str(d.get("password", ""))[:200], self.c["password"]):
            self.errori_pw.append(ora)
            return web.json_response({"e": "Password sbagliata" if self.c["password"] else "Password non ancora scelta: entra dal computer"}, status=403)
        return self.apri_sessione(web.json_response({}))

    async def w_stato(self, req):
        f = self.fotografia()
        disp = [{"id": i, **{k: v for k, v in d.items() if k != "chiave"}, "vivo": i in self.vivi, "versione": self.vivi.get(i, {}).get("versione", ""),
                 "stato": self.vivi.get(i, {}).get("stato", {})} for i, d in self.c["dispositivi"].items()]
        hb = self.c["homebridge"]
        return web.json_response({**f, "dispositivi": sorted(disp, key=lambda d: d.get("ordine", 0)), "permessi": PERMESSI,
                                  "homebridge": {"url": hb["url"], "utente": hb["utente"], "ha_password": bool(hb["password"])},
                                  "steam": {"ha_chiave": bool(self.c["steam"]["chiave"]), "msg": self.amici_msg},
                                  "calendari": {"icloud_utente": self.c.get("calendari", {}).get("icloud_utente", ""),
                                                "ha_password": bool(self.c.get("calendari", {}).get("icloud_password")),
                                                "ha_link": bool(self.c.get("calendari", {}).get("link")),
                                                "msg": getattr(self, "cal_msg", ""), "n": len(getattr(self, "eventi", []))},
                                  "meteo": self.c.get("meteo", BASE["meteo"]),
                                  "wifi": [w["ssid"] for w in self.c["wifi"]], "ha_password": bool(self.c["password"]),
                                  "sfondo": self.c.get("box", {}).get("sfondo", ""),
                                  "chiave_ssh": (DATI / "id_casa_hub.pub").read_text().strip(), "versione": self.pacchetto()[1],
                                  "distribuzioni": self.distribuzioni})

    async def w_sfondo(self, req):
        p = DATI / "sfondo.jpg"
        return web.FileResponse(p, headers={"Cache-Control": "no-store"}) if p.exists() else web.Response(status=404)

    async def w_azione(self, req):
        d, cosa = await req.json(), req.match_info["cosa"]
        testo = lambda k, n=100: str(d.get(k, "")).strip()[:n]
        e = None
        if cosa == "dispositivo":
            x = self.c["dispositivi"].get(testo("id"))
            if not x:
                return web.json_response({"e": "Computer sconosciuto"}, status=404)
            if d.get("azione") == "elimina":
                v = self.vivi.get(testo("id"))
                if v:
                    v["w"].close()
                del self.c["dispositivi"][testo("id")]
                self.ia_righe.pop(testo("id"), None)
            else:
                x["approvato"] = bool(d.get("approvato", x["approvato"]))
                x["nome"] = testo("nome", 40) or x["nome"]
                if isinstance(d.get("permessi"), dict):
                    x["permessi"] = {k: bool(d["permessi"].get(k)) for k in PERMESSI}
                if d.get("sposta") in (-1, 1):
                    o = sorted(self.c["dispositivi"], key=lambda k: self.c["dispositivi"][k].get("ordine", 0))
                    i = o.index(testo("id"))
                    j = max(0, min(len(o) - 1, i + d["sposta"]))
                    o[i], o[j] = o[j], o[i]
                    for n, k in enumerate(o):
                        self.c["dispositivi"][k]["ordine"] = n
        elif cosa == "homebridge":
            h = self.c["homebridge"]
            if not re.match(r"https?://", testo("url")):
                return web.json_response({"e": "L'indirizzo deve iniziare con http://"}, status=400)
            h["url"], h["utente"] = testo("url"), testo("utente")
            if d.get("password"):
                h["password"] = str(d["password"])[:200]
            self.hb_token = None
            await asyncio.to_thread(self.luci_raccogli)
            e = None if self.s["luci_ok"] else self.s["luci_msg"]
        elif cosa == "steam":
            k = testo("chiave")
            if k and not re.fullmatch(r"[0-9A-Fa-f]{32}", k):
                return web.json_response({"e": "La chiave ha 32 caratteri, da 0 a 9 e da A a F"}, status=400)
            self.c["steam"]["chiave"] = k
            await asyncio.to_thread(self.leggi_amici)
            e = self.amici_msg or None
        elif cosa == "calendari":    # campi vuoti: resta quello salvato; "togli" li cancella
            c = self.c.setdefault("calendari", dict(BASE["calendari"]))
            if d.get("azione") == "togli":
                c.update(icloud_utente="", icloud_password="", link="")
            else:
                c["icloud_utente"] = testo("utente") or c.get("icloud_utente", "")
                if testo("password"):
                    c["icloud_password"] = testo("password")
                if testo("link", 400):
                    if not testo("link", 400).startswith(("https://", "webcal://")):
                        return web.json_response({"e": "Il link deve cominciare con https:// o webcal://"}, status=400)
                    c["link"] = testo("link", 400)
            await asyncio.to_thread(self.leggi_calendari)
            e = self.cal_msg or None
        elif cosa == "meteo":
            l = [x.strip()[:40] for x in testo("luoghi", 300).split(",") if x.strip()][:6]
            if not l:
                return web.json_response({"e": "Scrivi almeno un luogo"}, status=400)
            self.c["meteo"] = l
        elif cosa == "sfondo":     # lo sfondo del box a schermo fermo: la pagina lo manda gia' ridotto a 1024x600
            p = DATI / "sfondo.jpg"
            if d.get("azione") == "togli":
                p.unlink(missing_ok=True)
                self.c.setdefault("box", {})["sfondo"] = ""
            else:
                try:
                    dati = base64.b64decode(str(d.get("dati", "")), validate=True)
                except ValueError:
                    dati = b""
                if not dati.startswith(b"\xff\xd8") or len(dati) > 1_500_000:
                    return web.json_response({"e": "Serve un'immagine JPEG fino a 1,5 MB"}, status=400)
                p.write_bytes(dati)
                self.c.setdefault("box", {})["sfondo"] = hashlib.sha256(dati).hexdigest()[:12]
                log("sfondo del box nuovo", self.c["box"]["sfondo"])
        elif cosa == "wifi":
            s = testo("ssid", 32)
            self.c["wifi"] = [w for w in self.c["wifi"] if w["ssid"] != s]
            if d.get("azione") != "elimina":
                pw = str(d.get("password", ""))
                if not s or not (8 <= len(pw) <= 63):
                    return web.json_response({"e": "Servono il nome della rete e una password da 8 a 63 caratteri"}, status=400)
                self.c["wifi"].append({"ssid": s, "password": pw})
        elif cosa == "password":
            pw = str(d.get("password", ""))
            if len(pw) < 10:
                return web.json_response({"e": "Almeno 10 caratteri"}, status=400)
            self.c["password"] = await asyncio.to_thread(scrypt, pw)
        elif cosa == "distribuisci":
            h = testo("dest")
            if not re.fullmatch(r"[a-z_][a-z0-9_-]*@[A-Za-z0-9.-]+", h):
                return web.json_response({"e": "Scrivilo come utente@indirizzo"}, status=400)
            if self.distribuzioni.get(h, {}).get("fine", "x") is None:
                return web.json_response({"e": "Già in corso"}, status=409)
            self.tieni(self.distribuisci(h))
        else:
            return web.json_response({"e": "Azione sconosciuta"}, status=404)
        self.salva()
        return web.json_response({"e": e} if e else {})

    async def avvia(self):
        r = web.AppRunner(self.app(), access_log=None)
        await r.setup()
        await web.TCPSite(r, "0.0.0.0", 8770, ssl_context=self.tls).start()
        srv = await asyncio.start_server(self.computer, "0.0.0.0", 8771, ssl=self.tls, limit=col.LIMITE)
        log("casa-hub in ascolto, versione", self.pacchetto()[1])
        await asyncio.gather(srv.serve_forever(), self.diffondi(), self.ogni(self.server, 10), self.ogni(self.luci_raccogli, 5),
                             self.ogni(self.leggi_lavori, 20), self.ogni(self.leggi_amici, 60), self.ogni(self.leggi_calendari, 300))


if __name__ == "__main__":
    asyncio.run(Hub().avvia())
