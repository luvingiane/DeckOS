"""The PC's monitors and their brightness, all of them, as the user.
Linux with Plasma 6: org.kde.ScreenBrightness (internal and DDC/CI, already read by Plasma: no ddcutil waits).
Without Plasma: ddcutil. Windows: dxva2.dll (DDC/CI).
A monitor: {"id": "display0" | "ddc:1" | "win:0", "name": "27E40", "bright": 0-100}."""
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
        out.append({"id": d, "name": v.get("Label") or d, "bright": round(v.get("Brightness", 0) * 100 / max(1, v.get("MaxBrightness", 1)))})
    return out


def _ddc():
    r = subprocess.run(["ddcutil", "detect", "--brief"], capture_output=True, text=True, timeout=30)
    out = []
    for n, name in re.findall(r"Display (\d+)\n(?:.*\n)*?\s+Monitor:\s+\S*?:(\S*?):", r.stdout):
        g = subprocess.run(["ddcutil", "getvcp", "10", "--brief", "--display", n], capture_output=True, text=True, timeout=15).stdout.split()
        if len(g) >= 5 and g[0] == "VCP":
            out.append({"id": f"ddc:{n}", "name": name or f"Monitor {n}", "bright": round(int(g[3]) * 100 / max(1, int(g[4])))})
    return out


def _name_edid(screen):
    """The name written in the monitor (EDID in the registry), from the screen's Windows name (\\\\.\\DISPLAY1)."""
    import ctypes
    import winreg
    from ctypes import wintypes as W

    class Disp(ctypes.Structure):
        _fields_ = [("cb", W.DWORD), ("name", W.WCHAR * 32), ("text", W.WCHAR * 128), ("flag", W.DWORD), ("id", W.WCHAR * 128), ("k", W.WCHAR * 128)]
    d = Disp(cb=ctypes.sizeof(Disp))
    if not ctypes.windll.user32.EnumDisplayDevicesW(screen, 0, ctypes.byref(d), 1):
        return ""
    p = d.id.split("#")                     # \\\\?\\DISPLAY#AOC2790#5&...#{...}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{p[1]}\{p[2]}\Device Parameters") as k:
            e = winreg.QueryValueEx(k, "EDID")[0]
    except (OSError, IndexError):
        return ""
    return next((e[o + 5:o + 18].split(b"\n")[0].decode("ascii", "ignore").strip() for o in (54, 72, 90, 108) if e[o:o + 4] == b"\0\0\0\xfc"), "")


def _win(set_to=None):
    """DDC/CI with dxva2.dll, as the user. set: (number, brightness), otherwise it reads them all."""
    import ctypes
    from ctypes import wintypes as W
    u, dx, out, found = ctypes.windll.user32, ctypes.windll.dxva2, [], []

    class Physical(ctypes.Structure):
        _fields_ = [("h", W.HANDLE), ("text", W.WCHAR * 128)]

    class Info(ctypes.Structure):
        _fields_ = [("cb", W.DWORD), ("a", W.RECT), ("b", W.RECT), ("flag", W.DWORD), ("name", W.WCHAR * 32)]
    turn = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.c_void_p, W.LPARAM)(lambda m, *_: found.append(m) or True)
    u.EnumDisplayMonitors(None, None, turn, 0)
    for i, m in enumerate(found):
        n, info = W.DWORD(), Info(cb=ctypes.sizeof(Info))
        u.GetMonitorInfoW(W.HMONITOR(m), ctypes.byref(info))
        if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(W.HMONITOR(m), ctypes.byref(n)) or not n.value:
            continue
        f = (Physical * n.value)()
        if not dx.GetPhysicalMonitorsFromHMONITOR(W.HMONITOR(m), n, f):
            continue
        try:
            bottom, now, high = W.DWORD(), W.DWORD(), W.DWORD()
            if (set_to and set_to[0] != i) or not dx.GetMonitorBrightness(W.HANDLE(f[0].h), ctypes.byref(bottom), ctypes.byref(now), ctypes.byref(high)):
                continue                    # does not speak DDC/CI (or it is off in its menu)
            field = max(1, high.value - bottom.value)
            if set_to and not dx.SetMonitorBrightness(W.HANDLE(f[0].h), bottom.value + round(field * set_to[1] / 100)):
                raise OSError("the monitor refuses the brightness")
            out.append({"id": f"win:{i}", "name": _name_edid(info.name) or f"Monitor {i + 1}", "bright": round((now.value - bottom.value) * 100 / field)})
        finally:
            dx.DestroyPhysicalMonitors(n, f)
    return out


def listing():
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


def set_to(id_, bright):
    bright = max(0, min(100, int(bright)))
    if id_.startswith("win:"):
        if not _win((int(id_[4:]), bright)):
            raise OSError("monitor not reachable")
    elif id_.startswith("ddc:"):
        subprocess.run(["ddcutil", "setvcp", "10", str(bright), "--display", id_[4:]], capture_output=True, timeout=15, check=True)
    else:
        if not re.fullmatch(r"display\d+", id_):
            raise ValueError("invalid monitor")
        mx = _bus("get-property", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "MaxBrightness")
        _bus("call", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "SetBrightness", "iu", str(round(mx * bright / 100)), "0")


if __name__ == "__main__":
    print(listing())
