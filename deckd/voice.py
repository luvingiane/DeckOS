"""Discord calls: the CasaDeck Vencord plugin connects to deckd (a user Unix socket, a named pipe on Windows) and sends the voice state."""
import asyncio
import json
import os
import time
from pathlib import Path

EMPTY = {"channel": None, "mute": False, "deaf": False, "people": [], "incoming": [], "outputs": [], "mics": []}
COMMANDS = ("mute", "deaf", "output", "mic", "exit", "answer", "reject")


# the plugin built before the English rename (Vencord dist up to 2026-12-21) speaks Italian: deckd understands both
OLD_KEYS = {"canale": "channel", "nome": "name", "luogo": "place", "da": "since", "muto": "mute", "sordo": "deaf",
            "persone": "people", "parla": "speaks", "uscite": "outputs", "microfoni": "mics", "arrivo": "incoming",
            "gruppo": "group", "scelto": "chosen"}
OLD_COMMANDS = {"mute": "muto", "deaf": "sordo", "output": "uscita", "mic": "microfono", "exit": "esci", "answer": "rispondi", "reject": "rifiuta"}


def _english(x):
    if isinstance(x, dict):
        return {OLD_KEYS.get(k, k): _english(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_english(v) for v in x]
    return x


PIPE = r"\\.\pipe\casa-deck-discord"     # Windows: same name in discord/casaDeck.discordDesktop/native.ts


def path():
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "casa-deck" / "discord.sock"


class Discord:
    def __init__(self, changed=lambda: None):
        self.state, self.changed, self.w, self.old = dict(EMPTY), changed, None, False

    @staticmethod
    def read(row):
        """Clean state from the plugin's JSON line: only the expected fields, of the right type."""
        d = _english(json.loads(row))
        c = d.get("channel")
        t = lambda x, n=48: str(x or "")[:n]
        pers = lambda p: {"id": t(p.get("id")), "io": bool(p.get("io")), "name": t(p.get("name")), "avatar": t(p.get("avatar"), 300),
                          "speaks": bool(p.get("speaks")), "mute": bool(p.get("mute")), "deaf": bool(p.get("deaf"))}
        return {"channel": {"id": t(c.get("id")), "name": t(c.get("name")), "place": t(c.get("place")), "since": int(c.get("since") or 0)} if c else None,
                "mute": bool(d.get("mute")), "deaf": bool(d.get("deaf")), "people": [pers(p) for p in d.get("people") or []][:12],
                **{k: [{"id": t(x.get("id"), 200), "name": t(x.get("name"), 60).rstrip("_ "), "chosen": bool(x.get("chosen"))} for x in d.get(k) or []][:12]
                   for k in ("outputs", "mics")},
                "incoming": [{"id": t(a.get("id")), "name": t(a.get("name")), "group": bool(a.get("group")), "avatar": t(a.get("avatar"), 300)}
                           for a in d.get("incoming") or []][:3]}

    async def client(self, r, w):
        self.w = w
        try:
            while row := await r.readline():
                row = row.decode("utf-8", "replace")
                try:
                    if row.startswith('{"error"'):         # the plugin's own errors (index.ts update)
                        print(time.strftime("%H:%M:%S"), "discord plugin:", row[:420].strip(), flush=True)
                        continue
                    before = [x["name"] for x in self.state["incoming"]]
                    self.old = any(k in row for k in ('"canale"', '"persone"', '"arrivo"'))
                    self.state = self.read(row)
                except (ValueError, AttributeError, TypeError):
                    continue
                now = [x["name"] for x in self.state["incoming"]]
                if now != before:          # a call ringing or no longer ringing: in the log, to tell later what the box should have shown
                    print(time.strftime("%H:%M:%S"), "discord: incoming call" if now else "discord: no longer ringing", ", ".join(now), flush=True)
                self.changed()
        except (ConnectionError, ValueError):
            pass
        finally:
            if self.w is w:                      # Discord closed: the call is gone
                self.w, self.state = None, dict(EMPTY)
                self.changed()
            w.close()

    async def listen(self):
        if os.name == "nt":
            # shortcut: pipe with the default DACL (other users of the PC read-only); enough on a one-person PC
            loop = asyncio.get_running_loop()
            await loop.start_serving_pipe(lambda: asyncio.StreamReaderProtocol(asyncio.StreamReader(1 << 18), self.client), PIPE)
            await asyncio.Event().wait()
        p = path()
        p.parent.mkdir(mode=0o700, exist_ok=True)
        p.parent.chmod(0o700)
        p.unlink(missing_ok=True)
        srv = await asyncio.start_unix_server(self.client, str(p), limit=1 << 18)
        p.chmod(0o600)
        await srv.serve_forever()

    def command(self, what, id_=""):
        if what not in COMMANDS:
            return "Unknown action"
        if not self.w:
            return "Discord is not connected"
        msg = {"cosa": OLD_COMMANDS[what], "id": id_} if self.old else {"what": what, "id": id_}
        self.w.write((json.dumps(msg) + "\n").encode())
        return None


if __name__ == "__main__":
    s = Discord.read('{"channel":{"id":"1","name":"a","since":5},"people":[{"id":"2","name":"b","speaks":true}],"incoming":[{"id":"9","name":"c"}],"token":"x"}')
    assert s["channel"]["since"] == 5 and s["people"][0]["speaks"] and s["incoming"][0]["id"] == "9" and "token" not in s
    assert Discord.read("{}") == EMPTY
    s = Discord.read('{"canale":{"id":"1","nome":"a","da":5},"persone":[{"id":"2","nome":"b","parla":true}],"arrivo":[{"id":"9","nome":"c","gruppo":true}],"uscite":[{"id":"d","nome":"x","scelto":true}]}')
    assert s["channel"]["name"] == "a" and s["people"][0]["speaks"] and s["incoming"][0]["group"] and s["outputs"][0]["chosen"]
    print("ok")
