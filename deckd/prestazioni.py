"""Il pannello del gioco, uguale su Linux e Windows: fotogrammi, processore, memoria, scheda video.

Le misure vengono da pc.py (Linux: /proc e /sys) o win.py (Windows: psutil) e da pc.gpu() (NVIDIA con nvidia-smi su
tutti e due i sistemi, AMD da /sys su Linux). I fotogrammi al secondo non li da' il sistema senza diritti di
amministratore: li danno il gioco stesso (la mod leonidual per GTA) o, su Linux, MangoHud se scrive i suoi registri
(vedi fps_mangohud). Senza una fonte la riga dei fotogrammi non c'e'.
"""
import os
import time
from pathlib import Path

import pc

# MangoHud con MANGOHUD_CONFIG="output_folder=~/.local/share/casa-deck/mangohud,autostart_log=1,log_interval=500":
# scrive un CSV per partita; l'ultima riga ha i fotogrammi. Vale solo se il file e' stato aggiornato da poco.
MANGOHUD = Path(os.environ.get("CASADECK_MANGOHUD", Path.home() / ".local/share/casa-deck/mangohud"))


def fps_mangohud(cartella=MANGOHUD):
    try:
        f = max(cartella.glob("*.csv"), key=lambda p: p.stat().st_mtime)
    except (ValueError, OSError):
        return 0
    if time.time() - f.stat().st_mtime > 5:
        return 0
    try:
        with open(f, "rb") as h:
            h.seek(max(0, f.stat().st_size - 4096))
            righe = h.read().decode(errors="replace").strip().splitlines()
        testa = next((r.split(",") for r in reversed(righe) if r.lower().startswith("fps,")), None)
        ultima = righe[-1].split(",")
        return round(float(ultima[testa.index("fps") if testa else 0]))
    except (OSError, ValueError, IndexError):
        return 0


def misure(macchina, fps=0):
    """Tutto quello che serve a riquadro e pannello, in un dizionario."""
    s = macchina.ultimo or macchina.stato()
    return {"fps": fps or 0, "cpu": s.get("cpu", 0), "temp": s.get("temp", -1), "mem": s.get("mem", 0), "maxmem": s.get("maxmem", 1),
            "gpu": pc.gpu()}


def sintesi(m):
    """La riga sotto il riquadro del gioco in Casa: "CPU 45% 61 °C · GPU 80% 67 °C · 60 fps"."""
    p = [f"CPU {m['cpu']}%" + (f" {round(m['temp'])} °C" if m["temp"] >= 0 else "")]
    g = m["gpu"]
    if g:
        p.append(f"GPU {g['uso']}%" + (f" {g['temp']} °C" if g["temp"] >= 0 else ""))
    if m["fps"]:
        p.append(f"{m['fps']} fps")
    return " · ".join(p)


def righe(m):
    """Le righe della finestra di dettaglio (deck/pag_finestra.c): DT titolo, DM nome/valore/percentuale."""
    r = [("DT", "Prestazioni")]
    if m["fps"]:
        r.append(("DM", "Fotogrammi", f"{m['fps']} fps", min(100, round(m["fps"] * 100 / 144))))
    cpu = f"{m['cpu']}%" + (f" · {round(m['temp'])} °C" if m["temp"] >= 0 else "")
    r += [("DM", "Processore", cpu, m["cpu"]),
          ("DM", "Memoria", f"{pc.quanto(m['mem'])} di {pc.quanto(m['maxmem'])}", round(100 * m["mem"] / max(1, m["maxmem"])))]
    g = m["gpu"]
    if g:
        r += [("DM", g["nome"], f"{g['uso']}%", g["uso"]),
              ("DM", "Memoria video", f"{pc.quanto(g['mem'])} di {pc.quanto(g['maxmem'])}", round(100 * g["mem"] / max(1, g["maxmem"])))]
        if g["temp"] >= 0:
            r.append(("DM", "Temperatura video", f"{g['temp']} °C" + (f" · {g['watt']} W" if g["watt"] >= 0 else ""), min(100, g["temp"])))
    if not m["fps"]:
        r.append(("DN", "Fotogrammi: servono il gioco (per GTA la mod leonidual) o, su Linux, MangoHud con il registro acceso."))
    return r
