#!/usr/bin/env python3
"""Prova dei lettori del boot0 da FEL (caricatore in DRAM, la SRAM del BROM non si tocca), senza scrivere su SD o flash: box in FEL (SD con sd_fel_switcher), deckd fermo.
Lancia la modalita' prova, aspetta il ritorno (o il reset del watchdog: la DRAM resta), legge la traccia."""
import struct, subprocess, sys, time
from pathlib import Path

O = Path.home() / ".cache/casa-deck/boot0"
SWITCHER = Path(sys.argv[1] if len(sys.argv) > 1 else "sd_fel_switcher.bin")
FLASH = Path(sys.argv[2] if len(sys.argv) > 2 else "flash-f133-16MB.bin")


def x(*a, t=30):
    return subprocess.run(["xfel", *a], capture_output=True, timeout=t)


def risponde():
    try:
        return x("version", t=5).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def leggi(ind, n):
    f = O / "letto.bin"
    x("read", hex(ind), str(n), str(f))
    return f.read_bytes()


assert risponde(), "box non in FEL"
x("ddr", "f133")
SD_SETTORI, FLASH_BYTE = 8192, 16 << 20      # 4 MB di SD, tutta la flash
z = bytearray(0x8000)
z[64:72] = struct.pack("<2I", SD_SETTORI, FLASH_BYTE)
(O / "zeri.bin").write_bytes(bytes(z))
x("write", "0x43ff0000", str(O / "zeri.bin"))
x("write", "0x43000000", str(O / "prova.bin"))
try:
    x("exec", "0x43000004", t=10)      # BASE + 4: carica_prova, torna a xfel
except subprocess.TimeoutExpired:
    pass
t0 = time.time()
while not risponde():
    if time.time() - t0 > 60:
        sys.exit("FEL non torna: serve spegnere e riaccendere")
    time.sleep(2)
print(f"FEL di nuovo dopo {time.time() - t0:.0f} s")
x("ddr", "f133")      # dopo un reset la DRAM va riaccesa; il contenuto resta
t = struct.unpack("<24I", leggi(0x43ff0000, 96))
print("traccia:", " ".join(hex(v) for v in t))
print("passo", t[7], "| sd_init", t[2], "passo interno", t[12], "ocr", hex(t[13]), "hc", t[3])
print("lettura SD 16:", t[4], "249:", t[5], "| seq A/B", t[9], t[10], "| flash:", t[6])
if t[7] >= 5:
    sd = leggi(0x43ff1000, 512)
    print("settore 16 = sd_fel_switcher:", sd == SWITCHER.read_bytes()[:512])
    fat = leggi(0x43ff1200, 512)
    print("settore 249 = FAT16:", fat[3:11], fat[0x36:0x3e])
    fl = leggi(0x43ff3000, 4096)
    print("flash 0-4K = backup:", fl == FLASH.read_bytes()[:4096])
if t[7] >= 7:
    print(f"SD {SD_SETTORI // 2048} MB: esito {t[18]}, {t[19]} Mcicli | flash {FLASH_BYTE >> 20} MB: esito {t[20]}, {t[21]} Mcicli")
    (O / "sd-4mb.bin").write_bytes(leggi(0x40000000, SD_SETTORI * 512))
    fl = leggi(0x41000000, FLASH_BYTE)
    b = FLASH.read_bytes()
    print("flash intera = backup:", fl == b, "| byte diversi:", sum(1 for i in range(0, len(b), 4096) if fl[i:i + 4096] != b[i:i + 4096]), "blocchi da 4K")
    print("SD 4 MB salvata in", O / "sd-4mb.bin", "(da confrontare con la lettura da Linux)")
