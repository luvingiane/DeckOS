"""La casa: Proxmox, ProxMenux e luci (Homebridge). La usano sia casa-hub sia deckd quando l'hub non risponde.
Chi eredita mette self.c (configurazione), self.s (stato), self.ca (certificato del PVE) e rileva_rete()."""
import json
import ssl
import time
import urllib.request

import pc


def nome_scheda(n):
    """"Ellesmere [Radeon RX 470/480/570/570X/580/580X/590]" -> "Radeon RX 470–590": senza nome in codice ne' elenco."""
    n = n.replace("[", "").replace("]", "")
    for marca in ("Radeon", "GeForce", "RTX", "Arc", "Quadro"):
        if marca in n:
            n = n[n.index(marca):]
            break
    if "/" in n:
        parti = n.split("/")
        n = f"{parti[0]}–{parti[-1].split()[0]}"
    return n.strip()


assert nome_scheda("Ellesmere [Radeon RX 470/480/570/570X/580/580X/590]") == "Radeon RX 470–590"
assert nome_scheda("GA104 [GeForce RTX 3070]") == "GeForce RTX 3070"
import proxmox


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def durata(sec):
    sec = int(sec)
    g, h = sec // 86400, (sec % 86400) // 3600
    if g:
        return f"{g} giorn{'o' if g == 1 else 'i'}"
    if h:
        return f"{h} or{'a' if h == 1 else 'e'}"
    return f"{sec // 60} min"


STATO = {"luci_ok": 0, "luci_conf": 0, "srv_conf": 0, "luci_msg": "In attesa di Homebridge.", "srv_ok": 0, "srv_cpu": 0, "srv_mem": 0, "srv_uptime": "",
         "srv_ram_tot": 0, "srv_core": 0, "srv_ver": ""}


class Casa:
    def casa_nuova(self):
        self.s.update(STATO)
        self.luci, self.guest = [], []
        self.extra = {}            # dati di ProxMenux per guest
        self.hb_token = None
        self.sistemi = {}          # vmid -> logo ricavato dalla configurazione

    def proxmenux(self):
        """IP, app e aggiornamenti per guest dal monitor di ProxMenux (se c'è). {vmid: {...}}"""
        ip, _ = self.rileva_rete()
        url = f"https://{ip}:{self.c['server'].get('proxmenux_porta', 8008)}/api/vms"
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # certificato autofirmato del PVE
        try:
            with urllib.request.urlopen(url, timeout=6, context=ctx) as r:
                vms = json.loads(r.read())
        except Exception:
            return {}
        out = {}
        for v in vms:
            app = []
            for a in v.get("app_watches") or []:
                app.append({"nome": a.get("name", ""), "url": a.get("logo_url") or "", "agg": int(bool(a.get("update_available")))})
            out[str(v.get("vmid"))] = {"ip": v.get("ip") or "", "app": app[:4]}
        return out

    def pve(self):
        srv = self.c["server"]
        if not srv.get("token"):
            raise RuntimeError("manca il token di Proxmox nella configurazione")
        ip, _ = self.rileva_rete()
        return proxmox.Proxmox(ip, 8006, srv["nodo"], srv["token"], self.ca)

    def logo_guest(self, p, tipo, vid, tag):
        """Il logo della distribuzione: dai tag, se no dal tipo di sistema nella configurazione (letta una volta sola)."""
        l = pc.logo_da(tag)
        if l or vid in self.sistemi:
            return l or self.sistemi[vid]
        try:
            self.sistemi[vid] = pc.logo_da(p.chiedi(p._p(tipo, vid) + "/config").get("ostype"))
        except (OSError, ValueError):
            return ""
        return self.sistemi[vid]

    def server(self):
        self.s["srv_conf"] = int(bool(self.c["server"].get("token")))
        try:
            p = self.pve()
            righe, st = p.guest(), p.stato()
        except Exception as e:
            if self.s["srv_ok"]:
                log("server:", repr(e))
            self.s["srv_ok"] = 0
            return
        self.extra = extra = self.proxmenux()
        gpu = self.gpu_passate(p, righe)
        guest = []
        for tipo, r in righe:
            vid = str(r["vmid"])
            x = extra.get(vid, {})
            on = r.get("status") == "running"
            guest.append({"id": vid, "nome": r.get("name") or vid, "tipo": tipo, "stato": r.get("status", ""),
                          "ip": x.get("ip", "") if on else "",
                          "cpu": round(r.get("cpu", 0) * 1000) if on else 0,            # millesimi dei core assegnati
                          "ncpu": round(float(r.get("cpus") or r.get("maxcpu") or 0)) or 1,
                          "mem": int(r.get("mem", 0) / 1048576) if on else 0, "maxmem": int(r.get("maxmem", 0) / 1048576),
                          "disco": round(r["disk"] * 100 / r["maxdisk"]) if r.get("maxdisk") and r.get("disk") else -1,
                          "uptime": int(r.get("uptime", 0)) if on else 0,
                          "tag": (r.get("tags") or "").replace(";", " · "),
                          "app": x.get("app", []), "logo": self.logo_guest(p, tipo, vid, r.get("tags")),
                          "gpu": gpu.get(vid, "")})
        guest.sort(key=lambda g: (g["stato"] != "running", int(g["id"])))
        self.guest = guest[:24]
        self.s.update(srv_ok=1, srv_cpu=round(st.get("cpu", 0) * 100),
                      srv_mem=round(st["memory"]["used"] * 100 / max(1, st["memory"]["total"])),
                      srv_uptime=durata(st.get("uptime", 0)),
                      srv_ram_tot=round(st["memory"]["total"] / 1073741824),
                      srv_core=(st.get("cpuinfo") or {}).get("cpus", 0),
                      srv_ver=(st.get("pveversion") or "").split("/")[1] if "/" in (st.get("pveversion") or "") else "")

    def gpu_passate(self, p, righe):
        """{vmid: nome della scheda} delle VM con una GPU passata (hostpci), dal config e dall'elenco PCI del nodo.
        Si rilegge ogni 5 minuti: config e schede cambiano di rado. Le VM che si contendono la stessa scheda: "(condivisa)"."""
        c = getattr(self, "gpu_cache", None)
        if c and time.time() - c[0] < 300:
            return c[1]
        out = {}
        try:
            pci = {d["id"]: nome_scheda(d.get("device_name") or d.get("device") or "")
                   for d in p.chiedi(f"/nodes/{p.nodo}/hardware/pci") if d.get("class", "").startswith("0x03")}   # 0x03: schede video
            usa = {}
            for tipo, r in righe:
                if tipo != "qemu":
                    continue
                vid = str(r["vmid"])
                conf = p.chiedi(f"/nodes/{p.nodo}/qemu/{vid}/config")
                for k, v in conf.items():
                    if not k.startswith("hostpci"):
                        continue
                    dev = str(v).split(",")[0]
                    dev = dev if dev.count(":") == 2 else "0000:" + dev
                    nome = next((n for i, n in pci.items() if i.startswith(dev.split(".")[0])), "")
                    if nome:
                        out[vid] = nome
                        usa.setdefault(dev.split(".")[0], []).append(vid)
            for vids in usa.values():
                if len(vids) > 1:
                    for v in vids:
                        out[v] += " (condivisa)"
        except Exception as e:
            log("gpu passate:", repr(e))
        self.gpu_cache = (time.time(), out)
        return out

    def hb(self, metodo, percorso, dati=None, token=True):
        url = self.c["homebridge"]["url"].rstrip("/") + percorso
        req = urllib.request.Request(url, method=metodo, data=json.dumps(dati).encode() if dati is not None else None,
                                     headers={"Content-Type": "application/json"})
        if token and self.hb_token:
            req.add_header("Authorization", "Bearer " + self.hb_token)
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.loads(r.read() or b"null")

    def hb_accedi(self):
        h = self.c["homebridge"]
        try:
            self.hb_token = self.hb("POST", "/api/auth/noauth", {}, token=False)["access_token"]
            return True
        except Exception:
            pass
        if not h.get("utente"):
            self.s["luci_msg"] = "Homebridge chiede l'accesso: inserisci utente e password in ~/.config/carplay-deck/config.json"
            return False
        try:
            self.hb_token = self.hb("POST", "/api/auth/login", {"username": h["utente"], "password": h["password"]},
                                    token=False)["access_token"]
            return True
        except Exception as e:
            self.s["luci_msg"] = f"Accesso a Homebridge non riuscito ({e.__class__.__name__})."
            return False

    def luci_raccogli(self):
        # configurate = ci sono le credenziali, o hanno risposto almeno una volta: un guasto momentaneo non le toglie dalla dock
        if self.c["homebridge"].get("utente"):
            self.s["luci_conf"] = 1
        if not self.hb_token and not self.hb_accedi():
            self.s["luci_ok"] = 0
            return
        try:
            acc = self.hb("GET", "/api/accessories")
        except Exception:
            self.hb_token = None
            self.s.update(luci_ok=0, luci_msg="Homebridge non risponde.")
            return
        luci = []
        for a in acc:
            if a.get("type") not in ("Lightbulb", "Switch", "Outlet"):
                continue
            v = a.get("values", {})
            stanza = (a.get("accessoryInformation") or {}).get("Manufacturer") or "Casa"
            luci.append({"id": a["uniqueId"], "nome": a.get("serviceName") or a.get("humanType", "Luce"),
                         "stanza": stanza[:30], "acceso": int(bool(v.get("On"))),
                         "lum": int(v.get("Brightness", 100) or 0), "dimmer": int("Brightness" in v)})
        self.luci = luci[:24]
        self.s.update(luci_ok=1, luci_conf=1, luci_msg="")

    def finestra_guest(self, resto):
        tipo, _, vid = resto.partition(":")
        return self.pve().dettaglio(tipo, vid, self.extra.get(vid), self.c["server"].get("avvisi"))

    def comando_casa(self, az, id_, val):
        """Torna None, oppure il testo da mostrare se non e' riuscito."""
        if az in ("guest_start", "guest_shutdown", "guest_reboot", "guest_stop", "guest_onboot"):
            tipo, _, vid = id_.partition(":")
            if az == "guest_onboot":
                return self.pve().avvio_automatico(tipo, vid, val == "1")
            return self.pve().azione(tipo, vid, az[6:])
        if az in ("luce", "luce_lum", "luci_tutte"):
            bersagli = [l["id"] for l in self.luci if l["acceso"]] if az == "luci_tutte" else [id_]
            for b in bersagli:
                try:
                    if az == "luce_lum":
                        self.hb("PUT", f"/api/accessories/{b}", {"characteristicType": "Brightness", "value": int(val)})
                    else:
                        self.hb("PUT", f"/api/accessories/{b}", {"characteristicType": "On", "value": val == "1"})
                except Exception as e:
                    log("homebridge:", e)
                    return "Homebridge non risponde"
        else:
            return "Azione non prevista"
