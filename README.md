<p align="center"><img src="docs/os/deckos-logo.svg" alt="DeckOS" height="72"></p>

<p align="center"><b>A home control panel OS for cheap touch hardware.</b><br>
It turns a wireless CarPlay box into a 7" panel for music, lights, servers, PCs, calendars, games and calls.</p>

<p align="center"><a href="README.it.md">Italiano</a> · <a href="docs/os.md">Architecture and roadmap</a></p>

![Overview](docs/screenshots/en/overview.png)

DeckOS is three pieces:

- **the panel** runs a tiny Linux (mainline kernel, busybox, about 14 MB in all) and one program, the **deck**, an LVGL
  interface;
- **`deckd`**, a small service on your PCs and servers (Linux or Windows), feeds it the house: what plays, the lights,
  the machines, the calendar;
- **casa-hub** (optional, Docker) keeps the shared state, so the panel keeps working with every PC off.

The panel holds no accounts and no passwords. Every screenshot here comes from the simulator with the bundled demo data
(`deck/demo.bin`), which draws the same pixels as the box.

## What it shows

| | |
|---|---|
| **Music** | Whatever plays on the PC (MPRIS, Windows media sessions, AirPlay through shairport-sync): cover, blurred background, live spectrum, controls, audio output. Drag the progress bar to seek, where the player allows it. A browser video in Picture-in-Picture plays live under the player. |
| **Speaker** | The box's own speaker: podcasts play on it with the PC off, and on Linux it shows up as an audio output of the PC ("Deck speaker"). |
| **Home** | The player with tiles in a row below it, or in a 2×3 / 2×4 grid beside it. A Discord call or a running game takes two rows; the tiles move to the next pages, a swipe away. |
| **Calendar** | A real month grid, with each day's events, times and calendar colours. From GNOME's calendars (iCloud, Google, CalDAV) on Linux, or iCloud and Google through the hub. |
| **Games** | The Steam library with covers, hours and friends; launch from the panel, or wake the PC first (Wake-on-LAN). For GTA VI with the leonidual mod: a native map with points of interest, weapons and a trainer. |
| **Podcasts** | Subscriptions, episodes and where you left off; played on the PC or on the box. |
| **Lights** | Homebridge accessories: on/off, brightness, rooms. |
| **Server** | A Proxmox host with its VMs and containers: load, memory, disks, start/stop with confirmation. |
| **Computers** | Every PC running `deckd`: status, processes, services, battery, sleep/restart/shutdown; "Turn on" when it is off. |
| **Apps** | The apps pinned in the PC dock, with their windows and menu actions. |
| **Discord** | The current call (who is talking, mute, output) and incoming calls with answer/decline, through a small Vencord plugin. |
| **AI** | Claude Code and Codex usage at list price, remaining plan limits, agent-dashboard jobs. |
| **Wi-Fi, Settings** | Networks and passwords, tile layout, dock pages, screen timeout, wallpaper, language (English or Italian). |
| **Text** | Latin, Greek, Cyrillic and Japanese; colour emoji drawn by `deckd`. |

<p>
<img src="docs/screenshots/en/home-grid.png" width="49%"> <img src="docs/screenshots/en/server.png" width="49%">
<img src="docs/screenshots/en/discord-call.png" width="49%"> <img src="docs/screenshots/en/ai.png" width="49%">
<img src="docs/screenshots/en/settings.png" width="49%"> <img src="docs/screenshots/en/lights.png" width="49%">
</p>

## How it works

```
 panel (DeckOS)                         PC / server                          home server (optional)
 ┌──────────────────────────┐  USB or  ┌──────────────────────────┐   TLS   ┌──────────────────────┐
 │ deck: LVGL, video layer, │  Wi-Fi   │ deckd: media, apps, PC,  │  HMAC   │ casa-hub: shared     │
 │ speaker                  │◄────────►│ calendar, games, images, │◄───────►│ state, keys, Proxmox,│
 │ Linux in RAM, A/B slots  │ text +   │ audio stream             │         │ Homebridge, calendars│
 └──────────────────────────┘ images   └──────────────────────────┘         └──────────────────────┘
```

- **The panel keeps no state.** It draws what `deckd` sends: a line protocol plus ready-made images, since the C906 core
  has no GPU. Video is JPEG, decoded by code written for the C906 onto the display's YUV layer.
- **The USB cable is the trusted channel:** the panel's key, the deckd addresses and the Wi-Fi networks travel only over
  it. Over Wi-Fi the panel proves the key with an HMAC-SHA256 challenge.
- **Any `deckd` can serve the panel.** With the PC off, a Raspberry Pi or a server shows what casa-hub keeps (calendar,
  games, AI limits), and wakes the PC on request.
- **Boot and update:** the system lives in two slots on the microSD; an update writes the older one and verifies it, so
  a broken image never replaces the good one. The SoC's ROM (FEL) is always there to load it again over USB.

More in [docs/os.md](docs/os.md): layers, security model, devices and what is still missing.

## Hardware

Today DeckOS runs on a "wireless CarPlay / Android Auto" box with the **Allwinner F133-B** (RISC-V C906, 64 MB),
board **F18_V21**:

- 7" MIPI-DSI panel, 1024×600, Goodix GT911 touch (5 fingers)
- iComm SV6256P Wi-Fi on SDIO (no Bluetooth on this chip)
- a small speaker on the codec's line out
- 16 MB SPI flash with the stock firmware, left untouched; a microSD slot that the boot ROM tries first

A Rockchip RK2928 tablet (800×480) is being ported. Other Allwinner and Rockchip boards need a board layer: see the
roadmap in [docs/os.md](docs/os.md).

## Install

### 1. On the PC

Linux (tested on Manjaro) with `python` 3.11+, `Pillow`, PipeWire; [`xfel`](https://github.com/xboot/xfel), a
`riscv64-linux-gnu-` toolchain, `make`, `git`, `bc`, `flex`, `bison`, `openssl`. Optional: `ffmpeg` (podcasts on the
box), `ddcutil` (monitor brightness), Plasma 6 on Wayland (window capture and PiP), Docker (casa-hub).
Windows: see [docs/windows.md](docs/windows.md).

### 2. Build the system

```sh
git clone https://github.com/luvingiane/DeckOS && cd DeckOS
tools/prepare.sh                  # LVGL and the kernel at pinned commits, in ~/.cache/casa-deck
```

BusyBox is not bundled (it is GPL: build it yourself). A static build that covers `box/applet.txt`:

```sh
git clone --depth 1 https://git.busybox.net/busybox && cd busybox
make defconfig && sed -i 's/# CONFIG_STATIC is not set/CONFIG_STATIC=y/' .config
make CROSS_COMPILE=riscv64-linux-gnu- -j"$(nproc)" && cp busybox ../box/busybox && cd ..
```

Then the interface and the image (the kernel with the initramfs inside):

```sh
cd deck && make -f Makefile.box && cd ..
tools/image.sh                    # -> ~/.cache/casa-deck/output/Image and deck.dtb
riscv64-linux-gnu-gcc -c box/tramp.S -o /tmp/tramp.o && riscv64-linux-gnu-objcopy -O binary -j .text /tmp/tramp.o box/tramp.bin
```

Wi-Fi is optional; to add it, follow [box/wifi/README.md](box/wifi/README.md) before running `image.sh`.

### 3. Install deckd

```sh
D=~/.local/share/carplay-deck && mkdir -p $D ~/.config/systemd/user
cp deckd/*.py $D/
cp ~/.cache/casa-deck/output/Image ~/.cache/casa-deck/output/deck.dtb box/tramp.bin box/prebuilt/fw_jump.bin $D/
cp deckd/carplay-deckd.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now carplay-deckd
```

On first start `deckd` writes `~/.config/carplay-deck/config.json` (mode 600): the Proxmox token, the Homebridge login
and the hub address go there. `xfel` needs access to the USB device `1f3a:efe8`, usually through a udev rule.

### 4. Prepare the box

1. Write a FEL switcher image (`sd_fel_switcher.bin`, not included: its origin is unknown) to a spare microSD **at
   8 KiB, on the right device**: `sudo dd if=sd_fel_switcher.bin of=/dev/sdX bs=1024 seek=8 conv=fsync`.
2. Put the card in the box, connect the box to the PC with a data USB cable and power it on. `deckd` sees the FEL device
   and uploads the system; the panel appears after about 90 seconds.
3. Make it standalone: `tools/sd_update.py --boot0 --restart` writes the loader and the system to the card from the box
   itself, over the cable, checked with MD5. From then on it boots from the card in a few seconds; run
   `tools/sd_update.py` again after every update.

### 5. Optional parts

- **casa-hub**: on a home server, `HUB_IP=<lan-ip> docker compose -f hub/compose.yml -p casa-hub up -d --build`, then
  open `https://<lan-ip>:8770` to approve PCs and set up Proxmox, Homebridge, Steam, calendars and Wi-Fi networks. The
  page can also install `deckd` on other PCs over SSH.
- **Discord**: `tools/discord.sh` builds Vencord with the `casaDeck` plugin (only the voice state goes out, to a local
  socket).
- **Window capture and PiP** (Plasma 6): `make -C capture install && kbuildsycoca6`.
- **Relay through another PC**: fill in `tools/relay/casa-relay.{socket,service}`, install them as user units and add
  `"<pi-ip>:8765"` to `box_fallbacks` in the `deckd` config.

## Try it without a box

```sh
tools/prepare.sh
cd deck && make -f Makefile.sim
./deck-sim demo.bin demo-           # Italian; DECK_LANG=en for English, DECK_LAYOUT=2x4 for the grid. PPM screenshots in deck/shot/
```

## Layout

| Path | What |
|---|---|
| `deck/` | The interface: LVGL 9, box and simulator entry points, JPEG decoder for the C906, video layer, speaker, translations (`lang/`) |
| `deckd/` | The service on PCs and servers: media, audio, apps and windows, PC stats, calendar, games, podcasts, Proxmox, Homebridge, AI usage, FEL loader |
| `hub/` | casa-hub: Docker image, web page (English and Italian), the TLS/HMAC endpoint for PCs |
| `box/` | Device tree, panel driver, kernel config and patches, init, Wi-Fi, boot0 |
| `capture/` | Window capture (KWin screencast → JPEG) and the PiP helper |
| `discord/` | The Vencord plugin |
| `tools/` | Build, install, update, screenshot and test scripts |
| `docs/` | DeckOS architecture and roadmap, Windows, web apps |

## Licenses

GNU GPL v3 or later ([LICENSE](LICENSE)); bundled or patched third-party code in [THIRD_PARTY.md](THIRD_PARTY.md).
