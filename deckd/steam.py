"""Steam friends in game, from the Web API: it needs a personal key, which stays on the hub."""
import json
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.steampowered.com/ISteamUser/"


def _ask(method, key, **p):
    # the key travels in a header: in the address it would end up in the logs
    r = urllib.request.Request(API + method + "?" + urllib.parse.urlencode(p), headers={"x-webapi-key": key})
    with urllib.request.urlopen(r, timeout=10) as x:
        return json.loads(x.read())


# what the computers may ask the hub with its key: reads only, only these
PER_I_COMPUTER = {"ISteamUserStats/GetPlayerAchievements/v1/": ("appid", "steamid", "l")}


def per_un_computer(key, method, p):
    """A Web API read on behalf of a connected computer (the key stays on the hub)."""
    if method not in PER_I_COMPUTER:
        raise ValueError("method not allowed")
    q = {k: str(p[k])[:40] for k in PER_I_COMPUTER[method] if k in p}
    r = urllib.request.Request("https://api.steampowered.com/" + method + "?" + urllib.parse.urlencode(q), headers={"x-webapi-key": key})
    try:
        with urllib.request.urlopen(r, timeout=10) as x:
            return json.loads(x.read())
    except urllib.error.HTTPError as e:
        if e.code in (400, 403):   # game without achievements, or private profile: Steam answers like this
            return {}
        raise


def friends_in_game(key, io, ask=_ask):
    """({game id: [names]}, error)."""
    try:
        ids = [a["steamid"] for a in ask("GetFriendList/v1/", key, steamid=io, relationship="friend").get("friendslist", {}).get("friends", [])]
        r = {}
        for i in range(0, len(ids), 100):
            for p in ask("GetPlayerSummaries/v2/", key, steamids=",".join(ids[i:i + 100]))["response"]["players"]:
                if p.get("gameid"):
                    r.setdefault(str(p["gameid"]), []).append(str(p.get("personaname", ""))[:40])
        return {k: sorted(v, key=str.lower) for k, v in r.items()}, None
    except urllib.error.HTTPError as e:
        return {}, {401: "Steam rejects the key, or the friends list is private", 403: "Steam rejects the key",
                    429: "Too many requests to Steam: retrying later"}.get(e.code, f"Steam answers {e.code}")
    except (OSError, ValueError, KeyError, TypeError):
        return {}, "Steam is not responding"


def listing(names):
    """'Anna', 'Anna and Marco', 'Anna, Marco and 3 others'."""
    if len(names) < 3:
        return " and ".join(names)
    return f"{names[0]}, {names[1]} and " + (names[2] if len(names) == 3 else f"{len(names) - 2} others")


if __name__ == "__main__":
    def fake(method, key, **p):
        if method.startswith("GetFriendList"):
            return {"friendslist": {"friends": [{"steamid": str(i)} for i in range(150)]}}
        s = p["steamids"].split(",")
        assert len(s) <= 100
        return {"response": {"players": [{"personaname": f"n{i}", **({"gameid": "42"} if int(i) % 60 == 0 else {})} for i in s]}}
    assert friends_in_game("k", "1", fake) == ({"42": ["n0", "n120", "n60"]}, None)
    assert listing([]) == "" and listing(["a", "b"]) == "a and b" and listing(["a", "b", "c"]) == "a, b and c" and listing(list("abcde")) == "a, b and 3 others"
    print("ok; fake key:", friends_in_game("0" * 32, "76561197960265729"))
