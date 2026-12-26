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


# ------------------------------------------------------------------ one-finger moves (colour lines and chains)

FULL_NAME = {"1": "index finger", "2": "middle finger", "3": "ring finger", "4": "little finger", "T": "thumb"}


def _span(pos):
    """[(3, 2), (2, 2), (1, 2)] -> 'strings 3–1 at fret 2' (a barre)."""
    return "strings %d–%d at fret %d" % (pos[0][0], pos[-1][0], pos[0][1])


def _at(pos):
    if len(pos) == 1:
        return "string %d fret %d" % pos[0]
    if len({f for _, f in pos}) == 1:
        return _span(pos)
    return ", ".join("string %d fret %d" % p for p in pos)


def _finger_map_barre(ch):
    """finger -> sorted [(string, fret)], a barre finger holding its whole span (so a barre that stays is one that
    stays, whatever the other fingers do above it)."""
    fm = _finger_map(ch)
    if fm is None:
        return None
    for b in ch.get("barres", []):
        if b.get("finger") in fm:
            fm[b["finger"]] = sorted(set(fm[b["finger"]]) | {(sn, b["fret"]) for sn in range(b["lo"], b["hi"] + 1)},
                                     reverse=True)
    return fm


def move_info(a, b):
    """What changes going from chord a to chord b, finger by finger, computed from the fingerings.

    Returns {"text": "add little finger, string 2 fret 3 …", "ring": {(string, fret), …} (dots of b to ring: a
    finger that arrives or moves), "ghost": [(string, fret, finger), …] (where a finger leaves a note that stops
    sounding)}, or None when either chord has no fingering."""
    fa, fb = _finger_map_barre(a), _finger_map_barre(b)
    if fa is None or fb is None:
        return None
    bfret = {6 - i: f for i, f in enumerate(b["frets"])}
    barre_frets = {sn: bb["fret"] for bb in b.get("barres", []) for sn in range(bb["lo"], bb["hi"] + 1)}
    ring, ghost, moves, adds, lifts = set(), [], [], [], []
    arrive = {}  # string -> index into moves/adds of the phrase that puts a finger on it
    behind = {}  # that phrase -> fingers that may stay down behind it
    for f, _ in FINGERS:
        pa, pb = fa.get(f) or [], fb.get(f) or []
        if pa == pb:
            continue
        name = FULL_NAME[f]
        for p in pb:
            if p not in pa:
                ring.add(p)
        for s_, x in pa:  # a note this finger held that is no longer fretted there and stops sounding (or drops)
            if (s_, x) not in pb and (bfret.get(s_) is None or bfret[s_] < x):
                ghost.append((s_, x, f))
        if pa and not pb:
            lifts.append((f, name, pa))
            continue
        if pb and not pa:
            phrase = ("add %s, %s" % (name, _at(pb))) if len(pb) == 1 or len({x for _, x in pb}) > 1 \
                else "lay the %s flat across %s" % (name, _span(pb))
            adds.append(phrase)
        elif len(pa) == 1 and len(pb) == 1:
            (sa, xa), (sb, xb) = pa[0], pb[0]
            if sa == sb:
                phrase = "slide %s along string %d to fret %d" % (name, sb, xb)
            elif xa == xb:
                phrase = "move %s across to string %d (same fret %d)" % (name, sb, xb)
            else:
                phrase = "move %s to string %d fret %d" % (name, sb, xb)
            moves.append(phrase)
        elif len(pa) > 1 and len(pb) == 1:
            phrase = "%s comes off the barre to string %d fret %d" % (name, pb[0][0], pb[0][1])
            moves.append(phrase)
        elif len(pb) > 1 and len({x for _, x in pb}) == 1:
            phrase = "%s lies flat across %s" % (name, _span(pb))
            moves.append(phrase)
        else:
            phrase = "move %s to %s" % (name, _at(pb))
            moves.append(phrase)
        for s_, x in pb:
            if (s_, x) not in pa:
                arrive.setdefault(s_, phrase)
    lift_txt = []
    for f, name, pa in lifts:
        fates, stay = [], None
        for s_, x in pa:
            y = bfret.get(s_)
            if y is None:
                fates.append("string %d not played" % s_)
            elif y == 0:
                fates.append("string %d open" % s_)
            elif y > x and s_ in arrive:
                stay = arrive[s_]
            elif y < x and barre_frets.get(s_) == y:
                fates.append("string %d drops to the barre, fret %d" % (s_, y))
            elif y < x:
                fates.append("string %d drops to fret %d" % (s_, y))
        if stay and not fates:
            behind.setdefault(stay, []).append(name)
            continue
        lift_txt.append("lift %s" % name + ((", " + "; ".join(fates)) if fates else ""))
    parts = [ph + ((" (%s may stay)" % " and ".join(n.replace(" finger", "") for n in behind[ph])) if ph in behind else "")
             for ph in moves + adds] + lift_txt
    return {"text": "; ".join(parts) if parts else "nothing moves", "ring": ring, "ghost": ghost}


def line_walk(chs):
    """A line in playing order -> (row of unique chords, the changes that reach each new chord).

    Returns to a chord already played are not new changes: A Asus4 A Asus2 A gives the row A Asus4 Asus2 and the
    changes A→Asus4, A→Asus2."""
    row, changes = [], []
    for k, ch in enumerate(chs):
        if any(c["id"] == ch["id"] for c in row):
            continue
        if row:
            changes.append((chs[k - 1], ch))
        row.append(ch)
    return row, changes


def mark_map(info):
    """move_info -> the marks chord_svg draws: rings on arriving dots, dashed circles where a finger left."""
    if not info:
        return None
    return {"ring": {(6 - s, x) for s, x in info["ring"]}, "ghost": [(6 - s, x, f) for s, x, f in info["ghost"]]}


# ------------------------------------------------------------------ scale stages

STAGES = ("octave", "position", "both")


def route_text(sc, stage):
    """What the front says to play, matching what the back draws for this stage."""
    run = sc.get("run")
    if not run:
        return "the notes on the map"
    nums = " ".join(run["degree"][d] for d in run["octave"])
    octave = ("the dots in number order, %s, then back down to START" % nums) if run["octave_full"] else \
        ("the dots in number order from START (%s) to the top note, then back down to START" % nums)
    whole = "START up to the highest note, down to the lowest, back up to the root"
    if stage == "octave":
        return octave
    if stage == "position":
        return "the whole position, " + whole
    return "first one octave (%s), then the whole position (%s)" % (octave.replace("the dots in number order, ", ""), whole)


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
            lw = "%s line '%s'" % (w, ln["id"])
            chs = [self.proj.chords[c] for c in ln["chords"] if self.chord(c, lw)]
            row, changes = line_walk(chs)
            ln["row"] = [c["id"] for c in row]
            ln["changes"] = []
            moves = ln.get("moves")
            if moves is not None and len(moves) != len(changes):
                self.rep.error(lw, "\"moves\" has %d caption(s) but the line has %d change(s) to a new chord (%s); give "
                                   "one per change, in order" % (len(moves), len(changes), ", ".join(
                                       "%s → %s" % (cname(x), cname(y)) for x, y in changes)))
                moves = None
            for k, (x, y) in enumerate(changes):
                info = move_info(x, y)
                text = (moves[k] if moves else (info["text"] if info else "")).rstrip(".")
                ln["changes"].append({"from": x["id"], "to": y["id"], "text": "%s → %s: %s" % (cname(x), cname(y), text),
                                      "marks": mark_map(info)})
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

    def resolve_week(self, n, w, npairs=3, unit="week"):
        where = "%s %s %d" % (self.lv["where"], unit, n)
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
        if npairs is not None and len(rw["pairs"]) != npairs:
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
            marks = {}
            if rp["line"]:  # a one-finger chain (D → Dsus4 → D → Dsus2): ring the finger that moves into each chord
                for x, y in line_walk(chs)[1]:
                    info = move_info(x, y)
                    if info and len(info["ring"]) + len(info["ghost"]) <= 2:  # not for a whole new grip
                        marks[y["id"]] = mark_map(info)
            rp["groups"] = [{"label": rp["text"], "ids": _uniq(ids), "note": "", "marks": marks, "seq": list(ids)}]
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
                               "ids": _uniq(b["chords"]), "note": self.bench_anchor(b), "pool": True})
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

    def resolve_sheet(self, rw, s, minutes=SESSION_MINUTES, where=None):
        where = where or "%s week %d session %s" % (self.lv["where"], rw["n"], s["name"])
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
        if total != minutes:
            self.rep.error(where, "blocks add up to %d minutes; %s must be exactly %d (%s)"
                           % (total, "a session" if minutes == SESSION_MINUTES else "this sheet", minutes,
                              " + ".join(str(b["minutes"]) for b in blocks)))
        caps = []
        for b in blocks:
            if b["song"] and b["song"]["capo"] and (b["song"]["title"], b["song"]["capo"]) not in caps:
                caps.append((b["song"]["title"], b["song"]["capo"]))
        title = s["title"]
        return {"week": rw["n"], "session": s["name"], "title": title, "focus": self.sub(s.get("focus", ""), rw, {}, where),
                "blocks": blocks, "caps": caps, "id": "w%d-%s" % (rw["n"], s["name"]), "week_r": rw,
                "drills": set(self.defined)}

    def resolve_block(self, rw, b, where):
        ctx = {}
        pairs = []
        for k in b.get("pairs", []):
            if not (isinstance(k, int) and 1 <= k <= len(rw["pairs"])):
                self.rep.error(where, "pairs lists the week's pair numbers 1-%d; got %r" % (len(rw["pairs"]), k))
                continue
            pairs.append(rw["pairs"][k - 1])
        # "changes": transitions a block names that are not week pairs (a new grip looped with a chord the player
        # owns, a warm-up progression); printed and drawn exactly like pairs
        for n, ch in enumerate(b.get("changes", [])):
            spec = {"chords": ch} if isinstance(ch, list) else ch
            cw = "%s change %d" % (where, n + 1)
            if not isinstance(spec, dict) or not spec.get("chords") or any(k in spec for k in ("weakest", "random")):
                self.rep.error(cw, "each entry of \"changes\" is a list of chord ids or a pair object with \"chords\"")
                continue
            if check_fields(spec, "pair", cw, self.rep):
                pairs.append(self.resolve_pair(spec, cw))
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
        shapes = []
        for c in b.get("shapes", []):
            if c.startswith("@"):  # a named set of the week's chords (week "shape_sets"), e.g. "@key"
                ids = rw["raw"].get("shape_sets", {}).get(c[1:])
                if ids is None:
                    self.rep.error(where, "shapes uses '%s' but week %d has no shape_sets['%s']" % (c, rw["n"], c[1:]))
                    continue
                shapes += [i for i in ids if self.chord(i, where + " (shape_sets['%s'])" % c[1:])]
            elif self.chord(c, where):
                shapes.append(c)
        stage = b.get("scale_stage", "position")
        if stage not in STAGES:
            self.rep.error(where, "scale_stage must be one of %s" % ", ".join(STAGES))
            stage = "position"
        ctx["stage"] = stage
        find = list(b.get("find_chords", []))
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
        # chords the block's text names that are chords of its song are drawn as the song's own voicings
        if song:
            smap = {symbol_key(k): v for k, v in self.proj.songs[song["id"]]["chords"].items()}
            text = " ".join([self.sub(b["title"], rw, ctx, where)] + paras + steps).replace("**", "")
            given = {symbol_key(self.proj.chords[c]["name"]) for c in shapes}
            for sym in named_chords(text):
                cid = smap.get(symbol_key(sym))
                if cid and cid in self.proj.chords and cid not in shapes and symbol_key(sym) not in given:
                    shapes.append(cid)
        return {"minutes": b["minutes"], "title": self.sub(b["title"], rw, ctx, where), "paras": paras, "steps": steps,
                "pairs": pairs, "shapes": shapes, "lines": lines, "scale": scale, "song": song, "benchmarks": benches,
                "stage": stage, "find": find,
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
        m = re.match(r"^pair([1-9])$", key)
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
        if key == "route":
            sid = ctx.get("scale")
            return route_text(self.proj.scales[sid], ctx.get("stage", "position")) if sid else None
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


def resolve_packet(proj, pk):
    """A side packet's sheets, resolved with the level machinery: each sheet is treated as a one-sheet "week" whose
    pairs are the sheet's own (any number), and its blocks must add up to the sheet's own `minutes`. The result
    has the shape of a level's sheets (week = sheet number, session = ""), so the session-sheet renderer, the
    chord-on-back check and the one-page fitting all apply unchanged."""
    r = Resolver(proj, pk)
    r.check_static()
    out = []
    for n, spec in enumerate(pk["sheet_specs"]):
        w = {"pairs": spec["pairs"], "scale": spec.get("scale"), "songs": [], "vars": spec["vars"],
             "key_chords": "", "shape_sets": spec["shape_sets"], "theme": spec.get("focus", "")}
        rw = r.resolve_week(n + 1, w, npairs=None, unit="sheet")
        s = {"name": "", "title": spec["title"], "focus": spec.get("focus", ""), "blocks": spec["blocks"]}
        sh = r.resolve_sheet(rw, s, minutes=spec["minutes"], where="%s sheet %d" % (pk["where"], n + 1))
        sh["id"] = "sheet-%d" % (n + 1)
        sh["minutes"] = spec["minutes"]
        out.append(sh)
    pk["weeks_resolved"] = []
    pk["sheets"] = out


# ------------------------------------------------------------------ the back of each sheet

def back_items(proj, lv, sheet):
    """What the back of a sheet shows, in order. Every chord the front names is here: the transitions (pairs and
    benchmark pairs), the other shapes the blocks name, each colour line as its own row, then the scales (with the
    stage the front asks for), the song sections worked today and any answers. Nothing is dropped for space; the
    layout (pages.py) gets denser instead."""
    items = []
    shown = set()

    def chord_ok(c):
        return c in proj.chords

    # 1. the transitions, grouped by pair, in the order the sheet uses them
    groups = []

    def add(g):
        g = {"label": g["label"], "ids": [i for i in g["ids"] if chord_ok(i)], "note": g.get("note", ""),
             "marks": g.get("marks") or {}, "seq": g.get("seq") or [], "pool": g.get("pool", False)}
        if g["ids"] and all((x["label"], x["ids"]) != (g["label"], g["ids"]) for x in groups):
            groups.append(g)
    for b in sheet["blocks"]:
        for p in b["pairs"]:
            for g in p["groups"]:
                if g.get("pool") and "anchor" not in sheet.get("drills", ()):
                    g = dict(g, note="")  # what stays and moves matters where the sheet runs the anchor hunt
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
        items.append({"kind": "changes", "groups": groups})
        for g in groups:
            shown.update(g["ids"])
    # 2. each colour line as a row of its chords in playing order, the moving finger ringed, a caption per change
    lines = []
    for b in sheet["blocks"]:
        for ln in b["lines"]:
            if ln["id"] not in [x["id"] for x in lines] and ln.get("row"):
                lines.append(ln)
    for g in groups:  # a pair that is exactly a colour line is drawn once, as that line (with its captions)
        ln = next((x for x in lines if x["row"] == g["ids"]), None)
        if ln and len(g["seq"]) > 2:
            g["line"] = ln
            lines.remove(ln)
    line_ids = {i for ln in lines for i in ln["row"]}
    # 3. other shapes named on the front (primer grips, the key's chords, a song's chords …), each drawn once
    extra = []
    for b in sheet["blocks"]:
        ids = [i for i in _uniq(b["shapes"]) if chord_ok(i) and i not in shown and i not in line_ids]
        also = [i for i in _uniq(b["shapes"]) if chord_ok(i) and (i in shown or i in line_ids)]
        if ids:
            extra.append({"label": b["title"], "ids": ids, "note": "", "also": also})
            shown.update(ids)
    small = [g for g in extra if len(g["ids"]) <= 3]
    if len(small) > 1:  # a few chords from several blocks: one group, so they pack tightly
        merged = {"label": "Also named on the front", "ids": [i for g in small for i in g["ids"]], "note": "", "merged": True}
        extra = [g for g in extra if len(g["ids"]) > 3]
        extra.insert(0, merged)
    if extra:
        items.append({"kind": "shapes", "groups": extra})
    if lines:
        items.append({"kind": "lines", "lines": lines})
        shown.update(line_ids)
    # 4. scales, each with the stage(s) its blocks ask for
    scales = {}
    for b in sheet["blocks"]:
        for sid, st in ([(b["scale"], b["stage"])] if b["scale"] else []) + \
                [(bm["scale"], "position") for _, bm in b["benchmarks"] if bm.get("scale")]:
            if sid and sid in proj.scales:
                scales[sid] = st if scales.get(sid, st) == st else "both"
    for sid, st in scales.items():
        items.append({"kind": "scale", "scale": sid, "stage": st})
    # 5. song sections worked today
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
                      "setup": ent["setup"]})
    answers = [b["answer"] for b in sheet["blocks"] if b["answer"]]
    if answers:
        items.append({"kind": "answer", "text": answers})
    return items


def drawn_chords(items):
    """Every chord id drawn on a back."""
    out = set()
    for it in items:
        if it["kind"] in ("changes", "shapes"):
            for g in it["groups"]:
                out.update(g["ids"])
        elif it["kind"] == "lines":
            for ln in it["lines"]:
                out.update(ln["row"])
    return out


# ------------------------------------------------------------------ chord names printed on a front

_ACC = r"(?:♯|♭|#)"
CHORD_TOKEN = re.compile(
    r"(?<![\w♯♭#/\-–'’])([A-G]" + _ACC + r"?)((?:maj|m|dim|aug|sus|add|°|ø)?\d{0,2}"
    r"(?:(?:sus|add|maj|♭|♯|#|b)\d{1,2}|\((?:add|maj|♭|♯|#|b)?\d{1,2}\))*(?:/[A-G]" + _ACC + r"?)?)(?![\w♯♭#\-–'’])")
_ROMAN = re.compile(r"^\s*=\s*[♭♯]?(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(?![a-z])")
_JOIN = re.compile(r"^(?:\s*(?:[,·→↔|/]|and|or|then)\s*|\s+)$")
_PAREN = re.compile(r"^\s*\([^)]*\)")


def named_chords(text):
    """Chord symbols printed in a piece of front text (plain text, ♯/♭ as printed).

    A token with a quality, extension or bass (Am, G7, Dsus2, D/F♯, Bm7(add11)) is always a chord. A bare letter
    (C, F♯) is a chord only in chord context: in a run of symbols (joined by spaces, commas, ·, →, ↔, |, "and",
    "then") that contains a chord, or followed (perhaps after a bracket) by "= <roman numeral>". So "C Am F G",
    "F C G D = ♭III ♭VII IV I" and "A (E-shape, fret 5) = I" are chords; "the key of C", "Section A", "C–E, D–F"
    and the note list "F B♭ D A♭" are not. Shape labels like "(E3)" are not chords."""
    ms = [m for m in CHORD_TOKEN.finditer(text)
          if not (re.fullmatch(r"[AE]\d{1,2}", m.group(0)) and text[max(0, m.start() - 1):m.start()] == "("
                  and text[m.end():m.end() + 1] == ")")
          and not re.fullmatch(r"[A-G]" + _ACC + r"?(?:1|2|3|4|8|10|12)", m.group(0))]
    runs, cur = [], []
    for m in ms:
        if cur and _JOIN.match(text[cur[-1].end():m.start()]):
            cur.append(m)
        else:
            if cur:
                runs.append(cur)
            cur = [m]
    if cur:
        runs.append(cur)
    out = []
    for run in runs:
        chordy = any(m.group(2) for m in run) or bool(_ROMAN.match(_PAREN.sub("", text[run[-1].end():])))
        for m in run:
            if m.group(2) or chordy or _ROMAN.match(_PAREN.sub("", text[m.end():])):
                out.append(m.group(0))
    return out


def symbol_key(sym):
    """'B♭m7(add11)' and 'Bbm7(add11)' -> one comparable key."""
    k = sym.replace("♯", "#").replace("♭", "b").replace(" ", "")
    return k.replace("ø7", "m7b5").replace("ø", "m7b5").replace("°", "dim")
