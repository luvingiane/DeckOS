#!/usr/bin/env python3
"""Rigenera i font del deck (Inter e Material Symbols) e icons.h. Uso: python3 genfont.py (dalla cartella deck)."""
import glob
import os
import subprocess

CONV = glob.glob(os.path.expanduser("~/.npm/_npx/*/node_modules/.bin/lv_font_conv"))[0]   # npx lv_font_conv
ICONE = """home music_note lightbulb dns apps monitor settings cloud cloud_off lan link_off check_circle airplay speaker
speaker_group tv volume_up volume_off skip_previous skip_next play_arrow pause brightness_6 restart_alt router info error
lock desktop_windows computer sports_esports cast tune dark_mode light_mode thermostat wifi stop play_circle
power_settings_new memory storage schedule speed update hard_drive terminal album power wifi_off close developer_board
deployed_code graphic_eq bolt arrow_upward database timer shuffle repeat repeat_one expand_more call call_end mic
mic_off headphones headset_off logout backup shield sell arrow_downward warning mode_fan open_in_new menu chevron_right
arrow_back bedtime smart_toy payments wifi_password pip_exit pip translate add remove image""".split()
TESTO = "0x20-0x7E,0xA0-0xFF,0x2013,0x2014,0x2022,0x2026,0x2192,0x00B0,0x00B7"

punti = {}
for riga in open("fonts/symbols.codepoints"):
    n, c = riga.split()
    punti[n] = int(c, 16)
mancano = [n for n in ICONE if n not in punti]
assert not mancano, mancano


def conv(font, rng, size, out):
    subprocess.run([CONV, "--no-compress", "--font", font, "-r", rng, "--size", str(size), "--bpp", "4",
                    "--format", "lvgl", "--lv-include", "lvgl/lvgl.h", "-o", out], check=True)


rng = ",".join(hex(punti[n]) for n in ICONE)
for size in (22, 28, 40, 56, 72):
    conv("fonts/Symbols-Fill.ttf", rng, size, f"gen/i_{size}.c")
conv("fonts/Symbols-Fill.ttf", ",".join(hex(punti[n]) for n in ("play_arrow", "pause")), 88, "gen/i_88.c")   # solo questi due
conv("fonts/Symbols-Fill.ttf", ",".join(hex(punti[n]) for n in ("play_arrow", "pause", "skip_previous", "skip_next")), 66, "gen/i_66.c")
for nome, f, size in (("f_r14", "Inter-Regular", 14), ("f_r16", "Inter-Regular", 16), ("f_r20", "Inter-Regular", 20),
                      ("f_s16", "Inter-SemiBold", 16), ("f_s20", "Inter-SemiBold", 20), ("f_s26", "Inter-SemiBold", 26),
                      ("f_b40", "Inter-Bold", 40), ("f_b72", "Inter-Bold", 72)):
    conv(f"fonts/{f}.ttf", TESTO, size, f"gen/{nome}.c")
conv("fonts/Inter-Bold.ttf", "0x30-0x3A,0x2D", 128, "gen/f_b128.c")
conv("fonts/Inter-Bold.ttf", "0x30-0x3A,0x2D", 96, "gen/f_b96.c")   # l'ora grande di Casa: solo cifre, due punti e trattino

with open("icons.h", "w") as h:
    h.write("/* generato da genfont.py: Material Symbols Rounded, riempite */\n")
    for n in ICONE:
        h.write(f'#define ICO_{n.upper()} "{chr(punti[n])}"\n')
    h.write("#ifdef ICO_TABELLA\nstatic const struct { const char *nome, *ico; } ICO_NOMI[] = {\n")
    for n in ICONE:
        h.write(f'\t{{ "{n}", ICO_{n.upper()} }},\n')
    h.write("};\n#endif\n")
print("ok", len(ICONE), "icone")
