#!/usr/bin/env python3
"""Registra un'istantanea vera di deckd per il simulatore. Uso: registra.py uscita.bin [copertina.png titolo artista]"""
import sys

import deckd

d = deckd.Deck()
d.audio()
d.media()
d.server()
d.app_stato()
d.monitor()
d.luci_raccogli()
d.macchina.stato()
if len(sys.argv) > 3:   # copertina di prova: il brano finto serve solo a vedere l'aspetto
    d.art_url = None
    d.copertina("file://" + sys.argv[2])
    d.s.update(play=1, titolo=sys.argv[3], artista=sys.argv[4], album=sys.argv[5] if len(sys.argv) > 5 else "",
               player="AirPlay", pos=92000, durata=234000, misto=0, ripeti=1, avanti=1, indietro=1)
fin = sys.argv[1] + ".fin"      # una finestra di dettaglio, per il simulatore
with open(fin, "w") as f:
    k = sys.argv[-1][2:] if sys.argv[-1].startswith("k=") else "guest:qemu:170"
    __import__("time").sleep(1.5)          # il tempo a KWin di mandare le finestre
    f.write("\n".join("\t".join(deckd.pulisci(x) for x in t) for t in d.finestra(k)) + "\nDF\t" + k + "\n")
open(sys.argv[1], "wb").write(d.istantanea(set()))
print("ok", sys.argv[1])
