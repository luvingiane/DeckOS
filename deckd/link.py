"""Link from a computer to casa-hub: JSON lines over TLS, always outgoing. Standard library only.

Trust: at the first connection the PC hands over a key of its own and stays waiting until it is approved from the hub's
page; from then on it answers an HMAC challenge. The hub's certificate is recognized by its fingerprint, saved the first time."""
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

import migrate

LIMIT = 1 << 22


def signature(key, challenge):
    return hmac.new(key.encode(), ("casa-deck:" + challenge).encode(), hashlib.sha256).hexdigest()


def row(d):
    return (json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def mac_address():
    """This PC's MAC on the default route (Linux), or the one Python sees (Windows): for Wake-on-LAN."""
    try:
        for l in Path("/proc/net/route").read_text().splitlines()[1:]:
            f = l.split()
            if f[1] == "00000000":
                return Path(f"/sys/class/net/{f[0]}/address").read_text().strip()
    except OSError:
        pass
    import uuid
    n = uuid.getnode()
    return "" if n >> 40 & 1 else ":".join(f"{n >> s & 0xff:02x}" for s in range(40, -1, -8))   # bit 40: made up, no card


def _broadcasts():
    """The broadcast address of each local IPv4 network (Linux: ip; elsewhere only 255.255.255.255 is used)."""
    import subprocess
    try:
        out = subprocess.run(["ip", "-4", "-j", "addr"], capture_output=True, text=True, timeout=3).stdout
        return [a["broadcast"] for i in json.loads(out) for a in i.get("addr_info", []) if a.get("broadcast")]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def wake_on_lan(mac):
    """The magic packet (6 x FF, then the MAC 16 times) as a broadcast on port 9 of every network here."""
    b = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if len(b) != 6:
        return
    p = b"\xff" * 6 + b * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for dest in ["255.255.255.255"] + _broadcasts():
            try:
                s.sendto(p, (dest, 9))
            except OSError:
                pass


def identity(folder):
    """Id and key of this computer, created only once."""
    p = Path(folder) / "dispositivo.json"
    migrate.file(p)                 # {"id", "chiave"} from before the English rename
    if not p.exists():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"id": secrets.token_hex(8), "key": secrets.token_hex(32)}, f)
    return json.loads(p.read_text())


def modules(folder):
    """deckd's files to install: everything except the tests."""
    return [f for f in sorted(Path(folder).glob("*.py")) if not f.name.startswith(("test_", "record"))]


def version(folder):
    return hashlib.sha256(b"".join(f.read_bytes() for f in modules(folder))).hexdigest()[:10]


class Rejected(Exception):
    pass


class Link:
    """state: off | waiting (to be approved) | connected. `home` is the last snapshot of the house sent by the hub."""

    def __init__(self, conf, io, presentation, run, changed=lambda: None, save_fingerprint=lambda i: None, log=print, window=None):
        self.conf, self.io, self.presentation = conf, io, presentation
        self.run, self.changed, self.save_fingerprint, self.log = run, changed, save_fingerprint, log
        self.window = window
        self.state, self.home, self.w, self.loop = "off", None, None, None
        self.expected, self.n, self.tasks = {}, itertools.count(1), set()

    def _change(self, state):
        if state != self.state:
            self.state = state
            self.log("casa-hub:", state)
            self.changed()

    async def _open(self):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE       # the fingerprint counts, checked below
        for ip in self.conf.get("addresses", []):
            try:
                r, w = await asyncio.wait_for(asyncio.open_connection(ip, self.conf.get("port", 8771), ssl=ctx, limit=LIMIT), 6)
            except (OSError, asyncio.TimeoutError):
                continue
            view = hashlib.sha256(w.get_extra_info("ssl_object").getpeercert(True)).hexdigest()
            if self.conf.get("fingerprint") and not hmac.compare_digest(view, self.conf["fingerprint"]):
                w.close()
                raise Rejected(f"the certificate of {ip} is not casa-hub's")
            s = w.get_extra_info("socket")
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            return r, w, view
        return None

    async def _enter(self, r, w):
        w.write(row({"t": "ciao", "id": self.io["id"], **self.presentation}))
        while True:
            m = json.loads(await asyncio.wait_for(r.readline(), 15) or b'{"t":"end"}')
            if m["t"] == "record":
                w.write(row({"t": "key", "key": self.io["key"]}))
            elif m["t"] == "challenge":
                w.write(row({"t": "test", "h": signature(self.io["key"], m["n"])}))
            elif m["t"] == "ok":
                return True
            elif m["t"] == "waiting":
                return False
            else:
                raise Rejected(m.get("e", "connection refused"))

    async def run_loop(self):
        self.loop = asyncio.get_running_loop()
        while True:
            w = None
            try:
                a = await self._open()
                if a:
                    r, w, view = a
                    if await self._enter(r, w):
                        if not self.conf.get("fingerprint"):
                            self.conf["fingerprint"] = view
                            self.save_fingerprint(view)
                        self.w = w
                        self._change("connected")
                        await self._listen(r, w)
                    else:
                        self._change("waiting")
            except Rejected as e:
                self.log("casa-hub:", e)
                self._change("off")
            except (OSError, ValueError, asyncio.TimeoutError, KeyError):
                pass
            finally:
                if w:
                    w.close()
                self.w = None
                for f in self.expected.values():
                    f.cancel()
                self.expected.clear()
            if self.state == "connected":
                self._change("off")
            await asyncio.sleep(8)

    async def _listen(self, r, w):
        # the hub speaks at least every 15 seconds: beyond that, the link is dead (PC back from suspend, network changed)
        while text := await asyncio.wait_for(r.readline(), 40):
            m = json.loads(text)
            if m["t"] == "home":
                self.home = m["v"]
                self.changed()
            elif m["t"] == "outcome" and m["n"] in self.expected:
                f = self.expected.pop(m["n"])
                if not f.done():
                    f.set_result(m)
            elif m["t"] == "wake":           # the hub asks every deckd: the one on the same network wakes the PC
                await asyncio.to_thread(wake_on_lan, str(m.get("mac", "")))
            elif m["t"] in ("cmd", "window"):
                t = asyncio.create_task(self._per_noi(m, w))
                self.tasks.add(t)
                t.add_done_callback(self.tasks.discard)

    async def _per_noi(self, m, w):
        v = None
        try:
            if m["t"] == "window":
                e, v = None, await asyncio.to_thread(self.window, m["k"])
            else:
                e = await asyncio.to_thread(self.run, m["act"], m["id"], m["val"])
        except Exception as x:
            e = f"Error: {x.__class__.__name__}"
        w.write(row({"t": "outcome", "n": m["n"], "e": e, "v": v}))

    def send(self, state):
        if self.w:
            self.w.write(row({"t": "state", "v": state}))

    def ask(self, **m):
        """From another thread: sends the request to the hub and waits for the outcome. Raises OSError if not connected."""
        async def f():
            if not self.w:
                raise OSError("hub not connected")
            n = next(self.n)
            a = self.expected[n] = self.loop.create_future()
            self.w.write(row({**m, "n": n}))
            try:
                return await asyncio.wait_for(a, 100)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                raise OSError("hub does not answer") from None
            finally:
                self.expected.pop(n, None)
        return asyncio.run_coroutine_threadsafe(f(), self.loop).result(105)
