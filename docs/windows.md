# deckd su Windows

Stesso protocollo e stesso hub del deckd Linux; sul PC cambiano solo i moduli che parlano col sistema. **Sempre come utente**: niente servizi, niente amministratore.

- `deckd/win.py`: stato del PC (psutil, nvidia-smi), volume e muto (pycaw), media (SMTC, `winsdk`).
- Installazione: `py -3.12 -m venv .venv-win`, poi `.venv-win\Scripts\pip install psutil pycaw winsdk Pillow numpy`.
- Avvio: `strumenti\deckd-win.ps1` (una volta); `-Installa` registra l'attività dell'utente all'accesso, `-Rimuovi` la toglie.
- Configurazione, identità e log: `<home>\.config\carplay-deck-win\` (mai su C:). `CASADECK_HOME` la sposta.
- Il primo collegamento all'hub resta «in attesa»: va approvato dalla pagina dell'hub.
- Non ancora: Discord (il plugin usa un socket Unix), giochi Steam, FEL/USB, finestre e PiP.
