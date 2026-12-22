#!/usr/bin/env python3
"""Aggiorna il sistema sulla microSD del box (avvio autonomo, box/boot0): costruisce l'immagine "slot" dai file installati
per deckd (~/.local/share/carplay-deck) e la scrive nello slot piu' vecchio dei due (A al settore 2048, B a 67584), via cavo,
dal box stesso: il box la riceve con nc e la scrive con dd. Lo slot buono resta finche' il nuovo non e' verificato (MD5).
Il box parte dallo slot valido col numero piu' alto. Uso: strumenti/sd_aggiorna.py [--boot0] [--riavvia]
  --boot0    riscrive anche il caricatore al settore 16 (raro: solo se box/boot0 e' cambiato)
  --riavvia  riavvia il box alla fine (prima controlla che non ci sia una chiamata in corso)"""
import hashlib
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
O = Path.home() / ".cache/casa-deck/boot0"
SLOT = {"A": 2048, "B": 2048 + 65536}
BOX, PC, PORTA = "192.168.7.2", "192.168.7.1", 9001


def bx(cmd, t=120):
    return subprocess.run([sys.executable, str(QUI / "bx.py"), cmd, str(t)], capture_output=True, text=True, timeout=t + 30).stdout


def seq(settore):
    """Il numero dell'immagine in quello slot (0 se non c'e' un'intestazione CASAIMG1)."""
    out = bx(f"dd if=/dev/mmcblk0 bs=512 skip={settore} count=1 2>/dev/null | od -An -c -N8; "
             f"dd if=/dev/mmcblk0 bs=512 skip={settore} count=1 2>/dev/null | od -An -tu4 -j8 -N4")
    righe = [r for r in out.splitlines() if r.strip() and "dd if" not in r and "FINE" not in r]
    magia = next((r for r in righe if "C   A   S   A" in r), "")
    num = next((r.split()[0] for r in righe if r.split() and r.split()[0].isdigit()), "0")
    return int(num) if "I   M   G   1" in magia else 0


def scrivi(dati, settore):
    def manda():
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((PC, PORTA))
        s.listen(1)
        s.settimeout(60)
        c, _ = s.accept()
        c.sendall(dati)
        c.close()
        s.close()
    t = threading.Thread(target=manda)
    t.start()
    time.sleep(1)
    bx(f"nc {PC} {PORTA} | dd of=/dev/mmcblk0 bs=512 seek={settore} 2>/dev/null; sync", 300)
    t.join()
    n = (len(dati) + 511) // 512
    atteso = hashlib.md5(dati + b"\0" * (n * 512 - len(dati))).hexdigest()
    letto = next((p for p in bx(f"dd if=/dev/mmcblk0 bs=512 skip={settore} count={n} 2>/dev/null | md5sum", 300).split()
                  if len(p) == 32), "")
    if letto != atteso:
        sys.exit(f"settore {settore}: scritto male (MD5 {letto or '?'} invece di {atteso}); lo slot vecchio e' intatto")
    print(f"settore {settore}: scritto e verificato ({len(dati) >> 10} KiB)")


def main():
    a = sys.argv[1:]
    if subprocess.run(["ping", "-c1", "-W2", BOX], capture_output=True).returncode:
        sys.exit("il box non risponde sul cavo")
    numero = int(time.time())
    subprocess.run(["sh", str(QUI.parent / "box/boot0/costruisci.sh"), str(numero)], check=True, capture_output=True)
    sa, sb = seq(SLOT["A"]), seq(SLOT["B"])
    dove = "A" if sa <= sb else "B"
    print(f"slot A {sa or 'vuoto'}, slot B {sb or 'vuoto'}: scrivo {dove} ({numero})")
    scrivi((O / "slot.bin").read_bytes(), SLOT[dove])
    if "--boot0" in a:
        scrivi((O / "boot0.bin").read_bytes(), 16)
    if "--riavvia" in a:
        if subprocess.run([sys.executable, str(Path.home() / ".local/share/carplay-deck/strumenti/in_chiamata.py")]).returncode:
            sys.exit("chiamata in corso: niente riavvio")
        bx("sync; reboot -f", 5)
        print("box riavviato: riparte dalla SD in pochi secondi")


if __name__ == "__main__":
    main()
