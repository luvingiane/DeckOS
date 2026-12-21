#!/usr/bin/env python3
"""Esegue un comando sul box via telnetd (192.168.7.2:2323) e stampa l'output. Uso: bx.py 'cmd' [attesa_s]"""
import socket, sys, time

cmd, attesa = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 3
s = socket.create_connection(("192.168.7.2", 2323), timeout=5)
out = b""


def leggi(t):
    global out
    fine = time.time() + t
    s.settimeout(0.2)
    while time.time() < fine:
        try:
            d = s.recv(65536)
        except socket.timeout:
            continue
        if not d:
            return
        # rifiuta ogni negoziazione telnet (IAC DO/WILL x -> WONT/DONT x)
        i = 0
        while i < len(d):
            if d[i] == 255 and i + 2 < len(d):
                s.send(bytes([255, 252 if d[i + 1] == 253 else 254, d[i + 2]]))
                i += 3
            else:
                out += d[i:i + 1]
                i += 1


leggi(1)
out = b""
s.send(cmd.encode() + b"; echo __F''INE__\n")
fine = time.time() + attesa
while b"__FINE__" not in out and time.time() < fine:
    leggi(0.3)
print(out.decode(errors="replace").replace("\r", ""))
