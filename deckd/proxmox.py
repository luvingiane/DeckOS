"""Proxmox VE via the API with a limited token (CasaDeck role: read, power, autostart)."""
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ACTIONS = {"start": "Startup", "shutdown": "Shutdown", "reboot": "Restart", "stop": "Force stop"}


def gb(b):
    b = float(b or 0)
    return f"{b / 1073741824:.1f} GB" if b >= 1073741824 else f"{b / 1048576:.0f} MB"


def duration(s):
    s = int(s or 0)
    g, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    return f"{g} g {h} h" if g else f"{h} h {m} min" if h else f"{m} min"


class Proxmox:
    def __init__(self, ip, port, nodo, token, ca):
        self.base, self.nodo, self.token = f"https://{ip}:{port}/api2/json", nodo, token
        self.ctx = ssl.create_default_context(cafile=os.path.expanduser(ca))
        self.ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT      # Proxmox's internal CA does not have all the extensions

    def ask(self, path, method="GET", data=None, timeout=10):
        body = urllib.parse.urlencode(data).encode() if data else (b"" if method != "GET" else None)
        r = urllib.request.Request(self.base + path, method=method, data=body,
                                   headers={"Authorization": "PVEAPIToken=" + self.token})
        with urllib.request.urlopen(r, context=self.ctx, timeout=timeout) as x:
            return json.loads(x.read())["data"]

    def guest(self):
        """[(type, data)] of VMs and containers, templates excluded."""
        return [(t, r) for t in ("qemu", "lxc") for r in self.ask(f"/nodes/{self.nodo}/{t}") if not r.get("template")]

    def state(self):
        return self.ask(f"/nodes/{self.nodo}/status")

    def _p(self, kind, vid):
        if kind not in ("qemu", "lxc") or not str(vid).isdigit():
            raise ValueError("invalid guest")
        return f"/nodes/{self.nodo}/{kind}/{vid}"

    def action(self, kind, vid, what, waiting=90):
        """Runs and waits for the task to end. Returns None on success, otherwise the reason given by Proxmox."""
        if what not in ACTIONS:
            return "Unknown action"
        try:
            upid = self.ask(f"{self._p(kind, vid)}/status/{what}", "POST", timeout=30)
            end = time.monotonic() + waiting
            while time.monotonic() < end:
                t = self.ask(f"/nodes/{self.nodo}/tasks/{urllib.parse.quote(upid, safe='')}/status")
                if t.get("status") == "stopped":
                    e = t.get("exitstatus", "")
                    return None if e == "OK" or e.startswith("WARNINGS") else f"{ACTIONS[what]} failed: {e}"
                time.sleep(1)
            return f"{ACTIONS[what]}: Proxmox has not finished yet"
        except urllib.error.HTTPError as e:
            return f"{ACTIONS[what]} refused: {e.reason}"
        except OSError:
            return "The server is not responding"

    def boot_automatic(self, kind, vid, si):
        try:
            self.ask(f"{self._p(kind, vid)}/config", "PUT", {"onboot": int(si)})
        except urllib.error.HTTPError as e:
            return f"Change refused: {e.reason}"
        except OSError:
            return "The server is not responding"

    def backup(self, vid):
        out = []
        for s in self.ask(f"/nodes/{self.nodo}/storage"):
            if "backup" not in s.get("content", "") or not s.get("active", 1):
                continue
            try:
                for b in self.ask(f"/nodes/{self.nodo}/storage/{s['storage']}/content?content=backup&vmid={vid}"):
                    out.append((b.get("ctime", 0), s["storage"], b.get("size", 0)))
            except urllib.error.HTTPError:
                pass
        return sorted(out, reverse=True)

    def detail(self, kind, vid, extra=None, alerts=None):
        """Rows of the management window (see window.py) for a guest."""
        p = self._p(kind, vid)
        with ThreadPoolExecutor(5) as t:     # one request at a time the window stayed empty for half a second
            f = [t.submit(self.ask, p + x) for x in ("/status/current", "/config", "/firewall/options", "/firewall/rules")]
            fb = t.submit(self.backup, vid)
        s, c = f[0].result(), f[1].result()
        extra, on = extra or {}, s.get("status") == "running"
        try:
            fw, rules = f[2].result(), f[3].result()
        except OSError:
            fw, rules = {}, []
        name = s.get("name") or c.get("name") or c.get("hostname") or str(vid)
        core = float(s.get("cpus") or 0)     # text, when it is a fraction ("0.5")
        perc = lambda a, b: round(a * 100 / b) if b else -1
        r = [("DET", f"guest:{kind}:{vid}", name, f"ID {vid}", "VM" if kind == "qemu" else "LXC",
              {"running": "On", "stopped": "Off", "paused": "Paused"}.get(s.get("status"), s.get("status", "")),
              "34d399" if on else "f87171")]
        r += [("DT", "Status"),
              ("DM", f"CPU ({core:g} core)", f"{s.get('cpu', 0) * 100:.1f}%", round(s.get("cpu", 0) * 100)),
              ("DM", "Memoria", f"{gb(s.get('mem') if on else 0)} / {gb(s.get('maxmem'))}", perc(s.get("mem", 0) if on else 0, s.get("maxmem"))),
              ("DM", "Disk", f"{gb(s['disk'])} / {gb(s.get('maxdisk'))}" if s.get("disk") else gb(s.get("maxdisk")),
               perc(s["disk"], s.get("maxdisk")) if s.get("disk") else -1)]
        if on:
            r += [("DM", "Read from disk", gb(s.get("diskread")), -1), ("DM", "Written to disk", gb(s.get("diskwrite")), -1),
                  ("DM", "Up since", duration(s.get("uptime")), -1),
                  ("DM", "Network in", gb(s.get("netin")), -1), ("DM", "Network out", gb(s.get("netout")), -1)]
        r += [("DS", "Resources"), ("DR", "Core", f"{core:g}"), ("DR", "Memoria", gb(s.get("maxmem"))),
              ("DR", "Address", extra.get("ip") or "–")]
        if c.get("tags"):
            r.append(("DR", "Tag", c["tags"].replace(";", ", ")))
        r.append(("DI", "Start at boot", "guest_onboot", f"{kind}:{vid}", int(bool(c.get("onboot")))))
        app = extra.get("app") or []
        if app:
            r.append(("DS", "Applicazioni"))
            r += [("DR", a["name"], "aggiornamento disponibile" if a["agg"] else "aggiornata") for a in app]
        r.append(("DS", "Hardware"))
        names = {"sockets": "Socket CPU", "cpu": "CPU type", "bios": "BIOS", "machine": "Machine", "ostype": "System", "arch": "Architettura",
                "vga": "Graphics card", "scsihw": "Controller", "swap": "Swap (MB)", "features": "Actions"}
        r += [("DR", n, str(c[k])) for k, n in names.items() if k in c]
        for k in sorted(c):
            base = k.rstrip("0123456789")
            if base in ("scsi", "virtio", "sata", "ide", "rootfs", "mp", "net", "hostpci", "virtiofs", "efidisk"):
                v = dict(x.split("=", 1) for x in str(c[k]).split(",") if "=" in x)
                first = str(c[k]).split(",")[0]
                if base == "net":
                    t = ", ".join(x for x in (v.get("bridge"), v.get("ip"), v.get("hwaddr") or v.get("virtio")) if x)
                else:
                    t = first + (f", {v['size']}" if "size" in v else "")
                r.append(("DR", k, t))
        r.append(("DT", "Backup"))
        try:
            b = fb.result()
        except OSError:
            b = []
        r += [("DR", time.strftime("%d/%m/%Y %H:%M", time.localtime(t)), f"{gb(d)} of {st}") for t, st, d in b[:12]]
        if not b:
            r.append(("DN", "No backups of this machine."))
        r += [("DT", "Firewall"), ("DR", "Firewall", "active" if fw.get("enable") else "off"),
              ("DR", "Inbound", fw.get("policy_in", "DROP")), ("DR", "Outbound", fw.get("policy_out", "ACCEPT"))]
        r += [("DR", f"{x.get('type', '').upper()} {x.get('action', '')}{'' if x.get('enable') else ' (off)'}",
               " ".join(str(x[k]) for k in ("macro", "proto", "dport", "source", "comment") if x.get(k)) or "all") for x in rules[:12]]
        if not rules:
            r.append(("DN", "No rules."))
        # warnings before shutting down or starting
        note = (alerts or {}).get(str(vid), "")
        pci = any(k.startswith("hostpci") for k in c)
        su = "It uses a PCI card of the server: if another machine is using it, starting may lock it up." if pci else ""
        i = f"{kind}:{vid}"
        r += [("DB", "guest_start", i, "Start", "play_arrow", "34d399", int(not on), f"Start {name}?" if su else "", su),
              ("DB", "guest_shutdown", i, "Shut down", "power_settings_new", "60a5fa", int(on), f"Shut down {name}?", note),
              ("DB", "guest_reboot", i, "Restart", "restart_alt", "60a5fa", int(on), f"Restart {name}?", note),
              ("DB", "guest_stop", i, "Force stop", "stop", "f87171", int(on), f"Force stop of {name}?",
               ("Like pulling the plug: unsaved data is lost. " + note).strip())]
        return r


if __name__ == "__main__":
    s = json.load(open(os.path.expanduser("~/.config/carplay-deck/config.json")))["server"]
    p = Proxmox(s["lan"], 8006, s["nodo"], s["token"], "~/.config/carplay-deck/pve-ca.pem")
    for t, r in p.guest():                   # all of them: each has its quirk
        d = p.detail(t, r["vmid"])
        assert d[0][0] == "DET" and sum(x[0] == "DB" for x in d) == 4
        print(r["vmid"], d[0][2], d[0][5], len(d), "rows")
    try:
        p._p("lxc", "1/../2")
        raise SystemExit("id not validated")
    except ValueError:
        print("ok")
