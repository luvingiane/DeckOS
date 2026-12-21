"""Prova delle finestre in un KWin virtuale: strumenti/prova-finestre.sh"""
import subprocess
import sys
import os
import time

if "dentro" not in sys.argv:
    sys.exit("usa strumenti/prova-finestre.sh: qui toccherebbe il desktop vero")
import finestre  # noqa: E402

assert finestre.titoli([{"titolo": "Posta — Zen Browser"}, {"titolo": "Posta — Zen Browser"}, {"titolo": "Zen Browser"}], "Zen Browser") == ["1. Posta", "2. Posta", "Zen Browser"]
f = finestre.Finestre()
E = dict(os.environ, WAYLAND_DISPLAY="casadeck-prova", QT_QPA_PLATFORM="wayland")
P = [subprocess.Popen(["kdialog", "--title", t, "--msgbox", t], env=E, stderr=subprocess.DEVNULL) for t in ("Uno", "Due", "Tre")]


def fino(c, cosa):
    for _ in range(100):
        if c():
            return
        time.sleep(0.1)
    print("FALLITA:", cosa, f.elenco, flush=True)
    os._exit(1)


tit = lambda t: next((w for w in f.elenco if w["titolo"].startswith(t)), None)
fino(lambda: len(f.elenco) == 3, "tre finestre")
ordine = [w["id"] for w in f.elenco]
assert f.schermi == 2
f.agisci(tit("Uno")["id"], "attiva")
fino(lambda: tit("Uno")["attiva"] and not tit("Due")["attiva"], "attiva proprio quella")
assert [w["id"] for w in f.elenco] == ordine, "l'ordine non cambia"
f.agisci(tit("Due")["id"], "riduci")
fino(lambda: tit("Due")["ridotta"] and not tit("Tre")["ridotta"], "riduci solo quella")
f.agisci(tit("Due")["id"], "attiva")
fino(lambda: tit("Due")["attiva"] and not tit("Due")["ridotta"], "riporta su")
s = tit("Tre")["schermo"]
f.agisci(tit("Tre")["id"], "schermo")
fino(lambda: tit("Tre")["schermo"] != s, "altro schermo")
for g in ("ingrandisci", "sinistra", "destra"):
    assert f.agisci(tit("Tre")["id"], g) is None
f.agisci(tit("Uno")["id"], "chiudi")
fino(lambda: len(f.elenco) == 2 and not tit("Uno"), "chiudi solo quella")
print("ok", flush=True)
for p in P:
    p.kill()
os._exit(0)
