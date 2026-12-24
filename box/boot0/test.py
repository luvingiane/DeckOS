#!/usr/bin/env python3
"""Test of the boot0 readers from FEL (loader in DRAM, the BROM's SRAM is not touched), without writing to SD or flash: box in FEL (SD with sd_fel_switcher), deckd stopped.
Runs the test mode, waits for the return (or the watchdog reset: the DRAM stays), reads the trace."""
import struct, subprocess, sys, time
from pathlib import Path

O = Path.home() / ".cache/casa-deck/boot0"
SWITCHER = Path(sys.argv[1] if len(sys.argv) > 1 else "sd_fel_switcher.bin")
FLASH = Path(sys.argv[2] if len(sys.argv) > 2 else "flash-f133-16MB.bin")


def x(*a, t=30):
    return subprocess.run(["xfel", *a], capture_output=True, timeout=t)


def answers():
    try:
        return x("version", t=5).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def read(ind, n):
    f = O / "read.bin"
    x("read", hex(ind), str(n), str(f))
    return f.read_bytes()


assert answers(), "box not in FEL"
x("ddr", "f133")
SD_SECTORS, FLASH_BYTE = 8192, 16 << 20      # 4 MB of SD, the whole flash
z = bytearray(0x8000)
z[64:72] = struct.pack("<2I", SD_SECTORS, FLASH_BYTE)
(O / "zeros.bin").write_bytes(bytes(z))
x("write", "0x43ff0000", str(O / "zeros.bin"))
x("write", "0x43000000", str(O / "test.bin"))
try:
    x("exec", "0x43000004", t=10)      # BASE + 4: load_test, back to xfel
except subprocess.TimeoutExpired:
    pass
t0 = time.time()
while not answers():
    if time.time() - t0 > 60:
        sys.exit("FEL does not come back: power the box off and on")
    time.sleep(2)
print(f"FEL again after {time.time() - t0:.0f} s")
x("ddr", "f133")      # after a reset the DRAM must be turned on again; its content stays
t = struct.unpack("<24I", read(0x43ff0000, 96))
print("trace:", " ".join(hex(v) for v in t))
print("step", t[7], "| sd_init", t[2], "inner step", t[12], "ocr", hex(t[13]), "hc", t[3])
print("lettura SD 16:", t[4], "249:", t[5], "| seq A/B", t[9], t[10], "| flash:", t[6])
if t[7] >= 5:
    sd = read(0x43ff1000, 512)
    print("sector 16 = sd_fel_switcher:", sd == SWITCHER.read_bytes()[:512])
    fat = read(0x43ff1200, 512)
    print("sector 249 = FAT16:", fat[3:11], fat[0x36:0x3e])
    fl = read(0x43ff3000, 4096)
    print("flash 0-4K = backup:", fl == FLASH.read_bytes()[:4096])
if t[7] >= 7:
    print(f"SD {SD_SECTORS // 2048} MB: outcome {t[18]}, {t[19]} Mcycles | flash {FLASH_BYTE >> 20} MB: outcome {t[20]}, {t[21]} Mcycles")
    (O / "sd-4mb.bin").write_bytes(read(0x40000000, SD_SECTORS * 512))
    fl = read(0x41000000, FLASH_BYTE)
    b = FLASH.read_bytes()
    print("flash intera = backup:", fl == b, "| byte diversi:", sum(1 for i in range(0, len(b), 4096) if fl[i:i + 4096] != b[i:i + 4096]), "4K blocks")
    print("4 MB of SD saved in", O / "sd-4mb.bin", "(compare with the read from Linux)")
