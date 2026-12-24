#!/usr/bin/env python3
"""Redoes the public README's screenshots from the simulator and the demo. Use: python3 tools/screenshots.py (from the root)."""
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DECK, DEMO = ROOT / "deck", ROOT / "tools/publish/deck/demo.bin"
NAMES = {"0-Home": "home", "1-Audio": "audio", "2-Lights": "lights", "3-Server": "server", "4-PC": "computers", "5-App": "apps",
        "6-AI": "ai", "7-Screens": "screens", "8-Options": "settings", "x-options-bottom": "settings-2", "x-call": "discord-call",
        "x-in-incoming": "incoming-call", "x-wifi": "wifi", "x-wifi-password": "wifi-password", "x-players": "players"}


def run_loop(lang, pre, home="row", wifi=False):
    env = {**os.environ, "DECK_LANG": lang, "DECK_LAYOUT": home}
    env.pop("WIFI_DIR", None)
    if wifi:
        env["WIFI_DIR"] = sys.argv[1]   # the /bin/wifi files copied from the box: the keyboard stays open, so a separate round
    subprocess.run([str(DECK / "deck-sim"), str(DEMO), pre], cwd=DECK, env=env, stdout=subprocess.DEVNULL, check=True)


for lang in ("it", "en"):
    out = ROOT / "tools/publish/docs/screenshots" / lang
    run_loop(lang, f"sc{lang}-")
    run_loop(lang, f"sg{lang}-", "2x2")
    if len(sys.argv) > 1:
        run_loop(lang, f"sw{lang}-", wifi=True)
    for k, name in NAMES.items():
        f = DECK / "shot" / f"{'sw' if k.startswith('x-wifi') else 'sc'}{lang}-{k}.ppm"
        if f.exists():
            Image.open(f).save(out / f"{name}.png", optimize=True)
    Image.open(DECK / "shot" / f"sg{lang}-0-Home.ppm").save(out / "home-grid.png", optimize=True)
    w = Image.new("RGB", (1600, 938))
    for i, k in enumerate(("0-Home", "3-Server", "6-AI", "2-Lights")):
        w.paste(Image.open(DECK / "shot" / f"sc{lang}-{k}.ppm").resize((800, 469), Image.LANCZOS), (800 * (i % 2), 469 * (i // 2)))
    w.save(out / "overview.png", optimize=True)
    print(lang, "done")
