# deckd su Windows

Stesso protocollo e stesso hub del deckd Linux; sul PC cambiano solo i moduli che parlano col sistema. **Sempre come utente**: niente servizi, niente amministratore.

- `deckd/win.py`: stato del PC (psutil, nvidia-smi), audio (pycaw: volume, uscite, muto per app; spettro in loopback WASAPI), media con copertina (SMTC), app di Start
  (anche dello Store), attività pianificate dell'utente al posto dei servizi, notifiche, messaggi, podcast (lettore di Windows, niente mpv).
- `deckd/finestre_win.py`: finestre (elenco, gesti, menu classici), «Guarda sul deck» (Windows.Graphics.Capture) e tocchi. Stessa interfaccia di `finestre.py`.
- `deckd/gta.py`: GTA VI (VODKA). Riquadro di Casa, pagina «GTA VI» (prestazioni, interruttori, armi, azioni) e avvio/chiusura.
  Il secondo schermo è la mod leonidual (branch `casa-deck` di `AntonioDOrazio/leonidual`): deckd è cliente del suo WebSocket su 127.0.0.1:8780,
  quindi niente porte aperte in più e nessuna pagina nuova sul box (è la finestra di dettaglio generica). L'FPS lo conta la mod dai tick dello script.
- Installazione: nessuna a mano. `strumenti\deckd-win.ps1` crea da solo il venv in `~\.config\carplay-deck-win\venv` (fuori dal repo, così una pulizia da Linux non lo cancella) e ci installa le dipendenze.
- Avvio: `strumenti\deckd-win.ps1` (una volta); `-Installa` registra l'attività dell'utente all'accesso, `-Rimuovi` la toglie.
- Configurazione, identità e log: `<home>\.config\carplay-deck-win\` (mai su C:). `CASADECK_HOME` la sposta.
- Il primo collegamento all'hub resta «in attesa»: va approvato dalla pagina dell'hub.
- App web 1:1 (`docs/app-web.md`): leonidual compare nella pagina App del box mentre gira il gioco; serve Edge (c'e' sempre) o Chrome.
- Pannello del gioco (`deckd/prestazioni.py`): giochi Steam riconosciuti dal registro dell'utente; fotogrammi da leonidual.
- Il box prende 192.168.7.1 per il PC via DHCP sulla scheda NCM: nessun IP da impostare.
- Discord: il plugin Vencord CasaDeck si collega a deckd sulla named pipe `\\.\pipe\casa-deck-discord` (niente porte).
  Serve Vencord installato col suo installer; poi `strumenti\discord-win.ps1 -Da <dist>` copia la build (la stessa di Linux,
  `strumenti/discord.sh compila`) in `%APPDATA%\Vencord\dist` con copia di
  riserva, e si riavvia Discord. `-Ripristina` torna indietro.
  Se un aggiornamento di Discord fa reinstallare Vencord (attività `UpdateVencord`), il plugin sparisce: si rilancia `discord-win.ps1 -Da`.
- App: con `app: "auto"` sono quelle fissate sulla barra delle applicazioni, più Steam. Gli id non hanno spazi (`visual-studio-2022`).
- Messaggi di Telegram e WhatsApp: dal centro notifiche; «da leggere» = notifiche ancora lì. Serve il permesso in Impostazioni > Privacy > Notifiche.
- PiP: spento apposta su Windows (scelta del 23/12); per un video c'è «Guarda sul deck».
- Schermi: DDC/CI con `dxva2.dll`, nessuna libreria in più.
- Pagina dell'hub già entrati: `strumenti\deckd-win.ps1 -Hub`.
- Prima di riavviare deckd o Discord: `strumenti/in_chiamata.py` (esce 1 se c'è una chiamata).

## Cosa Windows non dà a un utente normale

- Comandare le finestre dei programmi avviati come amministratore.
- Temperatura della CPU e giri delle ventole (serve un driver).
- Fotogrammi dei giochi senza mod: PresentMon vuole il gruppo «Performance Log Users».
- Caricare il box via FEL: xfel vuole il driver WinUSB. Il box parte dalla microSD.
- Menu delle app senza menu classico (browser, Electron, Store). Niente AirPlay (shairport-sync).
