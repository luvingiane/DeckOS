"""One-time move of a configuration written before the English rename (24/12/2026): Italian keys and values -> English.
Used by deckd (config.json) and the hub (casa.json -> home.json). The old file stays next to it as .pre-en."""
import json
import os
from pathlib import Path

KEYS = {
    "altri": "others",
    "amici": "friends",
    "approvato": "approved",
    "arrivo": "incoming",
    "arte": "art",
    "artista": "artist",
    "attiva": "active",
    "avvia": "start",
    "avvisi": "alerts",
    "az": "act",
    "azione": "action",
    "box_chiave": "box_key",
    "box_ripieghi": "box_fallbacks",
    "calendari": "calendars",
    "calendari_nascosti": "calendars_hidden",
    "canale": "channel",
    "caricamento_automatico": "loading_automatic",
    "casa": "home",
    "casa_disp": "home_layout",
    "cerca": "search",
    "chiave": "key",
    "chiudi": "close",
    "colore": "color",
    "comandabile": "controllable",
    "comandi": "commands",
    "da": "since",
    "dati": "data",
    "dispositivi": "devices",
    "dock_nascoste": "dock_hidden",
    "durata": "duration",
    "eventi": "events",
    "fine": "end",
    "finestre": "windows",
    "finito": "finished",
    "fisso": "fixed",
    "fuso": "timezone",
    "gioco_amici": "game_friends",
    "gioco_logo": "game_logo",
    "gioco_logo_p": "game_logo_p",
    "gruppo": "group",
    "ia": "ai",
    "icloud_utente": "icloud_user",
    "icona": "icon",
    "immagine": "image",
    "impronta": "fingerprint",
    "indirizzi": "addresses",
    "lanciatore": "launcher",
    "lavori": "jobs",
    "letti": "read",
    "letto": "read",
    "limiti": "limits",
    "lingua": "lang",
    "luci": "lights",
    "luci_conf": "lights_conf",
    "lum_box": "box_brightness",
    "luogo": "place",
    "messaggi": "messages",
    "meteo": "weather",
    "minuti": "minutes",
    "modo_rete": "mode_network",
    "muto": "mute",
    "nome": "name",
    "nome_pc": "name_pc",
    "nomi_uscite": "names_outputs",
    "ordine": "order",
    "orologio": "clock",
    "pannello": "panel",
    "parla": "speaks",
    "pausa_s": "pause_s",
    "permessi": "permissions",
    "persone": "people",
    "porta": "port",
    "porta_box": "port_box",
    "processo": "process",
    "proxmenux_porta": "proxmenux_port",
    "scelto": "chosen",
    "schermi": "screens",
    "scorciatoia": "shortcut",
    "sfondo": "background",
    "sfondo_si": "background_si",
    "sordo": "deaf",
    "spegnimento_s": "shutdown_s",
    "sposta": "move",
    "stato": "state",
    "titolo": "title",
    "ultimi": "last",
    "ultimo": "last",
    "uscite_nascoste": "outputs_hidden",
    "utente": "user",
    "versione": "version",
    "versione_config": "version_config",
    "vetro": "glass",
    "vetro_modo": "glass_mode",
    "vivo": "alive",
}
VALUES = {
    "basso": "bottom",
    "calendario": "calendar",
    "cavo": "cable",
    "centro": "center",
    "giochi": "games",
    "ia": "ai",
    "luci": "lights",
    "messaggi": "messages",
    "opzioni": "options",
    "ovunque": "everywhere",
    "riga": "row",
    "schermi": "screens",
}
LISTS = ("home", "dock_hidden")                          # values that are page or tile keys
ENUMS = ("home_layout", "clock", "glass_mode", "mode_network")


def tile(v):
    """A Home tile or dock entry: "luci" -> "lights", "luce:x" -> "light:x", "wid:meteo-0" -> "wid:weather-0"."""
    if v.startswith("luce:"):
        return "light:" + v[5:]
    if v.startswith("wid:meteo-"):
        return "wid:weather-" + v[10:]
    if v.startswith("wid:"):
        return "wid:" + VALUES.get(v[4:], v[4:])
    return VALUES.get(v, v)


def convert(o, key=""):
    if isinstance(o, dict):
        return {KEYS.get(k, k): convert(v, KEYS.get(k, k)) for k, v in o.items()}
    if isinstance(o, list):
        return [tile(x) if key in LISTS and isinstance(x, str) else convert(x) for x in o]
    if isinstance(o, str) and key in ENUMS:
        return VALUES.get(o, o)
    return o


def file(new, old=None):
    """new: the configuration file read from now on. old: its pre-rename name, if different. Returns True if it moved."""
    new = Path(new)
    src = Path(old) if old and Path(old).exists() and not new.exists() else new
    if not src.exists():
        return False
    try:
        c = json.loads(src.read_text())
    except ValueError:
        return False
    if not isinstance(c, dict) or not (set(c) & set(KEYS)):
        return False                                     # already English
    backup = src.with_name(src.name + ".pre-en")
    if not backup.exists():
        backup.write_bytes(src.read_bytes())
        os.chmod(backup, 0o600)
    tmp = new.with_name(new.name + ".tmp")
    tmp.write_text(json.dumps(convert(c), indent=1, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    tmp.replace(new)
    return True


if __name__ == "__main__":
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "casa.json").write_text(json.dumps({"casa": ["luci", "luce:7", "wid:meteo-0", "wid:calendario", "app:zen"], "casa_disp": "riga",
                                            "dispositivi": {"ab12": {"nome": "Pi", "permessi": {"comandabile": True}}}, "wifi": [{"ssid": "Casa"}]}))
    assert file(d / "home.json", d / "casa.json") and not file(d / "home.json", d / "casa.json")
    c = json.loads((d / "home.json").read_text())
    assert c["home"] == ["lights", "light:7", "wid:weather-0", "wid:calendar", "app:zen"] and c["home_layout"] == "row", c
    assert c["devices"]["ab12"] == {"name": "Pi", "permissions": {"controllable": True}} and c["wifi"] == [{"ssid": "Casa"}], c
    assert (d / "casa.json.pre-en").exists() and oct((d / "home.json").stat().st_mode)[-3:] == "600"
    print("ok")
