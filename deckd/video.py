"""A PC window on the deck's screen: KWin -> PipeWire -> JPEG -> box (port 8766).
From the box: a line "id<tab>1" (full screen) or "id<tab>0" (under the player), then one byte for every frame shown.
The box confirms every frame drawn: if it cannot keep up some are skipped, and the delay does not build up. The audio stays on the PC."""
import asyncio
import re
import shutil
import struct
import sys
from pathlib import Path

PORT = 8766
FULL, PLAYER, IN_FLIGHT = (1024, 576), (928, 528), 2      # multiples of 16


def command(nodo, size):
    return ["gst-launch-1.0", "-q", "pipewiresrc", f"path={int(nodo)}", "do-timestamp=true", "!", "queue", "max-size-buffers=1", "leaky=downstream", "!",
            "videorate", "drop-only=true", "max-rate=30", "!", "videoconvertscale", "add-borders=true", "!",
            f"video/x-raw,format=I420,width={size[0]},height={size[1]},pixel-aspect-ratio=1/1,colorimetry=bt709", "!",
            "jpegenc", f"quality={88}", "!", "fdsink", "fd=1", "sync=false"]


def split(resto, piece):
    """(whole frames, leftover): in a baseline JPEG FF D9 appears only at the end."""
    b, r = resto + piece, []
    while (i := b.find(b"\xff\xd9")) >= 0:
        r.append(b[:i + 2])
        b = b[i + 2:]
    return r, b


def program(name):
    if sys.platform == "win32":
        return name                        # capture, touches and PiP are done by windows_win.py, without separate programs
    p = Path.home() / ".local/bin" / name
    return str(p) if p.exists() else shutil.which(name)


def capture_present():
    return program("casa-capture")


def stop(processes):
    for x in processes:
        if x.returncode is None:
            x.terminate()


async def serve(r, w, allowed, env, size_di, log=print, row=None):
    """One connection = one window. Length 0 = window closed or minimized. row: the first line, if already read."""
    P, tasks = asyncio.subprocess, []
    proc = []
    try:
        if row is None:
            row = (await asyncio.wait_for(r.readline(), 5)).decode(errors="replace").strip()
        wid, _, full = row.partition("\t")
        full, size = full == "1", FULL if full == "1" else PLAYER
        if not re.fullmatch(r"\{[0-9a-f-]{36}\}", wid) or not allowed(wid) or not capture_present():
            w.write(struct.pack("<I", 0))
            return
        s = {"last": None, "inflight": 0, "end": False, "n": 0, "now": 0, "open": 0}
        poke = asyncio.Event()
        alive = {}                              # number -> (capture, gstreamer)

        async def read(n, g):
            resto = b""
            while piece := await g.stdout.read(1 << 16):
                whole, resto = split(resto, piece)
                if whole and n >= s["now"]:
                    s["now"], s["last"] = n, whole[-1]
                    for v in [v for v in alive if v < n]:           # the new capture has started: the old one goes
                        stop(alive.pop(v))
                    poke.set()
            if n == s["open"]:
                s["end"] = True
                poke.set()

        async def open():
            """KWin stops sending frames when the window changes size: each size has its own capture."""
            c = await asyncio.create_subprocess_exec(capture_present(), wid, stdin=P.PIPE, stdout=P.PIPE, stderr=P.DEVNULL, env=env)
            proc.append(c)
            nodo = (await asyncio.wait_for(c.stdout.readline(), 5)).strip()
            if not nodo.isdigit():
                return False
            g = await asyncio.create_subprocess_exec(*command(nodo, size), stdout=P.PIPE, stderr=P.DEVNULL, env=env)
            proc.append(g)
            s["open"] += 1
            alive[s["open"]] = (c, g)
            tasks.append(asyncio.create_task(read(s["open"], g)))
            return True

        async def acks():
            try:
                while b := await r.read(256):
                    s["inflight"] -= len(b)
                    poke.set()
            except OSError:
                pass                       # box restarted: without this the capture would stay on
            s["end"] = s["via"] = True
            poke.set()

        async def follow():
            """Closed or minimized: end. Size changed and stopped: a new capture."""
            big = lambda: [round(v) for v in size_di(wid)[2:]]
            my = before = big()
            while allowed(wid):
                await asyncio.sleep(0.05)
                now = big()
                if now and now != my and now == before:
                    my = now
                    if not await open():
                        break
                before = now
            s["end"] = True
            poke.set()
        if not await open():
            w.write(struct.pack("<I", 0))
            return
        tasks += [asyncio.create_task(x) for x in (acks(), follow())]
        log("video: started", size)
        while not s["end"]:
            await poke.wait()
            poke.clear()
            if s["last"] and s["inflight"] < IN_FLIGHT:
                f, s["last"] = s["last"], None
                w.write(struct.pack("<I", len(f)) + f)
                s["inflight"] += 1
                s["n"] += 1
                await w.drain()
        if not s.get("via"):
            w.write(struct.pack("<I", 0))
        log("video: ended,", s["n"], "frames")
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        for t in tasks:
            t.cancel()
        for x in reversed(proc):
            stop([x])
            await x.wait()
        w.close()


if __name__ == "__main__":
    a, b = b"\xff\xd8\xff1\xff\x00\xff\xd9", b"\xff\xd8\xff22\xff\xd9"
    t, resto, everything = a + b + a[:3], b"", []
    for i in range(len(t)):
        x, resto = split(resto, t[i:i + 1])
        everything += x
    assert everything == [a, b] and resto == a[:3]

    async def reject():
        srv = await asyncio.start_server(lambda r, w: serve(r, w, lambda _: False, None, None), "127.0.0.1", 0)
        r, w = await asyncio.open_connection(*srv.sockets[0].getsockname())
        w.write(b"{00000000-0000-0000-0000-000000000000}\t1\n")
        assert await r.read() == b"\0\0\0\0", "window not in the list: no capture"
        w.close()
    asyncio.run(reject())
    print("ok")
