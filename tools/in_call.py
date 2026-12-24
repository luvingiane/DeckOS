#!/usr/bin/env python3
"""Tells whether a Discord call is in progress (Linux and Windows), from deckd's last snapshot (V row). Exits 1 if in a call, 0 if free."""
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
    print("deckd does not answer:", e)
    sys.exit(0)
end = d.rfind(b"\nEND\n")
start = d.rfind(b"BEGIN\n", 0, end)
rows = d[start:end].split(b"\n") if start >= 0 else []
call = any(r.startswith(b"V\t") for r in rows)
print("in a call" if call else "libero")
sys.exit(1 if call else 0)
