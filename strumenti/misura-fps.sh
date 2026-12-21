#!/bin/sh
# Fotogrammi al secondo sul box vero: spettro (Casa, Audio) e scorrimento (Server, App, finestra). Dati veri, serve deckd attivo.
Q=$(dirname "$0"); B="python3 $Q/bx.py"
prova() { # nome comandi
	printf '%-10s ' "$1"
	$B "echo sveglia > /tmp/deck.cmd; sleep 1; $2 sleep 1; : > /tmp/deck.prof; sleep 6; tail -1 /tmp/deck.prof" 14 | grep -o "lv .*"
}
prova Casa "echo 'pagina 0' > /tmp/deck.cmd;"
prova Audio "echo 'pagina 1' > /tmp/deck.cmd;"
prova Server "echo 'pagina 3' > /tmp/deck.cmd; sleep 1; echo scorri > /tmp/deck.cmd;"
prova App "echo 'pagina 4' > /tmp/deck.cmd; sleep 1; echo scorri > /tmp/deck.cmd;"
prova Finestra "echo 'pagina 3' > /tmp/deck.cmd; sleep 1; echo 'apri guest:lxc:102' > /tmp/deck.cmd; sleep 3; echo scorri > /tmp/deck.cmd;"
$B "echo 'pagina 0' > /tmp/deck.cmd" 2 > /dev/null
