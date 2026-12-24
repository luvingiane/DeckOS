"""Una finestra del PC sullo schermo del deck: KWin -> PipeWire -> JPEG -> box (porta 8766).
Dal box: una riga "id<tab>1" (tutto schermo) o "id<tab>0" (sotto al player), poi un byte per ogni fotogramma mostrato.
Il box conferma ogni fotogramma disegnato: se non sta dietro se ne saltano, e il ritardo non si accumula. L'audio resta sul PC."""
import asyncio
import re
import shutil
import struct
import sys
from pathlib import Path

PORTA = 8766
PIENO, PLAYER, IN_VOLO = (1024, 576), (928, 528), 2      # multipli di 16


def comando(nodo, misura):
    return ["gst-launch-1.0", "-q", "pipewiresrc", f"path={int(nodo)}", "do-timestamp=true", "!", "queue", "max-size-buffers=1", "leaky=downstream", "!",
            "videorate", "drop-only=true", "max-rate=30", "!", "videoconvertscale", "add-borders=true", "!",
            f"video/x-raw,format=I420,width={misura[0]},height={misura[1]},pixel-aspect-ratio=1/1,colorimetry=bt709", "!",
            "jpegenc", f"quality={88}", "!", "fdsink", "fd=1", "sync=false"]


def dividi(resto, pezzo):
    """(fotogrammi interi, avanzo): in un JPEG baseline FF D9 compare solo in fondo."""
    b, r = resto + pezzo, []
    while (i := b.find(b"\xff\xd9")) >= 0:
        r.append(b[:i + 2])
        b = b[i + 2:]
    return r, b


def programma(nome):
    if sys.platform == "win32":
        return nome                        # cattura, tocchi e PiP li fa finestre_win.py, senza programmi a parte
    p = Path.home() / ".local/bin" / nome
    return str(p) if p.exists() else shutil.which(nome)


def cattura_presente():
    return programma("casa-cattura")


def ferma(processi):
    for x in processi:
        if x.returncode is None:
            x.terminate()


async def servi(r, w, permessa, ambiente, misura_di, log=print, riga=None):
    """Una connessione = una finestra. Lunghezza 0 = finestra chiusa o ridotta. riga: la prima riga, se gia' letta."""
    P, compiti = asyncio.subprocess, []
    proc = []
    try:
        if riga is None:
            riga = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip()
        wid, _, pieno = riga.partition("\t")
        pieno, misura = pieno == "1", PIENO if pieno == "1" else PLAYER
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid) or not permessa(wid) or not cattura_presente():
            w.write(struct.pack("<I", 0))
            return
        s = {"ultimo": None, "volo": 0, "fine": False, "n": 0, "ora": 0, "aperte": 0}
        novita = asyncio.Event()
        vive = {}                              # numero -> (cattura, gstreamer)

        async def leggi(n, g):
            resto = b""
            while pezzo := await g.stdout.read(1 << 16):
                interi, resto = dividi(resto, pezzo)
                if interi and n >= s["ora"]:
                    s["ora"], s["ultimo"] = n, interi[-1]
                    for v in [v for v in vive if v < n]:           # la cattura nuova e' partita: via la vecchia
                        ferma(vive.pop(v))
                    novita.set()
            if n == s["aperte"]:
                s["fine"] = True
                novita.set()

        async def apri():
            """KWin smette di mandare fotogrammi quando la finestra cambia misura: ogni misura ha la sua cattura."""
            c = await asyncio.create_subprocess_exec(cattura_presente(), wid, stdin=P.PIPE, stdout=P.PIPE, stderr=P.DEVNULL, env=ambiente)
            proc.append(c)
            nodo = (await asyncio.wait_for(c.stdout.readline(), 5)).strip()
            if not nodo.isdigit():
                return False
            g = await asyncio.create_subprocess_exec(*comando(nodo, misura), stdout=P.PIPE, stderr=P.DEVNULL, env=ambiente)
            proc.append(g)
            s["aperte"] += 1
            vive[s["aperte"]] = (c, g)
            compiti.append(asyncio.create_task(leggi(s["aperte"], g)))
            return True

        async def conferme():
            try:
                while b := await r.read(256):
                    s["volo"] -= len(b)
                    novita.set()
            except OSError:
                pass                       # box riavviato: senza questo la cattura resterebbe accesa
            s["fine"] = s["via"] = True
            novita.set()

        async def segui():
            """Chiusa o ridotta a icona: fine. Misura cambiata e ferma: cattura nuova."""
            grande = lambda: [round(v) for v in misura_di(wid)[2:]]
            mia = prima = grande()
            while permessa(wid):
                await asyncio.sleep(0.05)
                ora = grande()
                if ora and ora != mia and ora == prima:
                    mia = ora
                    if not await apri():
                        break
                prima = ora
            s["fine"] = True
            novita.set()
        if not await apri():
            w.write(struct.pack("<I", 0))
            return
        compiti += [asyncio.create_task(x) for x in (conferme(), segui())]
        log("video: avviato", misura)
        while not s["fine"]:
            await novita.wait()
            novita.clear()
            if s["ultimo"] and s["volo"] < IN_VOLO:
                f, s["ultimo"] = s["ultimo"], None
                w.write(struct.pack("<I", len(f)) + f)
                s["volo"] += 1
                s["n"] += 1
                await w.drain()
        if not s.get("via"):
            w.write(struct.pack("<I", 0))
        log("video: finito,", s["n"], "fotogrammi")
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        for t in compiti:
            t.cancel()
        for x in reversed(proc):
            ferma([x])
            await x.wait()
        w.close()


if __name__ == "__main__":
    a, b = b"\xff\xd8\xff1\xff\x00\xff\xd9", b"\xff\xd8\xff22\xff\xd9"
    t, resto, tutti = a + b + a[:3], b"", []
    for i in range(len(t)):
        x, resto = dividi(resto, t[i:i + 1])
        tutti += x
    assert tutti == [a, b] and resto == a[:3]

    async def rifiuta():
        srv = await asyncio.start_server(lambda r, w: servi(r, w, lambda _: False, None, None), "127.0.0.1", 0)
        r, w = await asyncio.open_connection(*srv.sockets[0].getsockname())
        w.write(b"{00000000-0000-0000-0000-000000000000}\t1\n")
        assert await r.read() == b"\0\0\0\0", "finestra non in elenco: niente cattura"
        w.close()
    asyncio.run(rifiuta())
    print("ok")
