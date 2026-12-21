#!/bin/sh
# Prova i comandi sulle finestre in un KWin virtuale: il desktop vero non si tocca.
cd "$(dirname "$0")/../deckd" || exit 1
T=$(mktemp); printf '#!/bin/sh\ncd %s; QT_QPA_PLATFORM=wayland timeout 25 python3 prova_finestre.py dentro > %s.log 2>&1\n' "$PWD" "$T" > "$T"; chmod +x "$T"
timeout -k 2 40 env -u DISPLAY dbus-run-session -- kwin_wayland --virtual --width 1280 --height 720 --output-count 2 --no-lockscreen --socket casadeck-prova --exit-with-session "$T" > /dev/null 2>&1
tail -3 "$T.log"
