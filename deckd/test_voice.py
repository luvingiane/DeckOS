"""Test: a command from the box reaches the plugin; Discord closing clears the call; a second broken state does no harm."""
import asyncio
import json
import os
import tempfile

os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
import voice  # noqa: E402


async def main():
    n = []
    d = voice.Discord(lambda: n.append(1))
    t = asyncio.create_task(d.listen())
    await asyncio.sleep(0.1)
    assert oct(voice.path().stat().st_mode)[-3:] == "600" and d.command("mute") == "Discord is not connected"
    r, w = await asyncio.open_unix_connection(str(voice.path()))
    w.write(b'{"channel":{"id":"5","name":"x"},"incoming":[{"id":"9","name":"y"}]}\nbroken\n[1]\n')
    await asyncio.sleep(0.1)
    assert d.state["channel"]["id"] == "5" and len(n) == 1
    assert d.command("answer", "9") is None and json.loads(await r.readline()) == {"what": "answer", "id": "9"}
    assert d.command("delete") == "Unknown action"
    w.close()
    await asyncio.sleep(0.1)
    assert d.state == voice.EMPTY and len(n) == 2
    t.cancel()
    print("ok")

asyncio.run(main())
