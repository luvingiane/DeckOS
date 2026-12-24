"""Test of the real hub in this process: registration, approval, challenge, permissions, commands between computers, fingerprint, page."""
import asyncio
import json
import os
import socket
import ssl
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

T = Path(tempfile.mkdtemp())
os.environ["HOME_DATA"] = str(T / "hub")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import hub as H  # noqa: E402
from aiohttp import web  # noqa: E402
import link as col  # noqa: E402


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def until(f, sec=12):
    for _ in range(sec * 20):
        if f():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("time out")


async def main():
    h = H.Hub()
    h.command_home = lambda act, i, v: finished.append((act, i, v))
    h.server = h.lights_collect = lambda: None
    finished, P, W = [], port(), port()
    srv = await asyncio.start_server(h.computer, "127.0.0.1", P, ssl=h.tls)
    r = web.AppRunner(h.app())
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", W, ssl_context=h.tls).start()

    def computer(name, **conf):
        (T / name).mkdir(exist_ok=True)
        ric = []
        c = col.Link({"addresses": ["127.0.0.1"], "port": P, **conf}, col.identity(T / name), {"name": name, "version": "1"},
                             lambda *a: ric.append(a), save_fingerprint=lambda i: None, log=lambda *a: None, window=lambda k: [("DET", k, name)])
        return c, ric, asyncio.create_task(c.run_loop())
    a, _, ta = computer("alfa")
    await until(lambda: a.state == "waiting")
    d = h.c["devices"][a.io["id"]]
    assert not d["approved"] and not h.alive, "waiting sees nothing"
    d["approved"] = True
    await until(lambda: a.state == "connected" and a.home)
    assert a.conf["fingerprint"] == h.fingerprint and "key" not in json.dumps(a.home)
    b, seen, tb = computer("beta")
    await until(lambda: b.state == "waiting")
    h.c["devices"][b.io["id"]]["approved"] = True
    await until(lambda: b.state == "connected")
    ask = lambda c, **m: asyncio.to_thread(lambda: c.ask(**m))
    cmd = lambda c, act, a=None: ask(c, t="cmd", a=a, act=act, id="x", val="1")
    assert "permission" in (await cmd(a, "guest_stop"))["e"] and not finished, "server: off by default"
    assert (await cmd(a, "light"))["e"] is None and finished == [("light", "x", "1")]
    assert "cannot command" in (await cmd(a, "volume", b.io["id"]))["e"] and not seen
    d["permissions"]["others"] = True
    assert (await cmd(a, "volume", b.io["id"]))["e"] is None and seen == [("volume", "x", "1")]
    m = await ask(a, t="window", k="pc:" + b.io["id"])
    assert m["v"] == [["DET", "pc:" + b.io["id"], "beta"]], m
    assert "not responding" in (await ask(a, t="window", k="pc:" + "0" * 16))["e"]
    # wrong key and wrong certificate
    falso = col.Link({"addresses": ["127.0.0.1"], "port": P}, {"id": a.io["id"], "key": "0" * 64}, {"name": "falso"}, None, log=lambda *x: err.append(x))
    err = []
    tf = asyncio.create_task(falso.run_loop())
    await until(lambda: err)
    assert "invalid key" in str(err) and falso.state == "off" and a.state == "connected"
    other, _, tz = computer("zeta", fingerprint="ab" * 32)
    other.log = lambda *x: err.append(x)
    await until(lambda: "certificate" in str(err))
    # page
    ctx = ssl._create_unverified_context()

    def http(p, data=None, **t):
        q = urllib.request.Request(f"https://127.0.0.1:{W}{p}", data=data, headers=t)
        try:
            with urllib.request.urlopen(q, context=ctx, timeout=5) as x:
                return x.status, x.headers.get("Set-Cookie", ""), x.read()
        except urllib.error.HTTPError as e:
            return e.code, "", e.read()
    H_ = lambda *x, **k: asyncio.to_thread(http, *x, **k)
    assert (await H_("/api/state"))[0] == 401 and (await H_("/page.js"))[0] == 401
    assert (await ask(a, t="ticket"))["e"], "no admin, no ticket"
    d["permissions"]["admin"] = True
    via = (await ask(a, t="ticket"))["v"]
    s, ck, _ = await H_(via)
    assert s == 200 and "HttpOnly" in ck and "Secure" in ck and (await H_(via))[0] == 403, "the ticket works once"
    ck = ck.split(";")[0]
    s, _, body = await H_("/api/state", Cookie=ck)
    assert s == 200 and a.io["key"].encode() not in body
    j = b'{"password":"a long password here"}'
    assert (await H_("/api/password", j, Cookie=ck, Origin="https://elsewhere.it"))[0] == 403
    assert (await H_("/api/password", j, Cookie=ck, Origin=f"https://127.0.0.1:{W}"))[0] == 200
    o = f"https://127.0.0.1:{W}"
    assert (await H_("/api/enter", b'{"password":"sbagliata"}', Origin=o))[0] == 403 and (await H_("/api/enter", j, Origin=o))[0] == 200
    assert "a password" not in (T / "hub/home.json").read_text() and oct((T / "hub/home.json").stat().st_mode)[-3:] == "600"
    for t in (ta, tb, tf, tz):
        t.cancel()
    srv.close()
    await r.cleanup()
    print("ok")

asyncio.run(main())
