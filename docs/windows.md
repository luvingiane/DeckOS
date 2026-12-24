# deckd on Windows

Same protocol and same hub as the Linux deckd; on the PC only the modules that talk to the system change. **Always as the user**: no services, no administrator.

- `deckd/win.py`: PC state (psutil, nvidia-smi), audio (pycaw: volume, outputs, per-app mute; spectrum via WASAPI loopback), media with cover (SMTC), Start apps
  (Store ones included), the user's scheduled tasks in place of services, notifications, messages, podcasts (Windows' player, no mpv).
- `deckd/windows_win.py`: windows (list, gestures, classic menus), "Watch on the deck" (Windows.Graphics.Capture) and touches. Same interface as `windows.py`.
- `deckd/gta.py`: GTA VI (VODKA). Home tile, "GTA VI" page (performance, switches, weapons, actions) and start/close.
  The second screen is the leonidual mod (`casa-deck` branch of `AntonioDOrazio/leonidual`): deckd is a client of its WebSocket on 127.0.0.1:8780,
  so no extra open ports and no new page on the box (it is the generic detail window). The mod counts the FPS from the script's ticks.
- Install: nothing by hand. `tools\deckd-win.ps1` creates the venv in `~\.config\carplay-deck-win\venv` by itself (outside the repo, so a cleanup from Linux does not delete it) and installs the dependencies there.
- Start: `tools\deckd-win.ps1` (once); `-Install` registers the user's task at logon, `-Remove` removes it.
- Configuration, identity and logs: `<home>\.config\carplay-deck-win\` (never on C:). `CASADECK_HOME` moves it.
- The first connection to the hub stays "waiting": it must be approved from the hub's page.
- 1:1 web apps (`docs/app-web.md`): leonidual shows on the box's Apps page while the game runs; it needs Edge (always there) or Chrome.
- Game panel (`deckd/performance.py`): Steam games recognized from the user's registry; frames from leonidual.
- The box gives the PC 192.168.7.1 via DHCP on the NCM adapter: no IP to set.
- Discord: the CasaDeck Vencord plugin connects to deckd on the named pipe `\\.\pipe\casa-deck-discord` (no ports).
  Vencord must be installed with its installer; then `tools\discord-win.ps1 -From <dist>` copies the build (the same as Linux,
  `tools/discord.sh build`) into `%APPDATA%\Vencord\dist` with a backup copy, and Discord is restarted. `-Restore` goes back.
  If a Discord update makes Vencord reinstall itself (`UpdateVencord` task), the plugin disappears: run `discord-win.ps1 -From` again.
- Apps: with `app: "auto"` they are the ones pinned on the taskbar, plus Steam. Ids have no spaces (`visual-studio-2022`).
- Telegram and WhatsApp messages: from the notification center; "unread" = notifications still there. It needs the permission in Settings > Privacy > Notifications.
- PiP: off on purpose on Windows (decision of 23/12); for a video there is "Watch on the deck".
- Screens: DDC/CI with `dxva2.dll`, no extra library.
- The hub's page already logged in: `tools\deckd-win.ps1 -Hub`.
- Before restarting deckd or Discord: `tools/in_call.py` (exits 1 if there is a call).
- Since 24/12 the code is in English: the configuration from before is converted at the first start (`config.json.pre-en` kept).

## What Windows does not give a normal user

- Controlling the windows of programs started as administrator.
- CPU temperature and fan speeds (they need a driver).
- Game frames without a mod: PresentMon wants the "Performance Log Users" group.
- Loading the box over FEL: xfel wants the WinUSB driver. The box boots from the microSD.
- Menus of apps without a classic menu (browsers, Electron, Store). No AirPlay (shairport-sync).
