"""The game panel, the same on Linux and Windows: frames, processor, memory, video card.

The metrics come from pc.py (Linux: /proc and /sys) or win.py (Windows: psutil) and from pc.gpu() (NVIDIA with nvidia-smi on
both systems, AMD from /sys on Linux). The system does not give frames per second without administrator
rights: the game itself gives them (the leonidual mod for GTA) or, on Linux, MangoHud if it writes its logs
(see fps_mangohud). Without a source there is no frames row.
"""
import os
import time
from pathlib import Path

import pc

# MangoHud with MANGOHUD_CONFIG="output_folder=~/.local/share/casa-deck/mangohud,autostart_log=1,log_interval=500":
# it writes one CSV per session; the last line has the frames. It counts only if the file was updated recently.
MANGOHUD = Path(os.environ.get("CASADECK_MANGOHUD", Path.home() / ".local/share/casa-deck/mangohud"))


def fps_mangohud(folder=MANGOHUD):
    try:
        f = max(folder.glob("*.csv"), key=lambda p: p.stat().st_mtime)
    except (ValueError, OSError):
        return 0
    if time.time() - f.stat().st_mtime > 5:
        return 0
    try:
        with open(f, "rb") as h:
            h.seek(max(0, f.stat().st_size - 4096))
            rows = h.read().decode(errors="replace").strip().splitlines()
        head = next((r.split(",") for r in reversed(rows) if r.lower().startswith("fps,")), None)
        last = rows[-1].split(",")
        return round(float(last[head.index("fps") if head else 0]))
    except (OSError, ValueError, IndexError):
        return 0


def metrics(machine, fps=0):
    """Everything tile and panel need, in one dictionary."""
    s = machine.last or machine.state()
    return {"fps": fps or 0, "cpu": s.get("cpu", 0), "temp": s.get("temp", -1), "mem": s.get("mem", 0), "maxmem": s.get("maxmem", 1),
            "gpu": pc.gpu()}


def summary(m):
    """The line under the game tile in Home: "CPU 45% 61 °C · GPU 80% 67 °C · 60 fps"."""
    p = [f"CPU {m['cpu']}%" + (f" {round(m['temp'])} °C" if m["temp"] >= 0 else "")]
    g = m["gpu"]
    if g:
        p.append(f"GPU {g['use']}%" + (f" {g['temp']} °C" if g["temp"] >= 0 else ""))
    if m["fps"]:
        p.append(f"{m['fps']} fps")
    return " · ".join(p)


def rows(m):
    """The detail window's rows (deck/page_window.c): DT title, DM name/value/percentage."""
    r = [("DT", "Performance")]
    if m["fps"]:
        r.append(("DM", "Frames", f"{m['fps']} fps", min(100, round(m["fps"] * 100 / 144))))
    cpu = f"{m['cpu']}%" + (f" · {round(m['temp'])} °C" if m["temp"] >= 0 else "")
    r += [("DM", "Processore", cpu, m["cpu"]),
          ("DM", "Memoria", f"{pc.amount(m['mem'])} of {pc.amount(m['maxmem'])}", round(100 * m["mem"] / max(1, m["maxmem"])))]
    g = m["gpu"]
    if g:
        r += [("DM", g["name"], f"{g['use']}%", g["use"]),
              ("DM", "Memoria video", f"{pc.amount(g['mem'])} of {pc.amount(g['maxmem'])}", round(100 * g["mem"] / max(1, g["maxmem"])))]
        if g["temp"] >= 0:
            r.append(("DM", "GPU temperature", f"{g['temp']} °C" + (f" · {g['watt']} W" if g["watt"] >= 0 else ""), min(100, g["temp"])))
    if not m["fps"]:
        r.append(("DN", "Frames: they need the game (for GTA the leonidual mod) or, on Linux, MangoHud with logging on."))
    return r
