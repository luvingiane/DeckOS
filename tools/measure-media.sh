#!/bin/sh
# Measures the media panel on the real box. Use: measure-media.sh cover1 cover2 screenshot_folder
Q=$(dirname "$0"); B="python3 $Q/bx.py"
ping -c1 -W2 192.168.7.2 > /dev/null || { echo "the box is not on: not stopping deckd, it may be loading"; exit 1; }
systemctl --user stop carplay-deckd
trap 'systemctl --user start carplay-deckd' EXIT
timeout 70 python3 "$Q/test-media.py" 62 "$1" "$2" > "$3/test.log" 2>&1 &
sleep 5
$B 'echo wake > /tmp/deck.cmd' 2 > /dev/null; sleep 1
for p in 0 1; do
	echo "page $p"
	$B "echo 'page $p' > /tmp/deck.cmd; sleep 1; : > /tmp/deck.prof; sleep 11; cat /tmp/deck.prof; free -m | sed -n 2p" 18 | grep -E "ms:|^Mem"
	"$Q/fb-shot.sh" "$3/b$p.png"
done
kill %1 2>/dev/null; wait
grep -v ddc "$3/test.log" | tail -4
