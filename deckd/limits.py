"""What is left of the AI subscriptions, and when to alert. Claude: `/usage` of the official CLI (uses no tokens, needs `claude auth login`).
Codex: codexbar. From codexbar only percentages and expiry times are kept: the e-mail it returns is not saved."""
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

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DAYS = "lun mar mer gio ven sab dom".split()
DURATIONS = {300: "5 hours", 10080: "Settimana", 43200: "30 days"}


def expiry(t, current_time=None):
    """Epoch from 'Dec 21, 1:59pm (Europe/Rome)' or '1pm'; 0 if not understood."""
    m = re.search(r"(?:([A-Z][a-z]{2})[a-z]* (\d{1,2})(?:, (\d{4}))?(?:,| at)? )?(\d{1,2})(?::(\d\d))? ?([ap])m(?: \(([\w/+-]+)\))?", t)
    if not m:
        return 0
    month, g, year, h, mi, ap, tz = m.groups()
    try:
        now = datetime.fromtimestamp(current_time or time.time(), ZoneInfo(tz) if tz else None).astimezone(ZoneInfo(tz) if tz else None)
        d = now.replace(hour=int(h) % 12 + 12 * (ap == "p"), minute=int(mi or 0), second=0, microsecond=0)
        if month:
            d = d.replace(year=int(year or now.year), month=MONTHS.index(month.lower()) + 1, day=int(g))
            if not year and d < now - timedelta(days=180):
                d = d.replace(year=d.year + 1)
        elif d < now:
            d += timedelta(days=1)
        return int(d.timestamp())
    except (ValueError, KeyError, OSError):
        return 0


def read_text(t, current_time=None):
    """Windows [{name, used, end}] from the /usage text; empty if the CLI is not connected."""
    r = []
    for which, model, used, end in re.findall(r"^Current (session|week)(?: \(([^)]*)\))?: (\d+)% used(?: · resets (.*))?$", t, re.M):
        name = "5 hours" if which == "session" else "Settimana" if model in ("", "all models") else f"Settimana {model.removesuffix(' only')}"
        r.append({"name": name, "used": min(100, int(used)), "end": expiry(end, current_time)})
    return r


def claude():
    exe = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    if not os.path.exists(exe):
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    p = subprocess.run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--setting-sources", ""],
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env, cwd=os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    f = read_text(str(json.loads(p.stdout).get("result", "")))
    if f:
        return {"windows": f, "state": ""}
    a = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, env=env)
    return {"windows": [], "state": "" if json.loads(a.stdout).get("loggedIn") else "login"}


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
            f.append({"name": DURATIONS.get(m) or f"{round(m / 60)} hours", "used": min(100, int(w["usedPercent"])),
                      "end": int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()) if t else 0})
    return {"windows": f, "state": ""}


def when(end, current_time=None):
    a, d = datetime.fromtimestamp(current_time or time.time()), datetime.fromtimestamp(end)
    hours = f"{d:%H:%M}"
    return f"at {hours}" if a.date() == d.date() else f"tomorrow at {hours}" if (d.date() - a.date()).days == 1 else f"{DAYS[d.weekday()]} {d.day} at {hours}"


class Limits:
    def __init__(self, folder, notify, sources=None, log=print):
        self.file, self.notify, self.log = Path(folder) / "limits.json", notify, log
        self.sources = sources or {"Claude": claude, "Codex": codex}
        try:
            self.data = json.loads(self.file.read_text())      # survives restarts: no double or lost alerts
        except (OSError, ValueError):
            self.data = {}
        self.read = 0

    def update(self, current_time=None):
        """Every minute: the expiry times; every five: a new reading. If a source fails the last good reading stays."""
        now = current_time or time.time()
        before = json.dumps(self.data)
        for chi, d in self.data.items():
            for f in d["windows"]:
                if f["end"] and f["end"] <= now:
                    if now - f["end"] < 3600:                 # with the PC off for hours the news is old
                        self.notify(f"{chi}: {f['name']}", "Limit renewed, back to 100%")
                    f.update(used=0, end=0, finished=False)
        if now - self.read >= 300:
            self.read = now
            for chi, read in self.sources.items():
                try:
                    n = read()
                except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, subprocess.TimeoutExpired) as e:
                    self.log("limits", chi, "not read:", type(e).__name__)
                    continue
                v = self.data.get(chi, {"windows": []})
                if n is None or not n["windows"] and not n["state"]:
                    continue
                if not n["windows"]:                          # disconnected: the last reading stays, with its time
                    self.data[chi] = {**v, "state": n["state"], "alle": v.get("alle", 0)}
                    continue
                stale = {f["name"]: f for f in v["windows"]}
                for f in n["windows"]:
                    if f["end"] and f["end"] <= now:         # reading left behind the expiry
                        f.update(used=0, end=0)
                    f["finished"] = f["used"] >= 100
                    if f["finished"] and not stale.get(f["name"], {}).get("finished"):
                        self.notify(f"{chi}: {f['name']}", "Limit reached" + (f", back {when(f['end'], now)}" if f["end"] else ""))
                self.data[chi] = {**n, "alle": int(now)}
        if json.dumps(self.data) != before:
            t = self.file.with_suffix(".tmp")
            t.write_text(json.dumps(self.data))
            t.replace(self.file)


def join(many):
    """The same subscription seen from several PCs: the most recent reading counts."""
    r = {}
    for d in many:
        for chi, x in (d or {}).items():
            if chi not in r or (bool(x["windows"]), x.get("alle", 0)) > (bool(r[chi]["windows"]), r[chi].get("alle", 0)):
                r[chi] = x
    return r


def rows(data, current_time=None):
    """For the deck: (who, window, % left or -1, note)."""
    now, r = current_time or time.time(), []
    for chi, d in sorted(data.items()):
        old = d.get("alle", 0) and now - d["alle"] > 1200
        for f in d["windows"]:
            note = f"read {when(d['alle'], now)}" if old else f"renews {when(f['end'], now)}" if f["end"] else ""
            r.append((chi, f["name"], 100 - f["used"], note))
        if not d["windows"] and d.get("state") == "login":
            r.append((chi, "", -1, "The CLI is not logged in"))
    return r


if __name__ == "__main__":
    import tempfile
    os.environ["TZ"] = "Europe/Rome"
    time.tzset()
    T = datetime(2026, 12, 21, 10, 40, tzinfo=ZoneInfo("Europe/Rome")).timestamp()
    s = "You are currently using your subscription to power your Claude Code usage\n\nCurrent session: 88% used · resets Dec 21, 1pm (Europe/Rome)\n" \
        "Current week (all models): 68% used · resets Dec 21, 11:00pm (Europe/Rome)\nCurrent week (Sonnet only): 3% used\n"
    f = read_text(s, T)
    assert [(x["name"], x["used"]) for x in f] == [("5 hours", 88), ("Settimana", 68), ("Settimana Sonnet", 3)]
    assert f[0]["end"] == T + 8400 and when(f[0]["end"], T) == "at 13:00" and f[2]["end"] == 0
    assert expiry("Jan 2 at 9:30am (Europe/Rome)", T) > T and expiry("9am", T) > T and expiry("boh", T) == 0
    assert read_text("Estimated cost: $0.0000") == []
    with tempfile.TemporaryDirectory() as d:
        A, L = [], {"used": 40, "end": T + 1000}
        source = lambda: {"windows": [{"name": "5 hours", **L}], "state": ""}
        q = Limits(d, lambda *a: A.append(a[1]), {"Claude": source})
        q.update(T)
        assert not A
        L["used"] = 100
        q.update(T + 300)
        q.update(T + 600)
        assert len(A) == 1 and A[0].startswith("Limit reached, back at"), A
        q = Limits(d, lambda *a: A.append(a[1]), {"Claude": source})             # restart: the exhausted alert does not repeat
        q.update(T + 700)
        assert len(A) == 1
        q.update(T + 1001)                                                     # the CLI still answers with the old numbers
        q.update(T + 1400)
        assert A[1:] == ["Limit renewed, back to 100%"] and rows(q.data, T + 1400)[0][2] == 100, (A, q.data)
        q.sources = {"Claude": lambda: json.loads("broken")}
        q.log = lambda *a: None
        q.update(T + 3000)
        assert rows(q.data, T + 3000)[0][3].startswith("read")
    print("ok", {k: (v() or {}) for k, v in (("Claude", claude), ("Codex", codex))})
