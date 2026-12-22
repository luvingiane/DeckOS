"""Quanto resta degli abbonamenti IA, e quando avvisare. Claude: `/usage` della CLI ufficiale (non consuma token, serve `claude auth login`).
Codex: codexbar. Da codexbar si tengono solo percentuali e scadenze: l'e-mail che restituisce non si salva."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MESI = "jan feb mar apr may jun jul aug sep oct nov dec".split()
GIORNI = "lun mar mer gio ven sab dom".split()
DURATE = {300: "5 ore", 10080: "Settimana", 43200: "30 giorni"}


def scadenza(t, adesso=None):
    """Epoch da 'Dec 21, 1:59pm (Europe/Rome)' o '1pm'; 0 se non si capisce."""
    m = re.search(r"(?:([A-Z][a-z]{2})[a-z]* (\d{1,2})(?:, (\d{4}))?(?:,| at)? )?(\d{1,2})(?::(\d\d))? ?([ap])m(?: \(([\w/+-]+)\))?", t)
    if not m:
        return 0
    mese, g, anno, h, mi, ap, tz = m.groups()
    try:
        ora = datetime.fromtimestamp(adesso or time.time(), ZoneInfo(tz) if tz else None).astimezone(ZoneInfo(tz) if tz else None)
        d = ora.replace(hour=int(h) % 12 + 12 * (ap == "p"), minute=int(mi or 0), second=0, microsecond=0)
        if mese:
            d = d.replace(year=int(anno or ora.year), month=MESI.index(mese.lower()) + 1, day=int(g))
            if not anno and d < ora - timedelta(days=180):
                d = d.replace(year=d.year + 1)
        elif d < ora:
            d += timedelta(days=1)
        return int(d.timestamp())
    except (ValueError, KeyError, OSError):
        return 0


def leggi_testo(t, adesso=None):
    """Finestre [{nome, usato, fine}] dal testo di /usage; vuoto se la CLI non e' collegata."""
    r = []
    for quale, modello, usato, fine in re.findall(r"^Current (session|week)(?: \(([^)]*)\))?: (\d+)% used(?: · resets (.*))?$", t, re.M):
        nome = "5 ore" if quale == "session" else "Settimana" if modello in ("", "all models") else f"Settimana {modello.removesuffix(' only')}"
        r.append({"nome": nome, "usato": min(100, int(usato)), "fine": scadenza(fine, adesso)})
    return r


def claude():
    exe = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    if not os.path.exists(exe):
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    p = subprocess.run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--setting-sources", ""],
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env, cwd=os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    f = leggi_testo(str(json.loads(p.stdout).get("result", "")))
    if f:
        return {"finestre": f, "stato": ""}
    a = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, env=env)
    return {"finestre": [], "stato": "" if json.loads(a.stdout).get("loggedIn") else "accedi"}


def codex():
    exe = shutil.which("codexbar") or str(Path.home() / ".local/bin/codexbar")
    if not os.path.exists(exe):
        return None
    p = subprocess.run([exe, "usage", "--provider", "codex", "--json"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    u = json.loads(p.stdout)[0].get("usage") or {}
    f = []
    for w in (u.get("primary"), u.get("secondary")):
        if w and w.get("usedPercent") is not None:
            t = w.get("resetsAt")
            m = w.get("windowMinutes") or 0
            f.append({"nome": DURATE.get(m) or f"{round(m / 60)} ore", "usato": min(100, int(w["usedPercent"])),
                      "fine": int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()) if t else 0})
    return {"finestre": f, "stato": ""}


def quando(fine, adesso=None):
    a, d = datetime.fromtimestamp(adesso or time.time()), datetime.fromtimestamp(fine)
    ore = f"{d:%H:%M}"
    return f"alle {ore}" if a.date() == d.date() else f"domani alle {ore}" if (d.date() - a.date()).days == 1 else f"{GIORNI[d.weekday()]} {d.day} alle {ore}"


class Limiti:
    def __init__(self, cartella, avvisa, fonti=None, log=print):
        self.file, self.avvisa, self.log = Path(cartella) / "limiti.json", avvisa, log
        self.fonti = fonti or {"Claude": claude, "Codex": codex}
        try:
            self.dati = json.loads(self.file.read_text())      # sopravvive ai riavvii: niente avvisi doppi ne' persi
        except (OSError, ValueError):
            self.dati = {}
        self.letti = 0

    def aggiorna(self, adesso=None):
        """Ogni minuto: le scadenze; ogni cinque: una lettura nuova. Se una fonte fallisce resta l'ultima lettura buona."""
        ora = adesso or time.time()
        prima = json.dumps(self.dati)
        for chi, d in self.dati.items():
            for f in d["finestre"]:
                if f["fine"] and f["fine"] <= ora:
                    if ora - f["fine"] < 3600:                 # a PC spento da ore la notizia e' vecchia
                        self.avvisa(f"{chi}: {f['nome']}", "Limite rinnovato, di nuovo al 100%")
                    f.update(usato=0, fine=0, finito=False)
        if ora - self.letti >= 300:
            self.letti = ora
            for chi, leggi in self.fonti.items():
                try:
                    n = leggi()
                except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, subprocess.TimeoutExpired) as e:
                    self.log("limiti", chi, "non letti:", type(e).__name__)
                    continue
                v = self.dati.get(chi, {"finestre": []})
                if n is None or not n["finestre"] and not n["stato"]:
                    continue
                if not n["finestre"]:                          # scollegato: l'ultima lettura resta, con la sua ora
                    self.dati[chi] = {**v, "stato": n["stato"], "alle": v.get("alle", 0)}
                    continue
                vecchie = {f["nome"]: f for f in v["finestre"]}
                for f in n["finestre"]:
                    if f["fine"] and f["fine"] <= ora:         # lettura rimasta indietro rispetto alla scadenza
                        f.update(usato=0, fine=0)
                    f["finito"] = f["usato"] >= 100
                    if f["finito"] and not vecchie.get(f["nome"], {}).get("finito"):
                        self.avvisa(f"{chi}: {f['nome']}", "Limite esaurito" + (f", torna {quando(f['fine'], ora)}" if f["fine"] else ""))
                self.dati[chi] = {**n, "alle": int(ora)}
        if json.dumps(self.dati) != prima:
            t = self.file.with_suffix(".tmp")
            t.write_text(json.dumps(self.dati))
            t.replace(self.file)


def unisci(tanti):
    """Lo stesso abbonamento visto da piu' PC: vale la lettura piu' recente."""
    r = {}
    for d in tanti:
        for chi, x in (d or {}).items():
            if chi not in r or (bool(x["finestre"]), x.get("alle", 0)) > (bool(r[chi]["finestre"]), r[chi].get("alle", 0)):
                r[chi] = x
    return r


def righe(dati, adesso=None):
    """Per il deck: (chi, finestra, % rimasta o -1, nota)."""
    ora, r = adesso or time.time(), []
    for chi, d in sorted(dati.items()):
        vecchia = d.get("alle", 0) and ora - d["alle"] > 1200
        for f in d["finestre"]:
            nota = f"letto {quando(d['alle'], ora)}" if vecchia else f"si rinnova {quando(f['fine'], ora)}" if f["fine"] else ""
            r.append((chi, f["nome"], 100 - f["usato"], nota))
        if not d["finestre"] and d.get("stato") == "accedi":
            r.append((chi, "", -1, "La CLI non ha fatto l'accesso"))
    return r


if __name__ == "__main__":
    import tempfile
    os.environ["TZ"] = "Europe/Rome"
    time.tzset()
    T = datetime(2026, 12, 21, 10, 40, tzinfo=ZoneInfo("Europe/Rome")).timestamp()
    s = "You are currently using your subscription to power your Claude Code usage\n\nCurrent session: 88% used · resets Dec 21, 1pm (Europe/Rome)\n" \
        "Current week (all models): 68% used · resets Dec 21, 11:00pm (Europe/Rome)\nCurrent week (Sonnet only): 3% used\n"
    f = leggi_testo(s, T)
    assert [(x["nome"], x["usato"]) for x in f] == [("5 ore", 88), ("Settimana", 68), ("Settimana Sonnet", 3)]
    assert f[0]["fine"] == T + 8400 and quando(f[0]["fine"], T) == "alle 13:00" and f[2]["fine"] == 0
    assert scadenza("Jan 2 at 9:30am (Europe/Rome)", T) > T and scadenza("9am", T) > T and scadenza("boh", T) == 0
    assert leggi_testo("Estimated cost: $0.0000") == []
    with tempfile.TemporaryDirectory() as d:
        A, L = [], {"usato": 40, "fine": T + 1000}
        fonte = lambda: {"finestre": [{"nome": "5 ore", **L}], "stato": ""}
        q = Limiti(d, lambda *a: A.append(a[1]), {"Claude": fonte})
        q.aggiorna(T)
        assert not A
        L["usato"] = 100
        q.aggiorna(T + 300)
        q.aggiorna(T + 600)
        assert len(A) == 1 and A[0].startswith("Limite esaurito, torna alle"), A
        q = Limiti(d, lambda *a: A.append(a[1]), {"Claude": fonte})             # riavvio: l'esaurito non si ripete
        q.aggiorna(T + 700)
        assert len(A) == 1
        q.aggiorna(T + 1001)                                                     # la CLI risponde ancora coi numeri vecchi
        q.aggiorna(T + 1400)
        assert A[1:] == ["Limite rinnovato, di nuovo al 100%"] and righe(q.dati, T + 1400)[0][2] == 100, (A, q.dati)
        q.fonti = {"Claude": lambda: json.loads("rotto")}
        q.log = lambda *a: None
        q.aggiorna(T + 3000)
        assert righe(q.dati, T + 3000)[0][3].startswith("letto")
    print("ok", {k: (v() or {}) for k, v in (("Claude", claude), ("Codex", codex))})
