# The box's WiFi driver (SV6256P)

Source: https://github.com/cdhigh/armbian_sv6256p, commit d0c7c5a (GPL). Adapted to our 6.1 kernel: `ssv6x5x-6.1.patch`
(it drops the USB part and a function that exists only from 6.2). The `.eh_frame` tables must be removed from the module
(`riscv64-linux-gnu-objcopy --remove-section=.eh_frame --remove-section=.rela.eh_frame`): they use a relocation the 6.1-rc3 loader does not know.
On the box: `insmod ssv.ko tu_stacfgpath=/lib/firmware/ssv6x5x-wifi.cfg`, with `ssv6x5x-sw.bin` in `/lib/firmware`. It costs about 2.5 MB of RAM.

`sdio_test.c`: checks that the chip answers, without a driver.

## wpa_supplicant

Static wpa_supplicant 2.11 (1.2 MB, about 0.5 MB of RAM), configured in `wpa_supplicant.config`, on libnl 3.11.0
(`--disable-pthreads --disable-cli --enable-static`; `lib/socket.c` needs `#include <time.h>` right after `nl-default.h`).
On the box: `ctrl_interface=/tmp/wpa` (there is no `/var/run`), `wpa_supplicant -B -i wlan0 -D nl80211 -c w.conf`.
It finds 2.4 and 5 GHz networks.

## Connecting

Network and password in `~/.config/casa-deck/wifi.conf` on the PC (600, outside the repo), copied into the box's RAM as `/tmp/w.conf`.
`wpa_cli -p /tmp/wpa -i wlan0 reconfigure`, then `udhcpc -i wlan0 -s udhcpc.sh`. Telnet listens only on 192.168.7.2 (init).
From the LAN the box reaches the PCs with deckd; the hub, if it is on another network, only through a PC.

## The deck to deckd without the cable

Over the cable deckd sends the box its key (`KEY`, 32 bytes, in `box_key` of the 600 config) and where to find it on the network
(`DECKD`: the PC's home IPv4s, then `box_fallbacks`). The box keeps them in `/tmp/deck.key` (600) and `/tmp/deck.addresses`.
The deck tries the cable first, then those addresses; over the network deckd sends `CHALLENGE` and wants `REPLY` = HMAC-SHA256 of the
key over the number (deck/sha256.h, checked by deck/test_sha256.c). After 6 s without data it changes path; on WiFi it retries
the cable every 10 s and goes back to it as soon as it answers. Test with the cable attached: `echo "net wifi" > /tmp/deck.cmd` (then `net cable`).
Measured: cable unplugged -> WiFi in ~8 s, cable again -> cable in less than 10 s. The PiP video goes only over the cable.
Fallback through another PC on the LAN (here the Pi 2): `tools/relay/casa-relay.{socket,service}`, user units
with `systemd-socket-proxyd` forwarding to the PC's deckd over Tailscale; the address goes in `box_fallbacks` of deckd's
config. deckd asks for the key along this path too (it comes from a Tailscale IP, not from the cable).
