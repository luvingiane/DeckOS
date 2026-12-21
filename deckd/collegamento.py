"""Collegamento di un computer a casa-hub: righe JSON su TLS, sempre in uscita. Solo libreria standard.

Fiducia: al primo collegamento il PC consegna una chiave sua e resta in attesa finche' non viene approvato dalla pagina
dell'hub; da li' in poi risponde a una sfida HMAC. Il certificato dell'hub si riconosce dall'impronta, salvata la prima volta."""
import asyncio
import hashlib
import hmac
import itertools
import json
import os
import secrets
import socket
import ssl
from pathlib import Path

LIMITE = 1 << 22


def firma(chiave, sfida):
    return hmac.new(chiave.encode(), ("casa-deck:" + sfida).encode(), hashlib.sha256).hexdigest()


def riga(d):
    return (json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def identita(cartella):
    """Id e chiave di questo computer, creati una volta sola."""
    p = Path(cartella) / "dispositivo.json"
    if not p.exists():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"id": secrets.token_hex(8), "chiave": secrets.token_hex(32)}, f)
    return json.loads(p.read_text())


def moduli(cartella):
    """I file di deckd da installare: tutto tranne le prove."""
    return [f for f in sorted(Path(cartella).glob("*.py")) if not f.name.startswith(("prova_", "registra"))]


def versione(cartella):
    return hashlib.sha256(b"".join(f.read_bytes() for f in moduli(cartella))).hexdigest()[:10]


class Rifiutato(Exception):
    pass


class Collegamento:
    """stato: spento | attesa (da approvare) | collegato. `casa` e' l'ultima fotografia della casa mandata dall'hub."""

    def __init__(self, conf, io, presentazione, esegui, cambiato=lambda: None, salva_impronta=lambda i: None, log=print, finestra=None):
        self.conf, self.io, self.presentazione = conf, io, presentazione
        self.esegui, self.cambiato, self.salva_impronta, self.log = esegui, cambiato, salva_impronta, log
        self.finestra = finestra
        self.stato, self.casa, self.w, self.ciclo = "spento", None, None, None
        self.attese, self.n, self.compiti = {}, itertools.count(1), set()

    def _cambia(self, stato):
        if stato != self.stato:
            self.stato = stato
            self.log("casa-hub:", stato)
            self.cambiato()

    async def _apri(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE       # vale l'impronta, controllata qui sotto
        for ip in self.conf.get("indirizzi", []):
            try:
                r, w = await asyncio.wait_for(asyncio.open_connection(ip, self.conf.get("porta", 8771), ssl=ctx, limit=LIMITE), 6)
            except (OSError, asyncio.TimeoutError):
                continue
            vista = hashlib.sha256(w.get_extra_info("ssl_object").getpeercert(True)).hexdigest()
            if self.conf.get("impronta") and not hmac.compare_digest(vista, self.conf["impronta"]):
                w.close()
                raise Rifiutato(f"il certificato di {ip} non è quello di casa-hub")
            s = w.get_extra_info("socket")
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            return r, w, vista
        return None

    async def _entra(self, r, w):
        w.write(riga({"t": "ciao", "id": self.io["id"], **self.presentazione}))
        while True:
            m = json.loads(await asyncio.wait_for(r.readline(), 15) or b'{"t":"fine"}')
            if m["t"] == "registra":
                w.write(riga({"t": "chiave", "chiave": self.io["chiave"]}))
            elif m["t"] == "sfida":
                w.write(riga({"t": "prova", "h": firma(self.io["chiave"], m["n"])}))
            elif m["t"] == "ok":
                return True
            elif m["t"] == "attesa":
                return False
            else:
                raise Rifiutato(m.get("e", "collegamento rifiutato"))

    async def gira(self):
        self.ciclo = asyncio.get_running_loop()
        while True:
            w = None
            try:
                a = await self._apri()
                if a:
                    r, w, vista = a
                    if await self._entra(r, w):
                        if not self.conf.get("impronta"):
                            self.conf["impronta"] = vista
                            self.salva_impronta(vista)
                        self.w = w
                        self._cambia("collegato")
                        await self._ascolta(r, w)
                    else:
                        self._cambia("attesa")
            except Rifiutato as e:
                self.log("casa-hub:", e)
                self._cambia("spento")
            except (OSError, ValueError, asyncio.TimeoutError, KeyError):
                pass
            finally:
                if w:
                    w.close()
                self.w = None
                for f in self.attese.values():
                    f.cancel()
                self.attese.clear()
            if self.stato == "collegato":
                self._cambia("spento")
            await asyncio.sleep(8)

    async def _ascolta(self, r, w):
        # l'hub parla almeno ogni 15 secondi: oltre, il collegamento e' morto (PC tornato dalla sospensione, rete cambiata)
        while testo := await asyncio.wait_for(r.readline(), 40):
            m = json.loads(testo)
            if m["t"] == "casa":
                self.casa = m["v"]
                self.cambiato()
            elif m["t"] == "esito" and m["n"] in self.attese:
                f = self.attese.pop(m["n"])
                if not f.done():
                    f.set_result(m)
            elif m["t"] in ("cmd", "finestra"):
                t = asyncio.create_task(self._per_noi(m, w))
                self.compiti.add(t)
                t.add_done_callback(self.compiti.discard)

    async def _per_noi(self, m, w):
        v = None
        try:
            if m["t"] == "finestra":
                e, v = None, await asyncio.to_thread(self.finestra, m["k"])
            else:
                e = await asyncio.to_thread(self.esegui, m["az"], m["id"], m["val"])
        except Exception as x:
            e = f"Errore: {x.__class__.__name__}"
        w.write(riga({"t": "esito", "n": m["n"], "e": e, "v": v}))

    def manda(self, stato):
        if self.w:
            self.w.write(riga({"t": "stato", "v": stato}))

    def chiedi(self, **m):
        """Da un altro thread: manda la richiesta all'hub e aspetta l'esito. Solleva OSError se non e' collegato."""
        async def f():
            if not self.w:
                raise OSError("hub non collegato")
            n = next(self.n)
            a = self.attese[n] = self.ciclo.create_future()
            self.w.write(riga({**m, "n": n}))
            try:
                return await asyncio.wait_for(a, 100)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                raise OSError("hub non risponde") from None
            finally:
                self.attese.pop(n, None)
        return asyncio.run_coroutine_threadsafe(f(), self.ciclo).result(105)
