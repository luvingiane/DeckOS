#!/usr/bin/env python3
"""Fakes the Discord plugin on deckd's socket: call in progress, who speaks, incoming call. Prints the commands received."""
import json, os, socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(os.environ["XDG_RUNTIME_DIR"] + "/casa-deck/discord.sock"); s.settimeout(0.2)
def send(incoming, speaks):
    P = [{"id": str(i), "name": n, "speaks": i == speaks, "mute": i == 3} for i, n in enumerate(("Test one", "Test two", "Test three", "Test four"))]
    s.sendall((json.dumps({"channel": {"id": "1", "name": "Deck test", "place": "Fake", "since": int(T)}, "people": P,
               "incoming": [{"id": "77", "name": "Fake call", "group": False}] if incoming else []}) + "\n").encode())
T = time.time(); duration = float(sys.argv[1])
while time.time() - T < duration:
    send("incoming" in sys.argv, int(time.time() * 2) % 4)
    try: print("ricevuto:", s.recv(4096).decode().strip())
    except TimeoutError: pass
    time.sleep(0.2)
