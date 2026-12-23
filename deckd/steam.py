"""Amici di Steam in gioco, dalla Web API: serve una chiave personale, che resta sull'hub."""
import json
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.steampowered.com/ISteamUser/"


def _chiedi(metodo, chiave, **p):
    # la chiave viaggia in un'intestazione: nell'indirizzo finirebbe nei registri
    r = urllib.request.Request(API + metodo + "?" + urllib.parse.urlencode(p), headers={"x-webapi-key": chiave})
    with urllib.request.urlopen(r, timeout=10) as x:
        return json.loads(x.read())


# quello che i computer possono chiedere all'hub con la sua chiave: solo letture, solo queste
PER_I_COMPUTER = {"ISteamUserStats/GetPlayerAchievements/v1/": ("appid", "steamid", "l")}


def per_un_computer(chiave, metodo, p):
    """Una lettura della Web API per conto di un computer collegato (la chiave resta sull'hub)."""
    if metodo not in PER_I_COMPUTER:
        raise ValueError("metodo non permesso")
    q = {k: str(p[k])[:40] for k in PER_I_COMPUTER[metodo] if k in p}
    r = urllib.request.Request("https://api.steampowered.com/" + metodo + "?" + urllib.parse.urlencode(q), headers={"x-webapi-key": chiave})
    try:
        with urllib.request.urlopen(r, timeout=10) as x:
            return json.loads(x.read())
    except urllib.error.HTTPError as e:
        if e.code in (400, 403):   # gioco senza obiettivi, o profilo privato: Steam risponde cosi'
            return {}
        raise


def amici_in_gioco(chiave, io, chiedi=_chiedi):
    """({id gioco: [nomi]}, errore)."""
    try:
        ids = [a["steamid"] for a in chiedi("GetFriendList/v1/", chiave, steamid=io, relationship="friend").get("friendslist", {}).get("friends", [])]
        r = {}
        for i in range(0, len(ids), 100):
            for p in chiedi("GetPlayerSummaries/v2/", chiave, steamids=",".join(ids[i:i + 100]))["response"]["players"]:
                if p.get("gameid"):
                    r.setdefault(str(p["gameid"]), []).append(str(p.get("personaname", ""))[:40])
        return {k: sorted(v, key=str.lower) for k, v in r.items()}, None
    except urllib.error.HTTPError as e:
        return {}, {401: "Steam non accetta la chiave, o la lista amici è privata", 403: "Steam non accetta la chiave",
                    429: "Troppe richieste a Steam: riprovo più tardi"}.get(e.code, f"Steam risponde {e.code}")
    except (OSError, ValueError, KeyError, TypeError):
        return {}, "Steam non risponde"


def elenco(nomi):
    """'Anna', 'Anna e Marco', 'Anna, Marco e altri 3'."""
    if len(nomi) < 3:
        return " e ".join(nomi)
    return f"{nomi[0]}, {nomi[1]} e " + (nomi[2] if len(nomi) == 3 else f"altri {len(nomi) - 2}")


if __name__ == "__main__":
    def finto(metodo, chiave, **p):
        if metodo.startswith("GetFriendList"):
            return {"friendslist": {"friends": [{"steamid": str(i)} for i in range(150)]}}
        s = p["steamids"].split(",")
        assert len(s) <= 100
        return {"response": {"players": [{"personaname": f"n{i}", **({"gameid": "42"} if int(i) % 60 == 0 else {})} for i in s]}}
    assert amici_in_gioco("k", "1", finto) == ({"42": ["n0", "n120", "n60"]}, None)
    assert elenco([]) == "" and elenco(["a", "b"]) == "a e b" and elenco(["a", "b", "c"]) == "a, b e c" and elenco(list("abcde")) == "a, b e altri 3"
    print("ok; chiave falsa:", amici_in_gioco("0" * 32, "76561197960265729"))
