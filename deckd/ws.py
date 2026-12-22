"""Un cliente WebSocket minimo (RFC 6455), solo libreria standard: per il protocollo di debug del browser (app_web.py).
Bloccante: si usa da un thread. Testo in uscita, testo e binario in entrata; ping risposti da soli."""
import base64
import os
import socket
import struct
import threading


class Ws:
    def __init__(self, host, porta, percorso, timeout=10):
        self.s = socket.create_connection((host, porta), timeout=timeout)
        chiave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET {percorso} HTTP/1.1\r\nHost: {host}:{porta}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {chiave}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        testa = b""
        while b"\r\n\r\n" not in testa:
            d = self.s.recv(4096)
            if not d:
                raise OSError("chiuso durante l'apertura")
            testa += d
        if b" 101 " not in testa.split(b"\r\n", 1)[0]:
            raise OSError("non e' un WebSocket: " + testa.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.buf = testa.split(b"\r\n\r\n", 1)[1]
        self.s.settimeout(None)
        self.lock = threading.Lock()

    def _servono(self, n):
        while len(self.buf) < n:
            d = self.s.recv(1 << 20)
            if not d:
                raise OSError("chiuso")
            self.buf += d

    def manda(self, op, dati=b""):
        m, n = os.urandom(4), len(dati)
        if n < 126:
            testa = bytes([0x80 | op, 0x80 | n])
        elif n < 65536:
            testa = bytes([0x80 | op, 0x80 | 126]) + struct.pack(">H", n)
        else:
            testa = bytes([0x80 | op, 0x80 | 127]) + struct.pack(">Q", n)
        mascherati = bytes(b ^ m[k % 4] for k, b in enumerate(dati))
        with self.lock:
            self.s.sendall(testa + m + mascherati)

    def testo(self, t):
        self.manda(1, t.encode())

    def ricevi(self):
        """Il prossimo messaggio di testo o binario (i frammenti li unisce, i ping li risponde). OSError a connessione chiusa."""
        pezzi = b""
        while True:
            self._servono(2)
            fin, op, n, i = self.buf[0] & 0x80, self.buf[0] & 0x0F, self.buf[1] & 0x7F, 2
            if n == 126:
                self._servono(4)
                n, i = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                self._servono(10)
                n, i = struct.unpack(">Q", self.buf[2:10])[0], 10
            self._servono(i + n)
            dati, self.buf = self.buf[i:i + n], self.buf[i + n:]
            if op == 8:
                raise OSError("chiuso dall'altra parte")
            if op == 9:
                self.manda(10, dati)
                continue
            if op == 10:
                continue
            pezzi += dati
            if fin:
                return pezzi

    def chiudi(self):
        try:
            self.manda(8)
        except OSError:
            pass
        self.s.close()
