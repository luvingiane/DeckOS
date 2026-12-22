# App web sul box ("secondo schermo")

Una pagina che gira sul PC (il pannello di una mod, un companion, una dashboard) mostrata **1:1** sul box, accanto
alla dock, e comandata col dito. Su Linux e su Windows allo stesso modo: e' la base per tutte le app di questo tipo.

## Come funziona
- `deckd/app_web.py` apre la pagina in un browser **senza finestra** (Chromium o Chrome su Linux, Edge o Chrome su
  Windows), **come utente**, con un profilo suo in `DATI/app-web/<id>`. Il debug del browser ascolta solo su 127.0.0.1.
- Dal protocollo di debug (CDP, `Page.startScreencast`) prende i fotogrammi della pagina a 928x592, li rifa' JPEG
  baseline 4:2:0 (Pillow) e li manda al box sul canale video (porta 8766, riga `web:<id>`, misura 2).
- Il box (`deck/pag_video.c`, `ui_app_apri`) li mostra accanto alla dock e manda i tocchi (`app_tocco`, x,y,fase:
  0 giu', 1 muove a 30 al secondo, 2 su), che tornano alla pagina come tocchi veri (`Input.dispatchTouchEvent`).
- Toccando la dock si esce; il browser si chiude dopo 2 minuti che nessuno guarda.
- `deckd/ws.py`: il cliente WebSocket (solo libreria standard).

## Aggiungere un'app
Una voce in `app_web` nella configurazione di deckd (o fornita da un modulo, come `gta.APP_WEB`):

    {"id": "leonidual", "nome": "GTA VI · leonidual", "url": "http://127.0.0.1:8780/?box", "processo": "vodka.exe"}

- `processo` (facoltativo): l'app compare nella pagina App del box solo mentre gira quel programma.
- La pagina vede una finestra di 928x592 con il tocco: se serve, un parametro come `?box` le fa togliere cio' che sul
  box non ha senso (leonidual nasconde la scheda Nero).
- Prova senza box: `python3 deckd/app_web.py <url>` salva un fotogramma in `prova.jpg`.

## Limiti
- Niente audio della pagina (il browser e' muto). Niente tastiera.
- Il canale video e' solo sul cavo (192.168.7.x): in WiFi le app web non si aprono.
