#!/usr/bin/env python3
"""Updates the system on the box's microSD (standalone boot, box/boot0): builds the "slot" image from the files installed
for deckd (~/.local/share/carplay-deck) and writes it into the older of the two slots (A at sector 2048, B at 67584), over the cable,
from the box itself: the box receives it with nc and writes it with dd. The good slot stays until the new one is verified (MD5).
The box boots from the valid slot with the highest number. Use: tools/sd_update.py [--boot0] [--restart]
  --boot0    also rewrites the loader at sector 16 (rare: only if box/boot0 changed)
  --restart  restarts the box at the end (first it checks there is no call in progress)"""
import hashlib
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
O = Path.home() / ".cache/casa-deck/boot0"
SLOT = {"A": 2048, "B": 2048 + 65536}
BOX, PC, PORT = "192.168.7.2", "192.168.7.1", 9001


def bx(cmd, t=120):
    return subprocess.run([sys.executable, str(HERE / "bx.py"), cmd, str(t)], capture_output=True, text=True, timeout=t + 30).stdout


def seq(sector):
    """The image number in that slot (0 if there is no CASAIMG1 header)."""
    out = bx(f"dd if=/dev/mmcblk0 bs=512 skip={sector} count=1 2>/dev/null | od -An -c -N8; "
             f"dd if=/dev/mmcblk0 bs=512 skip={sector} count=1 2>/dev/null | od -An -tu4 -j8 -N4")
    rows = [r for r in out.splitlines() if r.strip() and "dd if" not in r and "END" not in r]
    magic = next((r for r in rows if "C   A   S   A" in r), "")
    num = next((r.split()[0] for r in rows if r.split() and r.split()[0].isdigit()), "0")
    return int(num) if "I   M   G   1" in magic else 0


def write(data, sector):
    def send():
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((PC, PORT))
        s.listen(1)
        s.settimeout(60)
        c, _ = s.accept()
        c.sendall(data)
        c.close()
        s.close()
    t = threading.Thread(target=send)
    t.start()
    time.sleep(1)
    bx(f"nc {PC} {PORT} | dd of=/dev/mmcblk0 bs=512 seek={sector} 2>/dev/null; sync", 300)
    t.join()
    n = (len(data) + 511) // 512
    expected = hashlib.md5(data + b"\0" * (n * 512 - len(data))).hexdigest()
    read = next((p for p in bx(f"dd if=/dev/mmcblk0 bs=512 skip={sector} count={n} 2>/dev/null | md5sum", 300).split()
                  if len(p) == 32), "")
    if read != expected:
        sys.exit(f"sector {sector}: badly written (MD5 {read or '?'} instead of {expected}); the old slot is intact")
    print(f"sector {sector}: written and verified ({len(data) >> 10} KiB)")


def main():
    a = sys.argv[1:]
    if subprocess.run(["ping", "-c1", "-W2", BOX], capture_output=True).returncode:
        sys.exit("the box does not answer on the cable")
    number = int(time.time())
    subprocess.run(["sh", str(HERE.parent / "box/boot0/build.sh"), str(number)], check=True, capture_output=True)
    sa, sb = seq(SLOT["A"]), seq(SLOT["B"])
    where = "A" if sa <= sb else "B"
    print(f"slot A {sa or 'empty'}, slot B {sb or 'empty'}: writing {where} ({number})")
    write((O / "slot.bin").read_bytes(), SLOT[where])
    if "--boot0" in a:
        write((O / "boot0.bin").read_bytes(), 16)
    if "--restart" in a:
        if subprocess.run([sys.executable, str(Path.home() / ".local/share/carplay-deck/tools/in_call.py")]).returncode:
            sys.exit("call in progress: no restart")
        bx("sync; reboot -f", 5)
        print("box restarted: it boots again from the SD in a few seconds")


if __name__ == "__main__":
    main()
