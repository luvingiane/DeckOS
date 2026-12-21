"""Rimette in passo il BROM Allwinner (FEL) dopo un caricamento interrotto: restano in coda risposte mai lette
e xfel fallisce con "usb bulk send error" finche' qualcuno non le legge. Solo Linux (usbdevfs)."""
import ctypes
import fcntl
import glob
import os
import struct


class _Bulk(ctypes.Structure):
    _fields_ = [("ep", ctypes.c_uint), ("len", ctypes.c_uint), ("attesa", ctypes.c_uint), ("dati", ctypes.c_void_p)]


CLAIMINTERFACE = 0x8004550F
BULK = (3 << 30) | (ctypes.sizeof(_Bulk) << 16) | (ord("U") << 8) | 2


def trova():
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            v = [open(f"{d}/{n}").read().strip() for n in ("idVendor", "idProduct", "busnum", "devnum")]
        except OSError:
            continue
        if v[:2] == ["1f3a", "efe8"]:
            return f"/dev/bus/usb/{int(v[2]):03d}/{int(v[3]):03d}"
    return None


def svuota():
    """Legge le risposte rimaste. Torna quante erano."""
    p = trova()
    if not p:
        return 0
    fd = os.open(p, os.O_RDWR)
    try:
        fcntl.ioctl(fd, CLAIMINTERFACE, struct.pack("I", 0))
        buf, n = ctypes.create_string_buffer(16384), 0
        while n < 64:
            try:
                fcntl.ioctl(fd, BULK, _Bulk(0x82, len(buf), 300, ctypes.addressof(buf)))
            except OSError:
                break
            n += 1
        return n
    finally:
        os.close(fd)


if __name__ == "__main__":
    print(trova(), svuota())
