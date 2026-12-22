# Driver WiFi del box (SV6256P)

Sorgente: https://github.com/cdhigh/armbian_sv6256p, commit d0c7c5a (GPL). Adattamento al nostro kernel 6.1: `ssv6x5x-6.1.patch`
(toglie la parte USB e una funzione che esiste solo da 6.2). Dal modulo vanno tolte le tabelle `.eh_frame`
(`riscv64-linux-gnu-objcopy --remove-section=.eh_frame --remove-section=.rela.eh_frame`): usano un riferimento che il caricatore del 6.1-rc3 non conosce.
Sul box: `insmod ssv.ko tu_stacfgpath=/lib/firmware/ssv6x5x-wifi.cfg`, con `ssv6x5x-sw.bin` in `/lib/firmware`. Costa circa 2,5 MB di RAM.

`sdio_prova.c`: verifica che il chip risponda, senza driver.

## wpa_supplicant

wpa_supplicant 2.11 statico (1,2 MB, circa 0,5 MB di RAM), configurazione in `wpa_supplicant.config`, su libnl 3.11.0
(`--disable-pthreads --disable-cli --enable-static`; in `lib/socket.c` serve `#include <time.h>` subito dopo `nl-default.h`).
Sul box: `ctrl_interface=/tmp/wpa` (non c'è `/var/run`), `wpa_supplicant -B -i wlan0 -D nl80211 -c w.conf`.
Trova reti a 2,4 e 5 GHz.

## Collegamento

Rete e password in `~/.config/casa-deck/wifi.conf` sul PC (600, fuori dal repo), copiata nella RAM del box come `/tmp/w.conf`.
`wpa_cli -p /tmp/wpa -i wlan0 reconfigure`, poi `udhcpc -i wlan0 -s udhcpc.sh`. Telnet ascolta solo su 192.168.7.2 (init).
Dalla LAN il box raggiunge i PC con deckd; l'hub, se sta in un'altra rete, solo attraverso un PC.

## Il deck verso deckd senza cavo

Via cavo deckd manda al box la sua chiave (`CHIAVE`, 32 byte, in `box_chiave` della config 600) e dove trovarlo in rete
(`DECKD`: gli IPv4 di casa del PC, poi `box_ripieghi`). Il box li tiene in `/tmp/deck.chiave` (600) e `/tmp/deck.indirizzi`.
Il deck prova prima il cavo, poi quegli indirizzi; da rete deckd manda `SFIDA` e vuole `RISPOSTA` = HMAC-SHA256 della
chiave sul numero (deck/sha256.h, verificato da deck/prova_sha256.c). Dopo 6 s senza dati cambia strada; in WiFi riprova
il cavo ogni 10 s e ci torna appena risponde. Prova col cavo attaccato: `echo "rete wifi" > /tmp/deck.cmd` (poi `rete cavo`).
Misurato: cavo staccato -> WiFi in ~8 s, cavo di nuovo -> cavo in meno di 10 s. Il video in PiP passa solo dal cavo.
Ripiego attraverso un altro PC della LAN (qui il Pi 2): `strumenti/inoltro/casa-inoltro.{socket,service}`, unita' utente
con `systemd-socket-proxyd` che inoltra al deckd del PC via Tailscale; l'indirizzo va in `box_ripieghi` della config di
deckd. deckd chiede la chiave anche lungo questa strada (arriva da un IP Tailscale, non dal cavo).
