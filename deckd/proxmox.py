"""Proxmox VE via API con un token limitato (ruolo CasaDeck: lettura, accensione, avvio automatico)."""
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

AZIONI = {"start": "Avvio", "shutdown": "Spegnimento", "reboot": "Riavvio", "stop": "Arresto forzato"}


def gb(b):
    b = float(b or 0)
    return f"{b / 1073741824:.1f} GB" if b >= 1073741824 else f"{b / 1048576:.0f} MB"


def durata(s):
    s = int(s or 0)
    g, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    return f"{g} g {h} h" if g else f"{h} h {m} min" if h else f"{m} min"


class Proxmox:
    def __init__(self, ip, porta, nodo, token, ca):
        self.base, self.nodo, self.token = f"https://{ip}:{porta}/api2/json", nodo, token
        self.ctx = ssl.create_default_context(cafile=os.path.expanduser(ca))
        self.ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT      # la CA interna di Proxmox non ha tutte le estensioni

    def chiedi(self, percorso, metodo="GET", dati=None, timeout=10):
        corpo = urllib.parse.urlencode(dati).encode() if dati else (b"" if metodo != "GET" else None)
        r = urllib.request.Request(self.base + percorso, method=metodo, data=corpo,
                                   headers={"Authorization": "PVEAPIToken=" + self.token})
        with urllib.request.urlopen(r, context=self.ctx, timeout=timeout) as x:
            return json.loads(x.read())["data"]

    def guest(self):
        """[(tipo, dati)] di VM e container, modelli esclusi."""
        return [(t, r) for t in ("qemu", "lxc") for r in self.chiedi(f"/nodes/{self.nodo}/{t}") if not r.get("template")]

    def stato(self):
        return self.chiedi(f"/nodes/{self.nodo}/status")

    def _p(self, tipo, vid):
        if tipo not in ("qemu", "lxc") or not str(vid).isdigit():
            raise ValueError("guest non valido")
        return f"/nodes/{self.nodo}/{tipo}/{vid}"

    def azione(self, tipo, vid, cosa, attesa=90):
        """Esegue e aspetta la fine del compito. Torna None se riuscito, altrimenti il motivo dato da Proxmox."""
        if cosa not in AZIONI:
            return "Azione non prevista"
        try:
            upid = self.chiedi(f"{self._p(tipo, vid)}/status/{cosa}", "POST", timeout=30)
            fine = time.monotonic() + attesa
            while time.monotonic() < fine:
                t = self.chiedi(f"/nodes/{self.nodo}/tasks/{urllib.parse.quote(upid, safe='')}/status")
                if t.get("status") == "stopped":
                    e = t.get("exitstatus", "")
                    return None if e == "OK" or e.startswith("WARNINGS") else f"{AZIONI[cosa]} non riuscito: {e}"
                time.sleep(1)
            return f"{AZIONI[cosa]}: Proxmox non ha ancora finito"
        except urllib.error.HTTPError as e:
            return f"{AZIONI[cosa]} rifiutato: {e.reason}"
        except OSError:
            return "Il server non risponde"

    def avvio_automatico(self, tipo, vid, si):
        try:
            self.chiedi(f"{self._p(tipo, vid)}/config", "PUT", {"onboot": int(si)})
        except urllib.error.HTTPError as e:
            return f"Modifica rifiutata: {e.reason}"
        except OSError:
            return "Il server non risponde"

    def backup(self, vid):
        out = []
        for s in self.chiedi(f"/nodes/{self.nodo}/storage"):
            if "backup" not in s.get("content", "") or not s.get("active", 1):
                continue
            try:
                for b in self.chiedi(f"/nodes/{self.nodo}/storage/{s['storage']}/content?content=backup&vmid={vid}"):
                    out.append((b.get("ctime", 0), s["storage"], b.get("size", 0)))
            except urllib.error.HTTPError:
                pass
        return sorted(out, reverse=True)

    def dettaglio(self, tipo, vid, extra=None, avvisi=None):
        """Righe della finestra di gestione (vedi finestra.py) per un guest."""
        p = self._p(tipo, vid)
        with ThreadPoolExecutor(5) as t:     # una richiesta alla volta la finestra restava vuota mezzo secondo
            f = [t.submit(self.chiedi, p + x) for x in ("/status/current", "/config", "/firewall/options", "/firewall/rules")]
            fb = t.submit(self.backup, vid)
        s, c = f[0].result(), f[1].result()
        extra, on = extra or {}, s.get("status") == "running"
        try:
            fw, regole = f[2].result(), f[3].result()
        except OSError:
            fw, regole = {}, []
        nome = s.get("name") or c.get("name") or c.get("hostname") or str(vid)
        core = float(s.get("cpus") or 0)     # testo, quando e' una frazione ("0.5")
        perc = lambda a, b: round(a * 100 / b) if b else -1
        r = [("DET", f"guest:{tipo}:{vid}", nome, f"ID {vid}", "VM" if tipo == "qemu" else "LXC",
              {"running": "Acceso", "stopped": "Spento", "paused": "In pausa"}.get(s.get("status"), s.get("status", "")),
              "34d399" if on else "f87171")]
        r += [("DT", "Stato"),
              ("DM", f"CPU ({core:g} core)", f"{s.get('cpu', 0) * 100:.1f}%", round(s.get("cpu", 0) * 100)),
              ("DM", "Memoria", f"{gb(s.get('mem') if on else 0)} / {gb(s.get('maxmem'))}", perc(s.get("mem", 0) if on else 0, s.get("maxmem"))),
              ("DM", "Disco", f"{gb(s['disk'])} / {gb(s.get('maxdisk'))}" if s.get("disk") else gb(s.get("maxdisk")),
               perc(s["disk"], s.get("maxdisk")) if s.get("disk") else -1)]
        if on:
            r += [("DM", "Letti dal disco", gb(s.get("diskread")), -1), ("DM", "Scritti su disco", gb(s.get("diskwrite")), -1),
                  ("DM", "Acceso da", durata(s.get("uptime")), -1),
                  ("DM", "Rete in entrata", gb(s.get("netin")), -1), ("DM", "Rete in uscita", gb(s.get("netout")), -1)]
        r += [("DS", "Risorse"), ("DR", "Core", f"{core:g}"), ("DR", "Memoria", gb(s.get("maxmem"))),
              ("DR", "Indirizzo", extra.get("ip") or "–")]
        if c.get("tags"):
            r.append(("DR", "Tag", c["tags"].replace(";", ", ")))
        r.append(("DI", "Avvio automatico", "guest_onboot", f"{tipo}:{vid}", int(bool(c.get("onboot")))))
        app = extra.get("app") or []
        if app:
            r.append(("DS", "Applicazioni"))
            r += [("DR", a["nome"], "aggiornamento disponibile" if a["agg"] else "aggiornata") for a in app]
        r.append(("DS", "Hardware"))
        nomi = {"sockets": "Socket CPU", "cpu": "Tipo di CPU", "bios": "BIOS", "machine": "Macchina", "ostype": "Sistema", "arch": "Architettura",
                "vga": "Scheda video", "scsihw": "Controller", "swap": "Swap (MB)", "features": "Funzioni"}
        r += [("DR", n, str(c[k])) for k, n in nomi.items() if k in c]
        for k in sorted(c):
            base = k.rstrip("0123456789")
            if base in ("scsi", "virtio", "sata", "ide", "rootfs", "mp", "net", "hostpci", "virtiofs", "efidisk"):
                v = dict(x.split("=", 1) for x in str(c[k]).split(",") if "=" in x)
                primo = str(c[k]).split(",")[0]
                if base == "net":
                    t = ", ".join(x for x in (v.get("bridge"), v.get("ip"), v.get("hwaddr") or v.get("virtio")) if x)
                else:
                    t = primo + (f", {v['size']}" if "size" in v else "")
                r.append(("DR", k, t))
        r.append(("DT", "Backup"))
        try:
            b = fb.result()
        except OSError:
            b = []
        r += [("DR", time.strftime("%d/%m/%Y %H:%M", time.localtime(t)), f"{gb(d)} su {st}") for t, st, d in b[:12]]
        if not b:
            r.append(("DN", "Nessun backup di questa macchina."))
        r += [("DT", "Firewall"), ("DR", "Firewall", "attivo" if fw.get("enable") else "spento"),
              ("DR", "In entrata", fw.get("policy_in", "DROP")), ("DR", "In uscita", fw.get("policy_out", "ACCEPT"))]
        r += [("DR", f"{x.get('type', '').upper()} {x.get('action', '')}{'' if x.get('enable') else ' (spenta)'}",
               " ".join(str(x[k]) for k in ("macro", "proto", "dport", "source", "comment") if x.get(k)) or "tutto") for x in regole[:12]]
        if not regole:
            r.append(("DN", "Nessuna regola."))
        # avvertenze prima di spegnere o accendere
        nota = (avvisi or {}).get(str(vid), "")
        pci = any(k.startswith("hostpci") for k in c)
        su = "Usa una scheda PCI del server: se la sta già usando un'altra macchina, l'avvio può bloccarla." if pci else ""
        i = f"{tipo}:{vid}"
        r += [("DB", "guest_start", i, "Avvia", "play_arrow", "34d399", int(not on), f"Avviare {nome}?" if su else "", su),
              ("DB", "guest_shutdown", i, "Spegni", "power_settings_new", "60a5fa", int(on), f"Spegnere {nome}?", nota),
              ("DB", "guest_reboot", i, "Riavvia", "restart_alt", "60a5fa", int(on), f"Riavviare {nome}?", nota),
              ("DB", "guest_stop", i, "Forza arresto", "stop", "f87171", int(on), f"Forzare l'arresto di {nome}?",
               ("Come staccare la corrente: i dati non salvati si perdono. " + nota).strip())]
        return r


if __name__ == "__main__":
    s = json.load(open(os.path.expanduser("~/.config/carplay-deck/config.json")))["server"]
    p = Proxmox(s["lan"], 8006, s["nodo"], s["token"], "~/.config/carplay-deck/pve-ca.pem")
    for t, r in p.guest():                   # tutti: ognuno ha la sua stranezza
        d = p.dettaglio(t, r["vmid"])
        assert d[0][0] == "DET" and sum(x[0] == "DB" for x in d) == 4
        print(r["vmid"], d[0][2], d[0][5], len(d), "righe")
    try:
        p._p("lxc", "1/../2")
        raise SystemExit("id non validato")
    except ValueError:
        print("ok")
