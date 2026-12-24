#!/usr/bin/env python3
"""Dice se c'e' una chiamata Discord in corso (Linux e Windows), dall'ultima istantanea di deckd (riga V). Esce 1 se in chiamata, 0 se libero."""
import socket, sys
try:
    s = socket.create_connection(("127.0.0.1", 8765), 5)
    s.settimeout(5)
    d = b""
    while b"\nEND\n" not in d and len(d) < 50_000_000:
        b = s.recv(1 << 20)
        if not b:
            break
        d += b
    s.close()
except OSError as e:
    print("deckd non risponde:", e)
    sys.exit(0)
fine = d.rfind(b"\nEND\n")
inizio = d.rfind(b"BEGIN\n", 0, fine)
righe = d[inizio:fine].split(b"\n") if inizio >= 0 else []
chiamata = any(r.startswith(b"V\t") for r in righe)
print("in chiamata" if chiamata else "libero")
sys.exit(1 if chiamata else 0)
