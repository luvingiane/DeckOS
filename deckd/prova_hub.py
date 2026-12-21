"""Prova dell'hub vero in questo processo: registrazione, approvazione, sfida, permessi, comandi tra computer, impronta, pagina."""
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
os.environ["CASA_DATI"] = str(T / "hub")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
import hub as H  # noqa: E402
from aiohttp import web  # noqa: E402
import collegamento as col  # noqa: E402


def porta():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def fino(f, sec=12):
    for _ in range(sec * 20):
        if f():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("tempo scaduto")


async def main():
    h = H.Hub()
    h.comando_casa = lambda az, i, v: fatti.append((az, i, v))
    h.server = h.luci_raccogli = lambda: None
    fatti, P, W = [], porta(), porta()
    srv = await asyncio.start_server(h.computer, "127.0.0.1", P, ssl=h.tls)
    r = web.AppRunner(h.app())
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", W, ssl_context=h.tls).start()

    def computer(nome, **conf):
        (T / nome).mkdir(exist_ok=True)
        ric = []
        c = col.Collegamento({"indirizzi": ["127.0.0.1"], "porta": P, **conf}, col.identita(T / nome), {"nome": nome, "versione": "1"},
                             lambda *a: ric.append(a), salva_impronta=lambda i: None, log=lambda *a: None, finestra=lambda k: [("DET", k, nome)])
        return c, ric, asyncio.create_task(c.gira())
    a, _, ta = computer("alfa")
    await fino(lambda: a.stato == "attesa")
    d = h.c["dispositivi"][a.io["id"]]
    assert not d["approvato"] and not h.vivi, "in attesa non vede niente"
    d["approvato"] = True
    await fino(lambda: a.stato == "collegato" and a.casa)
    assert a.conf["impronta"] == h.impronta and "chiave" not in json.dumps(a.casa)
    b, visti, tb = computer("beta")
    await fino(lambda: b.stato == "attesa")
    h.c["dispositivi"][b.io["id"]]["approvato"] = True
    await fino(lambda: b.stato == "collegato")
    chiedi = lambda c, **m: asyncio.to_thread(lambda: c.chiedi(**m))
    cmd = lambda c, az, a=None: chiedi(c, t="cmd", a=a, az=az, id="x", val="1")
    assert "permesso" in (await cmd(a, "guest_stop"))["e"] and not fatti, "server: di base no"
    assert (await cmd(a, "luce"))["e"] is None and fatti == [("luce", "x", "1")]
    assert "non può comandare" in (await cmd(a, "volume", b.io["id"]))["e"] and not visti
    d["permessi"]["altri"] = True
    assert (await cmd(a, "volume", b.io["id"]))["e"] is None and visti == [("volume", "x", "1")]
    m = await chiedi(a, t="finestra", k="pc:" + b.io["id"])
    assert m["v"] == [["DET", "pc:" + b.io["id"], "beta"]], m
    assert "non risponde" in (await chiedi(a, t="finestra", k="pc:" + "0" * 16))["e"]
    # chiave sbagliata e certificato sbagliato
    falso = col.Collegamento({"indirizzi": ["127.0.0.1"], "porta": P}, {"id": a.io["id"], "chiave": "0" * 64}, {"nome": "falso"}, None, log=lambda *x: err.append(x))
    err = []
    tf = asyncio.create_task(falso.gira())
    await fino(lambda: err)
    assert "chiave non valida" in str(err) and falso.stato == "spento" and a.stato == "collegato"
    altro, _, tz = computer("zeta", impronta="ab" * 32)
    altro.log = lambda *x: err.append(x)
    await fino(lambda: "certificato" in str(err))
    # pagina
    ctx = ssl._create_unverified_context()

    def http(p, dati=None, **t):
        q = urllib.request.Request(f"https://127.0.0.1:{W}{p}", data=dati, headers=t)
        try:
            with urllib.request.urlopen(q, context=ctx, timeout=5) as x:
                return x.status, x.headers.get("Set-Cookie", ""), x.read()
        except urllib.error.HTTPError as e:
            return e.code, "", e.read()
    H_ = lambda *x, **k: asyncio.to_thread(http, *x, **k)
    assert (await H_("/api/stato"))[0] == 401 and (await H_("/pagina.js"))[0] == 401
    assert (await chiedi(a, t="biglietto"))["e"], "senza admin niente biglietto"
    d["permessi"]["admin"] = True
    via = (await chiedi(a, t="biglietto"))["v"]
    s, ck, _ = await H_(via)
    assert s == 200 and "HttpOnly" in ck and "Secure" in ck and (await H_(via))[0] == 403, "il biglietto vale una volta"
    ck = ck.split(";")[0]
    s, _, corpo = await H_("/api/stato", Cookie=ck)
    assert s == 200 and a.io["chiave"].encode() not in corpo
    j = b'{"password":"una password lunga"}'
    assert (await H_("/api/password", j, Cookie=ck, Origin="https://altrove.it"))[0] == 403
    assert (await H_("/api/password", j, Cookie=ck, Origin=f"https://127.0.0.1:{W}"))[0] == 200
    o = f"https://127.0.0.1:{W}"
    assert (await H_("/api/entra", b'{"password":"sbagliata"}', Origin=o))[0] == 403 and (await H_("/api/entra", j, Origin=o))[0] == 200
    assert "una password" not in (T / "hub/casa.json").read_text() and oct((T / "hub/casa.json").stat().st_mode)[-3:] == "600"
    for t in (ta, tb, tf, tz):
        t.cancel()
    srv.close()
    await r.cleanup()
    print("ok")

asyncio.run(main())
