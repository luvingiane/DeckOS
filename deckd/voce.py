"""Chiamate di Discord: il plugin Vencord CasaDeck si collega a deckd (socket Unix dell'utente, su Windows una named pipe) e manda lo stato della voce."""
import asyncio
import json
import os
from pathlib import Path

VUOTO = {"canale": None, "muto": False, "sordo": False, "persone": [], "arrivo": [], "uscite": [], "microfoni": []}
COMANDI = ("muto", "sordo", "uscita", "microfono", "esci", "rispondi", "rifiuta")


PIPE = r"\\.\pipe\casa-deck-discord"     # Windows: stesso nome in discord/casaDeck.discordDesktop/native.ts


def percorso():
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "casa-deck" / "discord.sock"


class Discord:
    def __init__(self, cambiato=lambda: None):
        self.stato, self.cambiato, self.w = dict(VUOTO), cambiato, None

    @staticmethod
    def leggi(riga):
        """Stato pulito dalla riga JSON del plugin: solo i campi attesi, del tipo giusto."""
        d = json.loads(riga)
        c = d.get("canale")
        t = lambda x, n=48: str(x or "")[:n]
        pers = lambda p: {"id": t(p.get("id")), "io": bool(p.get("io")), "nome": t(p.get("nome")), "avatar": t(p.get("avatar"), 300),
                          "parla": bool(p.get("parla")), "muto": bool(p.get("muto")), "sordo": bool(p.get("sordo"))}
        return {"canale": {"id": t(c.get("id")), "nome": t(c.get("nome")), "luogo": t(c.get("luogo")), "da": int(c.get("da") or 0)} if c else None,
                "muto": bool(d.get("muto")), "sordo": bool(d.get("sordo")), "persone": [pers(p) for p in d.get("persone") or []][:12],
                **{k: [{"id": t(x.get("id"), 200), "nome": t(x.get("nome"), 60).rstrip("_ "), "scelto": bool(x.get("scelto"))} for x in d.get(k) or []][:12]
                   for k in ("uscite", "microfoni")},
                "arrivo": [{"id": t(a.get("id")), "nome": t(a.get("nome")), "gruppo": bool(a.get("gruppo")), "avatar": t(a.get("avatar"), 300)}
                           for a in d.get("arrivo") or []][:3]}

    async def cliente(self, r, w):
        self.w = w
        try:
            while riga := await r.readline():
                try:
                    self.stato = self.leggi(riga)
                except (ValueError, AttributeError, TypeError):
                    continue
                self.cambiato()
        except (ConnectionError, ValueError):
            pass
        finally:
            if self.w is w:                      # Discord chiuso: la chiamata non c'e' piu'
                self.w, self.stato = None, dict(VUOTO)
                self.cambiato()
            w.close()

    async def ascolta(self):
        if os.name == "nt":
            # shortcut: pipe col DACL predefinito (altri utenti del PC in sola lettura); basta su un PC di una persona
            loop = asyncio.get_running_loop()
            await loop.start_serving_pipe(lambda: asyncio.StreamReaderProtocol(asyncio.StreamReader(1 << 18), self.cliente), PIPE)
            await asyncio.Event().wait()
        p = percorso()
        p.parent.mkdir(mode=0o700, exist_ok=True)
        p.parent.chmod(0o700)
        p.unlink(missing_ok=True)
        srv = await asyncio.start_unix_server(self.cliente, str(p), limit=1 << 18)
        p.chmod(0o600)
        await srv.serve_forever()

    def comando(self, cosa, id_=""):
        if cosa not in COMANDI:
            return "Azione non prevista"
        if not self.w:
            return "Discord non è collegato"
        self.w.write((json.dumps({"cosa": cosa, "id": id_}) + "\n").encode())
        return None


if __name__ == "__main__":
    s = Discord.leggi('{"canale":{"id":"1","nome":"a","da":5},"persone":[{"id":"2","nome":"b","parla":true}],"arrivo":[{"id":"9","nome":"c"}],"token":"x"}')
    assert s["canale"]["da"] == 5 and s["persone"][0]["parla"] and s["arrivo"][0]["id"] == "9" and "token" not in s
    assert Discord.leggi("{}") == VUOTO
    print("ok")
