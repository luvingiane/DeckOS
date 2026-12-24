#!/bin/sh
# Frames per second on the real box: spectrum (Home, Audio) and scrolling (Server, Apps, window). Real data, needs deckd running.
Q=$(dirname "$0"); B="python3 $Q/bx.py"
test() { # name commands
	printf '%-10s ' "$1"
	$B "echo wake > /tmp/deck.cmd; sleep 1; $2 sleep 1; : > /tmp/deck.prof; sleep 6; tail -1 /tmp/deck.prof" 14 | grep -o "lv .*"
}
test Home "echo 'page 0' > /tmp/deck.cmd;"
test Audio "echo 'page 1' > /tmp/deck.cmd;"
test Server "echo 'page 3' > /tmp/deck.cmd; sleep 1; echo scroll > /tmp/deck.cmd;"
test App "echo 'page 4' > /tmp/deck.cmd; sleep 1; echo scroll > /tmp/deck.cmd;"
test Window "echo 'page 3' > /tmp/deck.cmd; sleep 1; echo 'open guest:lxc:102' > /tmp/deck.cmd; sleep 3; echo scroll > /tmp/deck.cmd;"
$B "echo 'page 0' > /tmp/deck.cmd" 2 > /dev/null
