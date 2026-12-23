"""I monitor del PC e la loro luminosita', tutti, come utente.
Linux con Plasma 6: org.kde.ScreenBrightness (interni e DDC/CI, gia' letti da Plasma: niente attese di ddcutil).
Senza Plasma: ddcutil. Windows: la libreria monitorcontrol (DDC/CI), se c'e'.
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


def _win():
    from monitorcontrol import get_monitors
    out = []
    for i, m in enumerate(get_monitors()):
        with m:
            out.append({"id": f"win:{i}", "nome": f"Monitor {i + 1}", "lum": m.get_luminance()})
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
        from monitorcontrol import get_monitors
        with get_monitors()[int(id_[4:])] as m:
            m.set_luminance(lum)
    elif id_.startswith("ddc:"):
        subprocess.run(["ddcutil", "setvcp", "10", str(lum), "--display", id_[4:]], capture_output=True, timeout=15, check=True)
    else:
        if not re.fullmatch(r"display\d+", id_):
            raise ValueError("monitor non valido")
        mx = _bus("get-property", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "MaxBrightness")
        _bus("call", KDE, f"/org/kde/ScreenBrightness/{id_}", KDE + ".Display", "SetBrightness", "iu", str(round(mx * lum / 100)), "0")


if __name__ == "__main__":
    print(elenco())
