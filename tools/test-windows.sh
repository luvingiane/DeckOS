#!/bin/sh
# Tests the window commands in a virtual KWin: the real desktop is not touched.
cd "$(dirname "$0")/../deckd" || exit 1
T=$(mktemp); printf '#!/bin/sh\ncd %s; QT_QPA_PLATFORM=wayland timeout 25 python3 test_windows.py inside > %s.log 2>&1\n' "$PWD" "$T" > "$T"; chmod +x "$T"
timeout -k 2 40 env -u DISPLAY dbus-run-session -- kwin_wayland --virtual --width 1280 --height 720 --output-count 2 --no-lockscreen --socket casadeck-test --exit-with-session "$T" > /dev/null 2>&1
tail -3 "$T.log"
