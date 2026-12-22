# deckd su Windows

Stesso protocollo e stesso hub del deckd Linux; sul PC cambiano solo i moduli che parlano col sistema. **Sempre come utente**: niente servizi, niente amministratore.

- `deckd/win.py`: stato del PC (psutil, nvidia-smi), volume e muto (pycaw), media (SMTC, `winsdk`).
- `deckd/gta.py`: GTA VI (VODKA). Riquadro di Casa, pagina «GTA VI» (prestazioni, interruttori, armi, azioni) e avvio/chiusura.
  Il secondo schermo è la mod leonidual (branch `casa-deck` di `AntonioDOrazio/leonidual`): deckd è cliente del suo WebSocket su 127.0.0.1:8780,
  quindi niente porte aperte in più e nessuna pagina nuova sul box (è la finestra di dettaglio generica). L'FPS lo conta la mod dai tick dello script.
- Installazione: `py -3.12 -m venv .venv-win`, poi `.venv-win\Scripts\pip install psutil pycaw winsdk Pillow numpy`.
- Avvio: `strumenti\deckd-win.ps1` (una volta); `-Installa` registra l'attività dell'utente all'accesso, `-Rimuovi` la toglie.
- Configurazione, identità e log: `<home>\.config\carplay-deck-win\` (mai su C:). `CASADECK_HOME` la sposta.
- Il primo collegamento all'hub resta «in attesa»: va approvato dalla pagina dell'hub.
- App web 1:1 (`docs/app-web.md`): leonidual compare nella pagina App del box mentre gira il gioco; serve Edge (c'e' sempre) o Chrome.
- Pannello del gioco (`deckd/prestazioni.py`): giochi Steam riconosciuti dal registro dell'utente; fotogrammi da leonidual.
- Il box prende 192.168.7.1 per il PC via DHCP sulla scheda NCM: nessun IP da impostare.
- Non ancora: Discord (il plugin usa un socket Unix), finestre e PiP del desktop.
