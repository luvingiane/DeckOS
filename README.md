# carplay-deck

A home control panel on a cheap wireless CarPlay box. The box runs Linux and an LVGL interface; a small daemon on your
PC feeds it music, lights, servers, computers, Discord calls and AI usage.

[Italiano](README.it.md)

![Overview](docs/screenshots/en/overview.png)

Every screenshot comes from the simulator with the bundled demo data (`deck/demo.bin`). The simulator draws the same
pixels the box shows.

## What it does

| | |
|---|---|
| **Music** | Whatever plays on the PC (MPRIS, AirPlay through shairport-sync): cover, blurred background, live spectrum, controls, audio output. A Picture-in-Picture browser video plays live under the player. |
| **Lights** | Homebridge accessories: on/off, brightness, rooms. |
| **Server** | A Proxmox host with its VMs and containers: load, memory, disks, apps inside, start/stop/reboot with confirmation. |
| **Computers** | Every PC running `deckd`: status, top processes, services, battery, sleep/restart/shutdown. |
| **Apps** | The apps pinned in the PC dock, with their windows and menu actions; a Steam game shows its time played and friends online. |
| **Discord** | The current voice call (who is talking, mute) and incoming calls, through a small Vencord plugin. |
| **AI** | Claude Code and Codex usage at list price, remaining plan limits, jobs from agent-dashboard. |
| **Wi-Fi** | Network list, password keyboard, saved networks. |
| **Home** | The player with four tiles in a row below it, or with four or six tiles in a grid next to the cover. Each tile shows a page, an app, a light or a VM. |
| **Settings** | Tile layout and contents, when Home goes back to the clock after a pause, which pages stay in the dock, Wi-Fi, connection, audio output names, screen timeout, wallpaper, language. |
| **Wallpaper** | Uploaded in the casa-hub page (Box tab), resized in the browser; every `deckd` prepares it for the box, shown when nothing is playing. |
| **AirPlay around the house** | A `deckd` on a Raspberry Pi or server reads its shairport-sync over the system D-Bus (build it with `--with-dbus-interface --with-mpris-interface`). When nothing plays on the computer serving the panel, the box shows the session playing elsewhere and sends play/pause/skip to it through the hub. No cover art for those yet. Tapping the source line (it shows "· 3 players") lists everything playing and lets you pick. |
| **Text** | Latin, Greek, Cyrillic and Japanese (kana and the ~3000 common kanji, from Noto Sans CJK); "decorative" Unicode letters such as 𝓣𝓱𝓮 or 𝐁𝐨𝐥𝐝 are turned back into plain letters by `deckd`. Emoji arrive in colour as small images: `deckd` draws them with Noto Color Emoji (`fonts-noto-color-emoji`). Chinese and Korean still show boxes. |
| **Language** | Italian or English, in Settings. |

<p>
<img src="docs/screenshots/en/server.png" width="49%"> <img src="docs/screenshots/en/ai.png" width="49%">
<img src="docs/screenshots/en/home-grid.png" width="49%"> <img src="docs/screenshots/en/settings.png" width="49%">
<img src="docs/screenshots/en/players.png" width="49%"> <img src="docs/screenshots/en/discord-call.png" width="49%">
<img src="docs/screenshots/en/lights.png" width="49%"> <img src="docs/screenshots/en/wifi.png" width="49%">
</p>

## How it works

```
 box (Allwinner F133, 64 MB)                 PC (Linux)                          server (optional)
 ┌──────────────────────────┐   USB    ┌──────────────────────────┐   TLS   ┌──────────────────────┐
 │ deck: LVGL on /dev/fb0   │◄────────►│ deckd: media, apps,      │◄───────►│ casa-hub: other PCs, │
 │ Linux 6.1 in RAM (FEL)   │ ethernet │ windows, PC stats, FEL   │  HMAC   │ Proxmox, Homebridge, │
 └──────────────────────────┘          │ loader, images           │         │ AI, Wi-Fi networks   │
                                       └──────────────────────────┘         └──────────────────────┘
```

- **The box** keeps no state. It draws what `deckd` sends: a text protocol plus ready-made ARGB images, since the
  C906 core has no GPU and every heavy step happens on the PC. Video is JPEG over a second socket, decoded by a
  decoder written for the C906 (`deck/jpeg_c906.h`) onto the YUV hardware layer under the interface.
- **`deckd`** runs as a user service on any Linux PC. With the box on USB it uploads the system through FEL at power
  on (about 1.5 minutes), then serves the panel. Without a desktop (a Raspberry Pi, a server) it still serves the
  panel over the network, with what casa-hub knows: when the PC is off, the box connects to the first `deckd` that
  answers and moves back to the PC when it returns. Box settings (key, brightness, timeout, language, tiles, time zone)
  live in casa-hub, so every `deckd` shows the same panel.
- **`casa-hub`** is optional. It lets several PCs see each other, and talks to Proxmox, Homebridge and agent-dashboard.
  It runs in Docker, listens only on the address you give it, and each PC authenticates with its own key (HMAC
  challenge).

## Hardware

The target is a "wireless CarPlay / Android Auto" box built on the **Allwinner F133-B** (RISC-V C906, 64 MB DDR2),
board marked **F18_V21**, with:

- 7" MIPI-DSI panel, 1024×600, Goodix GT911 touch (I²C3)
- iComm **SV6256P** Wi-Fi on SDIO (SDC1)
- 16 MB SPI NOR flash with the stock firmware (Melis RTOS), left untouched
- a microSD slot, which the boot ROM tries before the flash

Other boxes with the same SoC and panel may work after changes to `box/sun20i-f133-carplay.dts`.

## Status

It runs every day on a desk, with these limits:

- **It boots on its own from the microSD**, in 6-8 seconds, with any PC or just a charger: `box/boot0` loads the system
  from one of two image slots on the card (the newest valid one; the other is the fallback). If a boot attempt fails,
  the next one goes to FEL and `deckd` uploads the system over USB as before (a mark in an RTC register, cleared by
  Linux once it starts). The rest of the card is a 905 MB FAT32 partition, not used yet. Booting from the SPI flash is
  not done.
- **The first install still goes through FEL**, and FEL needs a microSD (I use a 16 KiB `sd_fel_switcher.bin` written at
  8 KiB). Its origin is unknown, so it is not in this repo. It resets the USB PHY, clears the RTC FEL flag and jumps
  to the BROM FEL entry at `0x20`.
- **Wi-Fi** covers scan, connect, DHCP and saved networks, and the panel falls back to it when the USB cable is gone
  (about 8 seconds to switch, back to the cable within 10). Over Wi-Fi the box proves a key it received over the cable
  (HMAC-SHA256 challenge). The PiP video still needs the cable. Booting from the SD, the box finds a `deckd` over
  Wi-Fi by itself, with no PC next to it.
- **OpenSBI** is provided as a binary (`box/prebuilt/fw_jump.bin`, v1.9, BSD-2-Clause). It contains a change that lets
  it start without a UART; that source patch was lost and has to be redone. The platform file with the cache setup is
  in `box/opensbi-sun20i-d1.c`.
- **Hardware button:** a long press cuts power. Short presses probably go through the KEYADC (LRADC), whose driver is
  not enabled yet.
- The panel timing is one pixel off; the deck compensates in software.
- Window list, window capture and PiP need **KDE Plasma 6 on Wayland**. Without Plasma, everything else works.
- The casa-hub web page is in Italian only. Code comments and identifiers are in Italian.

## Install

### 1. What you need

On the PC (any recent Linux; tested on Manjaro):

- `python` 3.11+ with `Pillow`; PipeWire (`wpctl`, `pactl`, `pw-record`)
- [`xfel`](https://github.com/xboot/xfel) and a `riscv64-linux-gnu-` cross toolchain (`gcc`, `binutils`)
- `make`, `git`, `bc`, `flex`, `bison`, `openssl` (to build the kernel)
- optional: `ddcutil` (monitor brightness), Plasma 6 + `wayland-scanner` + `libxkbcommon` (window capture and PiP),
  Docker (casa-hub)

### 2. Build the box system

```sh
git clone https://github.com/luvingiane/carplay-deck && cd carplay-deck
strumenti/prepara.sh              # LVGL and the kernel (smaeul d1/all) at pinned commits, in ~/.cache/casa-deck
```

BusyBox is not bundled (GPL: build it yourself). A static build that covers the applets listed in `box/applet.txt`:

```sh
git clone --depth 1 https://git.busybox.net/busybox && cd busybox
make defconfig && sed -i 's/# CONFIG_STATIC is not set/CONFIG_STATIC=y/' .config
make CROSS_COMPILE=riscv64-linux-gnu- -j"$(nproc)" && cp busybox ../box/busybox && cd ..
```

Then the interface and the image (kernel with the initramfs inside):

```sh
cd deck && make -f Makefile.box && cd ..
strumenti/image.sh                # -> ~/.cache/casa-deck/uscita/Image and deck.dtb
riscv64-linux-gnu-gcc -c box/tramp.S -o /tmp/tramp.o && riscv64-linux-gnu-objcopy -O binary -j .text /tmp/tramp.o box/tramp.bin
```

Wi-Fi is optional: without it the image works over USB only. To add it, follow `box/wifi/README.md` (driver, firmware,
static `wpa_supplicant`) before running `image.sh`.

### 3. Install deckd on the PC

```sh
D=~/.local/share/carplay-deck && mkdir -p $D ~/.config/systemd/user
cp deckd/*.py $D/
cp ~/.cache/casa-deck/uscita/Image ~/.cache/casa-deck/uscita/deck.dtb box/tramp.bin box/prebuilt/fw_jump.bin $D/
cp deckd/carplay-deckd.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now carplay-deckd
```

`deckd` writes `~/.config/carplay-deck/config.json` (mode 600) on first start. That is where the Proxmox token, the
Homebridge login and the server address go. `xfel` needs read/write access to the USB device `1f3a:efe8`, usually
through a udev rule.

### 4. Prepare the box

1. Write the FEL image to a spare microSD, **at 8 KiB, on the right device**:
   `sudo dd if=sd_fel_switcher.bin of=/dev/sdX bs=1024 seek=8 conv=fsync`
2. Put the card in the box and connect the box to the PC with a data USB cable.
3. Power it on. `deckd` sees the FEL device, uploads the system, and the panel appears after about 90 seconds.
4. Make it standalone: `strumenti/sd_aggiorna.py --boot0 --riavvia` writes the loader and the system to the card from
   the box itself (over the cable, checked with MD5) and reboots it. From then on it boots from the card in a few
   seconds; run `strumenti/sd_aggiorna.py` again after every system update (it writes the older slot).

### 5. Optional parts

- **casa-hub**: on a home server, `HUB_IP=<lan-ip> docker compose -f hub/compose.yml -p casa-hub up -d --build`, then
  open `https://<lan-ip>:8770`. From there you approve PCs and set up Proxmox, Homebridge, Steam and Wi-Fi networks.
  The page can also install `deckd` on other PCs over SSH.
- **Discord**: `strumenti/discord.sh` builds Vencord with the `casaDeck` plugin and installs it in place of your
  Vencord build, keeping a backup. The plugin sends only the voice state (channel, names, avatars, who is speaking) to
  a local Unix socket.
- **Window capture and PiP** (Plasma 6): `make -C cattura installa && kbuildsycoca6`.
- **Relay through another PC** (e.g. a Raspberry Pi on the same LAN, reaching the `deckd` PC over Tailscale): fill in
  and install `strumenti/inoltro/casa-inoltro.{socket,service}` as user units, then add `"<pi-ip>:8765"` to
  `box_ripieghi` in the `deckd` config. The box still has to pass the key challenge.

## Try it without a box

```sh
strumenti/prepara.sh
cd deck && make -f Makefile.sim
./deck-sim demo.bin demo-             # Italian; LINGUA=en for English. PPM screenshots in deck/shot/
```

`strumenti/demo.py` rebuilds `demo.bin` from a recording (`deckd/registra.py`), keeping only the images.

## Layout

| Path | What |
|---|---|
| `deck/` | The interface: LVGL 9, box and simulator entry points, JPEG decoder for the C906, video layer, translations (`lingue/`) |
| `deckd/` | The PC daemon: media, audio, apps and windows, PC stats, Proxmox, Homebridge, Steam, AI usage, FEL loader |
| `hub/` | casa-hub: Docker image, web page, the TLS/HMAC endpoint for PCs |
| `box/` | Device tree, panel driver, kernel config and patch, init, Wi-Fi, boot0 (work in progress) |
| `cattura/` | Window capture (KWin screencast → JPEG) and the PiP shortcut helper |
| `discord/` | The Vencord plugin |
| `strumenti/` | Build, install, screenshot and test scripts |

## Licenses

This project is licensed under the GNU GPL v3 or later ([LICENSE](LICENSE)); see [THIRD_PARTY.md](THIRD_PARTY.md) for bundled or patched third-party code.
