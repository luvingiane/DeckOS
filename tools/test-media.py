#!/usr/bin/env python3
"""Fake track and moving spectrum on the real box, to measure timings without playing anything.
The service must be stopped first: systemctl --user stop carplay-deckd. Use: test-media.py seconds cover1 cover2"""
import asyncio, math, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "deckd"))
import deckd

class Test(deckd.Deck):
    t0 = time.time()
    def media(self):
        t = time.time() - self.t0
        n = int(t // 6)
        self.s.update(play=1, title=["Midnight on the ring road", "Second track"][n % 2], artist="Test artist",
                      album="Test", player="AirPlay", pos=int(t % 6 * 1000) + 60000, duration=234000, mixed=0, repeat=1, forward=1, back=1)
        self.cover("file://" + os.path.abspath(sys.argv[2 + n % 2]))
        self.spectrum.proc = True
        self.spectrum.row = lambda: ("F\t" + "".join("%02x" % int(110 + 100 * math.sin(time.time() * 5 + i / 3)) for i in range(48)) + "\n").encode()
async def main():
    p = Test()
    try: await asyncio.wait_for(p.start(), float(sys.argv[1]))
    except asyncio.TimeoutError: pass
asyncio.run(main())
