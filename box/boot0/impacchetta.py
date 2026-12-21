#!/usr/bin/env python3
"""boot0 e immagini del box.
  impacchetta.py boot0 stub.bin carica.bin uscita.bin        -> boot0 eGON (payload DRAM di xfel compreso)
  impacchetta.py slot SEQ fw_jump.bin deck.dtb Image uscita  -> immagine "slot" letta da carica.c
  impacchetta.py prova                                       -> controlli sui formati"""
import struct, sys, zlib
from pathlib import Path

QUI = Path(__file__).parent
PAYLOAD = QUI / "f133-ddr.bin"          # xfel 96788a0, chips/d1_f133.c f133_ddr_payload (parametri DDR2 inclusi)
CARICA = {"fw_jump.bin": 0x40000000, "deck.dtb": 0x43e00000, "Image": 0x40200000}   # ordine: OpenSBI, DTB, kernel


def boot0(stub, carica, lungo=0x5000):
    p = PAYLOAD.read_bytes()
    assert 0x200 + len(p) <= 0x4400, "il payload DRAM invade il caricatore"
    assert len(stub) <= 0x200 - 0x30 and 0x4400 + len(carica) <= lungo
    b = bytearray(lungo)
    b[0:4] = struct.pack("<I", 0x0300006f)         # j +0x30
    b[4:12] = b"eGON.BT0"
    b[0x10:0x14] = struct.pack("<I", lungo)
    b[0x14:0x28] = struct.pack("<I4sIII", 0x30, b"3000", 0x20000, 0x20000, 0)
    b[0x28] = 0xFF                                  # il BROM ci scrive la sorgente; 0xFF = lanciato da FEL
    b[0x2c:0x30] = b"4.0\0"
    b[0x30:0x30 + len(stub)] = stub
    b[0x200:0x200 + len(p)] = p
    b[0x4400:0x4400 + len(carica)] = carica
    b[0xc:0x10] = struct.pack("<I", 0x5F0A6C39)
    b[0xc:0x10] = struct.pack("<I", sum(struct.unpack(f"<{lungo // 4}I", b)) & 0xffffffff)
    return bytes(b)


def slot(seq, pezzi):
    """pezzi: [(indirizzo, dati)]; ogni pezzo comincia a 512 byte interi (la SD legge a settori)."""
    corpo, voci, off = b"", [], 512
    for ind, d in pezzi:
        voci.append(struct.pack("<4I", ind, off, len(d), zlib.crc32(d)))
        pad = (-len(d)) % 512
        corpo += d + b"\0" * pad
        off += len(d) + pad
    voci += [b"\0" * 16] * (8 - len(voci))
    h = b"CASAIMG1" + struct.pack("<2I", seq, len(pezzi)) + b"".join(voci)
    h += struct.pack("<I", zlib.crc32(h))
    return h + b"\0" * (512 - len(h)) + corpo


def prova():
    s = slot(7, [(0x40000000, b"sbi"), (0x43e00000, b"dtb" * 300), (0x40200000, b"k" * 1000)])
    assert s[:8] == b"CASAIMG1" and len(s) % 512 == 0
    seq, n = struct.unpack_from("<2I", s, 8)
    assert (seq, n) == (7, 3)
    crc = struct.unpack_from("<I", s, 8 + 8 + 8 * 16)[0]
    assert crc == zlib.crc32(s[:8 + 8 + 8 * 16])
    for i in range(n):
        ind, off, ln, c = struct.unpack_from("<4I", s, 16 + 16 * i)
        assert off % 512 == 0 and zlib.crc32(s[off:off + ln]) == c
    b = boot0(b"\x13\0\0\0", b"\x13\0\0\0")
    assert sum(struct.unpack(f"<{len(b) // 4}I", b)) & 0xffffffff == (2 * struct.unpack_from("<I", b, 12)[0] - 0x5F0A6C39) & 0xffffffff
    print("formati ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "boot0":
        Path(a[3]).write_bytes(boot0(Path(a[1]).read_bytes(), Path(a[2]).read_bytes()))
    elif a[0] == "slot":
        Path(a[5]).write_bytes(slot(int(a[1]), [(CARICA[Path(f).name], Path(f).read_bytes()) for f in a[2:5]]))
    else:
        prova()
