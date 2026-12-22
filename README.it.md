# carplay-deck

Un pannello di controllo per la casa su un box CarPlay wireless economico. Sul box girano Linux e un'interfaccia LVGL;
un piccolo servizio sul PC gli manda musica, luci, server, computer, chiamate Discord e consumi dell'IA.

[English](README.md)

![Panoramica](docs/screenshots/it/overview.png)

Gli screenshot vengono dal simulatore con i dati di esempio inclusi (`deck/demo.bin`). Il simulatore disegna gli stessi
pixel del box.

## Cosa fa

| | |
|---|---|
| **Musica** | Quello che suona sul PC (MPRIS, AirPlay con shairport-sync): copertina, sfondo sfocato, spettro dal vivo, comandi, uscita audio. Un video del browser in Picture-in-Picture si vede dal vivo sotto il player. |
| **Luci** | Gli accessori di Homebridge: accensione, luminosità, stanze. |
| **Server** | Un host Proxmox con le sue VM e i container: carico, memoria, dischi, app dentro, avvio/spegnimento/riavvio con conferma. |
| **Computer** | Ogni PC con `deckd`: stato, processi, servizi, batteria, sospensione/riavvio/spegnimento. |
| **App** | Le app fissate nella dock del PC, con le loro finestre e le voci di menu; un gioco Steam mostra le ore giocate e gli amici in partita. |
| **Discord** | La chiamata in corso (chi parla, microfono) e quelle in arrivo, attraverso un piccolo plugin Vencord. |
| **IA** | Consumi di Claude Code e Codex a prezzo di listino, quanto resta dei limiti dell'abbonamento, lavori di agent-dashboard. |
| **Wi-Fi** | Elenco delle reti, tastiera per la password, reti salvate. |
| **Casa** | Il player con quattro riquadri in riga sotto, oppure con quattro o sei riquadri in griglia accanto alla copertina. Ogni riquadro mostra una pagina, un'app, una luce o una VM. |
| **Opzioni** | Disposizione e contenuto dei riquadri, dopo quanto una pausa riporta Casa all'orologio, quali pagine restano nella dock, Wi-Fi, collegamento, nomi delle uscite audio, spegnimento dello schermo, sfondo, lingua. |
| **Sfondo** | Si carica dalla pagina di casa-hub (scheda Box), ridotto nel browser; ogni `deckd` lo prepara per il box e compare quando non suona niente. |
| **AirPlay in casa** | Un `deckd` su un Raspberry o un server legge il suo shairport-sync dal D-Bus di sistema (compilato con `--with-dbus-interface --with-mpris-interface`). Se sul computer che serve il pannello non suona niente, il box mostra la sessione che suona altrove e le manda play/pausa/salto tramite l'hub. Per queste niente copertina, per ora. Toccando la riga della sorgente (mostra "· 3 lettori") si apre la lista di tutto ciò che suona e si sceglie. |
| **Testi** | Latino, greco, cirillico e giapponese (kana e i circa 3000 kanji comuni, da Noto Sans CJK); le lettere Unicode "decorative" come 𝓣𝓱𝓮 o 𝐁𝐨𝐥𝐝 le riporta a lettere normali `deckd`. Le emoji arrivano a colori come piccole immagini: le disegna `deckd` con Noto Color Emoji (`fonts-noto-color-emoji`). Cinese e coreano restano a quadratini. |
| **Lingua** | Italiano o inglese, in Opzioni. |

<p>
<img src="docs/screenshots/it/server.png" width="49%"> <img src="docs/screenshots/it/ai.png" width="49%">
<img src="docs/screenshots/it/home-grid.png" width="49%"> <img src="docs/screenshots/it/settings.png" width="49%">
<img src="docs/screenshots/it/players.png" width="49%"> <img src="docs/screenshots/it/discord-call.png" width="49%">
<img src="docs/screenshots/it/lights.png" width="49%"> <img src="docs/screenshots/it/wifi.png" width="49%">
</p>

## Come funziona

```
 box (Allwinner F133, 64 MB)                 PC (Linux)                          server (facoltativo)
 ┌──────────────────────────┐   USB    ┌──────────────────────────┐   TLS   ┌──────────────────────┐
 │ deck: LVGL su /dev/fb0   │◄────────►│ deckd: media, app,       │◄───────►│ casa-hub: altri PC,  │
 │ Linux 6.1 in RAM (FEL)   │ ethernet │ finestre, stato del PC,  │  HMAC   │ Proxmox, Homebridge, │
 └──────────────────────────┘          │ caricamento FEL, immagini│         │ IA, reti Wi-Fi       │
                                       └──────────────────────────┘         └──────────────────────┘
```

- **Il box** non conserva niente. Disegna quello che manda `deckd`: un protocollo a righe di testo più immagini ARGB già
  pronte, perché il C906 non ha una GPU e tutto il lavoro pesante si fa sul PC. Il video arriva in JPEG su un secondo
  socket e lo decodifica un decoder scritto per il C906 (`deck/jpeg_c906.h`) sullo strato YUV hardware, sotto
  l'interfaccia.
- **`deckd`** gira come servizio utente su qualsiasi PC Linux. Col box collegato via USB, all'accensione gli carica il
  sistema via FEL (circa un minuto e mezzo), poi gli serve il pannello. Anche senza desktop (un Raspberry Pi, un server)
  serve il pannello in rete, con quello che sa casa-hub: a PC spento il box si collega al primo `deckd` che risponde e
  torna al PC quando si riaccende. Le impostazioni del box (chiave, luminosità, spegnimento, lingua, riquadri, fuso
  orario) stanno in casa-hub, così ogni `deckd` mostra lo stesso pannello.
- **`casa-hub`** è facoltativo. Fa vedere tra loro più PC e parla con Proxmox, Homebridge e agent-dashboard. Gira in
  Docker, ascolta solo sull'indirizzo che gli dai, e ogni PC si presenta con la sua chiave (sfida HMAC).

## Hardware

Il box è un "CarPlay / Android Auto wireless" con **Allwinner F133-B** (RISC-V C906, 64 MB DDR2), scheda **F18_V21**:

- pannello MIPI-DSI da 7", 1024×600, touch Goodix GT911 (I²C3)
- Wi-Fi iComm **SV6256P** su SDIO (SDC1)
- flash SPI NOR da 16 MB col firmware originale (Melis RTOS), che resta intatto
- uno slot microSD, che il ROM di avvio prova prima della flash

Altri box con lo stesso SoC e lo stesso pannello possono funzionare adattando `box/sun20i-f133-carplay.dts`.

## Stato

Lo uso ogni giorno sulla scrivania, con questi limiti:

- **Parte da solo dalla microSD**, in 6-8 secondi, con qualsiasi PC o con un semplice caricatore: `box/boot0` carica il
  sistema da uno dei due slot sulla scheda (il più recente valido; l'altro fa da riserva). Se un avvio fallisce, quello
  dopo va in FEL e `deckd` carica il sistema via USB come prima (un segno in un registro dell'RTC, che Linux cancella
  appena parte). Il resto della scheda è una partizione FAT32 da 905 MB, non ancora usata. L'avvio dalla flash SPI non
  è fatto.
- **La prima installazione passa ancora dal FEL**, e per il FEL serve una microSD con un'immagine che mandi il ROM in FEL (io uso un `sd_fel_switcher.bin` da 16 KiB
  scritto a 8 KiB). Non ne conosco l'origine, quindi non è nel repo. Resetta il PHY USB, azzera il segnale FEL
  nell'RTC e salta all'ingresso FEL del ROM a `0x20`.
- **Il Wi-Fi** fa ricerca, collegamento, DHCP e reti salvate, e il pannello ci passa quando manca il cavo USB (circa 8
  secondi per cambiare, meno di 10 per tornare al cavo). In Wi-Fi il box dimostra una chiave ricevuta dal cavo (sfida
  HMAC-SHA256). Il video in PiP vuole ancora il cavo. Partendo dalla SD, il box trova da solo un `deckd`
  in Wi-Fi anche senza PC accanto.
- **OpenSBI** c'è solo come binario (`box/prebuilt/fw_jump.bin`, v1.9, BSD-2-Clause). Contiene una modifica che lo fa
  partire senza UART; quella patch è andata persa e va rifatta. Il file di piattaforma con l'accensione delle cache è
  `box/opensbi-sun20i-d1.c`.
- **Tasto fisico:** la pressione lunga toglie la corrente. Le pressioni brevi passano probabilmente dal KEYADC (LRADC),
  il cui driver non è ancora attivo.
- I tempi del pannello sono sfasati di un pixel; il deck lo compensa via software.
- Elenco e cattura delle finestre e PiP vogliono **KDE Plasma 6 su Wayland**. Senza Plasma il resto funziona.
- La pagina web di casa-hub è solo in italiano. Commenti e nomi nel codice sono in italiano.

## Installazione

### 1. Cosa serve

Sul PC (Linux recente; provato su Manjaro):

- `python` 3.11+ con `Pillow`; PipeWire (`wpctl`, `pactl`, `pw-record`)
- [`xfel`](https://github.com/xboot/xfel) e una toolchain `riscv64-linux-gnu-` (`gcc`, `binutils`)
- `make`, `git`, `bc`, `flex`, `bison`, `openssl` (per il kernel)
- facoltativi: `ddcutil` (luminosità del monitor), Plasma 6 + `wayland-scanner` + `libxkbcommon` (cattura delle
  finestre e PiP), Docker (casa-hub)

### 2. Il sistema del box

```sh
git clone https://github.com/luvingiane/carplay-deck && cd carplay-deck
strumenti/prepara.sh              # LVGL e il kernel (smaeul d1/all) a commit fissati, in ~/.cache/casa-deck
```

BusyBox non è incluso (è GPL: va compilato). Una compilazione statica che copre gli applet di `box/applet.txt`:

```sh
git clone --depth 1 https://git.busybox.net/busybox && cd busybox
make defconfig && sed -i 's/# CONFIG_STATIC is not set/CONFIG_STATIC=y/' .config
make CROSS_COMPILE=riscv64-linux-gnu- -j"$(nproc)" && cp busybox ../box/busybox && cd ..
```

Poi l'interfaccia e l'immagine (kernel con dentro l'initramfs):

```sh
cd deck && make -f Makefile.box && cd ..
strumenti/image.sh                # -> ~/.cache/casa-deck/uscita/Image e deck.dtb
riscv64-linux-gnu-gcc -c box/tramp.S -o /tmp/tramp.o && riscv64-linux-gnu-objcopy -O binary -j .text /tmp/tramp.o box/tramp.bin
```

Il Wi-Fi è facoltativo: senza, l'immagine funziona solo via USB. Per aggiungerlo segui `box/wifi/README.md` (driver,
firmware, `wpa_supplicant` statico) prima di lanciare `image.sh`.

### 3. deckd sul PC

```sh
D=~/.local/share/carplay-deck && mkdir -p $D ~/.config/systemd/user
cp deckd/*.py $D/
cp ~/.cache/casa-deck/uscita/Image ~/.cache/casa-deck/uscita/deck.dtb box/tramp.bin box/prebuilt/fw_jump.bin $D/
cp deckd/carplay-deckd.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now carplay-deckd
```

Al primo avvio `deckd` scrive `~/.config/carplay-deck/config.json` (permessi 600): lì vanno il token di Proxmox,
l'accesso a Homebridge e l'indirizzo del server. `xfel` deve poter leggere e scrivere il dispositivo USB `1f3a:efe8`,
di solito con una regola udev.

### 4. Il box

1. Scrivi l'immagine FEL su una microSD libera, **a 8 KiB e sul dispositivo giusto**:
   `sudo dd if=sd_fel_switcher.bin of=/dev/sdX bs=1024 seek=8 conv=fsync`
2. Metti la scheda nel box e collega il box al PC con un cavo USB dati.
3. Accendilo. `deckd` vede il dispositivo FEL, carica il sistema e il pannello compare dopo circa 90 secondi.
4. Rendilo autonomo: `strumenti/sd_aggiorna.py --boot0 --riavvia` scrive caricatore e sistema sulla scheda dal box
   stesso (via cavo, controllati con MD5) e lo riavvia. Da lì parte dalla scheda in pochi secondi; dopo ogni
   aggiornamento del sistema rilancia `strumenti/sd_aggiorna.py` (scrive lo slot più vecchio).

### 5. Parti facoltative

- **casa-hub**: su un server di casa, `HUB_IP=<ip-lan> docker compose -f hub/compose.yml -p casa-hub up -d --build`,
  poi apri `https://<ip-lan>:8770`. Da lì approvi i PC e configuri Proxmox, Homebridge, Steam e le reti Wi-Fi. La
  pagina sa anche installare `deckd` su altri PC via SSH.
- **Discord**: `strumenti/discord.sh` compila Vencord col plugin `casaDeck` e lo installa al posto della tua build di
  Vencord, tenendone una copia. Il plugin manda a un socket Unix locale solo lo stato della chiamata (canale, nomi,
  avatar, chi parla).
- **Cattura delle finestre e PiP** (Plasma 6): `make -C cattura installa && kbuildsycoca6`.
- **Inoltro attraverso un altro PC** (per esempio un Raspberry Pi nella stessa LAN, che raggiunge il PC con `deckd` via
  Tailscale): completa e installa come unità utente `strumenti/inoltro/casa-inoltro.{socket,service}`, poi aggiungi
  `"<ip-del-pi>:8765"` a `box_ripieghi` nella configurazione di `deckd`. Il box deve comunque superare la sfida.

## Provarlo senza il box

```sh
strumenti/prepara.sh
cd deck && make -f Makefile.sim
./deck-sim demo.bin demo-             # in italiano; LINGUA=en per l'inglese. Schermate PPM in deck/shot/
```

`strumenti/demo.py` rifà `demo.bin` da una registrazione (`deckd/registra.py`), tenendone solo le immagini.

## Struttura

| Cartella | Cosa c'è |
|---|---|
| `deck/` | L'interfaccia: LVGL 9, ingressi per box e simulatore, decoder JPEG per il C906, strato video, traduzioni (`lingue/`) |
| `deckd/` | Il servizio sul PC: media, audio, app e finestre, stato del PC, Proxmox, Homebridge, Steam, IA, caricamento FEL |
| `hub/` | casa-hub: immagine Docker, pagina web, l'ingresso TLS/HMAC per i PC |
| `box/` | Device tree, driver del pannello, configurazione e patch del kernel, init, Wi-Fi, boot0 (in lavorazione) |
| `cattura/` | Cattura delle finestre (screencast di KWin → JPEG) e l'aiuto per la scorciatoia del PiP |
| `discord/` | Il plugin Vencord |
| `strumenti/` | Script per compilare, installare, fare schermate e prove |

## Licenze

Il progetto è sotto licenza GNU GPL v3 o successiva ([LICENSE](LICENSE)); vedi [THIRD_PARTY.md](THIRD_PARTY.md) per il codice di terzi incluso o modificato.
