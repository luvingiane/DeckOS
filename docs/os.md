<p align="center"><img src="os/deckos-logo.svg" alt="DeckOS" height="64"></p>

# DeckOS

DeckOS is a small operating system for wall and desk panels built from cheap hardware: CarPlay boxes, old tablets,
Allwinner and Rockchip boards with a touch screen. A DeckOS device runs one program, the **deck** (an LVGL interface).
The house provides the data: **deckd** runs on the PCs and servers, and **casa-hub** keeps state and shared settings.

The panel holds no accounts and no passwords of its own. It shows the house and sends taps, and anything it shows can
come back from the network after a reboot.

## Architecture

```
 device (DeckOS)                                   network
 ┌─────────────────────────────────────────┐       ┌──────────────────────────────┐
 │ deck        LVGL UI: pages, tiles,      │ 8765  │ deckd   one per PC / server   │
 │             windows, video, speaker     │◄─────►│         snapshot, images,     │
 ├─────────────────────────────────────────┤ text  │         commands, audio 8767  │
 │ init        busybox: /proc /sys /dev,   │ rows  ├──────────────────────────────┤
 │             USB network, WiFi, watchdog │       │ casa-hub  shared state, keys, │
 ├─────────────────────────────────────────┤       │           calendars, games,   │
 │ kernel      mainline + board patches,   │       │           deployment          │
 │             device tree                 │       └──────────────────────────────┘
 ├─────────────────────────────────────────┤
 │ boot        boot0 + OpenSBI, slots A/B  │
 └─────────────────────────────────────────┘
```

| Layer | Today (F133 box) | Where |
|---|---|---|
| Boot | Own boot0: loads OpenSBI, DTB and kernel from microSD slot A or B (CRC32, highest sequence number wins); with no valid slot it falls back to FEL | `box/boot0/` |
| Kernel | `smaeul/linux` (D1/F133 branch) pinned, plus patches and config | `tools/prepare.sh`, `box/kernel*.patch`, `box/kernel.config`, `box/sun20i-f133-carplay.dts` |
| System | initramfs inside the kernel Image (about 14 MB): busybox `init`, USB NCM gadget with DHCP, WiFi (`ssv.ko`, `wpa_supplicant`), watchdog | `tools/image.sh`, `box/init`, `box/applet.txt`, `box/wifi/` |
| Interface | The deck: LVGL 9.2, fonts and translations, JPEG and blending accelerated for the C906, video on the display controller's YUV layer, ALSA speaker | `deck/` |
| Services | deckd (line protocol on TCP 8765, video 8766, audio 8767) and casa-hub | `deckd/`, `hub/` |

## Boot and update model

- Two image slots on the microSD (A at sector 2048, B at sector 67584). An update writes the older slot and verifies
  it; the boot0 picks the valid slot with the higher number. A broken image never replaces the good one.
- Recovery is the SoC's own ROM: FEL on Allwinner, MaskROM or the loader on Rockchip. A device can always be loaded
  again over USB.
- Today updates go over the USB cable (`tools/sd_update.py`).

## Security model

- The USB cable is the trusted channel. The panel's key, the deckd addresses and the WiFi networks travel only over it.
- Without the cable a panel proves the key with an HMAC-SHA256 challenge over a fresh random number.
- Secrets (API keys, accounts, calendars) stay in deckd and casa-hub, never on the panel.
- A maintenance shell is offered only on the point-to-point USB link.

## Devices

| Device | SoC | Screen | Status |
|---|---|---|---|
| CarPlay box F133-B | Allwinner F133 (RISC-V C906, 64 MB) | 7", 1024×600, 5-finger touch | Supported: daily use |
| Arnova AN7IG3 tablet | Rockchip RK2928 (Cortex-A9, Mali-400, 1 GB) | 7", 800×480, 5-finger touch | Porting: the vendor kernel (3.0) first, then mainline (the RK2928 is close to the RK3128) |
| Other Allwinner / Rockchip boxes and tablets | various | various | To do: needs a board layer |

## What is missing for a complete OS

Size: S = days, M = one or two weeks, L = more.

| # | Piece | Today | Missing | Size |
|---|---|---|---|---|
| 1 | **Board layer (BSP)** | Everything is wired for the F133 | `boards/<board>/` with device tree, kernel version and config, boot medium (SD, NAND `recovery`, SPI), display backend (DRM or fbdev), WiFi driver | M |
| 2 | **Resolution- and CPU-independent UI** | Layout fixed at 1024×600; C906 and sun4i DRM code paths | Layout computed from the screen size (800×480 and others); generic JPEG, blend and video paths; fbdev backend for old vendor kernels | M |
| 3 | **Per-panel identity and pairing** | One `box_key` for every panel; settings shared by all (`BOX_COMMON`) | A key per device, approved and revocable in the hub's page; a profile per panel (tiles, brightness, language, resolution) | M |
| 4 | **Network updates, signed, with rollback** | Cable only, unsigned images | Updates from deckd or the hub over WiFi; ed25519-signed images checked at boot; a boot counter that falls back to the good slot; A/B on NAND too | M |
| 5 | **Quick, painless install** | Several manual steps per device | One command, `tools/deckos.py install`: it detects the device on USB (Allwinner FEL, Rockchip loader or MaskROM, adb), takes a read-only backup, builds or downloads the image, writes and verifies it, first boot and pairing with a code on screen. Only physical steps (buttons, a udev rule) stay manual, explained as they come. Underneath: `build <board>` and `flash <board>`, pinned toolchains (riscv64, armv7-musl), reproducible builds, versions and release channels | M |
| 6 | **Install and port with your own AI** | Done ad hoc (the RK2928 port was explored by an agent) | An agent guide and a Claude Code skill in the repo: safety rules (backup first, no write without consent, recovery via FEL or MaskROM), the `deckos.py` commands, and the porting procedure (identify the SoC, read the vendor kernel, write `boards/<board>/`) | S |
| 7 | **Bring-your-own AI assistant on the panel** | The AI page shows usage only (`deckd/ai.py`, `deck/page_ai.c`) | An "Ask" page or tile, by voice or text: deckd forwards the question to the AI the user picks (Claude, OpenAI or a local model) with the user's key kept in deckd or the hub; short answers; house actions only through deckd's existing commands, confirmed on the panel | M |
| 8 | **Device security** | Root shell on USB only, WiFi passwords in RAM from deckd | SSH with keys (USB or paired devices only) instead of telnet; no network root | S |
| 9 | **System services** | Time and state come from deckd's snapshot | Logs and crashes sent to deckd and the hub; offline mode with the last snapshot cached; boot splash with the logo; DeckOS version in Settings | S |
| 10 | **More hardware** | Touch, WiFi, speaker on the F133 | Battery and PMIC (charge, level, safe shutdown), multi-finger gestures (ABS_MT slots), microphone, sensors and automatic brightness | M |
| 11 | **Quality** | Simulator at 1024×600, Python tests | Simulator at every supported resolution; images built in CI; tests for the protocol and pairing | S |

## Roadmap

1. **Second device**: board layer, UI for 800×480, per-panel key and profile, one-command install. This is the minimum
   for the RK2928 tablet.
2. **Self-service**: agent guide and skill, network updates with signatures and rollback.
3. **Assistant**: the bring-your-own AI "Ask" page.
4. **Polish**: device security, system services, extra hardware, CI.
