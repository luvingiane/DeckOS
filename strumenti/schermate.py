#!/usr/bin/env python3
"""Rifa le schermate del README pubblico dal simulatore e dalla demo. Uso: python3 strumenti/schermate.py (dalla radice)."""
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

RADICE = Path(__file__).resolve().parent.parent
DECK, DEMO = RADICE / "deck", RADICE / "strumenti/pubblica/deck/demo.bin"
NOMI = {"0-Casa": "home", "1-Audio": "audio", "2-Luci": "lights", "3-Server": "server", "4-PC": "computers", "5-App": "apps",
        "6-IA": "ai", "7-Schermi": "screens", "8-Opzioni": "settings", "x-opzioni-fondo": "settings-2", "x-chiamata": "discord-call",
        "x-in-arrivo": "incoming-call", "x-wifi": "wifi", "x-wifi-password": "wifi-password", "x-lettori": "players"}


def gira(lingua, pre, casa="riga", wifi=False):
    env = {**os.environ, "LINGUA": lingua, "CASA": casa}
    env.pop("WIFI_DIR", None)
    if wifi:
        env["WIFI_DIR"] = sys.argv[1]   # i file di /bin/wifi copiati dal box: la tastiera resta aperta, quindi giro a parte
    subprocess.run([str(DECK / "deck-sim"), str(DEMO), pre], cwd=DECK, env=env, stdout=subprocess.DEVNULL, check=True)


for lingua in ("it", "en"):
    out = RADICE / "strumenti/pubblica/docs/screenshots" / lingua
    gira(lingua, f"sc{lingua}-")
    gira(lingua, f"sg{lingua}-", "2x2")
    if len(sys.argv) > 1:
        gira(lingua, f"sw{lingua}-", wifi=True)
    for k, nome in NOMI.items():
        f = DECK / "shot" / f"{'sw' if k.startswith('x-wifi') else 'sc'}{lingua}-{k}.ppm"
        if f.exists():
            Image.open(f).save(out / f"{nome}.png", optimize=True)
    Image.open(DECK / "shot" / f"sg{lingua}-0-Casa.ppm").save(out / "home-grid.png", optimize=True)
    w = Image.new("RGB", (1600, 938))
    for i, k in enumerate(("0-Casa", "3-Server", "6-IA", "2-Luci")):
        w.paste(Image.open(DECK / "shot" / f"sc{lingua}-{k}.ppm").resize((800, 469), Image.LANCZOS), (800 * (i % 2), 469 * (i // 2)))
    w.save(out / "overview.png", optimize=True)
    print(lingua, "fatto")
