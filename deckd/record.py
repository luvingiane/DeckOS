#!/usr/bin/env python3
"""Records a real deckd snapshot for the simulator. Use: record.py output.bin [cover.png title artist]"""
import sys

import deckd

d = deckd.Deck()
d.audio()
d.media()
d.server()
d.app_state()
d.monitor()
d.lights_collect()
d.machine.state()
if len(sys.argv) > 3:   # test cover: the fake track is only there to see how it looks
    d.art_url = None
    d.cover("file://" + sys.argv[2])
    d.s.update(play=1, title=sys.argv[3], artist=sys.argv[4], album=sys.argv[5] if len(sys.argv) > 5 else "",
               player="AirPlay", pos=92000, duration=234000, mixed=0, repeat=1, forward=1, back=1)
win = sys.argv[1] + ".win"      # a detail window, for the simulator
with open(win, "w") as f:
    k = sys.argv[-1][2:] if sys.argv[-1].startswith("k=") else "guest:qemu:170"
    __import__("time").sleep(1.5)          # give KWin time to send the windows
    f.write("\n".join("\t".join(deckd.clean(x) for x in t) for t in d.window(k)) + "\nDF\t" + k + "\n")
open(sys.argv[1], "wb").write(d.snapshot(set()))
print("ok", sys.argv[1])
