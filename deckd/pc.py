"""This computer: state, processes, services, fans and commands. Only /proc, /sys and systemd, so it runs on a Raspberry too."""
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path


def _read(p, base=""):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return base


# logo name on homarr-labs/dashboard-icons, from the ID in /etc/os-release
LOGOS = {"manjaro": "manjaro-linux", "debian": "debian-linux", "raspbian": "raspberry-pi", "arch": "arch-linux", "ubuntu": "ubuntu-linux", "fedora": "fedora",
         "alpine": "alpine-linux", "nixos": "nixos", "centos": "centos", "windows": "microsoft-windows", "win1": "microsoft-windows",
         "macos": "apple", "linux": "linux", "l26": "linux"}      # the generic ones at the end: the first one found wins


def logo_since(so):
    """The logo from the system name, the tags or Proxmox's ostype."""
    so = (so or "").lower()
    return next((l for n, l in LOGOS.items() if n in so), "")


def card():
    """Board model ("Raspberry Pi 2 Model B…"); empty on PCs."""
    return _read("/proc/device-tree/model").strip("\0")


def system():
    d = dict(r.split("=", 1) for r in _read("/etc/os-release").splitlines() if "=" in r)
    return {"so": d.get("PRETTY_NAME", platform.system()).strip('"'), "kernel": platform.release(), "arch": platform.machine(),
            "logo": "raspberry-pi" if "Raspberry Pi" in card() else LOGOS.get(d.get("ID", "").strip('"'), ""), "name": socket.gethostname(), "core": os.cpu_count() or 1}


def temp():
    """The highest of the CPU sensors, in degrees; -1 if there are none."""
    t = []
    for h in Path("/sys/class/hwmon").glob("hwmon*"):
        if _read(h / "name") in ("k10temp", "zenpower", "coretemp", "cpu_thermal", "macsmc_soc_die"):
            t += [int(_read(f, "0")) / 1000 for f in h.glob("temp*_input")]
    if not t:
        t = [int(_read(z / "temp", "0")) / 1000 for z in Path("/sys/class/thermal").glob("thermal_zone*") if "cpu" in _read(z / "type").lower()]
    return round(max(t)) if t else -1


# finishing them would close the session, or the deck itself
PROTECTED = {"systemd", "(sd-pam)", "kwin_wayland", "kwin_wayland_wr", "Xwayland", "ksmserver", "startplasma-way", "dbus-broker", "dbus-broker-lau",
            "dbus-daemon", "login", "sshd", "sddm-helper", "pipewire", "wireplumber", "pipewire-pulse"}
EDGE = PROTECTED | {"plasmashell", "init"}          # below these an app starts: all its processes count together
SERVICES_KNOWN = ("pipewire.service", "pipewire-pulse.service", "wireplumber.service", "plasma-plasmashell.service")
MY = ("/.config/systemd/user/", "/.local/share/systemd/user/")


def _command(c, waiting=5):
    try:
        p = subprocess.run(c, capture_output=True, text=True, timeout=waiting, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, "", str(e)


def amount(mb):
    return f"{mb / 1024:.1f} GB".replace(".", ",") if mb >= 1024 else f"{round(mb)} MB"


def duration(s):
    g, h, m = s // 86400, s // 3600 % 24, s // 60 % 60
    return f"{g} g {h} h" if g else f"{h} h {m} min" if h else f"{m} min"


def gpu():
    """{name, use, mem, maxmem, temp, watt} or None. NVIDIA from its program, AMD from /sys."""
    if shutil.which("nvidia-smi"):
        rc, o, _ = _command(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader,nounits"])
        try:
            n, *v = [x.strip() for x in o.splitlines()[0].split(",")]
            v = [round(float(x)) for x in v]
            return {"name": n.replace("NVIDIA ", "").replace("GeForce ", ""), "use": v[0], "mem": v[1], "maxmem": v[2], "temp": v[3], "watt": v[4]}
        except (IndexError, ValueError):
            return None
    for d in Path("/sys/class/drm").glob("card[0-9]/device"):
        if (d / "gpu_busy_percent").exists():
            mb = lambda f: int(_read(d / f, "0") or 0) >> 20
            return {"name": "AMD graphics", "use": int(_read(d / "gpu_busy_percent", "0")), "mem": mb("mem_info_vram_used"), "maxmem": mb("mem_info_vram_total"), "temp": -1, "watt": -1}
    return None


def fans():
    """[(name, rpm)] of the ones spinning. Read only."""
    r = []
    for h in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        for f in sorted(h.glob("fan*_input")):
            rpm = int(_read(f, "0") or 0)
            if rpm > 0:
                n = _read(str(f).replace("_input", "_label"))
                r.append((n or "Fan " + re.search(r"fan(\d+)", f.name)[1], rpm))
    return r


def disks():
    """[(where, % used, MB free)], each volume only once."""
    r, seen = [], set()
    for row in _read("/proc/mounts").splitlines():
        dev, where, kind = row.split()[:3]
        where = where.replace("\\040", " ")
        if not dev.startswith("/dev/") or dev in seen or where.startswith(("/boot", "/snap", "/var/lib")) or kind in ("squashfs", "vfat"):
            continue
        seen.add(dev)
        try:
            d = os.statvfs(where)
        except OSError:
            continue
        if d.f_blocks:
            r.append(("System" if where == "/" else where.rsplit("/", 1)[-1], round(100 * (1 - d.f_bavail / d.f_blocks)), d.f_bavail * d.f_frsize >> 20))
    return r


def name_real(p):
    """A meaningful name: for containers the biggest process, for interpreters the script."""
    if p["name"] in ("bwrap", "sh", "bash", "zsh", "fish", "reaper") and p["n"] > 1:
        return p["grosso"][1]
    if re.fullmatch(r"python[\d.]*|node|perl|ruby", p["name"]):
        for x in _read(f"/proc/{p['pid']}/cmdline").split("\0")[1:]:
            if x in ("-c", "-e"):
                break                      # code on the command line: not a name
            if x and not x.startswith("-"):
                return x.rsplit("/", 1)[-1][:24]
    return p["name"]


def services():
    """[(unit, active, state)]: the ones added by the user, a few known ones, and everything that failed."""
    rc, o, _ = _command(["systemctl", "--user", "show", "-p", "Id,ActiveState,SubState,FragmentPath,Type", "*.service"], 8)
    r = []
    for b in o.split("\n\n"):
        d = dict(x.split("=", 1) for x in b.splitlines() if "=" in x)
        n = d.get("Id", "")
        if not n or n.startswith("app-") or n == "carplay-deckd.service":
            continue
        if any(m in d.get("FragmentPath", "") for m in MY) or n in SERVICES_KNOWN or d["ActiveState"] == "failed":
            r.append((n, d["ActiveState"], d["SubState"], d.get("Type", "")))
    return sorted(r, key=lambda x: (x[1] != "failed", x[1] != "active", x[0]))


def services_broken():
    return [x.split()[0] for x in _command(["systemctl", "--failed", "--no-legend", "--plain"])[1].splitlines() if x.strip()]


def battery():
    """(charge %, state) of the laptop, or None. Mice and keyboards (Device scope) do not count."""
    for d in Path("/sys/class/power_supply").glob("*"):
        if _read(d / "type") == "Battery" and _read(d / "scope") != "Device" and _read(d / "capacity").isdigit():
            return int(_read(d / "capacity")), {"Charging": "charging", "Full": "load", "Not charging": "connected"}.get(_read(d / "status"), "on battery")
    return None


class Machine:
    def __init__(self):
        self.before, self.fixed = None, system()
        self.proc_before, self.gpu, self.gpu_read, self.last = ({}, 0.0), None, 0.0, {}
        self.energy = None

    def cpu(self):
        v = [int(x) for x in _read("/proc/stat").split("\n", 1)[0].split()[1:9]]
        stopped, tot = v[3] + v[4], sum(v)
        p, self.before = self.before, (stopped, tot)
        return round(100 * (1 - (stopped - p[0]) / max(1, tot - p[1]))) if p else 0

    def state(self):
        m = {r.split(":")[0]: int(r.split()[1]) for r in _read("/proc/meminfo").splitlines()}
        d = os.statvfs("/")
        b = battery()
        self.last = {**self.fixed, "batt": b[0] if b else -1, "batt_state": b[1] if b else "", "cpu": self.cpu(), "mem": round((m["MemTotal"] - m["MemAvailable"]) / 1024), "maxmem": round(m["MemTotal"] / 1024),
                "disk": round(100 * (1 - d.f_bavail / d.f_blocks)), "temp": temp(), "on_since": int(float(_read("/proc/uptime", "0").split()[0]))}
        return self.last

    # ---------------------------------------------------------------- processes
    def processes(self):
        """App by app (an app = its first process and all its descendants): [{pid, start, name, n, cpu, mem, mine}]. cpu = % of the machine."""
        tic, page, P = os.sysconf("SC_CLK_TCK"), os.sysconf("SC_PAGE_SIZE"), {}
        for d in Path("/proc").glob("[0-9]*"):
            try:
                t = (d / "stat").read_text()
                n, v = t[t.index("(") + 1:t.rindex(")")], t[t.rindex(")") + 2:].split()
                P[int(d.name)] = {"name": n, "padre": int(v[1]), "elapsed": int(v[11]) + int(v[12]), "start": int(v[19]),
                                  "mem": int((d / "statm").read_text().split()[1]) * page / 1048576 - int((d / "statm").read_text().split()[2]) * page / 1048576,
                                  "uid": d.stat().st_uid}
            except (OSError, ValueError, IndexError):
                pass                       # ended in the meantime
        now = time.monotonic()
        (old, when), self.proc_before = self.proc_before, ({k: (p["start"], p["elapsed"]) for k, p in P.items()}, now)
        r = {}
        for k, p in P.items():
            if k == 2 or p["padre"] == 2:
                continue                   # kernel thread
            c = k
            while P[c]["padre"] in P and P[c]["padre"] > 1 and P[P[c]["padre"]]["name"] not in EDGE and P[c]["name"] not in EDGE:
                c = P[c]["padre"]
            g = r.setdefault(c, {"pid": c, "start": P[c]["start"], "name": P[c]["name"], "n": 0, "cpu": 0.0, "mem": 0.0, "mine": P[c]["uid"] == os.getuid(), "grosso": (0, "")})
            v = old.get(k)
            g["n"] += 1
            g["mem"] += p["mem"]
            g["grosso"] = max(g["grosso"], (p["mem"], p["name"]))
            if v and v[0] == p["start"] and now > when:
                g["cpu"] += 100 * (p["elapsed"] - v[1]) / tic / (now - when) / self.fixed["core"]
        return sorted(r.values(), key=lambda g: (-round(g["cpu"]), -g["mem"]))

    def finish(self, pid, start):
        """SIGTERM, only if it is still the same process (numbers get reused), it is ours and it does not hold the session."""
        try:
            t = Path(f"/proc/{pid}/stat").read_text()
            name = t[t.index("(") + 1:t.rindex(")")]
            if int(t[t.rindex(")") + 2:].split()[19]) != start:
                return "The process has already ended"
            if name in PROTECTED or pid == os.getpid() or Path(f"/proc/{pid}").stat().st_uid != os.getuid():
                return "This process cannot be closed"
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            return "The process has already ended"

    def restart_service(self, unit):
        if unit not in [x[0] for x in services()]:
            return "Unknown service"
        rc, _, e = _command(["systemctl", "--user", "restart", "--", unit], 30)
        return f"{unit[:-8]}: {e.strip()[:80] or 'not restarted'}" if rc else None

    # ---------------------------------------------------------------- power
    def can(self):
        """{action: command} for what the system already allows this user without a password: from logind, or from sudo (Raspberry)."""
        if self.energy is None:
            self.energy = {}
            for a, m in (("suspend", "CanSuspend"), ("reboot", "CanReboot"), ("poweroff", "CanPowerOff")):
                r = _command(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", m])[1]
                if '"yes"' in r:
                    self.energy[a] = ["systemctl", a]
                elif '"challenge"' in r and shutil.which("sudo") and "!authenticate" in _command(["sudo", "-n", "-ll", "/usr/bin/systemctl", a])[1]:
                    self.energy[a] = ["sudo", "-n", "/usr/bin/systemctl", a]
        return self.energy

    def power(self, what):
        if what not in self.can():
            return "Action not allowed on this computer"
        rc, _, e = _command(self.can()[what], 15)
        return e.strip()[:100] or "Failed" if rc else None

    # ---------------------------------------------------------------- the deck's window (rows: see deck/page_window.c)
    def window(self, key, name, voice, host):
        """voice(op, *data) -> id to tap. host = the box is attached to this computer."""
        s = self.last or self.state()
        if time.monotonic() - self.gpu_read > 2:
            self.gpu, self.gpu_read = gpu(), time.monotonic()
        g = self.gpu
        r = [("DET", key, name, "", "", "On", "34d399"), ("DT", "Status"),
             ("DM", "Processore", f"{s['cpu']}%", s["cpu"]),
             ("DM", "Memoria", f"{amount(s['mem'])} of {amount(s['maxmem'])}", round(100 * s["mem"] / s["maxmem"]))]
        if s["temp"] >= 0:
            r.append(("DM", "Temperature", f"{s['temp']} °C", s["temp"]))
        if s["batt"] >= 0:
            r.append(("DM", "Battery", f"{s['batt']}% · {s['batt_state']}", s["batt"], 1))
        if g:
            r += [("DM", g["name"], f"{g['use']}%", g["use"])]
            if g["maxmem"]:
                r.append(("DM", "Memoria video", f"{amount(g['mem'])} of {amount(g['maxmem'])}", round(100 * g["mem"] / g["maxmem"])))
            if g["temp"] >= 0:
                r.append(("DM", "GPU temperature", f"{g['temp']} °C" + (f" · {g['watt']} W" if g["watt"] >= 0 else ""), g["temp"]))
        r += [("DS", "Disks")] + [("DM", n, f"{p}% · {amount(mb)} liberi", p) for n, p, mb in disks()[:9]]
        v = fans()
        if v:
            r += [("DS", "Fans")] + [("DR", n, f"{x} rpm") for n, x in v]
        r += [("DS", "System"), ("DR", "Operating system", s["so"]), ("DR", "Kernel", s["kernel"]), ("DR", "Up since", duration(s["on_since"]))]
        r.append(("DT", "Processes"))
        for p in self.processes()[:24]:
            p["show"] = name_real(p)
            si = p["mine"] and p["name"] not in PROTECTED and p["pid"] != os.getpid()
            r.append(("DV", "pc_fn", voice("finish", p["pid"], p["start"]), f"{p['show']} · {round(p['cpu'])}% · {amount(p['mem'])}", -1, int(si), "",
                      f"Close {p['show']}?", "Unsaved data will be lost."))
        r += [("DT", "Services")]
        broken = services_broken()
        r.append(("DR", "System services", "Failed: " + ", ".join(x.rsplit(".", 1)[0] for x in broken) if broken else "No errors"))
        r.append(("DS", "User services"))
        for n, a, sub, kind in services()[:40]:
            ico = "error" if a == "failed" else "check_circle" if a == "active" else "stop"
            r.append(("DV", "pc_fn", voice("service", n), n[:-8], -1, 1, ico, f"{'Restart' if a == 'active' else 'Start'} {n[:-8]}?", ""))
        far = "To turn it back on, unplug and replug the power." if "Raspberry Pi" in card() else ""
        alert = far or ("The deck stays disconnected until you turn it back on." if host else "Unsaved data will be lost.")
        for a, t, i, c in (("suspend", "Suspend", "bedtime", "60a5fa"), ("reboot", "Restart", "restart_alt", "fbbf24"), ("poweroff", "Shut down", "power_settings_new", "f87171")):
            if a in self.can():
                r.append(("DB", "pc_fn", voice("energy", a), t, i, c, 1, f"{t if a == 'suspend' else 'Restart' if a == 'reboot' else 'Shut down'} {name}?",
                          alert if a != "reboot" else "Unsaved data will be lost." + (" The deck comes back by itself." if host else "")))
        return r


if __name__ == "__main__":
    m = Machine()
    m.state()
    time.sleep(0.5)
    s = m.state()
    assert 0 <= s["cpu"] <= 100 and 0 < s["mem"] < s["maxmem"]
    m.processes()
    f = subprocess.Popen(["sleep", "60"])
    time.sleep(0.5)
    P = m.processes()
    assert 0 < sum(p["cpu"] for p in P) <= 101 and not any(p["name"] == "sleep" and p["pid"] == f.pid for p in P), "the child counts in the parent's app"
    start = int(Path(f"/proc/{f.pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    assert m.finish(f.pid, start + 1) and f.poll() is None, "reused number: hands off"
    assert m.finish(os.getpid(), 0) and m.finish(1, int(Path("/proc/1/stat").read_text().rsplit(")", 1)[1].split()[19]))
    assert m.finish(f.pid, start) is None and f.wait(5) == -signal.SIGTERM
    assert m.restart_service("not-esiste.service") and m.power("halt") and duration(90061) == "1 g 1 h" and amount(1536) == "1,5 GB"
    R = m.window("pc:x", "Test", lambda *a: "k", True)
    print(*[" | ".join(str(x) for x in r) for r in R], sep="\n")
    print("ok", s)
