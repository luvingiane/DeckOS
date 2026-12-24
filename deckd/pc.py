"""Questo computer: stato, processi, servizi, ventole e comandi. Solo /proc, /sys e systemd, cosi' gira anche su un Raspberry."""
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path


def _leggi(p, base=""):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return base


# nome del logo su homarr-labs/dashboard-icons, dall'ID di /etc/os-release
LOGHI = {"manjaro": "manjaro-linux", "debian": "debian-linux", "raspbian": "raspberry-pi", "arch": "arch-linux", "ubuntu": "ubuntu-linux", "fedora": "fedora",
         "alpine": "alpine-linux", "nixos": "nixos", "centos": "centos", "windows": "microsoft-windows", "win1": "microsoft-windows",
         "macos": "apple", "linux": "linux", "l26": "linux"}      # i generici in fondo: vince il primo che si trova


def logo_da(so):
    """Il logo dal nome del sistema, dai tag o dall'ostype di Proxmox."""
    so = (so or "").lower()
    return next((l for n, l in LOGHI.items() if n in so), "")


def scheda():
    """Modello della scheda ("Raspberry Pi 2 Model B…"); vuoto sui PC."""
    return _leggi("/proc/device-tree/model").strip("\0")


def sistema():
    d = dict(r.split("=", 1) for r in _leggi("/etc/os-release").splitlines() if "=" in r)
    return {"so": d.get("PRETTY_NAME", platform.system()).strip('"'), "kernel": platform.release(), "arch": platform.machine(),
            "logo": "raspberry-pi" if "Raspberry Pi" in scheda() else LOGHI.get(d.get("ID", "").strip('"'), ""), "nome": socket.gethostname(), "core": os.cpu_count() or 1}


def temperatura():
    """La piu' alta tra i sensori della CPU, in gradi; -1 se non ce n'e'."""
    t = []
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        if _leggi(h / "name") in ("k10temp", "zenpower", "coretemp", "cpu_thermal", "macsmc_soc_die"):
            t += [int(_leggi(f, "0")) / 1000 for f in h.glob("temp*_input")]
    if not t:
        t = [int(_leggi(z / "temp", "0")) / 1000 for z in Path("/sys/class/thermal").glob("thermal_zone*") if "cpu" in _leggi(z / "type").lower()]
    return round(max(t)) if t else -1


# finirli chiuderebbe la sessione, o il deck stesso
PROTETTI = {"systemd", "(sd-pam)", "kwin_wayland", "kwin_wayland_wr", "Xwayland", "ksmserver", "startplasma-way", "dbus-broker", "dbus-broker-lau",
            "dbus-daemon", "login", "sshd", "sddm-helper", "pipewire", "wireplumber", "pipewire-pulse"}
CONFINE = PROTETTI | {"plasmashell", "init"}          # sotto questi comincia un'app: tutti i suoi processi contano insieme
SERVIZI_NOTI = ("pipewire.service", "pipewire-pulse.service", "wireplumber.service", "plasma-plasmashell.service")
MIEI = ("/.config/systemd/user/", "/.local/share/systemd/user/")


def _comando(c, attesa=5):
    try:
        p = subprocess.run(c, capture_output=True, text=True, timeout=attesa, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)


def quanto(mb):
    return f"{mb / 1024:.1f} GB".replace(".", ",") if mb >= 1024 else f"{round(mb)} MB"


def durata(s):
    g, h, m = s // 86400, s // 3600 % 24, s // 60 % 60
    return f"{g} g {h} h" if g else f"{h} h {m} min" if h else f"{m} min"


def gpu():
    """{nome, uso, mem, maxmem, temp, watt} o None. NVIDIA dal suo programma, AMD da /sys."""
    if shutil.which("nvidia-smi"):
        rc, o, _ = _comando(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader,nounits"])
        try:
            n, *v = [x.strip() for x in o.splitlines()[0].split(",")]
            v = [round(float(x)) for x in v]
            return {"nome": n.replace("NVIDIA ", "").replace("GeForce ", ""), "uso": v[0], "mem": v[1], "maxmem": v[2], "temp": v[3], "watt": v[4]}
        except (IndexError, ValueError):
            return None
    for d in Path("/sys/class/drm").glob("card[0-9]/device"):
        if (d / "gpu_busy_percent").exists():
            mb = lambda f: int(_leggi(d / f, "0") or 0) >> 20
            return {"nome": "Grafica AMD", "uso": int(_leggi(d / "gpu_busy_percent", "0")), "mem": mb("mem_info_vram_used"), "maxmem": mb("mem_info_vram_total"), "temp": -1, "watt": -1}
    return None


def ventole():
    """[(nome, giri)] di quelle che girano. Sola lettura."""
    r = []
    for h in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        for f in sorted(h.glob("fan*_input")):
            giri = int(_leggi(f, "0") or 0)
            if giri > 0:
                n = _leggi(str(f).replace("_input", "_label"))
                r.append((n or "Ventola " + re.search(r"fan(\d+)", f.name)[1], giri))
    return r


def dischi():
    """[(dove, % usata, MB liberi)], un volume una volta sola."""
    r, visti = [], set()
    for riga in _leggi("/proc/mounts").splitlines():
        dev, dove, tipo = riga.split()[:3]
        dove = dove.replace("\\040", " ")
        if not dev.startswith("/dev/") or dev in visti or dove.startswith(("/boot", "/snap", "/var/lib")) or tipo in ("squashfs", "vfat"):
            continue
        visti.add(dev)
        try:
            d = os.statvfs(dove)
        except OSError:
            continue
        if d.f_blocks:
            r.append(("Sistema" if dove == "/" else dove.rsplit("/", 1)[-1], round(100 * (1 - d.f_bavail / d.f_blocks)), d.f_bavail * d.f_frsize >> 20))
    return r


def nome_vero(p):
    """Un nome che dica qualcosa: per i contenitori il processo piu' grosso, per gli interpreti lo script."""
    if p["nome"] in ("bwrap", "sh", "bash", "zsh", "fish", "reaper") and p["n"] > 1:
        return p["grosso"][1]
    if re.fullmatch(r"python[\d.]*|node|perl|ruby", p["nome"]):
        for x in _leggi(f"/proc/{p['pid']}/cmdline").split("\0")[1:]:
            if x in ("-c", "-e"):
                break                      # codice sulla riga di comando: non e' un nome
            if x and not x.startswith("-"):
                return x.rsplit("/", 1)[-1][:24]
    return p["nome"]


def servizi():
    """[(unita', attivo, stato)]: quelli messi dall'utente, pochi noti, e tutto cio' che e' in errore."""
    rc, o, _ = _comando(["systemctl", "--user", "show", "-p", "Id,ActiveState,SubState,FragmentPath,Type", "*.service"], 8)
    r = []
    for b in o.split("\n\n"):
        d = dict(x.split("=", 1) for x in b.splitlines() if "=" in x)
        n = d.get("Id", "")
        if not n or n.startswith("app-") or n == "carplay-deckd.service":
            continue
        if any(m in d.get("FragmentPath", "") for m in MIEI) or n in SERVIZI_NOTI or d["ActiveState"] == "failed":
            r.append((n, d["ActiveState"], d["SubState"], d.get("Type", "")))
    return sorted(r, key=lambda x: (x[1] != "failed", x[1] != "active", x[0]))


def servizi_rotti():
    return [x.split()[0] for x in _comando(["systemctl", "--failed", "--no-legend", "--plain"])[1].splitlines() if x.strip()]


def batteria():
    """(carica %, stato in italiano) del portatile, o None. Mouse e tastiere (scope Device) non contano."""
    for d in Path("/sys/class/power_supply").glob("*"):
        if _leggi(d / "type") == "Battery" and _leggi(d / "scope") != "Device" and _leggi(d / "capacity").isdigit():
            return int(_leggi(d / "capacity")), {"Charging": "in carica", "Full": "carica", "Not charging": "collegata"}.get(_leggi(d / "status"), "a batteria")
    return None


class Macchina:
    def __init__(self):
        self.prima, self.fisso = None, sistema()
        self.proc_prima, self.gpu, self.gpu_letta, self.ultimo = ({}, 0.0), None, 0.0, {}
        self.energia = None

    def cpu(self):
        v = [int(x) for x in _leggi("/proc/stat").split("\n", 1)[0].split()[1:9]]
        fermo, tot = v[3] + v[4], sum(v)
        p, self.prima = self.prima, (fermo, tot)
        return round(100 * (1 - (fermo - p[0]) / max(1, tot - p[1]))) if p else 0

    def stato(self):
        m = {r.split(":")[0]: int(r.split()[1]) for r in _leggi("/proc/meminfo").splitlines()}
        d = os.statvfs("/")
        b = batteria()
        self.ultimo = {**self.fisso, "batt": b[0] if b else -1, "batt_stato": b[1] if b else "", "cpu": self.cpu(), "mem": round((m["MemTotal"] - m["MemAvailable"]) / 1024), "maxmem": round(m["MemTotal"] / 1024),
                "disco": round(100 * (1 - d.f_bavail / d.f_blocks)), "temp": temperatura(), "acceso_da": int(float(_leggi("/proc/uptime", "0").split()[0]))}
        return self.ultimo

    # ---------------------------------------------------------------- processi
    def processi(self):
        """App per app (un'app = il suo primo processo e tutti i discendenti): [{pid, inizio, nome, n, cpu, mem, mio}]. cpu = % della macchina."""
        tic, pag, P = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE"), {}
        for d in Path("/proc").glob("[0-9]*"):
            try:
                t = (d / "stat").read_text()
                n, v = t[t.index("(") + 1:t.rindex(")")], t[t.rindex(")") + 2:].split()
                P[int(d.name)] = {"nome": n, "padre": int(v[1]), "tempo": int(v[11]) + int(v[12]), "inizio": int(v[19]),
                                  "mem": int((d / "statm").read_text().split()[1]) * pag / 1048576 - int((d / "statm").read_text().split()[2]) * pag / 1048576,
                                  "uid": d.stat().st_uid}
            except (OSError, ValueError, IndexError):
                pass                       # finito nel frattempo
        ora = time.monotonic()
        (vecchi, quando), self.proc_prima = self.proc_prima, ({k: (p["inizio"], p["tempo"]) for k, p in P.items()}, ora)
        r = {}
        for k, p in P.items():
            if k == 2 or p["padre"] == 2:
                continue                   # thread del kernel
            c = k
            while P[c]["padre"] in P and P[c]["padre"] > 1 and P[P[c]["padre"]]["nome"] not in CONFINE and P[c]["nome"] not in CONFINE:
                c = P[c]["padre"]
            g = r.setdefault(c, {"pid": c, "inizio": P[c]["inizio"], "nome": P[c]["nome"], "n": 0, "cpu": 0.0, "mem": 0.0, "mio": P[c]["uid"] == os.getuid(), "grosso": (0, "")})
            v = vecchi.get(k)
            g["n"] += 1
            g["mem"] += p["mem"]
            g["grosso"] = max(g["grosso"], (p["mem"], p["nome"]))
            if v and v[0] == p["inizio"] and ora > quando:
                g["cpu"] += 100 * (p["tempo"] - v[1]) / tic / (ora - quando) / self.fisso["core"]
        return sorted(r.values(), key=lambda g: (-round(g["cpu"]), -g["mem"]))

    def finisci(self, pid, inizio):
        """SIGTERM, solo se e' ancora lo stesso processo (i numeri si riusano), e' nostro e non regge la sessione."""
        try:
            t = Path(f"/proc/{pid}/stat").read_text()
            nome = t[t.index("(") + 1:t.rindex(")")]
            if int(t[t.rindex(")") + 2:].split()[19]) != inizio:
                return "Il processo è già finito"
            if nome in PROTETTI or pid == os.getpid() or Path(f"/proc/{pid}").stat().st_uid != os.getuid():
                return "Questo processo non si può chiudere"
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            return "Il processo è già finito"

    def riavvia_servizio(self, unita):
        if unita not in [x[0] for x in servizi()]:
            return "Servizio sconosciuto"
        rc, _, e = _comando(["systemctl", "--user", "restart", "--", unita], 30)
        return f"{unita[:-8]}: {e.strip()[:80] or 'non riavviato'}" if rc else None

    # ---------------------------------------------------------------- energia
    def puo(self):
        """{azione: comando} per cio' che il sistema gia' concede a questo utente senza password: da logind, o da sudo (Raspberry)."""
        if self.energia is None:
            self.energia = {}
            for a, m in (("suspend", "CanSuspend"), ("reboot", "CanReboot"), ("poweroff", "CanPowerOff")):
                r = _comando(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", m])[1]
                if '"yes"' in r:
                    self.energia[a] = ["systemctl", a]
                elif '"challenge"' in r and shutil.which("sudo") and "!authenticate" in _comando(["sudo", "-n", "-ll", "/usr/bin/systemctl", a])[1]:
                    self.energia[a] = ["sudo", "-n", "/usr/bin/systemctl", a]
        return self.energia

    def alimentazione(self, cosa):
        if cosa not in self.puo():
            return "Azione non permessa su questo computer"
        rc, _, e = _comando(self.puo()[cosa], 15)
        return e.strip()[:100] or "Non riuscito" if rc else None

    # ---------------------------------------------------------------- finestra del deck (righe: vedi deck/pag_finestra.c)
    def finestra(self, chiave, nome, voce, ospita):
        """voce(op, *dati) -> identificativo da toccare. ospita = il box e' attaccato a questo computer."""
        s = self.ultimo or self.stato()
        if time.monotonic() - self.gpu_letta > 2:
            self.gpu, self.gpu_letta = gpu(), time.monotonic()
        g = self.gpu
        r = [("DET", chiave, nome, "", "", "Acceso", "34d399"), ("DT", "Stato"),
             ("DM", "Processore", f"{s['cpu']}%", s["cpu"]),
             ("DM", "Memoria", f"{quanto(s['mem'])} di {quanto(s['maxmem'])}", round(100 * s["mem"] / s["maxmem"]))]
        if s["temp"] >= 0:
            r.append(("DM", "Temperatura", f"{s['temp']} °C", s["temp"]))
        if s["batt"] >= 0:
            r.append(("DM", "Batteria", f"{s['batt']}% · {s['batt_stato']}", s["batt"], 1))
        if g:
            r += [("DM", g["nome"], f"{g['uso']}%", g["uso"])]
            if g["maxmem"]:
                r.append(("DM", "Memoria video", f"{quanto(g['mem'])} di {quanto(g['maxmem'])}", round(100 * g["mem"] / g["maxmem"])))
            if g["temp"] >= 0:
                r.append(("DM", "Temperatura video", f"{g['temp']} °C" + (f" · {g['watt']} W" if g["watt"] >= 0 else ""), g["temp"]))
        r += [("DS", "Dischi")] + [("DM", n, f"{p}% · {quanto(mb)} liberi", p) for n, p, mb in dischi()[:9]]
        v = ventole()
        if v:
            r += [("DS", "Ventole")] + [("DR", n, f"{x} giri/min") for n, x in v]
        r += [("DS", "Sistema"), ("DR", "Sistema operativo", s["so"]), ("DR", "Kernel", s["kernel"]), ("DR", "Acceso da", durata(s["acceso_da"]))]
        r.append(("DT", "Processi"))
        for p in self.processi()[:24]:
            p["mostra"] = nome_vero(p)
            si = p["mio"] and p["nome"] not in PROTETTI and p["pid"] != os.getpid()
            r.append(("DV", "pc_fn", voce("finisci", p["pid"], p["inizio"]), f"{p['mostra']} · {round(p['cpu'])}% · {quanto(p['mem'])}", -1, int(si), "",
                      f"Chiudere {p['mostra']}?", "I dati non salvati verranno persi."))
        r += [("DT", "Servizi")]
        rotti = servizi_rotti()
        r.append(("DR", "Servizi di sistema", "In errore: " + ", ".join(x.rsplit(".", 1)[0] for x in rotti) if rotti else "Nessun errore"))
        r.append(("DS", "Servizi dell'utente"))
        for n, a, sub, tipo in servizi()[:40]:
            ico = "error" if a == "failed" else "check_circle" if a == "active" else "stop"
            r.append(("DV", "pc_fn", voce("servizio", n), n[:-8], -1, 1, ico, f"{'Riavviare' if a == 'active' else 'Avviare'} {n[:-8]}?", ""))
        lontano = "Per riaccenderlo bisogna staccare e riattaccare la corrente." if "Raspberry Pi" in scheda() else ""
        avviso = lontano or ("Il deck resta scollegato finché non lo riaccendi." if ospita else "I dati non salvati verranno persi.")
        for a, t, i, c in (("suspend", "Sospendi", "bedtime", "60a5fa"), ("reboot", "Riavvia", "restart_alt", "fbbf24"), ("poweroff", "Spegni", "power_settings_new", "f87171")):
            if a in self.puo():
                r.append(("DB", "pc_fn", voce("energia", a), t, i, c, 1, f"{t[:-1] + 'ere' if a == 'suspend' else 'Riavviare' if a == 'reboot' else 'Spegnere'} {nome}?",
                          avviso if a != "reboot" else "I dati non salvati verranno persi." + (" Il deck torna da solo." if ospita else "")))
        return r


if __name__ == "__main__":
    m = Macchina()
    m.stato()
    time.sleep(0.5)
    s = m.stato()
    assert 0 <= s["cpu"] <= 100 and 0 < s["mem"] < s["maxmem"]
    m.processi()
    f = subprocess.Popen(["sleep", "60"])
    time.sleep(0.5)
    P = m.processi()
    assert 0 < sum(p["cpu"] for p in P) <= 101 and not any(p["nome"] == "sleep" and p["pid"] == f.pid for p in P), "il figlio conta nell'app del padre"
    inizio = int(Path(f"/proc/{f.pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    assert m.finisci(f.pid, inizio + 1) and f.poll() is None, "numero riusato: non si tocca"
    assert m.finisci(os.getpid(), 0) and m.finisci(1, int(Path("/proc/1/stat").read_text().rsplit(")", 1)[1].split()[19]))
    assert m.finisci(f.pid, inizio) is None and f.wait(5) == -signal.SIGTERM
    assert m.riavvia_servizio("non-esiste.service") and m.alimentazione("halt") and durata(90061) == "1 g 1 h" and quanto(1536) == "1,5 GB"
    R = m.finestra("pc:x", "Prova", lambda *a: "k", True)
    print(*[" | ".join(str(x) for x in r) for r in R], sep="\n")
    print("ok", s)
