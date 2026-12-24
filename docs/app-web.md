# Web apps on the box ("second screen")

A page running on the PC (a mod's panel, a companion, a dashboard) shown **1:1** on the box, next to
the dock, and driven by finger. The same on Linux and Windows: it is the base for every app of this kind.

## How it works
- `deckd/app_web.py` opens the page in a **windowless** browser (Chromium or Chrome on Linux, Edge or Chrome on
  Windows), **as the user**, with its own profile in `DATA/app-web/<id>`. The browser's debugger listens only on 127.0.0.1.
- From the debug protocol (CDP, `Page.startScreencast`) it takes the page's frames at 928x592, re-encodes them as baseline
  4:2:0 JPEG (Pillow) and sends them to the box on the video channel (port 8766, line `web:<id>`, size 2).
- The box (`deck/page_video.c`, `ui_app_open`) shows them next to the dock and sends the touches (`app_touch`, x,y,phase:
  0 down, 1 move at 30 a second, 2 up), which go back to the page as real touches (`Input.dispatchTouchEvent`).
- Tapping the dock exits; the browser closes after 2 minutes with nobody watching.
- `deckd/ws.py`: the WebSocket client (standard library only).

## Adding an app
An entry in `app_web` in deckd's configuration (or provided by a module, like `gta.APP_WEB`):

    {"id": "leonidual", "name": "GTA VI · leonidual", "url": "http://127.0.0.1:8780/?box", "process": "vodka.exe"}

- `process` (optional): the app shows on the box's Apps page only while that program runs.
- The page sees a 928x592 window with touch: if needed, a parameter like `?box` makes it drop what makes no sense on
  the box (leonidual hides the Black tab).
- Test without the box: `python3 deckd/app_web.py <url>` saves a frame in `test.jpg`.

## Limits
- No audio from the page (the browser is muted). No keyboard.
- The video channel is on the cable only (192.168.7.x): over WiFi web apps do not open.

## PC windows by finger (Linux only, KDE)
"Watch on the deck" shows a desktop window full screen (KWin capture, `capture/capture.c`), driven by finger:
the box sends the touches (`window_touch`), deckd maps them to the window's coordinates (on the box it is scaled
with bands) and passes them to `casa-touch` (`capture/touch.c`), which moves the PC's pointer and presses the left
button. KWin grants fake input per executable (`casa-touch.desktop`, `make -C capture install`), and casa-touch can
only do this. At the first touch the window comes to the front. The X at the top right goes back to the deck.
Minimized windows are neither watched nor touched. Side effect: the PC's mouse moves.
