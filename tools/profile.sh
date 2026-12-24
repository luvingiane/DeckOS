#!/bin/sh
# Where the deck spends its time while scrolling the given page (3 Server, 4 Apps). Use: profile.sh page
Q=$(dirname "$0")
python3 "$Q/bx.py" "echo wake > /tmp/deck.cmd; sleep 1; echo 'page $1' > /tmp/deck.cmd; sleep 1; echo scroll > /tmp/deck.cmd; sleep 1; rm -f /tmp/deck.pc; echo profile > /tmp/deck.cmd; sleep 11; cat /tmp/deck.pc" 25 | tr -d ' ' | grep -E '^[0-9a-f]{5,8}$' > /tmp/deck-pc.$$
riscv64-linux-gnu-addr2line -f -e "$Q/../deck/deck.simboli" < /tmp/deck-pc.$$ | awk 'NR%2' | sort | uniq -c | sort -rn | head -${2:-22}
wc -l < /tmp/deck-pc.$$; rm /tmp/deck-pc.$$
