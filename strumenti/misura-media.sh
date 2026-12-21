#!/bin/sh
# Misura il pannello media sul box vero. Uso: misura-media.sh copertina1 copertina2 cartella_schermate
Q=$(dirname "$0"); B="python3 $Q/bx.py"
ping -c1 -W2 192.168.7.2 > /dev/null || { echo "il box non e' acceso: non fermo deckd, potrebbe star caricando"; exit 1; }
systemctl --user stop carplay-deckd
trap 'systemctl --user start carplay-deckd' EXIT
timeout 70 python3 "$Q/prova-media.py" 62 "$1" "$2" > "$3/prova.log" 2>&1 &
sleep 5
$B 'echo sveglia > /tmp/deck.cmd' 2 > /dev/null; sleep 1
for p in 0 1; do
	echo "pagina $p"
	$B "echo 'pagina $p' > /tmp/deck.cmd; sleep 1; : > /tmp/deck.prof; sleep 11; cat /tmp/deck.prof; free -m | sed -n 2p" 18 | grep -E "ms:|^Mem"
	"$Q/fb-shot.sh" "$3/b$p.png"
done
kill %1 2>/dev/null; wait
grep -v ddc "$3/prova.log" | tail -4
