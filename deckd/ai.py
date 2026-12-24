"""AI usage from Claude Code's and Codex's local logs: tokens per day and model, and what they would have cost at list price.
Subscriptions are not paid per request: the amount is an estimate, not a spend. Only the counters are read, never the texts."""
import json
import time
from collections import defaultdict
from pathlib import Path

DAYS = 30
# $/million tokens (Anthropic price list, November 2026): input, output, cache read.
# Cache write: 1.25x the input (5 minutes) or 2x (one hour).
PRICELIST = {"claude-fable-5-2": (8, 40, .20), "claude-fable-5-1": (10, 50, .25), "claude-fable-5": (10, 50, 1),
           "claude-opus-5-5": (4, 20, .20), "claude-opus-5": (5, 25, .5), "claude-opus-4": (5, 25, .5),
           "claude-sonnet-5-5": (2, 10, .10), "claude-sonnet-5": (2, 10, .2), "claude-sonnet-4-6": (3, 15, .3),
           "claude-haiku-5-5": (.10, .50, .01), "claude-haiku-4-5": (1, 5, .1)}


def price(model):
    """The price list entry with the longest prefix: ids may have the date at the end. None if we do not know it."""
    k = max((k for k in PRICELIST if model == k or model.startswith(k + "-")), key=len, default=None)
    return PRICELIST.get(k)


def cost(model, u):
    """Dollars at list price for a count {in, out, read, w5, w1h}; None if the model is not on the price list."""
    p = price(model)
    if not p:
        return None
    return (u["in"] * p[0] + u["out"] * p[1] + u["read"] * p[2] + u["w5"] * p[0] * 1.25 + u["w1h"] * p[0] * 2) / 1e6


EMPTY = {"in": 0, "out": 0, "read": 0, "w5": 0, "w1h": 0, "n": 0}


class Logs:
    def __init__(self, claude=Path.home() / ".claude/projects", codex=Path.home() / ".codex/sessions"):
        self.claude, self.codex = claude, codex
        self.read = {}                                  # file -> bytes already read
        self.seen = {}                                  # request -> [day, model, output]: Claude repeats the same count over several lines
        self.counts = defaultdict(lambda: dict(EMPTY))    # (day, model) -> count
        self.codex_tot = {}                              # file -> last total: Codex writes the cumulative

    def _new(self, f, search):
        """New lines of the file that contain `search`; a half-written line is read again next time."""
        try:
            since, st = self.read.get(f, 0), f.stat()
            if st.st_size < since:
                since = 0
            if st.st_size == since:
                return
            with open(f, "rb") as h:
                h.seek(since)
                for row in h:
                    if not row.endswith(b"\n"):
                        break
                    since += len(row)
                    if search in row:
                        try:
                            yield json.loads(row)
                        except ValueError:
                            pass
            self.read[f] = since
        except OSError:
            return

    def update(self):
        limit = time.time() - DAYS * 86400
        first = time.strftime("%Y-%m-%d", time.localtime(limit))
        day = lambda t: time.strftime("%Y-%m-%d", time.localtime(
            __import__("datetime").datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp())) if t else ""
        recenti = lambda d: [f for f in d.rglob("*.jsonl") if f.stat().st_mtime > limit] if d.is_dir() else []
        for f in recenti(self.claude):
            for r in self._new(f, b'"usage"'):
                m = r.get("message")
                u = m.get("usage") if isinstance(m, dict) else None
                k = (m.get("id"), r.get("requestId")) if u else None
                if not u or str(m.get("model", "")).startswith("<"):
                    continue
                if k in self.seen:                      # repeated: counts only if the output has grown meanwhile
                    v, o = self.seen[k], u.get("output_tokens") or 0
                    if o > v[2]:
                        self.counts[(v[0], v[1])]["out"] += o - v[2]
                        v[2] = o
                    continue
                g = day(r.get("timestamp"))
                self.seen[k] = [g, m.get("model") or "?", u.get("output_tokens") or 0]
                cc = u.get("cache_creation") or {}
                w1h = cc.get("ephemeral_1h_input_tokens", 0) or 0
                self._sum(g, m.get("model") or "?", u.get("input_tokens"), u.get("output_tokens"), u.get("cache_read_input_tokens"),
                            (u.get("cache_creation_input_tokens") or 0) - w1h, w1h)
        for f in recenti(self.codex):
            model = self.codex_tot.get(f, ("codex", None))[0]
            for r in self._new(f, b'"'):
                p = r.get("payload") or {}
                model = p.get("model") or model
                t = (p.get("info") or {}).get("total_token_usage") if p.get("type") == "token_count" else None
                if t:
                    before = self.codex_tot.get(f, (None, None))[1] or {}
                    d = lambda c: max(0, (t.get(c) or 0) - (before.get(c) or 0))
                    self._sum(day(r.get("timestamp")), model, d("input_tokens") - d("cached_input_tokens"), d("output_tokens"),
                                d("cached_input_tokens"), 0, 0)
                    self.codex_tot[f] = (model, t)
                else:
                    self.codex_tot[f] = (model, self.codex_tot.get(f, (None, None))[1])
        for k in [k for k in self.counts if k[0] < first]:
            del self.counts[k]
        for k in [k for k, v in self.seen.items() if v[0] < first]:
            del self.seen[k]

    def _sum(self, g, model, zoom, out, read, w5, w1h):
        c = self.counts[(g, model)]
        for k, v in (("in", zoom), ("out", out), ("read", read), ("w5", w5), ("w1h", w1h), ("n", 1)):
            c[k] += max(0, v or 0)

    def rows(self):
        """[[day, model, count]] to send to the hub."""
        return [[g, m, dict(c)] for (g, m), c in sorted(self.counts.items())]


def summary(rows):
    """From rows() of one or more PCs: today, 30 days, per model and per day. cost None = model without a price."""
    today = time.strftime("%Y-%m-%d")
    tok = lambda c: c["in"] + c["out"] + c["read"] + c["w5"] + c["w1h"]
    r = {"today": {"token": 0, "cost": 0.0}, "month": {"token": 0, "cost": 0.0}, "models": {}, "days": defaultdict(float)}
    for g, m, c in rows:
        d, t = cost(m, c), tok(c)
        for where in ("month", "today") if g == today else ("month",):
            r[where]["token"] += t
            r[where]["cost"] += d or 0
        x = r["models"].setdefault(m, {"token": 0, "output": 0, "requests": 0, "cost": 0.0 if d is not None else None})
        x["token"] += t
        x["output"] += c["out"]
        x["requests"] += c["n"]
        if d is not None:
            x["cost"] += d
            r["days"][g] += d
    r["models"] = sorted(({"name": k, **v} for k, v in r["models"].items()), key=lambda v: (-(v["cost"] or 0), -v["token"]))
    r["days"] = sorted(r["days"].items())
    return r


if __name__ == "__main__":
    import tempfile
    assert price("claude-haiku-4-5-20251001") == PRICELIST["claude-haiku-4-5"] and price("claude-opus-4-8")[0] == 5
    assert price("claude-opus-5-5") != price("claude-opus-5") and price("gpt-6-luna") is None
    assert abs(cost("claude-opus-5-5", {"in": 1e6, "out": 1e6, "read": 1e6, "w5": 1e6, "w1h": 1e6}) - (4 + 20 + .2 + 5 + 8)) < 1e-9
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.jsonl"
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        r = json.dumps({"timestamp": ts, "requestId": "r", "message": {"id": "m", "model": "claude-opus-5-5", "usage": {"input_tokens": 10, "output_tokens": 5}}})
        f.write_text(r + "\n" + r.replace('": 5}', '": 9}') + "\n" + r[:20])          # grown duplicate and half-written line
        R = Logs(Path(d), Path(d) / "no")
        R.update()
        assert R.rows()[0][2] == {"in": 10, "out": 9, "read": 0, "w5": 0, "w1h": 0, "n": 1}
        R.update()
        assert R.rows()[0][2]["n"] == 1
    R, t = Logs(), time.time()
    R.update()
    a = time.time()
    R.update()
    s = summary(R.rows())
    print("ok %.1fs, then %.2fs" % (a - t, time.time() - a), s["today"], s["month"], [(m["name"], m["requests"], m["cost"] and round(m["cost"])) for m in s["models"][:5]])
