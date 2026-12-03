"""Expand a level's four session templates and its four-week plan into the
sixteen session sheets of the printed packet (weeks 1-4 x sessions A-D).

A sheet is fully resolved: every "this week's ..." in a template becomes the
literal chords, scale, song section and tempo of that week, so a player holding
one sheet never needs another page. Everything a sheet names is validated here
(chord, scale and song ids, song sections, loop bars, drill ids, placeholders),
and each resolved sheet must still total exactly 45 minutes.

Templates (AUTHORING.md section 6):

* text may use placeholders: {week}, {session}, {pair1} {pair2} {pair3} (bold transition
  names), {pair} {anchor} {how} {where} {loop} (the block's first pair),
  {scale}, {key_chords}, {song} {sections} {tempo} {bpm} {slow} {capo} (the
  block's song), {song1} {song1.tempo} ... (the week's songs by position),
  {v:name} (the week's free-text vars);
* `steps` items are text, {"text": ..., "if": cond, "weeks": [..]} or
  {"drill": id, "if": cond, "weeks": [..]} (the drill's short `step` inline);
* `weeks` overrides any block field for some weeks: {"4": {...}, "2-3": {...}}.
"""

import re

from . import theory as T
from .model import SESSION_MINUTES, check_fields, parse_bars, is_slot_special, week_keys, _metronome

FINGERS = [("1", "index"), ("2", "middle"), ("3", "ring"), ("4", "little finger"), ("T", "thumb")]
FINGER_NAME = dict(FINGERS)
CONDITIONS = ("thumb", "no_thumb", "line", "two", "pair_song", "not_pair_song", "record", "no_record")
PH_RE = re.compile(r"\{([A-Za-z0-9_:.\-]+)\}")


def cname(ch):
    return T.pretty_symbol(ch["name"])


def frets_text(ch):
    fr = ch["frets"]
    if all(f is None or f < 10 for f in fr):
        return "".join("x" if f is None else str(f) for f in fr)
    return "-".join("x" if f is None else str(f) for f in fr)


# ------------------------------------------------------------------ anchors (what stays, slides, jumps)

def _finger_map(ch):
    out = {}
    if not ch.get("fingers"):
        return None
    for i, (f, fg) in enumerate(zip(ch["frets"], ch["fingers"])):
        if f and fg:
            out.setdefault(fg, []).append((6 - i, f))
    return {k: sorted(v, reverse=True) for k, v in out.items()}


def _where(pos):
    if len(pos) == 1:
        return "string %d fret %d" % pos[0]
    frets = {f for _, f in pos}
    if len(frets) == 1:
        return "a barre across strings %d–%d at fret %d" % (pos[0][0], pos[-1][0], pos[0][1])
    return ", ".join("string %d fret %d" % p for p in pos)


def _and(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def anchor_auto(a, b, short=False):
    """One sentence: which fingers stay, slide along a string, move or lift going from chord a to chord b.
    short: only what stays or slides (for chains of three or more chords)."""
    fa, fb = _finger_map(a), _finger_map(b)
    if fa is None or fb is None:
        return ""
    stays, moves, offon = [], [], []
    for f, name in FINGERS:
        pa, pb = fa.get(f), fb.get(f)
        if not pa and not pb:
            continue
        if pa and not pb:
            offon.append("%s lifts" % name)
        elif pb and not pa:
            offon.append("%s goes on %s" % (name, _where(pb)))
        elif pa == pb:
            stays.append((name, pa))
        elif len(pa) > 1 or len(pb) > 1:
            fra, frb = {x for _, x in pa}, {x for _, x in pb}
            if fra == frb and len(fra) == 1:
                stays.append((name, pb))
            else:
                moves.append("%s moves to %s" % (name, _where(pb)))
        else:
            (sa, xa), (sb, xb) = pa[0], pb[0]
            if sa == sb:
                moves.append("%s slides along string %d, fret %d → %d" % (name, sa, xa, xb))
            elif xa == xb:
                moves.append("%s crosses from string %d to string %d (fret %d)" % (name, sa, sb, xb))
            else:
                moves.append("%s jumps from string %d fret %d to string %d fret %d" % (name, sa, xa, sb, xb))
    parts = []
    if stays:
        names = _and([n for n, _ in stays])
        parts.append("%s stay%s (%s)" % (names, "s" if len(stays) == 1 else "", "; ".join(_where(p) for _, p in stays)))
    else:
        parts.append("no finger stays")
    if short:
        parts += [m for m in moves if "slides" in m]
    else:
        parts += moves + offon
    s = "; ".join(parts)
    return s[0].upper() + s[1:] + "."


# ------------------------------------------------------------------ helpers

def song_tempo_text(song, ws):
    """'52 bpm (70% of the record's 74)' / 'with the record (≈129 bpm)' / both."""
    rec = song.get("tempo")
    bits = []
    if ws and ws.get("tempo"):
        t = ws["tempo"]
        if rec:
            bits.append("%d bpm (%d%% of the record's %d)" % (t, int(round(100.0 * t / rec)), rec))
        else:
            bits.append("%d bpm" % t)
    if ws and ws.get("record"):
        bits.append(("then with the record" if bits else "with the record") + ((" (≈%d bpm)" % rec) if rec else ""))
    return ", ".join(bits)


def capo_text(song):
    out = []
    if song.get("capo"):
        out.append("Capo %d" % song["capo"])
    if song.get("detune"):
        out.append("tune down %s" % {1: "a half step", 2: "a whole step"}.get(song["detune"], "%d half steps" % song["detune"]))
    if song["tuning"] != T.STANDARD_TUNING:
        out.append("%s tuning" % T.tuning_label(song["tuning"]).replace("Tuning ", "").replace("tuning ", ""))
    return ", ".join(out)


class Resolver:
    def __init__(self, proj, lv):
        self.proj, self.lv, self.rep = proj, lv, proj.rep
        self.drills = {d["id"]: d for d in lv["drills"]}
        self.lines = {ln["id"]: ln for ln in lv["lines"]}

    # ---------------------------------------------------------- level-wide checks

    def chord(self, cid, where):
        return self.proj.ref("chord", cid, where)

    def check_static(self):
        lv, w = self.lv, self.lv["where"]
        for ln in lv["lines"]:
            for c in ln["chords"]:
                self.chord(c, "%s line '%s'" % (w, ln["id"]))
        for n, b in enumerate(lv["benchmarks"]):
            for c in b["chords"]:
                self.chord(c, "%s benchmark %d" % (w, n + 1))
            if b.get("scale"):
                self.proj.ref("scale", b["scale"], "%s benchmark %d" % (w, n + 1))
        for d in lv["drills"]:
            for c in self._placeholders(d.get("step", "")):
                if c not in ("anchor", "pair", "how", "loop", "slow", "bpm", "song", "tempo", "sections"):
                    self.rep.error("%s drill '%s'" % (w, d["id"]), "step uses {%s}; a drill step may use only "
                                   "{pair} {anchor} {how} {loop} {song} {sections} {tempo} {bpm} {slow}" % c)

    @staticmethod
    def _placeholders(text):
        return PH_RE.findall(text or "")

    # ---------------------------------------------------------- weeks

    def resolve_week(self, n, w):
        where = "%s week %d" % (self.lv["where"], n)
        rw = {"n": n, "where": where, "raw": w, "theme": w.get("theme", ""), "vars": w["vars"],
              "key_chords": w.get("key_chords", ""), "scale": None, "songs": [], "pairs": []}
        if w.get("scale"):
            rw["scale"] = w["scale"] if self.proj.ref("scale", w["scale"], where) else None
        for ws in w["songs"]:
            s = self.proj.ref("song", ws["song"], where + " songs")
            if not s:
                continue
            secs = self._sections(s, ws.get("sections", []), where + " song '%s'" % ws["song"])
            rw["songs"].append({"id": s["id"], "song": s, "spec": ws, "sections": secs})
        for pn, p in enumerate(w["pairs"]):
            rw["pairs"].append(self.resolve_pair(p, "%s pair %d" % (where, pn + 1)))
        if len(rw["pairs"]) != 3:
            self.rep.error(where, "a week has exactly three pairs (pair 1 is the hard one); got %d" % len(rw["pairs"]))
        return rw

    def _sections(self, s, names, where):
        have = [sec["name"] for sec in s["sections"]]
        if names == ["all"]:
            return list(have)
        out = []
        for nm in names:
            if nm not in have:
                self.rep.error(where, "no section '%s' in '%s' (sections: %s)" % (nm, s["id"], ", ".join(have)))
            else:
                out.append(nm)
        return out

    def resolve_pair(self, p, where):
        kinds = [k for k in ("chords", "weakest", "random") if k in p]
        if len(kinds) != 1:
            self.rep.error(where, "a pair needs exactly one of \"chords\", \"weakest\" or \"random\"")
            return {"kind": "chords", "chords": [], "text": "?", "anchor": "", "how": "", "song": None,
                    "loop": None, "loop_text": "", "where": "", "groups": [], "thumb": False}
        kind = kinds[0]
        ids = [c for c in p[kind] if self.chord(c, where)]
        chs = [self.proj.chords[c] for c in ids]
        rp = {"kind": kind, "chords": ids, "how": p.get("how", ""), "where": p.get("where", ""),
              "song": None, "loop": None, "loop_text": "", "anchor": "", "groups": []}
        if kind == "chords":
            if not ids and not p.get("label"):
                self.rep.error(where, "a pair with no chords needs a \"label\"")
            join = p.get("join") or ("↔" if len(ids) == 2 else "→")
            if join not in ("↔", "→"):
                self.rep.error(where, "join must be ↔ or →")
            rp["text"] = p.get("label") or (" %s " % join).join(cname(c) for c in chs)
            rp["line"] = len(ids) > 2
            if p.get("anchor"):
                rp["anchor"] = p["anchor"]
            elif len(chs) >= 2:
                steps = []
                for a, b in zip(chs, chs[1:]):
                    if a["id"] == b["id"]:
                        continue
                    t = anchor_auto(a, b, short=len(chs) > 2)
                    if t:
                        steps.append(t if len(chs) == 2 else "%s → %s: %s" % (cname(a), cname(b), t))
                rp["anchor"] = " ".join(steps)
            rp["groups"] = [{"label": rp["text"], "ids": _uniq(ids), "note": ""}]
        elif kind == "weakest":
            rp["text"] = "your weakest pair"
            rp["anchor"] = "What stays, slides and jumps for each benchmark pair: on the back."
            rp["default"] = " ↔ ".join(cname(c) for c in chs)
            rp["line"] = False
            pool = p.get("pool", [])
            groups = []
            for k in pool:
                if not (isinstance(k, int) and 1 <= k <= len(self.lv["benchmarks"])):
                    self.rep.error(where, "pool lists benchmark numbers 1-%d; got %r" % (len(self.lv["benchmarks"]), k))
                    continue
                b = self.lv["benchmarks"][k - 1]
                if not b["chords"]:
                    self.rep.error(where, "benchmark %d has no \"chords\", so it cannot be in a weakest-pair pool" % k)
                    continue
                groups.append({"label": "Benchmark %d: %s" % (k, b.get("label") or _bench_label(self.proj, b)),
                               "ids": _uniq(b["chords"]), "note": self.bench_anchor(b)})
            rp["pool"] = pool
            rp["groups"] = groups or [{"label": "Default pair", "ids": _uniq(ids), "note": ""}]
        else:
            rp["text"] = "random pairs"
            rp["line"] = False
            rp["groups"] = [{"label": "Random-pair pool", "ids": _uniq(ids), "note": ""}]
        rp["thumb"] = any(ch.get("fingers") and "T" in ch["fingers"] for ch in chs) and kind == "chords"
        if p.get("song"):
            s = self.proj.ref("song", p["song"], where)
            if s:
                rp["song"] = s["id"]
                if p.get("loop"):
                    rp["loop"] = parse_bars(p["loop"])
                    for bar in rp["loop"]:
                        for tok in bar:
                            if not is_slot_special(tok) and tok not in s["chords"]:
                                self.rep.error(where, "loop uses '%s', which is not a chord symbol of '%s' (%s)"
                                               % (tok, s["id"], ", ".join(s["chords"])))
                    rp["loop_text"] = bars_text(rp["loop"])
        elif p.get("loop"):
            self.rep.error(where, "\"loop\" needs \"song\" (the song the bars come from)")
        return rp

    def bench_anchor(self, b):
        """The stays/slides/jumps answer for a benchmark pair: its own "anchor", the hand-written anchor of the week
        pair with the same chords, or computed."""
        if b.get("anchor"):
            return b["anchor"]
        ids = set(b["chords"])
        for w in self.lv["week_plan"]:
            for p in w["pairs"]:
                if set(p.get("chords", [])) == ids and p.get("anchor"):
                    return p["anchor"]
        chs = [self.proj.chords[c] for c in b["chords"] if c in self.proj.chords]
        if len(chs) == 2:
            return anchor_auto(chs[0], chs[1])
        return ""

    # ---------------------------------------------------------- sheets

    def resolve(self):
        self.check_static()
        weeks = [self.resolve_week(n + 1, w) for n, w in enumerate(self.lv["week_plan"])]
        self.lv["weeks_resolved"] = weeks
        sheets = []
        for rw in weeks:
            for s in self.lv["sessions"]:
                sheets.append(self.resolve_sheet(rw, s))
        return sheets

    def resolve_sheet(self, rw, s):
        where = "%s week %d session %s" % (self.lv["where"], rw["n"], s["name"])
        self.session = s["name"]
        self.defined = set()  # drills whose steps are already printed on this sheet
        blocks = []
        for bn, b in enumerate(s["blocks"]):
            eff = dict(b)
            for key, ov in b.get("weeks", {}).items():
                if rw["n"] in (week_keys(key) or []):
                    eff.update(ov)
            eff.pop("weeks", None)
            if eff.get("minutes", 0) <= 0:
                continue  # a week can drop a block by giving it 0 minutes
            blocks.append(self.resolve_block(rw, eff, "%s block #%d '%s'" % (where, bn + 1, b["title"])))
        total = sum(b["minutes"] for b in blocks)
        if total != SESSION_MINUTES:
            self.rep.error(where, "blocks add up to %d minutes; a session must be exactly %d (%s)"
                           % (total, SESSION_MINUTES, " + ".join(str(b["minutes"]) for b in blocks)))
        caps = []
        for b in blocks:
            if b["song"] and b["song"]["capo"] and (b["song"]["title"], b["song"]["capo"]) not in caps:
                caps.append((b["song"]["title"], b["song"]["capo"]))
        title = s["title"]
        return {"week": rw["n"], "session": s["name"], "title": title, "focus": self.sub(s.get("focus", ""), rw, {}, where),
                "blocks": blocks, "caps": caps, "id": "w%d-%s" % (rw["n"], s["name"]), "week_r": rw}

    def resolve_block(self, rw, b, where):
        ctx = {}
        pairs = []
        for k in b.get("pairs", []):
            if not (isinstance(k, int) and 1 <= k <= len(rw["pairs"])):
                self.rep.error(where, "pairs lists the week's pair numbers 1-3; got %r" % (k,))
                continue
            pairs.append(rw["pairs"][k - 1])
        p0 = pairs[0] if pairs else None
        song = self.block_song(rw, b, p0, where)
        # a block without pairs works on the week's pair 1 (the hard change) or the pair its song comes from
        pc = p0
        if pc is None and isinstance(b.get("song"), str) and re.match(r"^pair[123]$", b["song"]):
            pc = rw["pairs"][int(b["song"][4]) - 1]
        if pc is None and rw["pairs"]:
            pc = rw["pairs"][0]
        ctx.update(pair=pc, song=song, pairs=pairs, pair1=rw["pairs"][0] if rw["pairs"] else None)
        scale = None
        if b.get("scale"):
            sid = rw["scale"] if b["scale"] == "week" else b["scale"]
            if b["scale"] == "week" and not rw["raw"].get("scale"):
                self.rep.error(where, "scale \"week\" but week %d has no scale" % rw["n"])
            elif sid and self.proj.ref("scale", sid, where):
                scale = sid
        ctx["scale"] = scale
        shapes = [c for c in b.get("shapes", []) if self.chord(c, where)]
        lines = []
        for lid in b.get("lines", []):
            if lid in self.lines:
                lines.append(self.lines[lid])
            else:
                self.rep.error(where, "unknown line '%s' (this level's lines: %s)" % (lid, ", ".join(self.lines) or "none"))
        benches = []
        for k in b.get("benchmarks", []):
            if isinstance(k, int) and 1 <= k <= len(self.lv["benchmarks"]):
                benches.append((k, self.lv["benchmarks"][k - 1]))
            else:
                self.rep.error(where, "benchmarks lists benchmark numbers 1-%d; got %r" % (len(self.lv["benchmarks"]), k))
        if b.get("drill") and b["drill"] not in self.drills:
            self.rep.error(where, "unknown drill id '%s'" % b["drill"])
        ins = b.get("instructions", [])
        ins = [ins] if isinstance(ins, str) else list(ins)
        paras = [self.sub(x, rw, ctx, where) for x in ins]
        steps = []
        for st in b.get("steps", []):
            r = self.resolve_step(st, rw, ctx, p0, song, where)
            if r:
                steps.append(r)
        met = None
        if b.get("metronome") is not None:
            m = b["metronome"]
            if m == "song":
                if song and song["bpm"]:
                    met = {"start": song["bpm"], "target": None}
                else:
                    self.rep.error(where, "metronome \"song\" but the block's song has no tempo this week")
            else:
                met = _metronome(m, where, self.rep)
        return {"minutes": b["minutes"], "title": self.sub(b["title"], rw, ctx, where), "paras": paras, "steps": steps,
                "pairs": pairs, "shapes": shapes, "lines": lines, "scale": scale, "song": song, "benchmarks": benches,
                "metronome": met, "record": self.sub(b.get("record", ""), rw, ctx, where),
                "record_each": b.get("record_each", False),
                "target": self.sub(b.get("target", ""), rw, ctx, where),
                "writein": [self.sub(x, rw, ctx, where) for x in b.get("writein", [])],
                "answer": self.sub(b.get("answer", ""), rw, ctx, where)}

    def block_song(self, rw, b, p0, where):
        spec = b.get("song")
        if spec is None:
            return None
        sid, ws = None, None
        if isinstance(spec, int) and not isinstance(spec, bool):
            if 1 <= spec <= len(rw["songs"]):
                ws = rw["songs"][spec - 1]
                sid = ws["id"]
            else:
                self.rep.error(where, "song %d: week %d has %d songs" % (spec, rw["n"], len(rw["songs"])))
                return None
        elif isinstance(spec, str) and re.match(r"^pair[123]$", spec):
            p = rw["pairs"][int(spec[4]) - 1] if int(spec[4]) <= len(rw["pairs"]) else None
            if not p or not p["song"]:
                self.rep.error(where, "song \"%s\": week %d's pair %s names no song; override the block for that week"
                               % (spec, rw["n"], spec[4]))
                return None
            sid = p["song"]
        elif isinstance(spec, str):
            if not self.proj.ref("song", spec, where):
                return None
            sid = spec
        else:
            self.rep.error(where, "song must be a week song number (1, 2), \"pair1\" or a song id")
            return None
        if ws is None:
            ws = next((x for x in rw["songs"] if x["id"] == sid), None)
        s = self.proj.songs[sid]
        secs = ws["sections"] if ws else []
        if "sections" in b:
            secs = self._sections(s, b["sections"], where)
        show = list(secs)
        if b.get("show") == "all":
            show = [sec["name"] for sec in s["sections"]]
        elif b.get("show"):
            self.rep.error(where, "show must be \"all\" (print every section of the song on the back)")
        spec_d = ws["spec"] if ws else {}
        bpm = spec_d.get("tempo") or (s.get("tempo") if spec_d.get("record") else None)
        return {"id": sid, "title": s["title"], "sections": secs, "show": show, "tempo": song_tempo_text(s, spec_d),
                "bpm": bpm, "record": bool(spec_d.get("record")), "capo": s.get("capo") or 0,
                "setup": capo_text(s), "note": spec_d.get("note", ""), "rec_bpm": s.get("tempo")}

    def resolve_step(self, st, rw, ctx, p0, song, where):
        if isinstance(st, str):
            return self.sub(st, rw, ctx, where)
        if not check_fields(st, "step", where + " step", self.rep):
            return None
        if ("text" in st) == ("drill" in st):
            self.rep.error(where, "a step needs exactly one of \"text\" or \"drill\"")
            return None
        if st.get("weeks") and rw["n"] not in st["weeks"]:
            return None
        cond = st.get("if")
        if cond:
            if cond not in CONDITIONS:
                self.rep.error(where, "step condition '%s' unknown (known: %s)" % (cond, ", ".join(CONDITIONS)))
                return None
            if not self.test(cond, ctx.get("pairs") or [], song, ctx.get("pair1")):
                return None
        if "text" in st:
            if st.get("count"):
                self.rep.error(where, "\"count\" goes with a \"drill\" step")
            return self.sub(st["text"], rw, ctx, where)
        d = self.drills.get(st["drill"])
        if not d:
            self.rep.error(where, "unknown drill id '%s'" % st["drill"])
            return None
        head = d["title"] + ((" " + st["count"]) if st.get("count") else "")
        seen = ctx.setdefault("_defined", self.defined)
        if d["id"] in seen and "{" not in (d["step"] or ""):
            return "**%s** — as above." % head  # already spelled out earlier on this sheet
        seen.add(d["id"])
        body = d["step"] or d["instructions"]
        return "**%s:** %s" % (head, self.sub(body, rw, ctx, where))

    @staticmethod
    def test(cond, pairs, song, pair1):
        p0 = pair1  # "pair_song": the week's pair 1 (the hard change) comes from this block's song
        if cond == "thumb":
            return any(p["thumb"] for p in pairs)
        if cond == "no_thumb":
            return not any(p["thumb"] for p in pairs)
        if cond == "line":
            return any(p.get("line") for p in pairs)
        if cond == "two":
            return not any(p.get("line") for p in pairs)
        if cond == "pair_song":
            return bool(p0 and song and p0["song"] == song["id"])
        if cond == "not_pair_song":
            return not (p0 and song and p0["song"] == song["id"])
        if cond == "record":
            return bool(song and song["record"])
        if cond == "no_record":
            return not (song and song["record"])
        return False

    # ---------------------------------------------------------- placeholders

    def sub(self, text, rw, ctx, where):
        if not text:
            return text or ""

        def rep_(m):
            v = self.value(m.group(1), rw, ctx)
            if v is None:
                self.rep.error(where, "placeholder {%s} has no value in week %d" % (m.group(1), rw["n"]))
                return m.group(0)
            return v
        return PH_RE.sub(rep_, text)

    def value(self, key, rw, ctx):
        p, song = ctx.get("pair"), ctx.get("song")
        if key == "week":
            return str(rw["n"])
        if key == "session":
            return getattr(self, "session", None)
        if key.startswith("v:"):
            return rw["vars"].get(key[2:])
        m = re.match(r"^pair([123])$", key)
        if m:
            k = int(m.group(1))
            return ("**%s**" % rw["pairs"][k - 1]["text"]) if k <= len(rw["pairs"]) else None
        if key == "pair":
            return ("**%s**" % p["text"]) if p else None
        if key in ("anchor", "how", "where"):
            return (p.get(key) or None) if p else None
        if key == "loop":
            return ("⟦%s⟧" % p["loop_text"]) if p and p["loop_text"] else None
        if key == "scale":
            sid = ctx.get("scale") or rw["scale"]
            return self.proj.scales[sid]["name"] if sid else None
        if key == "key_chords":
            return rw["key_chords"] or None
        m = re.match(r"^song([12])(?:\.(\w+))?$", key)
        if m:
            k = int(m.group(1))
            if k > len(rw["songs"]):
                return None
            ws = rw["songs"][k - 1]
            s = ws["song"]
            attr = m.group(2) or "title"
            return self._song_attr(attr, {"title": s["title"], "sections": ws["sections"],
                                          "tempo": song_tempo_text(s, ws["spec"]), "bpm": ws["spec"].get("tempo"),
                                          "setup": capo_text(s)})
        if key in ("song", "sections", "tempo", "bpm", "slow", "capo"):
            if not song:
                return None
            return self._song_attr({"song": "title", "capo": "setup"}.get(key, key), song)
        return None

    @staticmethod
    def _song_attr(attr, s):
        if attr == "title":
            return s["title"]
        if attr == "sections":
            return " + ".join(s["sections"]) if s["sections"] else None
        if attr == "tempo":
            return s["tempo"] or None
        if attr == "bpm":
            return str(s["bpm"]) if s.get("bpm") else None
        if attr == "slow":
            return str(s["bpm"] - 10) if s.get("bpm") else None
        if attr == "setup":
            return s["setup"] or "no capo"
        return None


def _uniq(ids):
    out = []
    for i in ids:
        if i not in out:
            out.append(i)
    return out


def _bench_label(proj, b):
    return " ↔ ".join(cname(proj.chords[c]) for c in b["chords"] if c in proj.chords)


def bars_text(bars):
    """[['Asus4','A'],['Dmaj9/F#'],['%']] -> '| Asus4 A | Dmaj9/F♯ | % |'."""
    out, prev = [], ""
    for bar in bars:
        toks = [t for t in bar if not t.startswith("[") and t != "."]
        txt = prev if toks == ["%"] else " ".join(T.pretty_symbol(t) for t in toks)
        out.append(txt)
        prev = txt
    return "| " + " | ".join(out) + " |"


def resolve_level(proj, lv):
    lv["sheets"] = Resolver(proj, lv).resolve()


# ------------------------------------------------------------------ the back of each sheet

def back_items(proj, lv, sheet):
    """What the back of a sheet shows, in order, each with a priority (1 = never dropped) and an estimated
    printed height in inches; pages.py drops the least essential items when the estimate runs over a page."""
    items = []
    shown = set()

    def chord_ok(c):
        return c in proj.chords

    # 1. the transitions, grouped by pair, in the order the sheet uses them
    groups = []

    def add(g):
        g = {"label": g["label"], "ids": [i for i in g["ids"] if chord_ok(i)], "note": g.get("note", "")}
        if g["ids"] and all((x["label"], x["ids"]) != (g["label"], g["ids"]) for x in groups):
            groups.append(g)
    for b in sheet["blocks"]:
        for p in b["pairs"]:
            for g in p["groups"]:
                add(g)
        for k, bm in b["benchmarks"]:
            if bm["chords"]:
                add({"label": "Benchmark %d: %s" % (k, bm.get("label") or _bench_label(proj, bm)), "ids": _uniq(bm["chords"])})
    # a random-pair pool draws only the chords no other group on the sheet already shows (and none if all are shown;
    # the front lists the pool by name)
    for g in groups:
        if g["label"] == "Random-pair pool":
            others = {i for h in groups if h is not g and h["label"] != "Random-pair pool" for i in h["ids"]}
            new = [i for i in g["ids"] if i not in others]
            g["label"] = "Random-pair pool" + ((" = all above" + (" +" if new else "")) if len(new) < len(g["ids"]) else "")
            g["ids"] = new
    groups = [g for g in groups if g["ids"]]
    seen_pool = set()
    for g in groups:  # two random pairs share one pool: draw it once
        if g["label"].startswith("Random-pair pool"):
            key = tuple(g["ids"])
            g["dup"] = key in seen_pool
            seen_pool.add(key)
    groups = [g for g in groups if not g.get("dup")]
    if groups:
        items.append({"kind": "changes", "groups": groups, "prio": 1})
        for g in groups:
            shown.update(g["ids"])
    # 2. other shapes named on the front: primer / block shapes first (kept longer), then colour lines (dropped first)
    extra, lines = [], []
    for b in sheet["blocks"]:
        if b["shapes"]:
            ids = [i for i in _uniq(b["shapes"]) if chord_ok(i) and i not in shown]
            if ids:
                extra.append({"label": b["title"], "ids": ids, "note": ""})
                shown.update(ids)
    for b in sheet["blocks"]:
        for ln in b["lines"]:
            ids = _uniq([i for i in ln["chords"] if chord_ok(i)])
            new = [i for i in ids if i not in shown]
            if new:
                lines.append({"label": ln["label"] or "Line %s" % ln["id"], "ids": new, "note": ln["note"]})
                shown.update(new)
    if extra or lines:  # one flowing block; the colour-line groups at the end are the first to go when space is short
        items.append({"kind": "shapes", "groups": extra + lines, "prio": 2.5, "keep": len(extra)})
    # 3. scales
    scales = []
    for b in sheet["blocks"]:
        for sid in ([b["scale"]] if b["scale"] else []) + [bm["scale"] for _, bm in b["benchmarks"] if bm.get("scale")]:
            if sid and sid not in scales and sid in proj.scales:
                scales.append(sid)
    for sid in scales:
        items.append({"kind": "scale", "scale": sid, "prio": 2})
    # 4. song sections worked today
    songs = []
    for b in sheet["blocks"]:
        sg = b["song"]
        if sg and sg["show"]:
            ent = next((x for x in songs if x["id"] == sg["id"]), None)
            if ent is None:
                ent = {"id": sg["id"], "sections": [], "focus": [], "setup": sg["setup"]}
                songs.append(ent)
            for sec in sg["show"]:
                if sec not in ent["sections"]:
                    ent["sections"].append(sec)
            for sec in sg["sections"]:
                if sec not in ent["focus"]:
                    ent["focus"].append(sec)
    for ent in songs:
        s = proj.songs[ent["id"]]
        order = [sec["name"] for sec in s["sections"]]
        ent["sections"].sort(key=order.index)
        items.append({"kind": "song", "song": ent["id"], "sections": ent["sections"], "focus": ent["focus"],
                      "setup": ent["setup"], "prio": 2})
    answers = [b["answer"] for b in sheet["blocks"] if b["answer"]]
    if answers:
        items.append({"kind": "answer", "text": answers, "prio": 1})
    return items
