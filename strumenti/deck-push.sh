#!/bin/sh
# Copia un nuovo binario deck sul box già avviato (via USB) e lo riavvia. Uso: deck-push.sh [percorso_deck]
# shortcut: il rootfs è in RAM, al prossimo avvio torna il deck dentro l'Image; per renderlo fisso va rifatta l'Image.
set -e
BIN=${1:-$(dirname "$0")/../deck/deck}
DIR=$(dirname "$0")
python3 -c "
import socket,sys
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(('192.168.7.1',9001)); s.listen(1); s.settimeout(30)
c,_=s.accept(); c.sendall(open(sys.argv[1],'rb').read()); c.close()" "$BIN" &
sleep 1
python3 "$DIR/bx.py" 'nc 192.168.7.1 9001 < /dev/null > /tmp/deck.new && chmod +x /tmp/deck.new && cp -f /tmp/deck.new /bin/deck.n && mv -f /bin/deck.n /bin/deck && rm -f /tmp/deck.new && killall deck; md5sum /bin/deck' 30
wait
md5sum "$BIN"
