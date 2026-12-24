"""A minimal WebSocket client (RFC 6455), standard library only: for the browser's debug protocol (app_web.py).
Blocking: used from a thread. Text out, text and binary in; pings answered by themselves."""
import base64
import os
import socket
import struct
import threading


class Ws:
    def __init__(self, host, port, path, timeout=10):
        self.s = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head:
            d = self.s.recv(4096)
            if not d:
                raise OSError("closed while opening")
            head += d
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise OSError("not a WebSocket: " + head.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.s.settimeout(None)
        self.lock = threading.Lock()

    def _needed(self, n):
        while len(self.buf) < n:
            d = self.s.recv(1 << 20)
            if not d:
                raise OSError("closed")
            self.buf += d

    def send(self, op, data=b""):
        m, n = os.urandom(4), len(data)
        if n < 126:
            head = bytes([0x80 | op, 0x80 | n])
        elif n < 65536:
            head = bytes([0x80 | op, 0x80 | 126]) + struct.pack(">H", n)
        else:
            head = bytes([0x80 | op, 0x80 | 127]) + struct.pack(">Q", n)
        masked = bytes(b ^ m[k % 4] for k, b in enumerate(data))
        with self.lock:
            self.s.sendall(head + m + masked)

    def text(self, t):
        self.send(1, t.encode())

    def receive(self):
        """The next text or binary message (fragments are joined, pings are answered). OSError when the connection is closed."""
        pieces = b""
        while True:
            self._needed(2)
            win, op, n, i = self.buf[0] & 0x80, self.buf[0] & 0x0F, self.buf[1] & 0x7F, 2
            if n == 126:
                self._needed(4)
                n, i = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                self._needed(10)
                n, i = struct.unpack(">Q", self.buf[2:10])[0], 10
            self._needed(i + n)
            data, self.buf = self.buf[i:i + n], self.buf[i + n:]
            if op == 8:
                raise OSError("closed by the other side")
            if op == 9:
                self.send(10, data)
                continue
            if op == 10:
                continue
            pieces += data
            if win:
                return pieces

    def close(self):
        try:
            self.send(8)
        except OSError:
            pass
        self.s.close()
