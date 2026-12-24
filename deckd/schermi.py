"""I monitor del PC e la loro luminosita', tutti, come utente.
Linux con Plasma 6: org.kde.ScreenBrightness (interni e DDC/CI, gia' letti da Plasma: niente attese di ddcutil).
Senza Plasma: ddcutil. Windows: dxva2.dll (DDC/CI).
Un monitor: {"id": "display0" | "ddc:1" | "win:0", "nome": "27E40", "lum": 0-100}."""
import json
import re
import subprocess
import sys

KDE = "org.kde.ScreenBrightness"


def _bus(*a):
    r = subprocess.run(["busctl", "--user", "--json=short", *a], capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise OSError(r.stderr.strip())
    return json.loads(r.stdout)["data"] if r.stdout.strip() else None


def _kde():
    out = []
    for d in _bus("get-property", KDE, "/org/kde/ScreenBrightness", KDE, "DisplaysDBusNames"):
        p = _bus("call", KDE, f"/org/kde/ScreenBrightness/{d}", "org.freedesktop.DBus.Properties", "GetAll", "s", KDE + ".Display")[0]
        v = {k: x["data"] for k, x in p.items()}
        out.append({"id": d, "nome": v.get("Label") or d, "lum": round(v.get("Brightness", 0) * 100 / max(1, v.get("MaxBrightness", 1)))})
    return out


def _ddc():
    r = subprocess.run(["ddcutil", "detect", "--brief"], capture_output=True, text=True, timeout=30)
    out = []
    for n, nome in re.findall(r"Display (\d+)\n(?:.*\n)*?\s+Monitor:\s+\S*?:(\S*?):", r.stdout):
        g = subprocess.run(["ddcutil", "getvcp", "10", "--brief", "--display", n], capture_output=True, text=True, timeout=15).stdout.split()
        if len(g) >= 5 and g[0] == "VCP":
            out.append({"id": f"ddc:{n}", "nome": nome or f"Monitor {n}", "lum": round(int(g[3]) * 100 / max(1, int(g[4])))})
    return out


def _nome_edid(schermo):
    """Il nome scritto nel monitor (EDID nel registro), dal nome Windows dello schermo (\\\\.\\DISPLAY1)."""
    import ctypes
    import winreg
    from ctypes import wintypes as W

    class Disp(ctypes.Structure):
        _fields_ = [("cb", W.DWORD), ("nome", W.WCHAR * 32), ("testo", W.WCHAR * 128), ("flag", W.DWORD), ("id", W.WCHAR * 128), ("k", W.WCHAR * 128)]
    d = Disp(cb=ctypes.sizeof(Disp))
    if not ctypes.windll.user32.EnumDisplayDevicesW(schermo, 0, ctypes.byref(d), 1):
        return ""
    p = d.id.split("#")                     # \\\\?\\DISPLAY#AOC2790#5&...#{...}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{p[1]}\{p[2]}\Device Parameters") as k:
            e = winreg.QueryValueEx(k, "EDID")[0]
    except (OSError, IndexError):
        return ""
    return next((e[o + 5:o + 18].split(b"\n")[0].decode("ascii", "ignore").strip() for o in (54, 72, 90, 108) if e[o:o + 4] == b"\0\0\0\xfc"), "")


def _win(imposta=None):
    """DDC/CI con dxva2.dll, come utente. imposta: (numero, luminosita'), se no li legge tutti."""
    import ctypes
    from ctypes import wintypes as W
    u, dx, out, trovati = ctypes.windll.user32, ctypes.windll.dxva2, [], []

    class Fisico(ctypes.Structure):
        _fields_ = [("h", W.HANDLE), ("testo", W.WCHAR * 128)]

    class Info(ctypes.Structure):
        _fields_ = [("cb", W.DWORD), ("a", W.RECT), ("b", W.RECT), ("flag", W.DWORD), ("nome", W.WCHAR * 32)]
    giro = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.c_void_p, W.LPARAM)(lambda m, *_: trovati.append(m) or True)
    u.EnumDisplayMonitors(None, None, giro, 0)
    for i, m in enumerate(trovati):
        n, info = W.DWORD(), Info(cb=ctypes.sizeof(Info))
        u.GetMonitorInfoW(W.HMONITOR(m), ctypes.byref(info))
        if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(W.HMONITOR(m), ctypes.byref(n)) or not n.value:
            continue
        f = (Fisico * n.value)()
        if not dx.GetPhysicalMonitorsFromHMONITOR(W.HMONITOR(m), n, f):
            continue
        try:
            basso, ora, alto = W.DWORD(), W.DWORD(), W.DWORD()
            if (imposta and imposta[0] != i) or not dx.GetMonitorBrightness(W.HANDLE(f[0].h), ctypes.byref(basso), ctypes.byref(ora), ctypes.byref(alto)):
                continue                    # non parla DDC/CI (o spento nel suo menu)
            campo = max(1, alto.value - basso.value)
            if imposta and not dx.SetMonitorBrightness(W.HANDLE(f[0].h), basso.value + round(campo * imposta[1] / 100)):
                raise OSError("il monitor rifiuta la luminosita'")
            out.append({"id": f"win:{i}", "nome": _nome_edid(info.nome) or f"Monitor {i + 1}", "lum": round((ora.value - basso.value) * 100 / campo)})
        finally:
            dx.DestroyPhysicalMonitors(n, f)
    return out


def elenco():
    if sys.platform == "win32":
        try:
            return _win()
        except Exception:
            return []
    try:
        return _kde()
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError, TypeError):
        try:
            return _ddc()
        except (OSError, subprocess.SubprocessError):
            return []


def imposta(id_, lum):
    lum = max(0, min(100, int(lum)))
    if id_.startswith("win:"):
        if not _win((int(id_[4:]), lum)):
            raise OSError("monitor non raggiungibile")
    elif id_.startswith("ddc:"):
        subprocess.run(["ddcutil", "setvcp", "10", str(lum), "--display", id_[4:]], capture_output=True, timeout=15, check=True)
    else:
        if not re.fullmatch(r"display\d+", id_):
            raise ValueError("monitor non valido")
        mx = _bus("get-property", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "MaxBrightness")
        _bus("call", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "SetBrightness", "iu", str(round(mx * lum / 100)), "0")


if __name__ == "__main__":
    print(elenco())
