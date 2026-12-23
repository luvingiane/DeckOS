# deckd su Windows

Stesso protocollo e stesso hub del deckd Linux; sul PC cambiano solo i moduli che parlano col sistema. **Sempre come utente**: niente servizi, niente amministratore.

- `deckd/win.py`: stato del PC (psutil, nvidia-smi), volume e muto (pycaw), media (SMTC, `winsdk`).
- `deckd/gta.py`: GTA VI (VODKA). Riquadro di Casa, pagina «GTA VI» (prestazioni, interruttori, armi, azioni) e avvio/chiusura.
  Il secondo schermo è la mod leonidual (branch `casa-deck` di `AntonioDOrazio/leonidual`): deckd è cliente del suo WebSocket su 127.0.0.1:8780,
  quindi niente porte aperte in più e nessuna pagina nuova sul box (è la finestra di dettaglio generica). L'FPS lo conta la mod dai tick dello script.
- Installazione: `py -3.12 -m venv .venv-win`, poi `.venv-win\Scripts\pip install psutil pycaw winsdk Pillow numpy monitorcontrol tzdata`.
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
- Non ancora: finestre e PiP del desktop, messaggi di Telegram e WhatsApp.
- Pagine nuove (23/12), da provare su Windows: Giochi (libreria dal registro, obiettivi con lo Steam ID dell'account usato
  per ultimo), Schermi (monitor via `monitorcontrol`, DDC/CI), Podcast (serve `mpv` nel PATH, per esempio da scoop o winget,
  sempre come utente; le iscrizioni arrivano dall'hub, che le conserva da quando il deckd di Linux le ha pubblicate),
  meteo e calendari dell'hub (iCloud e Google). I messaggi di Telegram e WhatsApp su Windows non ci sono ancora.
