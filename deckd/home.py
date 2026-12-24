"""The house: Proxmox, ProxMenux and lights (Homebridge). Used by both casa-hub and deckd when the hub does not answer.
Whoever inherits sets self.c (configuration), self.s (state), self.ca (PVE certificate) and detect_network()."""
import json
import ssl
import time
import urllib.request

import pc


def name_card(n):
    """"Ellesmere [Radeon RX 470/480/570/570X/580/580X/590]" -> "Radeon RX 470–590": no code name or list."""
    n = n.replace("[", "").replace("]", "")
    for brand in ("Radeon", "GeForce", "RTX", "Arc", "Quadro"):
        if brand in n:
            n = n[n.index(brand):]
            break
    if "/" in n:
        parts = n.split("/")
        n = f"{parts[0]}–{parts[-1].split()[0]}"
    return n.strip()


assert name_card("Ellesmere [Radeon RX 470/480/570/570X/580/580X/590]") == "Radeon RX 470–590"
assert name_card("GA104 [GeForce RTX 3070]") == "GeForce RTX 3070"
import proxmox


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def duration(sec):
    sec = int(sec)
    g, h = sec // 86400, (sec % 86400) // 3600
    if g:
        return f"{g} day{'' if g == 1 else 's'}"
    if h:
        return f"{h} or{'a' if h == 1 else 'e'}"
    return f"{sec // 60} min"


STATE = {"lights_ok": 0, "lights_conf": 0, "srv_conf": 0, "lights_msg": "Waiting for Homebridge.", "srv_ok": 0, "srv_cpu": 0, "srv_mem": 0, "srv_uptime": "",
         "srv_ram_tot": 0, "srv_core": 0, "srv_ver": ""}


class Home:
    def home_new(self):
        self.s.update(STATE)
        self.lights, self.guest = [], []
        self.extra = {}            # ProxMenux data per guest
        self.hb_token = None
        self.systems = {}          # vmid -> logo taken from the configuration

    def proxmenux(self):
        """IP, apps and updates per guest from ProxMenux's monitor (if there). {vmid: {...}}"""
        ip, _ = self.detect_network()
        url = f"https://{ip}:{self.c['server'].get('proxmenux_port', 8008)}/api/vms"
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # the PVE's self-signed certificate
        try:
            with urllib.request.urlopen(url, timeout=6, context=ctx) as r:
                vms = json.loads(r.read())
        except Exception:
            return {}
        out = {}
        for v in vms:
            app = []
            for a in v.get("app_watches") or []:
                app.append({"name": a.get("name", ""), "url": a.get("logo_url") or "", "agg": int(bool(a.get("update_available")))})
            out[str(v.get("vmid"))] = {"ip": v.get("ip") or "", "app": app[:4]}
        return out

    def pve(self):
        srv = self.c["server"]
        if not srv.get("token"):
            raise RuntimeError("the Proxmox token is missing from the configuration")
        ip, _ = self.detect_network()
        return proxmox.Proxmox(ip, 8006, srv["nodo"], srv["token"], self.ca)

    def logo_guest(self, p, kind, vid, tag):
        """The distro logo: from the tags, otherwise from the system type in the configuration (read only once)."""
        l = pc.logo_since(tag)
        if l or vid in self.systems:
            return l or self.systems[vid]
        try:
            self.systems[vid] = pc.logo_since(p.ask(p._p(kind, vid) + "/config").get("ostype"))
        except (OSError, ValueError):
            return ""
        return self.systems[vid]

    def server(self):
        self.s["srv_conf"] = int(bool(self.c["server"].get("token")))
        try:
            p = self.pve()
            rows, st = p.guest(), p.state()
        except Exception as e:
            if self.s["srv_ok"]:
                log("server:", repr(e))
            self.s["srv_ok"] = 0
            return
        self.extra = extra = self.proxmenux()
        gpu = self.gpu_passed(p, rows)
        guest = []
        for kind, r in rows:
            vid = str(r["vmid"])
            x = extra.get(vid, {})
            on = r.get("status") == "running"
            guest.append({"id": vid, "name": r.get("name") or vid, "kind": kind, "state": r.get("status", ""),
                          "ip": x.get("ip", "") if on else "",
                          "cpu": round(r.get("cpu", 0) * 1000) if on else 0,            # thousandths of the assigned cores
                          "ncpu": round(float(r.get("cpus") or r.get("maxcpu") or 0)) or 1,
                          "mem": int(r.get("mem", 0) / 1048576) if on else 0, "maxmem": int(r.get("maxmem", 0) / 1048576),
                          "disk": round(r["disk"] * 100 / r["maxdisk"]) if r.get("maxdisk") and r.get("disk") else -1,
                          "uptime": int(r.get("uptime", 0)) if on else 0,
                          "tag": (r.get("tags") or "").replace(";", " · "),
                          "app": x.get("app", []), "logo": self.logo_guest(p, kind, vid, r.get("tags")),
                          "gpu": gpu.get(vid, "")})
        guest.sort(key=lambda g: (g["state"] != "running", int(g["id"])))
        self.guest = guest[:24]
        self.s.update(srv_ok=1, srv_cpu=round(st.get("cpu", 0) * 100),
                      srv_mem=round(st["memory"]["used"] * 100 / max(1, st["memory"]["total"])),
                      srv_uptime=duration(st.get("uptime", 0)),
                      srv_ram_tot=round(st["memory"]["total"] / 1073741824),
                      srv_core=(st.get("cpuinfo") or {}).get("cpus", 0),
                      srv_ver=(st.get("pveversion") or "").split("/")[1] if "/" in (st.get("pveversion") or "") else "")

    def gpu_passed(self, p, rows):
        """{vmid: card name} of the VMs with a passed-through GPU (hostpci), from the config and the node's PCI list.
        Re-read every 5 minutes: configs and cards rarely change. VMs that contend for the same card: "(shared)"."""
        c = getattr(self, "gpu_cache", None)
        if c and time.time() - c[0] < 300:
            return c[1]
        out = {}
        try:
            pci = {d["id"]: name_card(d.get("device_name") or d.get("device") or "")
                   for d in p.ask(f"/nodes/{p.nodo}/hardware/pci") if d.get("class", "").startswith("0x03")}   # 0x03: video cards
            use = {}
            for kind, r in rows:
                if kind != "qemu":
                    continue
                vid = str(r["vmid"])
                conf = p.ask(f"/nodes/{p.nodo}/qemu/{vid}/config")
                for k, v in conf.items():
                    if not k.startswith("hostpci"):
                        continue
                    dev = str(v).split(",")[0]
                    dev = dev if dev.count(":") == 2 else "0000:" + dev
                    name = next((n for i, n in pci.items() if i.startswith(dev.split(".")[0])), "")
                    if name:
                        out[vid] = name
                        use.setdefault(dev.split(".")[0], []).append(vid)
            for vids in use.values():
                if len(vids) > 1:
                    for v in vids:
                        out[v] += " (shared)"
        except Exception as e:
            log("passed-through gpus:", repr(e))
        self.gpu_cache = (time.time(), out)
        return out

    def hb(self, method, path, data=None, token=True):
        url = self.c["homebridge"]["url"].rstrip("/") + path
        req = urllib.request.Request(url, method=method, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json"})
        if token and self.hb_token:
            req.add_header("Authorization", "Bearer " + self.hb_token)
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.loads(r.read() or b"null")

    def hb_login(self):
        h = self.c["homebridge"]
        try:
            self.hb_token = self.hb("POST", "/api/auth/noauth", {}, token=False)["access_token"]
            return True
        except Exception:
            pass
        if not h.get("user"):
            self.s["lights_msg"] = "Homebridge needs a login: set user and password in ~/.config/carplay-deck/config.json"
            return False
        try:
            self.hb_token = self.hb("POST", "/api/auth/login", {"username": h["user"], "password": h["password"]},
                                    token=False)["access_token"]
            return True
        except Exception as e:
            self.s["lights_msg"] = f"Homebridge login failed ({e.__class__.__name__})."
            return False

    def lights_collect(self):
        # configured = the credentials are there, or they answered at least once: a temporary fault does not remove them from the dock
        if self.c["homebridge"].get("user"):
            self.s["lights_conf"] = 1
        if not self.hb_token and not self.hb_login():
            self.s["lights_ok"] = 0
            return
        try:
            acc = self.hb("GET", "/api/accessories")
        except Exception:
            self.hb_token = None
            self.s.update(lights_ok=0, lights_msg="Homebridge is not responding.")
            return
        lights = []
        for a in acc:
            if a.get("type") not in ("Lightbulb", "Switch", "Outlet"):
                continue
            v = a.get("values", {})
            room = (a.get("accessoryInformation") or {}).get("Manufacturer") or "Home"
            lights.append({"id": a["uniqueId"], "name": a.get("serviceName") or a.get("humanType", "Light"),
                         "room": room[:30], "on": int(bool(v.get("On"))),
                         "bright": int(v.get("Brightness", 100) or 0), "dimmer": int("Brightness" in v)})
        self.lights = lights[:24]
        self.s.update(lights_ok=1, lights_conf=1, lights_msg="")

    def window_guest(self, resto):
        kind, _, vid = resto.partition(":")
        return self.pve().detail(kind, vid, self.extra.get(vid), self.c["server"].get("alerts"))

    def command_home(self, act, id_, val):
        """Returns None, or the text to show if it did not work."""
        if act in ("guest_start", "guest_shutdown", "guest_reboot", "guest_stop", "guest_onboot"):
            kind, _, vid = id_.partition(":")
            if act == "guest_onboot":
                return self.pve().boot_automatic(kind, vid, val == "1")
            return self.pve().action(kind, vid, act[6:])
        if act in ("light", "light_brightness", "lights_all"):
            targets = [l["id"] for l in self.lights if l["on"]] if act == "lights_all" else [id_]
            for b in targets:
                try:
                    if act == "light_brightness":
                        self.hb("PUT", f"/api/accessories/{b}", {"characteristicType": "Brightness", "value": int(val)})
                    else:
                        self.hb("PUT", f"/api/accessories/{b}", {"characteristicType": "On", "value": val == "1"})
                except Exception as e:
                    log("homebridge:", e)
                    return "Homebridge is not responding"
        else:
            return "Unknown action"
