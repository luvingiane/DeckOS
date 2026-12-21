"""Uso dell'IA dai registri locali di Claude Code e Codex: token per giorno e modello, e quanto sarebbero costati a listino.
Gli abbonamenti non si pagano a richiesta: l'importo e' una stima, non una spesa. Si leggono solo i contatori, mai i testi."""
import json
import time
from collections import defaultdict
from pathlib import Path

GIORNI = 30
# $/milione di token (listino Anthropic, novembre 2026): ingresso, uscita, lettura dalla cache.
# Scrittura in cache: 1,25x l'ingresso (5 minuti) o 2x (un'ora).
LISTINO = {"claude-fable-5-2": (8, 40, .20), "claude-fable-5-1": (10, 50, .25), "claude-fable-5": (10, 50, 1),
           "claude-opus-5-5": (4, 20, .20), "claude-opus-5": (5, 25, .5), "claude-opus-4": (5, 25, .5),
           "claude-sonnet-5-5": (2, 10, .10), "claude-sonnet-5": (2, 10, .2), "claude-sonnet-4-6": (3, 15, .3),
           "claude-haiku-5-5": (.10, .50, .01), "claude-haiku-4-5": (1, 5, .1)}


def prezzo(modello):
    """Il listino col prefisso piu' lungo: gli id possono avere la data in coda. None se non lo conosciamo."""
    k = max((k for k in LISTINO if modello == k or modello.startswith(k + "-")), key=len, default=None)
    return LISTINO.get(k)


def costo(modello, u):
    """Dollari a listino per un conteggio {in, out, letti, w5, w1h}; None se il modello non e' a listino."""
    p = prezzo(modello)
    if not p:
        return None
    return (u["in"] * p[0] + u["out"] * p[1] + u["letti"] * p[2] + u["w5"] * p[0] * 1.25 + u["w1h"] * p[0] * 2) / 1e6


VUOTO = {"in": 0, "out": 0, "letti": 0, "w5": 0, "w1h": 0, "n": 0}


class Registri:
    def __init__(self, claude=Path.home() / ".claude/projects", codex=Path.home() / ".codex/sessions"):
        self.claude, self.codex = claude, codex
        self.letti = {}                                  # file -> byte gia' letti
        self.visti = {}                                  # richiesta -> [giorno, modello, uscita]: Claude ripete lo stesso conteggio su piu' righe
        self.conti = defaultdict(lambda: dict(VUOTO))    # (giorno, modello) -> conteggio
        self.codex_tot = {}                              # file -> ultimo totale: Codex scrive il cumulativo

    def _nuove(self, f, cerca):
        """Righe nuove del file che contengono `cerca`; la riga lasciata a meta' si rilegge la prossima volta."""
        try:
            da, st = self.letti.get(f, 0), f.stat()
            if st.st_size < da:
                da = 0
            if st.st_size == da:
                return
            with open(f, "rb") as h:
                h.seek(da)
                for riga in h:
                    if not riga.endswith(b"\n"):
                        break
                    da += len(riga)
                    if cerca in riga:
                        try:
                            yield json.loads(riga)
                        except ValueError:
                            pass
            self.letti[f] = da
        except OSError:
            return

    def aggiorna(self):
        limite = time.time() - GIORNI * 86400
        primo = time.strftime("%Y-%m-%d", time.localtime(limite))
        giorno = lambda t: time.strftime("%Y-%m-%d", time.localtime(
            __import__("datetime").datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp())) if t else ""
        recenti = lambda d: [f for f in d.rglob("*.jsonl") if f.stat().st_mtime > limite] if d.is_dir() else []
        for f in recenti(self.claude):
            for r in self._nuove(f, b'"usage"'):
                m = r.get("message")
                u = m.get("usage") if isinstance(m, dict) else None
                k = (m.get("id"), r.get("requestId")) if u else None
                if not u or str(m.get("model", "")).startswith("<"):
                    continue
                if k in self.visti:                      # ripetuta: conta solo se l'uscita nel frattempo e' cresciuta
                    v, o = self.visti[k], u.get("output_tokens") or 0
                    if o > v[2]:
                        self.conti[(v[0], v[1])]["out"] += o - v[2]
                        v[2] = o
                    continue
                g = giorno(r.get("timestamp"))
                self.visti[k] = [g, m.get("model") or "?", u.get("output_tokens") or 0]
                cc = u.get("cache_creation") or {}
                w1h = cc.get("ephemeral_1h_input_tokens", 0) or 0
                self._somma(g, m.get("model") or "?", u.get("input_tokens"), u.get("output_tokens"), u.get("cache_read_input_tokens"),
                            (u.get("cache_creation_input_tokens") or 0) - w1h, w1h)
        for f in recenti(self.codex):
            modello = self.codex_tot.get(f, ("codex", None))[0]
            for r in self._nuove(f, b'"'):
                p = r.get("payload") or {}
                modello = p.get("model") or modello
                t = (p.get("info") or {}).get("total_token_usage") if p.get("type") == "token_count" else None
                if t:
                    prima = self.codex_tot.get(f, (None, None))[1] or {}
                    d = lambda c: max(0, (t.get(c) or 0) - (prima.get(c) or 0))
                    self._somma(giorno(r.get("timestamp")), modello, d("input_tokens") - d("cached_input_tokens"), d("output_tokens"),
                                d("cached_input_tokens"), 0, 0)
                    self.codex_tot[f] = (modello, t)
                else:
                    self.codex_tot[f] = (modello, self.codex_tot.get(f, (None, None))[1])
        for k in [k for k in self.conti if k[0] < primo]:
            del self.conti[k]
        for k in [k for k, v in self.visti.items() if v[0] < primo]:
            del self.visti[k]

    def _somma(self, g, modello, ingr, usc, letti, w5, w1h):
        c = self.conti[(g, modello)]
        for k, v in (("in", ingr), ("out", usc), ("letti", letti), ("w5", w5), ("w1h", w1h), ("n", 1)):
            c[k] += max(0, v or 0)

    def righe(self):
        """[[giorno, modello, conteggio]] da mandare all'hub."""
        return [[g, m, dict(c)] for (g, m), c in sorted(self.conti.items())]


def riassunto(righe):
    """Da righe() di uno o piu' PC: oggi, 30 giorni, per modello e per giorno. costo None = modello senza listino."""
    oggi = time.strftime("%Y-%m-%d")
    tok = lambda c: c["in"] + c["out"] + c["letti"] + c["w5"] + c["w1h"]
    r = {"oggi": {"token": 0, "costo": 0.0}, "mese": {"token": 0, "costo": 0.0}, "modelli": {}, "giorni": defaultdict(float)}
    for g, m, c in righe:
        d, t = costo(m, c), tok(c)
        for dove in ("mese", "oggi") if g == oggi else ("mese",):
            r[dove]["token"] += t
            r[dove]["costo"] += d or 0
        x = r["modelli"].setdefault(m, {"token": 0, "uscita": 0, "richieste": 0, "costo": 0.0 if d is not None else None})
        x["token"] += t
        x["uscita"] += c["out"]
        x["richieste"] += c["n"]
        if d is not None:
            x["costo"] += d
            r["giorni"][g] += d
    r["modelli"] = sorted(({"nome": k, **v} for k, v in r["modelli"].items()), key=lambda v: (-(v["costo"] or 0), -v["token"]))
    r["giorni"] = sorted(r["giorni"].items())
    return r


if __name__ == "__main__":
    import tempfile
    assert prezzo("claude-haiku-4-5-20251001") == LISTINO["claude-haiku-4-5"] and prezzo("claude-opus-4-8")[0] == 5
    assert prezzo("claude-opus-5-5") != prezzo("claude-opus-5") and prezzo("gpt-6-luna") is None
    assert abs(costo("claude-opus-5-5", {"in": 1e6, "out": 1e6, "letti": 1e6, "w5": 1e6, "w1h": 1e6}) - (4 + 20 + .2 + 5 + 8)) < 1e-9
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.jsonl"
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        r = json.dumps({"timestamp": ts, "requestId": "r", "message": {"id": "m", "model": "claude-opus-5-5", "usage": {"input_tokens": 10, "output_tokens": 5}}})
        f.write_text(r + "\n" + r.replace('": 5}', '": 9}') + "\n" + r[:20])          # doppione cresciuto e riga a meta'
        R = Registri(Path(d), Path(d) / "no")
        R.aggiorna()
        assert R.righe()[0][2] == {"in": 10, "out": 9, "letti": 0, "w5": 0, "w1h": 0, "n": 1}
        R.aggiorna()
        assert R.righe()[0][2]["n"] == 1
    R, t = Registri(), time.time()
    R.aggiorna()
    a = time.time()
    R.aggiorna()
    s = riassunto(R.righe())
    print("ok %.1fs, poi %.2fs" % (a - t, time.time() - a), s["oggi"], s["mese"], [(m["nome"], m["richieste"], m["costo"] and round(m["costo"])) for m in s["modelli"][:5]])
