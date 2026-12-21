#!/usr/bin/env python3
"""Brano finto e spettro in movimento sul box vero, per misurare i tempi senza far suonare niente.
Va fermato prima il servizio: systemctl --user stop carplay-deckd. Uso: prova-media.py secondi copertina1 copertina2"""
import asyncio, math, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "deckd"))
import deckd

class Prova(deckd.Deck):
    t0 = time.time()
    def media(self):
        t = time.time() - self.t0
        n = int(t // 6)
        self.s.update(play=1, titolo=["Mezzanotte in tangenziale est", "Secondo brano"][n % 2], artista="Artista di prova",
                      album="Prova", player="AirPlay", pos=int(t % 6 * 1000) + 60000, durata=234000, misto=0, ripeti=1, avanti=1, indietro=1)
        self.copertina("file://" + os.path.abspath(sys.argv[2 + n % 2]))
        self.spettro.proc = True
        self.spettro.riga = lambda: ("F\t" + "".join("%02x" % int(110 + 100 * math.sin(time.time() * 5 + i / 3)) for i in range(48)) + "\n").encode()
async def main():
    p = Prova()
    try: await asyncio.wait_for(p.avvia(), float(sys.argv[1]))
    except asyncio.TimeoutError: pass
asyncio.run(main())
