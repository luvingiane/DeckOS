#!/usr/bin/env python3
"""Runs a command on the box via telnetd (192.168.7.2:2323) and prints the output. Use: bx.py 'cmd' [wait_s]"""
import socket, sys, time

cmd, waiting = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 3
s = socket.create_connection(("192.168.7.2", 2323), timeout=5)
out = b""


def read(t):
    global out
    end = time.time() + t
    s.settimeout(0.2)
    while time.time() < end:
        try:
            d = s.recv(65536)
        except socket.timeout:
            continue
        if not d:
            return
        # refuses every telnet negotiation (IAC DO/WILL x -> WONT/DONT x)
        i = 0
        while i < len(d):
            if d[i] == 255 and i + 2 < len(d):
                s.send(bytes([255, 252 if d[i + 1] == 253 else 254, d[i + 2]]))
                i += 3
            else:
                out += d[i:i + 1]
                i += 1


read(1)
out = b""
s.send(cmd.encode() + b"; echo __F''INE__\n")
end = time.time() + waiting
while b"__END__" not in out and time.time() < end:
    read(0.3)
print(out.decode(errors="replace").replace("\r", ""))
