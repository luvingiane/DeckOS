"""Prova: un comando dal box arriva al plugin; Discord che si chiude azzera la chiamata; un secondo stato rotto non fa danni."""
import asyncio
import json
import os
import tempfile

os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
import voce  # noqa: E402


async def main():
    n = []
    d = voce.Discord(lambda: n.append(1))
    t = asyncio.create_task(d.ascolta())
    await asyncio.sleep(0.1)
    assert oct(voce.percorso().stat().st_mode)[-3:] == "600" and d.comando("muto") == "Discord non è collegato"
    r, w = await asyncio.open_unix_connection(str(voce.percorso()))
    w.write(b'{"canale":{"id":"5","nome":"x"},"arrivo":[{"id":"9","nome":"y"}]}\nrotto\n[1]\n')
    await asyncio.sleep(0.1)
    assert d.stato["canale"]["id"] == "5" and len(n) == 1
    assert d.comando("rispondi", "9") is None and json.loads(await r.readline()) == {"cosa": "rispondi", "id": "9"}
    assert d.comando("cancella") == "Azione non prevista"
    w.close()
    await asyncio.sleep(0.1)
    assert d.stato == voce.VUOTO and len(n) == 2
    t.cancel()
    print("ok")

asyncio.run(main())
