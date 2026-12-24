<p align="center"><img src="docs/os/deckos-logo.svg" alt="DeckOS" height="72"></p>

<p align="center"><b>Un sistema operativo da pannello di casa per hardware touch economico.</b><br>
Trasforma un box CarPlay wireless in un pannello da 7" per musica, luci, server, PC, calendario, giochi e chiamate.</p>

<p align="center"><a href="README.md">English</a> · <a href="docs/os.md">Architettura e roadmap</a></p>

![Panoramica](docs/screenshots/it/overview.png)

DeckOS è fatto di tre pezzi:

- **il pannello** esegue un Linux minuscolo (kernel mainline, busybox, circa 14 MB in tutto) e un solo programma, il
  **deck**, un'interfaccia LVGL;
- **`deckd`**, un piccolo servizio sui PC e sui server (Linux o Windows), gli porta la casa: cosa suona, le luci, le
  macchine, il calendario;
- **casa-hub** (facoltativo, Docker) tiene lo stato comune, così il pannello funziona anche con tutti i PC spenti.

Il pannello non ha account né password. Gli screenshot vengono dal simulatore con i dati di esempio inclusi
(`deck/demo.bin`), che disegna gli stessi pixel del box.

## Cosa mostra

| | |
|---|---|
| **Musica** | Quello che suona sul PC (MPRIS, sessioni multimediali di Windows, AirPlay con shairport-sync): copertina, sfondo sfocato, spettro dal vivo, comandi, uscita audio. Trascinando la barra ci si sposta nel brano, dove il player lo permette. Un video del browser in Picture-in-Picture si vede dal vivo sotto il player. |
| **Altoparlante** | L'altoparlante del box: i podcast ci suonano a PC spento, e su Linux compare come uscita audio del PC («Deck speaker»). |
| **Casa** | Il player con i riquadri in riga sotto, oppure in griglia 2×3 o 2×4 accanto. Una chiamata Discord o un gioco aperto occupano due righe; i riquadri passano alle pagine dopo, a uno swipe. |
| **Calendario** | Una vera griglia del mese, con gli eventi di ogni giorno, l'ora e il colore del calendario. Dai calendari di GNOME (iCloud, Google, CalDAV) su Linux, oppure iCloud e Google tramite l'hub. |
| **Giochi** | La libreria Steam con copertine, ore e amici; si avvia dal pannello, o prima si accende il PC (Wake-on-LAN). Per GTA VI con la mod leonidual: mappa nativa con i punti di interesse, armi e trainer. |
| **Podcast** | Iscrizioni, puntate e il punto in cui eri rimasto; si ascoltano sul PC o sul box. |
| **Luci** | Gli accessori di Homebridge: accensione, luminosità, stanze. |
| **Server** | Un host Proxmox con VM e container: carico, memoria, dischi, avvio e spegnimento con conferma. |
| **Computer** | Ogni PC con `deckd`: stato, processi, servizi, batteria, sospensione/riavvio/spegnimento; «Accendi» quando è spento. |
| **App** | Le app fissate nella dock del PC, con le loro finestre e le voci di menu. |
| **Discord** | La chiamata in corso (chi parla, microfono, uscita) e quelle in arrivo con rispondi/rifiuta, attraverso un piccolo plugin Vencord. |
| **IA** | Consumi di Claude Code e Codex a prezzo di listino, limiti dell'abbonamento rimasti, lavori di agent-dashboard. |
| **Wi-Fi, Opzioni** | Reti e password, disposizione dei riquadri, pagine della dock, spegnimento dello schermo, sfondo, lingua (italiano o inglese). |
| **Testi** | Latino, greco, cirillico e giapponese; emoji a colori disegnate da `deckd`. |

<p>
<img src="docs/screenshots/it/home-grid.png" width="49%"> <img src="docs/screenshots/it/server.png" width="49%">
<img src="docs/screenshots/it/discord-call.png" width="49%"> <img src="docs/screenshots/it/ai.png" width="49%">
<img src="docs/screenshots/it/settings.png" width="49%"> <img src="docs/screenshots/it/lights.png" width="49%">
</p>

## Come funziona

```
 pannello (DeckOS)                      PC / server                          server di casa (facoltativo)
 ┌──────────────────────────┐  USB o   ┌──────────────────────────┐   TLS   ┌──────────────────────┐
 │ deck: LVGL, strato video,│  Wi-Fi   │ deckd: media, app, PC,   │  HMAC   │ casa-hub: stato      │
 │ altoparlante             │◄────────►│ calendario, giochi,      │◄───────►│ comune, chiavi,      │
 │ Linux in RAM, slot A/B   │ testo +  │ immagini, audio          │         │ Proxmox, Homebridge  │
 └──────────────────────────┘ immagini └──────────────────────────┘         └──────────────────────┘
```

- **Il pannello non conserva niente.** Disegna quello che manda `deckd`: un protocollo a righe più immagini già pronte,
  perché il C906 non ha una GPU. Il video arriva in JPEG e lo decodifica codice scritto per il C906 sullo strato YUV
  dello schermo.
- **Il cavo USB è il canale fidato:** la chiave del pannello, gli indirizzi dei deckd e le reti Wi-Fi passano solo da
  lì. In Wi-Fi il pannello dimostra la chiave con una sfida HMAC-SHA256.
- **Qualsiasi `deckd` può servire il pannello.** A PC spento un Raspberry Pi o un server mostra quello che tiene
  casa-hub (calendario, giochi, limiti dell'IA) e, se glielo chiedi, accende il PC.
- **Avvio e aggiornamenti:** il sistema sta in due slot sulla microSD; un aggiornamento scrive il più vecchio e lo
  verifica, così un'immagine rotta non sostituisce mai quella buona. Il ROM del chip (FEL) c'è sempre per ricaricarlo
  via USB.

Di più in [docs/os.md](docs/os.md) (in inglese): livelli, modello di sicurezza, dispositivi e cosa manca.

## Hardware

Oggi DeckOS gira su un box «CarPlay / Android Auto wireless» con **Allwinner F133-B** (RISC-V C906, 64 MB), scheda
**F18_V21**:

- pannello MIPI-DSI da 7", 1024×600, touch Goodix GT911 (5 dita)
- Wi-Fi iComm SV6256P su SDIO (questo chip non ha il Bluetooth)
- un piccolo altoparlante sull'uscita di linea del codec
- flash SPI da 16 MB col firmware originale, lasciato intatto; uno slot microSD che il ROM prova per primo

È in porting un tablet Rockchip RK2928 (800×480). Altre schede Allwinner e Rockchip hanno bisogno di un livello per
scheda: vedi la roadmap in [docs/os.md](docs/os.md).

## Installazione

### 1. Sul PC

Linux (provato su Manjaro) con `python` 3.11+, `Pillow`, PipeWire; [`xfel`](https://github.com/xboot/xfel), una
toolchain `riscv64-linux-gnu-`, `make`, `git`, `bc`, `flex`, `bison`, `openssl`. Facoltativi: `ffmpeg` (podcast sul
box), `ddcutil` (luminosità del monitor), Plasma 6 su Wayland (cattura delle finestre e PiP), Docker (casa-hub).
Windows: vedi [docs/windows.md](docs/windows.md).

### 2. Il sistema

```sh
git clone https://github.com/luvingiane/DeckOS && cd DeckOS
tools/prepare.sh                  # LVGL e il kernel a commit fissati, in ~/.cache/casa-deck
```

BusyBox non è incluso (è GPL: va compilato). Una compilazione statica che copre `box/applet.txt`:

```sh
git clone --depth 1 https://git.busybox.net/busybox && cd busybox
make defconfig && sed -i 's/# CONFIG_STATIC is not set/CONFIG_STATIC=y/' .config
make CROSS_COMPILE=riscv64-linux-gnu- -j"$(nproc)" && cp busybox ../box/busybox && cd ..
```

Poi l'interfaccia e l'immagine (il kernel con dentro l'initramfs):

```sh
cd deck && make -f Makefile.box && cd ..
tools/image.sh                    # -> ~/.cache/casa-deck/output/Image e deck.dtb
riscv64-linux-gnu-gcc -c box/tramp.S -o /tmp/tramp.o && riscv64-linux-gnu-objcopy -O binary -j .text /tmp/tramp.o box/tramp.bin
```

Il Wi-Fi è facoltativo; per aggiungerlo segui [box/wifi/README.md](box/wifi/README.md) prima di lanciare `image.sh`.

### 3. deckd

```sh
D=~/.local/share/carplay-deck && mkdir -p $D ~/.config/systemd/user
cp deckd/*.py $D/
cp ~/.cache/casa-deck/output/Image ~/.cache/casa-deck/output/deck.dtb box/tramp.bin box/prebuilt/fw_jump.bin $D/
cp deckd/carplay-deckd.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now carplay-deckd
```

Al primo avvio `deckd` scrive `~/.config/carplay-deck/config.json` (permessi 600): lì vanno il token di Proxmox,
l'accesso a Homebridge e l'indirizzo dell'hub. `xfel` deve poter usare il dispositivo USB `1f3a:efe8`, di solito con
una regola udev.

### 4. Il box

1. Scrivi un'immagine che mandi il ROM in FEL (`sd_fel_switcher.bin`, non inclusa: l'origine non è nota) su una
   microSD libera, **a 8 KiB e sul dispositivo giusto**: `sudo dd if=sd_fel_switcher.bin of=/dev/sdX bs=1024 seek=8 conv=fsync`.
2. Metti la scheda nel box, collegalo al PC con un cavo USB dati e accendilo. `deckd` vede il dispositivo FEL e carica
   il sistema; il pannello compare dopo circa 90 secondi.
3. Rendilo autonomo: `tools/sd_update.py --boot0 --restart` scrive caricatore e sistema sulla scheda dal box stesso,
   via cavo, controllati con MD5. Da lì parte dalla scheda in pochi secondi; dopo ogni aggiornamento rilancia
   `tools/sd_update.py`.

### 5. Parti facoltative

- **casa-hub**: su un server di casa, `HUB_IP=<ip-lan> docker compose -f hub/compose.yml -p casa-hub up -d --build`,
  poi apri `https://<ip-lan>:8770` per approvare i PC e configurare Proxmox, Homebridge, Steam, calendari e reti Wi-Fi.
  La pagina sa anche installare `deckd` su altri PC via SSH.
- **Discord**: `tools/discord.sh` compila Vencord col plugin `casaDeck` (esce solo lo stato della chiamata, verso un
  socket locale).
- **Cattura delle finestre e PiP** (Plasma 6): `make -C capture install && kbuildsycoca6`.
- **Inoltro attraverso un altro PC**: completa `tools/relay/casa-relay.{socket,service}`, installali come unità utente
  e aggiungi `"<ip-del-pi>:8765"` a `box_fallbacks` nella configurazione di `deckd`.

## Provarlo senza il box

```sh
tools/prepare.sh
cd deck && make -f Makefile.sim
./deck-sim demo.bin demo-           # in italiano; DECK_LANG=en per l'inglese, DECK_LAYOUT=2x4 per la griglia. Schermate PPM in deck/shot/
```

## Struttura

| Cartella | Cosa c'è |
|---|---|
| `deck/` | L'interfaccia: LVGL 9, ingressi per box e simulatore, decoder JPEG per il C906, strato video, altoparlante, traduzioni (`lang/`) |
| `deckd/` | Il servizio sui PC e sui server: media, audio, app e finestre, stato del PC, calendario, giochi, podcast, Proxmox, Homebridge, IA, caricamento FEL |
| `hub/` | casa-hub: immagine Docker, pagina web (italiano e inglese), l'ingresso TLS/HMAC per i PC |
| `box/` | Device tree, driver del pannello, configurazione e patch del kernel, init, Wi-Fi, boot0 |
| `capture/` | Cattura delle finestre (screencast di KWin → JPEG) e l'aiuto per il PiP |
| `discord/` | Il plugin Vencord |
| `tools/` | Script per compilare, installare, aggiornare, fare schermate e prove |
| `docs/` | Architettura e roadmap di DeckOS, Windows, app web |

## Licenze

GNU GPL v3 o successiva ([LICENSE](LICENSE)); il codice di terzi incluso o modificato è in [THIRD_PARTY.md](THIRD_PARTY.md).
