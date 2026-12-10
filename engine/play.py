"""The play-along player's view of a song: the running order (`form`), the suggested strum, the timing map.

normalize() runs inside model.normalize_song. It validates `form`, `strum` (song and section), `timing` and
`play_tempo`, and stores on the song:

    s["occurrences"]  the form as a list of {label, section, bars (parsed), repeat, strum}
    s["form_print"]   section names printed as the chart's "Form:" line (only with "print_form": true)
    s["play"]         everything the player needs, expanded bar by bar (see player_data)

Nothing here is printed; the packets only use form_print.
"""

import re

STEP_CHARS = "DU-"
STRUM_STYLES = ("strum", "fingerpicked", "riff", "arpeggio")
FORM_CONFIDENCE = ("high", "medium", "low")
NO_CHORD = ("N.C.", "NC")
METER_RE = re.compile(r"^\[(\d{1,2})/(\d{1,2})(?:=(\d{1,2}(?:\+\d{1,2})*))?\]$")


def parse_meter(tok):
    m = METER_RE.match(tok)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), ([int(x) for x in m.group(3).split("+")] if m.group(3) else None)


def meter_key(m):
    return "%d/%d" % (m[0], m[1])


def song_meter(s):
    n, d = (int(x) for x in s["time"].split("/"))
    return (n, d, None)


def compound(m):
    return m[1] == 8 and m[0] % 3 == 0 and m[0] > 3


def quarters_per_beat(s):
    """What the song's tempo counts: quarters (x/4), dotted quarters (6/8, 9/8, 12/8), eighths (other x/8), halves."""
    m = song_meter(s)
    if compound(m):
        return 1.5
    return 4.0 / m[1]


def groups_of(m):
    """Eighth-note (or sixteenth) groups of an x/8 or x/16 bar: the written grouping, else 3s (6/8, 9/8, 12/8), else
    2s with a 3 at the end (7/8 = 2+2+3, 5/8 = 2+3)."""
    n, d, g = m
    if g:
        return g
    if n % 3 == 0:
        return [3] * (n // 3)
    if n % 2 == 0:
        return [2] * (n // 2)
    return [2] * ((n - 3) // 2) + [3]


def bar_quarters(m):
    return m[0] * 4.0 / m[1]


def clicks(m):
    """Metronome clicks of a bar: [(quarters from the downbeat, accent)], the downbeat accented."""
    n, d, _ = m
    if d <= 4:
        step = 4.0 / d
        return [[round(i * step, 4), 1 if i == 0 else 0] for i in range(n)]
    out, pos = [], 0
    for i, g in enumerate(groups_of(m)):
        out.append([round(pos * 4.0 / d, 4), 1 if i == 0 else 0])
        pos += g
    return out


def count_labels(m, unit):
    """The count under each strum step: 1 e + a 2 e + a (x/4), or each group counted from 1 (7/8 = 1 2 1 2 1 2 3)."""
    n, d, _ = m
    per = unit // d if unit >= d else 0
    if not per:
        return None
    if d <= 4:
        sub = {1: [""], 2: ["", "+"], 4: ["", "e", "+", "a"], 8: ["", "", "e", "", "+", "", "a", ""]}.get(per)
        if sub is None:
            return None
        return [(str(b + 1) if j == 0 else sub[j]) for b in range(n) for j in range(per)]
    out = []
    for g in groups_of(m):
        for k in range(g):
            out.extend([str(k + 1)] + ["+"] * (per - 1) if per > 1 else [str(k + 1)])
    return out


def steps_in(m, unit):
    """Number of strum steps in a bar of meter m at this unit (8 = eighths, 16 = sixteenths), or None."""
    x = m[0] * unit
    return x // m[1] if x % m[1] == 0 else None


def clean_pattern(p):
    return re.sub(r"[\s|]", "", p)


def check_strum(raw, where, rep, check_fields, song_m):
    """Validate a strum object; returns the normalised dict or None."""
    if not check_fields(raw, "strum", where, rep):
        return None
    st = {"style": raw.get("style", "strum"), "unit": raw.get("unit", 8), "note": raw.get("note", ""),
          "pattern": None, "patterns": {}}
    ok = True
    if st["style"] not in STRUM_STYLES:
        rep.error(where, "style must be one of %s" % ", ".join(STRUM_STYLES))
        ok = False
    if st["unit"] not in (8, 16):
        rep.error(where, "unit must be 8 (eighth-note steps) or 16 (sixteenth-note steps)")
        ok = False
    if st["style"] != "strum":
        if "pattern" in raw or "patterns" in raw:
            rep.error(where, "a '%s' part has no strum pattern; give a note saying what to play instead" % st["style"])
            ok = False
        if not st["note"]:
            rep.error(where, "a '%s' part needs a note (what to play instead of a strum)" % st["style"])
            ok = False
        return st if ok else None
    if "pattern" not in raw and not raw.get("patterns"):
        rep.error(where, "needs a pattern (D, U and - steps), e.g. \"D-DU-UDU\"")
        return None

    def one(p, m, label):
        if not isinstance(p, str):
            rep.error(where, "%s must be a string of D, U and -" % label)
            return None
        c = clean_pattern(p)
        bad = sorted(set(c) - set(STEP_CHARS))
        if bad:
            rep.error(where, "%s: only D (down), U (up) and - (no stroke) are allowed, not %s" % (label, " ".join(bad)))
            return None
        if "D" not in c and "U" not in c:
            rep.error(where, "%s has no strokes" % label)
            return None
        want = steps_in(m, st["unit"])
        if want is None:
            rep.error(where, "%s: a %s bar cannot be split into %dths" % (label, meter_key(m), st["unit"]))
            return None
        if len(c) != want:
            rep.error(where, "%s has %d steps but a %s bar has %d %s steps"
                      % (label, len(c), meter_key(m), want, "eighth-note" if st["unit"] == 8 else "sixteenth-note"))
            return None
        return c

    if "pattern" in raw:
        st["pattern"] = one(raw["pattern"], song_m, "pattern")
        ok = ok and st["pattern"] is not None
    pats = raw.get("patterns", {})
    if not isinstance(pats, dict):
        rep.error(where, "patterns must be an object {\"7/8\": \"D-D-D--\", ...}")
        return None
    for k, p in pats.items():
        mm = re.match(r"^(\d{1,2})/(\d{1,2})$", k)
        if not mm:
            rep.error(where, "patterns: key '%s' must be a time signature like \"7/8\"" % k)
            ok = False
            continue
        r = one(p, (int(mm.group(1)), int(mm.group(2)), None), "patterns[%s]" % k)
        if r is None:
            ok = False
        else:
            st["patterns"][k] = r
    return st if ok else None


def check_bar_tokens(bars, chords, sw, rep):
    """The bar-syntax checks shared by sections and form occurrences that carry their own bars."""
    ok = True
    for bi, bar in enumerate(bars):
        if bar == ["%"]:
            if bi == 0:
                rep.error(sw, "bar 1 is '%' (repeat previous bar) but there is no previous bar")
                ok = False
            continue
        for ti, tok in enumerate(bar):
            if tok.startswith("["):
                mt = parse_meter(tok)
                if mt is None:
                    rep.error(sw, "bar %d: '%s' is not a time signature; write it like [7/8] or [11/8=3+3+3+2]" % (bi + 1, tok))
                    ok = False
                elif ti != 0:
                    rep.error(sw, "bar %d: the time signature '%s' must come first in its bar" % (bi + 1, tok))
                    ok = False
                elif len(bar) == 1:
                    rep.error(sw, "bar %d: '%s' needs at least one chord after it" % (bi + 1, tok))
                    ok = False
                elif mt[2] and sum(mt[2]) != mt[0]:
                    rep.error(sw, "bar %d: grouping %s adds up to %d, not %d" % (bi + 1, "+".join(map(str, mt[2])), sum(mt[2]), mt[0]))
                    ok = False
                continue
            if tok in (".", "%") or tok in NO_CHORD:
                if tok == "%":
                    rep.error(sw, "bar %d: '%%' must be alone in its bar" % (bi + 1))
                    ok = False
                continue
            if tok not in chords:
                rep.error(sw, "bar %d uses chord symbol '%s' which is not a key in the song's \"chords\" map (%s)"
                          % (bi + 1, tok, ", ".join(chords) or "empty"))
                ok = False
    return ok


def resolve_bars(bars, start_meter):
    """Parsed bars -> [(meter, slot tokens)] with % expanded and time signatures applied."""
    out, meter, prev = [], start_meter, []
    for bar in bars:
        toks = list(bar)
        if toks == ["%"]:
            toks = list(prev)
        else:
            mt = parse_meter(toks[0]) if toks else None
            if mt:
                meter = mt
                toks = toks[1:]
            prev = toks
        out.append((meter, toks))
    return out


def normalize(s, raw, rep, check_fields, parse_bars):
    """Validate the player fields of a song (after its sections are normalised) and attach the player view."""
    where = s["where"]
    sm = song_meter(s)
    by_name = {sec["name"]: sec for sec in s["sections"]}
    ok = True

    # tempo the player runs at
    tempo = s.get("tempo") or raw.get("play_tempo")
    if raw.get("play_tempo") is not None:
        if s.get("tempo"):
            rep.error(where, "play_tempo is only for songs without a tempo (the player uses tempo)")
        if not 30 <= raw["play_tempo"] <= 300:
            rep.error(where, "play_tempo must be a bpm between 30 and 300")
            ok = False
    if not tempo:
        rep.error(where, "the play-along player needs a tempo: give \"tempo\" (printed) or \"play_tempo\" (player only)")
        ok = False

    # strum: the song's, then each section's
    song_strum = None
    if raw.get("strum") is not None:
        song_strum = check_strum(raw["strum"], where + " strum", rep, check_fields, sm)
        ok = ok and song_strum is not None
    else:
        rep.warn(where, "no strum: the player shows no strum row (give \"strum\", or a style such as fingerpicked)")
    sec_strum = {}
    for sec_raw in raw.get("sections", []):
        if isinstance(sec_raw, dict) and sec_raw.get("strum") is not None and sec_raw.get("name") in by_name:
            st = check_strum(sec_raw["strum"], "%s section '%s' strum" % (where, sec_raw["name"]), rep, check_fields, sm)
            if st is None:
                ok = False
            sec_strum[sec_raw["name"]] = st

    # form: the running order
    occs = []
    names_used = {}
    raw_form = raw.get("form")
    if raw_form is None:
        rep.warn(where, "no form: the player runs the sections once each in chart order (structure approximate)")
        raw_form = [sec["name"] for sec in s["sections"]]
        conf_default = "low"
    else:
        conf_default = "high"
    if not isinstance(raw_form, list) or not raw_form:
        rep.error(where, "form must be a non-empty list of section names or occurrence objects")
        return None
    for n, item in enumerate(raw_form):
        fw = "%s form #%d" % (where, n + 1)
        if isinstance(item, str):
            item = {"section": item}
        if not check_fields(item, "form_item", fw, rep):
            ok = False
            continue
        if "section" not in item and "bars" not in item:
            rep.error(fw, "give \"section\" (a section name), \"bars\" (an ending the chart doesn't draw), or both "
                          "(a pass of that section that plays differently on the record)")
            ok = False
            continue
        rpt = item.get("repeat")
        if rpt is not None and rpt < 1:
            rep.error(fw, "repeat must be 1 or more")
            ok = False
            continue
        if "section" in item:
            sec = by_name.get(item["section"])
            if sec is None:
                rep.error(fw, "form lists '%s' but there is no section with that name (%s)"
                          % (item["section"], ", ".join(sorted(by_name))))
                ok = False
                continue
            bars, rpt = sec["bars"], rpt or sec["repeat"]
            strum = sec_strum.get(sec["name"], song_strum)
            if "bars" in item:  # this pass of the section plays differently on the record (shorter, varied)
                bars = parse_bars(item["bars"])
                if not bars or not check_bar_tokens(bars, raw["chords"], fw, rep):
                    if not bars:
                        rep.error(fw, "has no bars")
                    ok = False
                    continue
                rpt = item.get("repeat") or 1
        else:
            if "label" not in item:
                rep.error(fw, "an occurrence with its own bars needs a label")
                ok = False
                continue
            bars = parse_bars(item["bars"])
            if not bars or not check_bar_tokens(bars, raw["chords"], fw, rep):
                if not bars:
                    rep.error(fw, "has no bars")
                ok = False
                continue
            rpt = rpt or 1
            strum = song_strum
        if item.get("strum") is not None:
            strum = check_strum(item["strum"], fw + " strum", rep, check_fields, sm)
            ok = ok and strum is not None
        occs.append({"label": item.get("label"), "section": item.get("section"), "bars": bars, "repeat": rpt,
                     "strum": strum})
        if item.get("section") and not item.get("label"):
            names_used[item["section"]] = names_used.get(item["section"], 0) + 1
    seen = {}
    for o in occs:  # default labels: the section name, numbered when it occurs more than once
        if o["label"] is None:
            if names_used.get(o["section"], 0) > 1:
                seen[o["section"]] = seen.get(o["section"], 0) + 1
                o["label"] = "%s %d" % (o["section"], seen[o["section"]])
            else:
                o["label"] = o["section"]
    conf = raw.get("form_confidence", conf_default)
    if conf not in FORM_CONFIDENCE:
        rep.error(where, "form_confidence must be one of %s" % ", ".join(FORM_CONFIDENCE))
        ok = False
    s["form_confidence"] = conf
    s["form_note"] = raw.get("form_note", "")
    if conf != "high" and not s["form_note"]:
        rep.warn(where, "form_confidence is %s: add a form_note saying what is approximate" % conf)
    s["occurrences"] = occs
    s["form_print"] = [o["section"] for o in occs if o["section"]] if raw.get("print_form") else []
    s["strum"] = song_strum
    s["recording"] = check_recording(raw.get("recording"), where, rep, check_fields)
    if not ok:
        return None

    s["play"] = expand(s, occs, tempo)
    nbars = len(s["play"]["bars"])

    # timing map
    tm = raw.get("timing")
    if tm is not None:
        tw = where + " timing"
        if not check_fields(tm, "timing", tw, rep):
            return None
        anchors = tm["anchors"]
        good = isinstance(anchors, list) and len(anchors) >= 1
        prev = None
        for a in anchors if good else []:
            if (not isinstance(a, list) or len(a) != 2 or not isinstance(a[0], int) or isinstance(a[0], bool)
                    or not isinstance(a[1], (int, float)) or isinstance(a[1], bool)):
                rep.error(tw, "each anchor is [bar, seconds], e.g. [1, 12.35]; got %r" % (a,))
                good = False
                break
            if not 1 <= a[0] <= nbars + 1:
                rep.error(tw, "anchor bar %d is outside the form (bars 1-%d, or %d for the end)" % (a[0], nbars, nbars + 1))
                good = False
            if a[1] < 0:
                rep.error(tw, "anchor time %s is negative" % a[1])
                good = False
            if prev and (a[0] <= prev[0] or a[1] <= prev[1]):
                rep.error(tw, "anchors must rise in both bar and time (%r after %r)" % (a, prev))
                good = False
            prev = a
        if not anchors:
            rep.error(tw, "needs at least one anchor [bar, seconds]")
        t_tempo = tm.get("tempo")
        if t_tempo is not None and (not isinstance(t_tempo, (int, float)) or not 20 <= t_tempo <= 400):
            rep.error(tw, "tempo must be a bpm between 20 and 400")
            good = False
        if not good:
            return None
        s["play"]["timing"] = {"anchors": anchors, "tempo": t_tempo, "recording": tm.get("recording", "")}
    return s


AUDIO_FILE_RE = re.compile(r"^[^/\\:*?\"<>|]+\.(mp3|m4a|aac|mp4|wav|aiff?|flac|ogg|oga|opus|webm)$", re.I)


def check_recording(rec, where, rep, check_fields):
    """`recording`: the recording the player is expected to have — facts only, and the file name to look for in the
    recordings folder (data/site.json). Returns the normalised dict or None."""
    if rec is None:
        return None
    rw = where + " recording"
    if not check_fields(rec, "recording", rw, rep):
        return None
    ok = True
    d = rec["duration"]
    if not isinstance(d, (int, float)) or isinstance(d, bool) or not 10 <= d <= 3600:
        rep.error(rw, "duration must be the length in seconds (10-3600), e.g. 290.6")
        ok = False
    if not AUDIO_FILE_RE.match(rec["file"]):
        rep.error(rw, "file must be a bare audio file name (no folders), e.g. \"Radiohead - Fake Plastic Trees.mp3\"")
        ok = False
    return dict(rec) if ok else None


def expand(s, occs, tempo):
    """The whole song bar by bar, in running order, with chords, clicks and strum rows resolved."""
    sm = song_meter(s)
    strums, strum_ix = [], {}
    meters = {}
    bars, out_occs, lines = [], [], []
    prev_sym = None

    def meter_ix(m):
        k = "%d/%d%s" % (m[0], m[1], ("=" + "+".join(map(str, m[2]))) if m[2] else "")
        if k not in meters:
            meters[k] = {"key": k, "sig": meter_key(m), "q": bar_quarters(m), "clicks": clicks(m)}
        return k

    def strum_row(st, m):
        if st is None:
            return None
        if st["style"] != "strum":
            key = ("style", st["style"], st["note"])
            row = {"style": st["style"], "note": st["note"]}
        else:
            mk = meter_key(m)
            pat = st["patterns"].get(mk) or (st["pattern"] if (m[0], m[1]) == (sm[0], sm[1]) else None)
            auto = pat is None
            n = steps_in(m, st["unit"])
            if auto:  # a meter the strum doesn't cover: one down-stroke per click
                if n is None:
                    return None
                pat = "".join("D" if any(abs(c[0] - i * 4.0 / st["unit"]) < 1e-6 for c in clicks(m)) else "-"
                              for i in range(n))
            key = ("strum", pat, st["unit"], mk, m[2] and tuple(m[2]), st["note"])
            row = {"style": "strum", "steps": pat, "unit": st["unit"], "counts": count_labels(m, st["unit"]),
                   "auto": auto, "note": st["note"]}
        if key not in strum_ix:
            strum_ix[key] = len(strums)
            strums.append(row)
        return strum_ix[key]

    for oi, o in enumerate(occs):
        rb = resolve_bars(o["bars"], sm)
        per = len(rb)
        first = len(bars)
        for p in range(o["repeat"]):
            # one line of bars per 3-4 bars of a pass, balanced (9 bars -> 3 + 3 + 3)
            nl = (per + 3) // 4
            sizes = [per // nl + (1 if i < per % nl else 0) for i in range(nl)]
            pos = len(bars)
            for sz in sizes:
                lines.append([pos, pos + sz])
                pos += sz
            for bi, (m, toks) in enumerate(rb):
                events = []
                n = len(toks)
                for j, tok in enumerate(toks):
                    if tok == ".":
                        if j == 0:
                            events.append([0, prev_sym, 1])
                        continue
                    sym = None if tok in NO_CHORD else tok
                    events.append([round(j / float(n), 4), sym, 0])
                    prev_sym = sym
                if not events:
                    events.append([0, prev_sym, 1])
                bars.append({"o": oi, "i": bi, "p": p, "m": meter_ix(m), "c": events, "s": strum_row(o["strum"], m)})
        out_occs.append({"label": o["label"], "section": o["section"] or "", "first": first, "n": len(bars) - first,
                         "per": per, "passes": o["repeat"]})
    syms = sorted({e[1] for b in bars for e in b["c"] if e[1]})
    return {"tempo": tempo, "qpb": quarters_per_beat(s), "time": s["time"], "bars": bars, "occs": out_occs,
            "lines": lines, "meters": meters, "strums": strums, "symbols": syms, "timing": None}
