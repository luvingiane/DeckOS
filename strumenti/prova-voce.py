#!/usr/bin/env python3
"""Finge il plugin di Discord sul socket di deckd: chiamata in corso, chi parla, chiamata in arrivo. Stampa i comandi ricevuti."""
import json, os, socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(os.environ["XDG_RUNTIME_DIR"] + "/casa-deck/discord.sock"); s.settimeout(0.2)
def manda(arrivo, parla):
    P = [{"id": str(i), "nome": n, "parla": i == parla, "muto": i == 3} for i, n in enumerate(("Prova uno", "Prova due", "Prova tre", "Prova quattro"))]
    s.sendall((json.dumps({"canale": {"id": "1", "nome": "Prova del deck", "luogo": "Finto", "da": int(T)}, "persone": P,
               "arrivo": [{"id": "77", "nome": "Chiamata finta", "gruppo": False}] if arrivo else []}) + "\n").encode())
T = time.time(); durata = float(sys.argv[1])
while time.time() - T < durata:
    manda("arrivo" in sys.argv, int(time.time() * 2) % 4)
    try: print("ricevuto:", s.recv(4096).decode().strip())
    except TimeoutError: pass
    time.sleep(0.2)
