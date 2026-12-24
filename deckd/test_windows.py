"""Windows test in a virtual KWin: tools/test-windows.sh"""
import subprocess
import sys
import os
import time

if "inside" not in sys.argv:
    sys.exit("use tools/test-windows.sh: here it would touch the real desktop")
import windows  # noqa: E402

assert windows.titles([{"title": "Posta — Zen Browser"}, {"title": "Posta — Zen Browser"}, {"title": "Zen Browser"}], "Zen Browser") == ["1. Posta", "2. Posta", "Zen Browser"]
f = windows.Windows()
E = dict(os.environ, WAYLAND_DISPLAY="casadeck-test", QT_QPA_PLATFORM="wayland")
P = [subprocess.Popen(["kdialog", "--title", t, "--msgbox", t], env=E, stderr=subprocess.DEVNULL) for t in ("Uno", "Due", "Tre")]


def until(c, what):
    for _ in range(100):
        if c():
            return
        time.sleep(0.1)
    print("FAILED:", what, f.listing, flush=True)
    os._exit(1)


title = lambda t: next((w for w in f.listing if w["title"].startswith(t)), None)
until(lambda: len(f.listing) == 3, "three windows")
order = [w["id"] for w in f.listing]
assert f.screens == 2
f.act(title("Uno")["id"], "active")
until(lambda: title("Uno")["active"] and not title("Due")["active"], "activates exactly that one")
assert [w["id"] for w in f.listing] == order, "the order does not change"
f.act(title("Due")["id"], "minimize")
until(lambda: title("Due")["minimized"] and not title("Tre")["minimized"], "minimizes only that one")
f.act(title("Due")["id"], "active")
until(lambda: title("Due")["active"] and not title("Due")["minimized"], "brings it back up")
s = title("Tre")["screen"]
f.act(title("Tre")["id"], "screen")
until(lambda: title("Tre")["screen"] != s, "other screen")
for g in ("maximize", "left", "right"):
    assert f.act(title("Tre")["id"], g) is None
f.act(title("Uno")["id"], "close")
until(lambda: len(f.listing) == 2 and not title("Uno"), "closes only that one")
print("ok", flush=True)
for p in P:
    p.kill()
os._exit(0)
