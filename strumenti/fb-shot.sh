#!/bin/sh
# Schermata del box via USB: fb-shot.sh uscita.png
OUT=${1:-shot.png}
DIR=$(dirname "$0")
python3 -c "
import socket,sys
from PIL import Image
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(('192.168.7.1',9000)); s.listen(1); s.settimeout(30)
c,_=s.accept(); d=b''
while True:
    b=c.recv(1<<20)
    if not b: break
    d+=b
Image.frombuffer('RGBA',(1024,600),d,'raw','BGRA',0,1).convert('RGB').save(sys.argv[1])" "$OUT" &
sleep 1
python3 "$DIR/bx.py" 'rm -f /tmp/foto; echo foto > /tmp/deck.cmd; while [ ! -e /tmp/foto ]; do sleep 0.1; done; nc 192.168.7.1 9000 < /tmp/foto; rm -f /tmp/foto' 20 > /dev/null
wait
