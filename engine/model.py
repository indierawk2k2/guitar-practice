"""Load, normalise and validate the JSON data files in ``data/``.

Every problem is collected into a :class:`Report` instead of raising, so one
build run shows *all* errors at once. Each message starts with the file and the
entry it concerns.
"""

import difflib
import json
import os
import re

from . import play
from . import theory as T

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SESSION_MINUTES = 45
SESSION_NAMES = ["A", "B", "C", "D"]
WEEKS_PLANNED = 4  # every level is planned as four weeks; weeks 5-6 repeat week 4


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, msg):
        self.errors.append("%s: %s" % (where, msg))

    def warn(self, where, msg):
        self.warnings.append("%s: %s" % (where, msg))


# ------------------------------------------------------------------ schema

def _t_str(v):
    return isinstance(v, str)


def _t_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _t_bool(v):
    return isinstance(v, bool)


def _t_list(v):
    return isinstance(v, list)


def _t_dict(v):
    return isinstance(v, dict)


def _t_any(v):
    return True


def _t_strlist(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _t_str_or_list(v):
    return isinstance(v, (str, list))


def _t_int_or_dict(v):
    return _t_int(v) or isinstance(v, dict)


TYPE_NAMES = {_t_str: "a string", _t_int: "a whole number", _t_bool: "true/false",
              _t_list: "a list", _t_dict: "an object {...}", _t_any: "anything",
              _t_strlist: "a list of strings", _t_str_or_list: "a string or a list",
              _t_int_or_dict: "a number or an object {...}"}

# field: (required, type)
SCHEMAS = {
    "chord": {
        "id": (True, _t_str), "name": (True, _t_str), "root": (True, _t_str),
        "quality": (False, _t_str), "formula": (False, _t_str_or_list),
        "omits": (False, _t_str_or_list), "bass": (False, _t_str),
        "frets": (True, _t_str_or_list), "fingers": (False, _t_str_or_list),
        "barre": (False, _t_any), "base_fret": (False, _t_int),
        "tuning": (False, _t_str_or_list), "tags": (False, _t_strlist),
        "group": (False, _t_str), "notes": (False, _t_str), "sample": (False, _t_bool),
    },
    "barre": {"fret": (True, _t_int), "from": (True, _t_int), "to": (True, _t_int),
              "finger": (False, _t_str_or_list)},
    "scale": {
        "id": (True, _t_str), "name": (True, _t_str), "scale": (False, _t_str),
        "root": (True, _t_str), "formula": (True, _t_str_or_list),
        "layout": (False, _t_str), "position": (False, _t_str),
        "frets": (False, _t_list), "dots": (False, _t_dict),
        "labels": (False, _t_str), "tuning": (False, _t_str_or_list),
        "fingering": (False, _t_dict),
        "description": (False, _t_str), "sample": (False, _t_bool),
    },
    "song": {
        "id": (True, _t_str), "title": (True, _t_str), "artist": (True, _t_str),
        "key": (True, _t_str), "capo": (False, _t_int), "tuning": (False, _t_str_or_list),
        "tempo": (False, _t_int), "feel": (False, _t_str), "time": (False, _t_str),
        "level": (False, _t_int), "chords": (True, _t_dict), "form": (False, _t_list),
        "sections": (True, _t_list), "why": (True, _t_str), "hard_change": (True, _t_str),
        "tips": (False, _t_strlist), "sample": (False, _t_bool),
        "role": (False, _t_str), "mix": (False, _t_bool), "confidence": (False, _t_str),
        "caveat": (False, _t_str), "theory": (False, _t_str), "steps": (False, _t_strlist),
        "sources": (False, _t_strlist), "detune": (False, _t_int), "alt_voicings": (False, _t_list),
        "order": (False, _t_int),
        # the play-along player (engine/play.py): running order, suggested strum, timing map
        "form_confidence": (False, _t_str), "form_note": (False, _t_str), "print_form": (False, _t_bool),
        "strum": (False, _t_dict), "timing": (False, _t_dict), "play_tempo": (False, _t_int),
        "recording": (False, _t_dict),
    },
    "form_item": {"section": (False, _t_str), "bars": (False, _t_str_or_list), "label": (False, _t_str),
                  "repeat": (False, _t_int), "strum": (False, _t_dict)},
    "strum": {"style": (False, _t_str), "unit": (False, _t_int), "pattern": (False, _t_str),
              "patterns": (False, _t_dict), "note": (False, _t_str)},
    "timing": {"anchors": (True, _t_list), "tempo": (False, _t_any), "recording": (False, _t_str)},
    "recording": {"artist": (True, _t_str), "title": (True, _t_str), "album": (False, _t_str),
                  "duration": (True, _t_any), "file": (True, _t_str)},
    "voicing_group": {"label": (True, _t_str), "chords": (True, _t_strlist), "note": (False, _t_str)},
    "bench": {"title": (True, _t_str), "artist": (True, _t_str), "teaches": (True, _t_str),
              "mix": (False, _t_bool), "level": (False, _t_str)},
    "section": {"name": (True, _t_str), "bars": (True, _t_str_or_list),
                "repeat": (False, _t_int), "note": (False, _t_str), "strum": (False, _t_dict)},
    "level": {
        "id": (True, _t_str), "number": (True, _t_int), "title": (True, _t_str),
        "summary": (True, _t_str), "goals": (True, _t_strlist),
        "exit_criteria": (True, _t_strlist), "drills": (False, _t_list),
        "benchmarks": (False, _t_list), "sessions": (True, _t_list),
        "chords": (False, _t_strlist), "scales": (False, _t_strlist),
        "songs": (False, _t_strlist), "weeks": (False, _t_int), "sample": (False, _t_bool),
        "status": (False, _t_str), "reading": (False, _t_list), "song_plan": (False, _t_str),
        "week_plan": (True, _t_list), "chord_groups": (False, _t_list), "lines": (False, _t_list),
        "stuck": (False, _t_str), "skip_ahead": (False, _t_str), "checkin": (False, _t_strlist),
        "flashcards": (False, _t_dict),
    },
    "flashcards": {"known": (False, _t_strlist), "extra": (False, _t_strlist)},
    "reading": {"chapter": (True, _t_str), "note": (False, _t_str)},
    # one week of the level: the literal content its four session sheets are resolved with
    "week": {"theme": (False, _t_str), "pairs": (True, _t_list), "scale": (False, _t_str),
             "key_chords": (False, _t_str), "songs": (False, _t_list), "vars": (False, _t_dict),
             "shape_sets": (False, _t_dict)},
    "pair": {"chords": (False, _t_strlist), "label": (False, _t_str), "join": (False, _t_str),
             "anchor": (False, _t_str), "how": (False, _t_str), "song": (False, _t_str),
             "loop": (False, _t_str), "where": (False, _t_str),
             "weakest": (False, _t_strlist), "pool": (False, _t_list), "random": (False, _t_strlist)},
    "week_song": {"song": (True, _t_str), "sections": (False, _t_strlist), "tempo": (False, _t_int),
                  "record": (False, _t_bool), "note": (False, _t_str)},
    "line": {"id": (True, _t_str), "label": (False, _t_str), "chords": (True, _t_strlist),
             "note": (False, _t_str), "moves": (False, _t_strlist)},
    "drill": {"id": (True, _t_str), "title": (True, _t_str), "instructions": (True, _t_str),
              "step": (False, _t_str), "chords": (False, _t_strlist), "scales": (False, _t_strlist),
              "metronome": (False, _t_int_or_dict)},
    "benchmark": {"name": (True, _t_str), "target": (True, _t_str), "chords": (False, _t_strlist),
                  "label": (False, _t_str), "scale": (False, _t_str),
                  "anchor": (False, _t_str)},
    "session": {"name": (True, _t_str), "title": (True, _t_str), "focus": (False, _t_str),
                "blocks": (True, _t_list)},
    "block": {"minutes": (True, _t_int), "title": (True, _t_str),
              "instructions": (False, _t_str_or_list), "steps": (False, _t_list),
              "pairs": (False, _t_list), "shapes": (False, _t_strlist), "lines": (False, _t_strlist),
              "scale": (False, _t_str), "song": (False, _t_any), "sections": (False, _t_strlist),
              "show": (False, _t_str), "benchmarks": (False, _t_list), "drill": (False, _t_str),
              "metronome": (False, _t_any), "record": (False, _t_str),
              "record_each": (False, _t_bool), "target": (False, _t_str),
              "writein": (False, _t_strlist), "answer": (False, _t_str), "weeks": (False, _t_dict),
              "scale_stage": (False, _t_str), "find_chords": (False, _t_strlist),
              "changes": (False, _t_list)},
    "block_override": {"minutes": (False, _t_int), "title": (False, _t_str),
              "scale_stage": (False, _t_str), "find_chords": (False, _t_strlist),
              "instructions": (False, _t_str_or_list), "steps": (False, _t_list),
              "pairs": (False, _t_list), "shapes": (False, _t_strlist), "lines": (False, _t_strlist),
              "scale": (False, _t_str), "song": (False, _t_any), "sections": (False, _t_strlist),
              "show": (False, _t_str), "benchmarks": (False, _t_list), "drill": (False, _t_str),
              "metronome": (False, _t_any), "record": (False, _t_str),
              "record_each": (False, _t_bool), "target": (False, _t_str),
              "writein": (False, _t_strlist), "answer": (False, _t_str), "changes": (False, _t_list)},
    "step": {"text": (False, _t_str), "drill": (False, _t_str), "count": (False, _t_str),
             "if": (False, _t_str), "weeks": (False, _t_list)},
    "metronome": {"start": (False, _t_int), "target": (False, _t_int)},
    # a side packet (data/packets/*.json): a few short routines printed as session-style sheets, outside the levels
    "packet": {"id": (True, _t_str), "title": (True, _t_str), "summary": (True, _t_str),
               "howto": (False, _t_strlist), "reading": (False, _t_list), "drills": (False, _t_list),
               "lines": (False, _t_list), "sheets": (True, _t_list), "sample": (False, _t_bool)},
    "packet_sheet": {"title": (True, _t_str), "minutes": (True, _t_int), "focus": (False, _t_str),
                     "pairs": (True, _t_list), "scale": (False, _t_str), "vars": (False, _t_dict),
                     "shape_sets": (False, _t_dict), "blocks": (True, _t_list)},
}


def check_fields(entry, schema_name, where, rep):
    """Report missing/unknown/wrongly-typed fields. Returns False if unusable."""
    schema = SCHEMAS[schema_name]
    if not isinstance(entry, dict):
        rep.error(where, "expected an object {...} for a %s, got %s" % (schema_name, type(entry).__name__))
        return False
    ok = True
    for k, v in entry.items():
        if k not in schema:
            close = difflib.get_close_matches(k, list(schema), n=1)
            hint = (" — did you mean '%s'?" % close[0]) if close else ""
            rep.error(where, "unknown field '%s'%s (allowed: %s)" % (k, hint, ", ".join(schema)))
            ok = False
        elif not schema[k][1](v):
            rep.error(where, "field '%s' must be %s, got %r" % (k, TYPE_NAMES[schema[k][1]], v))
            ok = False
    for k, (req, _) in schema.items():
        if req and k not in entry:
            rep.error(where, "missing required field '%s'" % k)
            ok = False
    return ok


# ------------------------------------------------------------------ loading

def load_dir(root, kind, rep):
    """Load every *.json in data/<kind>/. A file may hold one object or a list.
    Returns list of (entry, relpath)."""
    d = os.path.join(root, "data", kind)
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        rel = os.path.join("data", kind, fn)
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                obj = json.load(fh)
        except json.JSONDecodeError as e:
            rep.error(rel, "invalid JSON at line %d column %d: %s" % (e.lineno, e.colno, e.msg))
            continue
        for item in (obj if isinstance(obj, list) else [obj]):
            out.append((item, rel))
    return out


def _where(rel, kind, entry):
    ident = entry.get("id") if isinstance(entry, dict) else None
    return "%s [%s %s]" % (rel, kind, ("'%s'" % ident) if ident else "#?")


def _check_id(entry, where, rep, seen, kind):
    i = entry.get("id")
    if not isinstance(i, str) or not ID_RE.match(i):
        rep.error(where, "id %r must use only letters, digits, '_', '-', '.' (no spaces or '#'; write F# as 'Fsharp')" % (i,))
        return False
    if i in seen:
        rep.error(where, "duplicate %s id '%s' (also defined in %s)" % (kind, i, seen[i]))
        return False
    return True


# ------------------------------------------------------------------ chords

def _parse_six(v, what, allow_text):
    """Parse a 6-value per-string spec (list, '0 2 2 1 0 0', or 'x32010')."""
    if isinstance(v, str):
        s = v.strip()
        parts = re.split(r"[\s,]+", s) if re.search(r"[\s,]", s) else list(s)
    else:
        parts = list(v)
    if len(parts) != 6:
        raise ValueError("%s must have exactly 6 values, low E string (6) first; got %d: %r" % (what, len(parts), v))
    return parts


def parse_frets(v):
    out = []
    for p in _parse_six(v, "frets", False):
        if isinstance(p, str) and p.strip().lower() in ("x", "-"):
            out.append(None)
            continue
        try:
            n = int(p)
        except (TypeError, ValueError):
            raise ValueError("fret value %r is not a number or 'x'" % (p,))
        if n < 0 or n > 24:
            raise ValueError("fret value %r out of range 0-24" % (p,))
        out.append(n)
    return out


def parse_fingers(v):
    out = []
    for p in _parse_six(v, "fingers", True):
        s = "" if p is None else str(p).strip().upper()
        if s in ("", "0", "X", "-"):
            out.append(None)
        elif s in ("1", "2", "3", "4", "T"):
            out.append(s)
        else:
            raise ValueError("finger value %r must be 1-4, T (thumb), or 0/x for none" % (p,))
    return out


def string_no(i):
    """Index 0..5 (low->high) -> guitar string number 6..1."""
    return 6 - i


def string_label(i, tuning):
    return "string %d (%s)" % (string_no(i), T.pretty_acc(tuning[i]))


def normalize_chord(raw, rel, rep):
    where = _where(rel, "chord", raw)
    if not check_fields(raw, "chord", where, rep):
        return None
    c = {"id": raw["id"], "name": raw["name"], "file": rel, "where": where,
         "tags": raw.get("tags", []), "notes": raw.get("notes", ""),
         "sample": raw.get("sample", False)}
    ok = True
    try:
        T.parse_note(raw["root"])
        c["root"] = T._clean(raw["root"])
    except ValueError as e:
        rep.error(where, "root: %s" % e)
        return None
    q = raw.get("quality")
    qf = None
    if q is not None:
        if q in T.QUALITIES:
            qf = T.parse_formula(T.QUALITIES[q][0])
        elif "formula" not in raw:
            rep.error(where, "quality '%s' is not a built-in quality (%s); give an explicit \"formula\" too"
                      % (q, ", ".join(T.QUALITIES)))
            return None
    if "formula" in raw:
        try:
            c["formula"] = T.parse_formula(raw["formula"])
        except ValueError as e:
            rep.error(where, "formula: %s" % e)
            return None
        if qf is not None and sorted(set(qf)) != sorted(set(c["formula"])):
            rep.error(where, "formula '%s' disagrees with quality '%s' (= '%s'). Fix one, or drop "
                      "\"formula\" to use the built-in one" % (" ".join(c["formula"]), q, " ".join(qf)))
            ok = False
    elif qf is not None:
        c["formula"] = qf
    else:
        rep.error(where, "needs \"quality\" (one of: %s) and/or \"formula\" (e.g. \"1 3 5 b7\")" % ", ".join(T.QUALITIES))
        return None
    c["quality"] = q
    c["group"] = raw.get("group") or (T.QUALITIES[q][1] if q in T.QUALITIES else "Other")
    if c["group"] not in T.GROUP_ORDER:
        rep.warn(where, "group '%s' is not a standard group; it will be listed after the standard ones" % c["group"])
    try:
        c["omits"] = T.parse_formula(raw["omits"]) if raw.get("omits") else []
    except ValueError as e:
        rep.error(where, "omits: %s" % e)
        return None
    for o in c["omits"]:
        if o not in c["formula"]:
            rep.error(where, "omits '%s' is not in the formula '%s'" % (o, " ".join(c["formula"])))
            ok = False
    c["bass"] = None
    if raw.get("bass"):
        try:
            T.parse_note(raw["bass"])
            c["bass"] = T._clean(raw["bass"])
        except ValueError as e:
            rep.error(where, "bass: %s" % e)
            return None
    try:
        c["tuning"] = T.parse_tuning(raw.get("tuning"))
    except ValueError as e:
        rep.error(where, "tuning: %s" % e)
        return None
    try:
        c["frets"] = parse_frets(raw["frets"])
    except ValueError as e:
        rep.error(where, "frets: %s" % e)
        return None
    c["fingers"] = None
    if "fingers" in raw:
        try:
            c["fingers"] = parse_fingers(raw["fingers"])
        except ValueError as e:
            rep.error(where, "fingers: %s" % e)
            ok = False
    fretted = [f for f in c["frets"] if f]
    if all(f is None for f in c["frets"]):
        rep.error(where, "all six strings are muted")
        return None

    # --- fingers consistent with frets
    if c["fingers"]:
        for i, (f, fg) in enumerate(zip(c["frets"], c["fingers"])):
            if f and not fg:
                rep.error(where, "%s is fretted at %d but has no finger (fingers use 1-4 or T; 0/x only for open or muted strings)"
                          % (string_label(i, c["tuning"]), f))
                ok = False
            if not f and fg:
                rep.error(where, "%s is %s but has finger %s" % (string_label(i, c["tuning"]),
                                                                 "open" if f == 0 else "muted", fg))
                ok = False

    # --- base fret and diagram window
    maxf = max(fretted) if fretted else 0
    minf = min(fretted) if fretted else 1
    if "base_fret" in raw:
        base = raw["base_fret"]
        if base < 1:
            rep.error(where, "base_fret must be 1 or more")
            base = 1
    else:
        base = 1 if maxf <= 4 else minf
    nfrets = max(4, maxf - base + 1)
    if fretted and minf < base:
        rep.error(where, "fret %d is below base_fret %d (frets are absolute fret numbers, not relative to base_fret)" % (minf, base))
        ok = False
    if nfrets > 6:
        rep.error(where, "fretted notes span frets %d-%d, too wide for one diagram (max 6 frets); check the frets" % (base, maxf))
        ok = False
    if base > 1 and any(f == 0 for f in c["frets"]) and "base_fret" not in raw:
        rep.warn(where, "open strings combined with base_fret %d; diagram shows 'o' above the box" % base)
    c["base_fret"], c["nfrets"] = base, nfrets

    # --- barres (explicit, or inferred from fingers)
    c["barres"] = []
    if "barre" in raw:
        b = raw["barre"]
        blist = [] if b is False or b is None else (b if isinstance(b, list) else [b])
        for bb in blist:
            bw = where + " barre"
            if not check_fields(bb, "barre", bw, rep):
                ok = False
                continue
            hi, lo = max(bb["from"], bb["to"]), min(bb["from"], bb["to"])
            if lo < 1 or hi > 6 or hi == lo:
                rep.error(bw, "from/to must be two different string numbers 6 (low E) .. 1 (high E)")
                ok = False
                continue
            c["barres"].append({"fret": bb["fret"], "hi": hi, "lo": lo, "finger": str(bb.get("finger", "1"))})
    elif c["fingers"]:
        groups = {}
        for i, (f, fg) in enumerate(zip(c["frets"], c["fingers"])):
            if f and fg:
                groups.setdefault((fg, f), []).append(string_no(i))
        for (fg, f), strs in groups.items():
            if len(strs) >= 2:
                hi, lo = max(strs), min(strs)
                # only a real barre if no string in between is fretted lower
                between = [c["frets"][6 - s] for s in range(lo, hi + 1)]
                if all(x is not None and x >= f for x in between):
                    c["barres"].append({"fret": f, "hi": hi, "lo": lo, "finger": fg})
    for b in c["barres"]:
        for s in range(b["lo"], b["hi"] + 1):
            f = c["frets"][6 - s]
            if f is None or f < b["fret"]:
                rep.error(where, "barre at fret %d covers string %d, but that string is %s"
                          % (b["fret"], s, "muted" if f is None else "at fret %d" % f))
                ok = False
        for s in (b["lo"], b["hi"]):
            if c["frets"][6 - s] != b["fret"]:
                rep.error(where, "barre at fret %d should end on strings fretted at %d; string %d is at %s"
                          % (b["fret"], b["fret"], s, c["frets"][6 - s]))
                ok = False

    # --- the important check: sounding notes == root + formula (- omits) (+ bass)
    tokens = [t for t in c["formula"] if t not in c["omits"]]
    expected = T.formula_pcs(c["root"], tokens)
    names = T.pc_to_name(c["root"], c["formula"])
    toks = T.pc_to_token(c["root"], c["formula"])
    if c["bass"]:
        bpc = T.pc(c["bass"])
        expected = expected | {bpc}
        if bpc not in names:
            names[bpc] = c["bass"]
            toks[bpc] = T.SEMI_TO_TOKEN[(bpc - T.pc(c["root"])) % 12]
    sounding = []
    for i, f in enumerate(c["frets"]):
        if f is None:
            sounding.append(None)
            continue
        p = (T.pc(c["tuning"][i]) + f) % 12
        sounding.append({"pc": p, "fret": f, "string": string_no(i),
                         "name": names.get(p, T.pc_name(p)), "token": toks.get(p)})
    c["sounding"] = sounding
    got = {s["pc"] for s in sounding if s}
    if got != expected:
        extra = sorted(got - expected)
        missing = sorted(expected - got)
        parts = []
        for p in extra:
            locs = ["%s fret %d" % (string_label(6 - s["string"], c["tuning"]), s["fret"])
                    for s in sounding if s and s["pc"] == p]
            parts.append("%s is not in the chord (from %s)" % (T.pc_both(p), ", ".join(locs)))
        for p in missing:
            tok = toks.get(p, "?")
            parts.append("%s (the %s) is missing — add it, or list \"%s\" in \"omits\"" % (names.get(p, T.pc_both(p)), tok, tok))
        rep.error(where, "frets %s sound {%s} but %s %s + formula '%s'%s%s needs {%s}: %s" % (
            " ".join("x" if f is None else str(f) for f in c["frets"]),
            " ".join(T.pc_both(p) for p in sorted(got)),
            "root", c["root"], " ".join(c["formula"]),
            (" omits '%s'" % " ".join(c["omits"])) if c["omits"] else "",
            (" + bass %s" % c["bass"]) if c["bass"] else "",
            " ".join(names.get(p, T.pc_name(p)) for p in sorted(expected)),
            "; ".join(parts)))
        ok = False
    low = next((s for s in sounding if s), None)
    want_bass = c["bass"] or (None if "1" in c["omits"] else c["root"])
    if low and want_bass and low["pc"] != T.pc(want_bass):
        rep.error(where, "lowest sounding note is %s (%s fret %d) but the bass should be %s. Mute that "
                  "string, or if the inversion is intended name it as a slash chord with \"bass\": \"%s\""
                  % (low["name"], string_label(6 - low["string"], c["tuning"]), low["fret"],
                     want_bass, low["name"]))
        ok = False
    c["notes_spelled"] = [T.spell(c["root"], t) for t in tokens]
    c["valid"] = ok
    return c


# ------------------------------------------------------------------ scales

def normalize_scale(raw, rel, rep, adhoc=False):
    where = raw.get("_where") or _where(rel, "scale", raw)
    if not adhoc and not check_fields(raw, "scale", where, rep):
        return None
    s = {"id": raw.get("id", ""), "name": raw.get("name", ""), "file": rel, "where": where,
         "scale": raw.get("scale") or raw.get("name", ""), "position": raw.get("position", ""),
         "description": raw.get("description", ""), "sample": raw.get("sample", False)}
    try:
        T.parse_note(raw["root"])
        s["root"] = T._clean(raw["root"])
        s["formula"] = T.parse_formula(raw["formula"])
        s["tuning"] = T.parse_tuning(raw.get("tuning"))
    except ValueError as e:
        rep.error(where, str(e))
        return None
    layout = raw.get("layout", "pattern")
    if layout not in ("pattern", "neck"):
        rep.error(where, "layout must be \"pattern\" (dots listed) or \"neck\" (every scale note in the fret window)")
        return None
    s["layout"] = layout
    labels = raw.get("labels", "intervals")
    if labels not in ("intervals", "notes", "none"):
        rep.error(where, "labels must be \"intervals\", \"notes\" or \"none\"")
        labels = "intervals"
    s["labels"] = labels
    pcs = T.formula_pcs(s["root"], s["formula"])
    s["names"] = T.pc_to_name(s["root"], s["formula"])
    s["tokens"] = T.pc_to_token(s["root"], s["formula"])
    s["notes_spelled"] = [T.spell(s["root"], t) for t in s["formula"]]
    win = raw.get("frets")
    if win is not None:
        if not (isinstance(win, list) and len(win) == 2 and all(_t_int(x) for x in win)
                and 0 <= win[0] < win[1] <= 24):
            rep.error(where, "frets (the window) must be [first, last] with 0 <= first < last <= 24, e.g. [0, 15]")
            return None
    dots = {}  # string number -> sorted fret list
    if layout == "neck":
        if win is None:
            win = [0, 15]
        for i in range(6):
            sn = string_no(i)
            dots[sn] = [f for f in range(win[0], win[1] + 1)
                        if (T.pc(s["tuning"][i]) + f) % 12 in pcs]
        if raw.get("dots"):
            rep.error(where, "layout \"neck\" computes its dots; remove \"dots\" or use layout \"pattern\"")
    else:
        raw_dots = raw.get("dots")
        if not raw_dots:
            rep.error(where, "layout \"pattern\" needs \"dots\": {\"6\": [5, 8], \"5\": [5, 7], ...} (string number -> frets)")
            return None
        ok = True
        for k, frets in raw_dots.items():
            if k not in ("1", "2", "3", "4", "5", "6"):
                rep.error(where, "dots key %r must be a string number \"6\" (low E) .. \"1\" (high E)" % k)
                ok = False
                continue
            if not (isinstance(frets, list) and all(_t_int(f) and 0 <= f <= 24 for f in frets)):
                rep.error(where, "dots for string %s must be a list of fret numbers 0-24" % k)
                ok = False
                continue
            sn = int(k)
            i = 6 - sn
            for f in frets:
                p = (T.pc(s["tuning"][i]) + f) % 12
                if p not in pcs:
                    rep.error(where, "dot on %s fret %d is %s, which is not in %s %s (%s)" % (
                        string_label(i, s["tuning"]), f, T.pc_both(p), s["root"], s["scale"] or "scale",
                        " ".join(s["notes_spelled"])))
                    ok = False
            dots[sn] = sorted(set(frets))
        if not ok:
            return None
        allf = [f for fl in dots.values() for f in fl]
        if win is None:
            win = [max(0, min(allf) - (0 if min(allf) == 0 else 0)), max(allf)]
            if win[1] - win[0] < 3:
                win[1] = win[0] + 3
        for f in allf:
            if f < win[0] or f > win[1]:
                rep.error(where, "dot at fret %d is outside the window frets %s" % (f, win))
                return None
    s["window"] = win
    s["dots"] = dots
    s["run"] = None
    if raw.get("fingering") is not None and (layout != "pattern" or len(s["formula"]) < 5):
        rep.error(where, "\"fingering\" is only for pattern diagrams of a scale (5+ notes); a whole-neck map or an "
                         "interval shape is not played as a run")
    elif layout == "pattern" and len(s["formula"]) >= 5:
        s["run"] = scale_run(s, raw.get("fingering"), where, rep)
    return s


# ------------------------------------------------------------------ scale runs: order + fingering

STANDARD_MIDI = [40, 45, 50, 55, 59, 64]  # E2 A2 D3 G3 B3 E4, low string first


def _open_pitches(tuning):
    """Absolute pitch of each open string: the standard string moved to the nearest tuned note."""
    out = []
    for i, n in enumerate(tuning):
        d = (T.pc(n) - STANDARD_MIDI[i]) % 12
        out.append(STANDARD_MIDI[i] + (d - 12 if d > 6 else d))
    return out


def _names_list(sns):
    sns = ["%d" % n for n in sns]
    return ("String " + sns[0]) if len(sns) == 1 else ("Strings " + ", ".join(sns[:-1]) + " and " + sns[-1])


def scale_run(s, override, where, rep):
    """How to play a pattern diagram, worked out from its dots.

    Order: start on the lowest root, go up string by string (string 6 -> 1, low
    fret -> high fret on each) to the top note, down the same way to the lowest
    note, then back up to the root. Fingering: one finger per fret from the hand
    position that covers the most dots (finger = fret in open position); a
    string that does not fit is played with the hand shifted one or more frets
    for that string only, and gets a note saying so. ``override`` (the
    ``fingering`` field) replaces the computed fingers dot for dot."""
    dots = s["dots"]
    opens = _open_pitches(s["tuning"])
    seq = [(sn, f) for sn in range(6, 0, -1) for f in dots.get(sn, [])]
    pitch = lambda d: opens[6 - d[0]] + d[1]  # noqa: E731
    for a, b in zip(seq, seq[1:]):
        if pitch(b) <= pitch(a):
            rep.error(where, "string %d fret %d is not higher than string %d fret %d, so the position cannot be played "
                             "string by string in rising pitch; remove the overlapping note" % (b[0], b[1], a[0], a[1]))
            return None
    root = T.pc(s["root"])
    roots = [d for d in seq if pitch(d) % 12 == root]
    if not roots:
        rep.error(where, "a scale position needs at least one root (%s) to start from" % s["root"])
        return None
    k = seq.index(roots[0])
    run = {"start": roots[0], "up": seq[k:], "down": list(reversed(seq))[1:], "back": seq[1:k + 1]}
    octave, p0 = [], pitch(roots[0])
    for d in seq[k:]:
        if pitch(d) > p0 + 12:
            break
        octave.append(pitch(d) % 12)
    if pitch(seq[-1]) < p0 + 12:
        octave = []  # less than an octave above the start: no "say" line
    missing = [t for t in s["formula"] if octave and not T.formula_pcs(s["root"], [t]) & set(octave)]
    if missing:
        rep.error(where, "the first octave up from START (string %d fret %d) has no %s, so the run would skip a scale "
                         "note; add the missing dot(s)" % (roots[0][0], roots[0][1], ", ".join(missing)))
        return None
    run["octave_tokens"] = [s["tokens"][p] for p in octave]
    run["octave_names"] = [s["names"][p] for p in octave]
    # stage 1, "one octave": START up to the next root (or to the top note when the position has no full octave
    # above START); stage 2, "whole position": every dot. Each dot is labelled with its degree in this scale
    # (1 2 ♭3 …), so in one octave the numbers rise in playing order.
    top = next((j for j in range(k + 1, len(seq)) if pitch(seq[j]) == p0 + 12), None)
    run["octave"] = seq[k:top + 1] if top is not None else seq[k:]
    run["octave_full"] = top is not None
    run["degree"] = {d: T.pretty_interval(s["tokens"][pitch(d) % 12], False) for d in seq}

    # ---- fingering
    fretted = [f for _, f in seq if f > 0] or [1]
    lo, hi = min(fretted), max(fretted)
    if min(f for _, f in seq) == 0 and hi <= 4:
        base = 1  # open position: finger = fret number
    else:
        mins = {}
        for sn in dots:
            fl = [f for f in dots[sn] if f > 0]
            if fl:
                mins[min(fl)] = mins.get(min(fl), 0) + 1
        cands = range(lo, max(lo, hi - 3) + 1)
        base = max(cands, key=lambda b: (sum(1 for f in fretted if b <= f <= b + 3), mins.get(b, 0), -b))
    run["base"] = base
    fingers, shifted = {}, {}
    for sn in range(6, 0, -1):
        fl = [f for f in dots.get(sn, []) if f > 0]
        for f in dots.get(sn, []):
            if f == 0:
                fingers[(sn, 0)] = 0
        if not fl:
            continue
        if all(base <= f <= base + 3 for f in fl):
            sb = base
        elif max(fl) - min(fl) <= 3:
            sb = min(fl) if min(fl) < base else max(fl) - 3
        else:
            rep.error(where, "string %d (frets %s) spans more than four frets, so it has no one-finger-per-fret "
                             "fingering; give \"fingering\" explicitly" % (sn, " ".join(map(str, fl))))
            return None
        for f in fl:
            fingers[(sn, f)] = f - sb + 1
        if sb != base:
            shifted[sn] = sb
    if override is not None:
        ok = True
        new = {}
        for k2, fl in override.items():
            if k2 not in ("1", "2", "3", "4", "5", "6") or int(k2) not in dots:
                rep.error(where, "fingering key %r must be a string number that has dots" % k2)
                ok = False
                continue
            sn = int(k2)
            if not (isinstance(fl, list) and len(fl) == len(dots[sn]) and all(_t_int(x) and 0 <= x <= 4 for x in fl)):
                rep.error(where, "fingering for string %s must list one finger 0-4 per dot (%d dots: frets %s)"
                          % (k2, len(dots[sn]), " ".join(map(str, dots[sn]))))
                ok = False
                continue
            for f, g in zip(dots[sn], fl):
                if (f == 0) != (g == 0):
                    rep.error(where, "fingering string %s fret %d: finger 0 means open string, and only an open "
                                     "string may have it" % (k2, f))
                    ok = False
                new[(sn, f)] = g
            gs = [g for g in fl if g]
            if gs != sorted(set(gs)):
                rep.error(where, "fingering for string %s must rise with the frets (got %s)" % (k2, fl))
                ok = False
        if not ok:
            return None
        fingers.update(new)
        shifted = {sn: None for sn in {k3[0] for k3 in new} if any(
            new[(sn, f)] != (f - base + 1) for f in dots[sn] if f > 0)}
    run["fingers"] = fingers
    run["marked"] = {d for d in fingers if d[0] in shifted and d[1] > 0}  # dots whose finger is not the finger row's
    notes = []
    groups = {}
    for sn, sb in shifted.items():
        pat = " ".join(str(f) for f in dots[sn] if f > 0)
        fin = " ".join(str(fingers[(sn, f)]) for f in dots[sn] if f > 0)
        groups.setdefault((sb, pat, fin), []).append(sn)
    for (sb, pat, fin), sns in sorted(groups.items(), key=lambda kv: -max(kv[1])):
        who = _names_list(sorted(sns, reverse=True))
        if sb is None:
            notes.append("%s: frets %s = fingers %s (marked beside the dots)." % (who, pat, fin))
        elif sb < base:
            notes.append("%s: the index reaches back to fret %d and the hand follows (frets %s = fingers %s); "
                         "move back after." % (who, sb, pat, fin))
        else:
            notes.append("%s: the hand moves up %s, index on fret %d, so the little finger reaches fret %d "
                         "(frets %s = fingers %s); move back after." % (
                             who, "one fret" if sb - base == 1 else "%d frets" % (sb - base), sb, sb + 3, pat, fin))
    run["notes"] = notes
    return run


# ------------------------------------------------------------------ songs

SPECIAL_SLOTS = (".", "%", "N.C.", "NC")
SONG_ROLES = ("core", "alternate")
CONFIDENCE = ("high", "medium", "low")

# A bar may start with a time-signature token: "[11/8]" or "[11/8=3+3+3+2]"
# (eighth-note grouping; the groups must add up to the top number). It applies
# to that bar and the following bars of the same section, until the next one.
METER_RE = re.compile(r"^\[(\d{1,2})/(\d{1,2})(?:=(\d{1,2}(?:\+\d{1,2})*))?\]$")


def parse_meter(tok):
    """'[11/8=3+3+3+2]' -> (11, 8, [3, 3, 3, 2]); '[7/8]' -> (7, 8, None); else None."""
    m = METER_RE.match(tok)
    if not m:
        return None
    groups = [int(x) for x in m.group(3).split("+")] if m.group(3) else None
    return int(m.group(1)), int(m.group(2)), groups


def is_slot_special(tok):
    return tok in SPECIAL_SLOTS or bool(METER_RE.match(tok))


def parse_bars(v):
    """'A7 | D7 | A7 . . E7 | %' or ['A7', 'D7', ...] -> list of slot lists."""
    if isinstance(v, str):
        items = [b for b in (x.strip() for x in v.split("|")) if b != ""]
    else:
        items = [str(b).strip() for b in v]
    return [b.split() for b in items]


def normalize_song(raw, rel, rep):
    where = _where(rel, "song", raw)
    if not check_fields(raw, "song", where, rep):
        return None
    s = dict(raw)
    s["file"], s["where"] = rel, where
    s.setdefault("capo", 0)
    s.setdefault("time", "4/4")
    s.setdefault("tips", [])
    s.setdefault("sample", False)
    s.setdefault("feel", "")
    m = re.match(r"^(\d+)/(\d+)$", s["time"])
    if not m:
        rep.error(where, "time must look like \"4/4\" or \"6/8\"")
        return None
    s["beats"] = int(m.group(1))
    try:
        s["tuning"] = T.parse_tuning(raw.get("tuning"))
    except ValueError as e:
        rep.error(where, "tuning: %s" % e)
        return None
    for sym, cid in raw["chords"].items():
        if not isinstance(cid, str):
            rep.error(where, "chords: value for '%s' must be a chord id string" % sym)
    secs = []
    names = set()
    for n, sec in enumerate(raw["sections"]):
        sw = "%s section #%d" % (where, n + 1)
        if not check_fields(sec, "section", sw, rep):
            continue
        sw = "%s section '%s'" % (where, sec["name"])
        bars = parse_bars(sec["bars"])
        if not bars:
            rep.error(sw, "has no bars")
            continue
        play.check_bar_tokens(bars, raw["chords"], sw, rep)
        rpt = sec.get("repeat", 1)
        if rpt < 1:
            rep.error(sw, "repeat must be 1 or more")
            rpt = 1
        names.add(sec["name"])
        secs.append({"name": sec["name"], "bars": bars, "repeat": rpt, "note": sec.get("note", "")})
    s["sections"] = secs
    used = {tok for sec in secs for bar in sec["bars"] for tok in bar if not is_slot_special(tok)}
    for sym in raw["chords"]:
        if sym not in used:
            rep.warn(where, "chord symbol '%s' is in \"chords\" but never used in a section" % sym)
    if s.get("role") is not None and s["role"] not in SONG_ROLES:
        rep.error(where, "role must be one of %s" % ", ".join(SONG_ROLES))
    if s.get("confidence") is not None and s["confidence"] not in CONFIDENCE:
        rep.error(where, "confidence must be one of %s" % ", ".join(CONFIDENCE))
    if s.get("detune") is not None and not 1 <= s["detune"] <= 3:
        rep.error(where, "detune is semitones the whole guitar is tuned DOWN, 1-3 (e.g. 2 = D G C F A D)")
    for u in s.get("sources", []):
        if not re.match(r"^https?://\S+$", u):
            rep.error(where, "sources: %r is not a URL (http:// or https://)" % u)
    groups = []
    for n, g in enumerate(raw.get("alt_voicings", [])):
        if check_fields(g, "voicing_group", "%s alt_voicings #%d" % (where, n + 1), rep):
            groups.append({"label": g["label"], "chords": g["chords"], "note": g.get("note", "")})
    s["alt_voicings"] = groups
    s.setdefault("steps", [])
    s.setdefault("sources", [])
    if len(secs) == len(raw["sections"]):  # the player's view needs every section
        if play.normalize(s, raw, rep, check_fields, parse_bars) is None:
            return None
    return s


# ------------------------------------------------------------------ levels

def _metronome(v, where, rep):
    if v is None:
        return None
    if _t_int(v):
        return {"start": None, "target": v}
    if not check_fields(v, "metronome", where + " metronome", rep):
        return None
    return {"start": v.get("start"), "target": v.get("target")}


def normalize_level(raw, rel, rep):
    """Shape checks for a level. The session templates are expanded into the per-week
    sheets (and cross-checked against chords, songs and scales) by engine/sheets.py."""
    where = _where(rel, "level", raw)
    if not check_fields(raw, "level", where, rep):
        return None
    lv = dict(raw)
    lv["file"], lv["where"] = rel, where
    lv.setdefault("sample", False)
    lv.setdefault("weeks", 4)
    for k in ("status", "song_plan", "stuck", "skip_ahead"):
        lv.setdefault(k, "")
    lv.setdefault("checkin", [])
    fc = {"known": [], "extra": []}
    if "flashcards" in raw and check_fields(raw["flashcards"], "flashcards", where + " flashcards", rep):
        fc.update({k: list(v) for k, v in raw["flashcards"].items()})
    lv["flashcards"] = fc
    reading = []
    for n, r in enumerate(raw.get("reading", [])):
        if isinstance(r, str):
            r = {"chapter": r}
        if check_fields(r, "reading", "%s reading #%d" % (where, n + 1), rep):
            reading.append({"chapter": r["chapter"], "note": r.get("note", "")})
    lv["reading"] = reading
    plan = []
    for n, w in enumerate(raw.get("week_plan", [])):
        ww = "%s week %d" % (where, n + 1)
        if not check_fields(w, "week", ww, rep):
            continue
        w = dict(w)
        pairs = []
        for pn, p in enumerate(w["pairs"]):
            if check_fields(p, "pair", "%s pair %d" % (ww, pn + 1), rep):
                pairs.append(dict(p))
        w["pairs"] = pairs
        songs = []
        for sn, ws in enumerate(w.get("songs", [])):
            if check_fields(ws, "week_song", "%s song #%d" % (ww, sn + 1), rep):
                songs.append(dict(ws))
        w["songs"] = songs
        w.setdefault("vars", {})
        for k, v in w["vars"].items():
            if not isinstance(v, str):
                rep.error(ww, "vars['%s'] must be a string" % k)
        w.setdefault("shape_sets", {})
        for k, v in w["shape_sets"].items():
            if not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
                rep.error(ww, "shape_sets['%s'] must be a list of chord ids" % k)
        plan.append(w)
    lv["week_plan"] = plan
    if len(plan) != WEEKS_PLANNED:
        rep.error(where, "week_plan must have exactly %d weeks (one session sheet per week and session); got %d"
                  % (WEEKS_PLANNED, len(plan)))
    if lv["weeks"] < WEEKS_PLANNED:
        rep.error(where, "weeks (log rows) must be at least %d" % WEEKS_PLANNED)
    lines = []
    for n, ln in enumerate(raw.get("lines", [])):
        if check_fields(ln, "line", "%s lines #%d" % (where, n + 1), rep):
            lines.append({"id": ln["id"], "label": ln.get("label", ""), "chords": ln["chords"], "note": ln.get("note", ""),
                          "moves": ln.get("moves")})
    lv["lines"] = lines
    groups = []
    for n, g in enumerate(raw.get("chord_groups", [])):
        if check_fields(g, "voicing_group", "%s chord_groups #%d" % (where, n + 1), rep):
            groups.append({"label": g["label"], "chords": list(g["chords"]), "note": g.get("note", "")})
    lv["chord_groups"] = groups
    drills = []
    for n, d in enumerate(raw.get("drills", [])):
        dw = "%s drill #%d" % (where, n + 1)
        if not check_fields(d, "drill", dw, rep):
            continue
        d = dict(d)
        d["metronome"] = _metronome(d.get("metronome"), dw, rep)
        d.setdefault("chords", [])
        d.setdefault("scales", [])
        d.setdefault("step", "")
        drills.append(d)
    lv["drills"] = drills
    benches = []
    for n, b in enumerate(raw.get("benchmarks", [])):
        if check_fields(b, "benchmark", "%s benchmark #%d" % (where, n + 1), rep):
            b = dict(b)
            b.setdefault("chords", [])
            benches.append(b)
    lv["benchmarks"] = benches
    sessions = []
    for n, sraw in enumerate(raw["sessions"]):
        sw = "%s session #%d" % (where, n + 1)
        if not check_fields(sraw, "session", sw, rep):
            continue
        sw = "%s session %s" % (where, sraw["name"])
        blocks = []
        for bn, b in enumerate(sraw["blocks"]):
            bw = "%s block #%d" % (sw, bn + 1)
            if not check_fields(b, "block", bw, rep):
                continue
            b = dict(b)
            if b["minutes"] <= 0:
                rep.error(bw, "minutes must be positive")
            ok = True
            for wk, ov in b.get("weeks", {}).items():
                if not check_fields(ov, "block_override", "%s weeks['%s']" % (bw, wk), rep):
                    ok = False
                elif week_keys(wk) is None:
                    rep.error(bw, "weeks key '%s' must be a week number, a range like '3-4' or a list like '1,3'" % wk)
                    ok = False
            if ok:
                blocks.append(b)
        sessions.append({"name": sraw["name"], "title": sraw["title"],
                         "focus": sraw.get("focus", ""), "blocks": blocks})
    got = [s["name"] for s in sessions]
    if got != SESSION_NAMES:
        rep.error(where, "sessions must be exactly A, B, C, D in that order; got %s" % (", ".join(got) or "none"))
    lv["sessions"] = sessions
    lv["sheets"] = []  # filled in by sheets.resolve_level once every chord, song and scale is loaded
    return lv


def week_keys(key):
    """'3' -> [3]; '3-4' -> [3, 4]; '1,3' -> [1, 3]; anything else -> None."""
    out = []
    for part in str(key).split(","):
        part = part.strip()
        m = re.match(r"^(\d+)(?:-(\d+))?$", part)
        if not m:
            return None
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if not 1 <= a <= b <= WEEKS_PLANNED:
            return None
        out += list(range(a, b + 1))
    return out


PACKET_MINUTES = (5, 20)  # a side-packet sheet is a short routine, not a 45-minute session


def normalize_packet(raw, rel, rep):
    """Shape checks for a side packet: a few short routines, each one sheet (front + back) like a session sheet.
    Each sheet carries its own pairs (any number) and blocks; engine/sheets.py resolves them with the level
    machinery (resolve_packet)."""
    where = _where(rel, "packet", raw)
    if not check_fields(raw, "packet", where, rep):
        return None
    pk = {"id": raw["id"], "title": raw["title"], "summary": raw["summary"], "howto": list(raw.get("howto", [])),
          "file": rel, "where": where, "packet": True, "sample": raw.get("sample", False), "number": 0,
          "benchmarks": [], "week_plan": [], "sessions": [], "chord_groups": [], "flashcards": {"known": [], "extra": []}}
    reading = []
    for n, r in enumerate(raw.get("reading", [])):
        if isinstance(r, str):
            r = {"chapter": r}
        if check_fields(r, "reading", "%s reading #%d" % (where, n + 1), rep):
            reading.append({"chapter": r["chapter"], "note": r.get("note", "")})
    pk["reading"] = reading
    pk["lines"] = [{"id": ln["id"], "label": ln.get("label", ""), "chords": ln["chords"], "note": ln.get("note", ""),
                    "moves": ln.get("moves")}
                   for n, ln in enumerate(raw.get("lines", []))
                   if check_fields(ln, "line", "%s lines #%d" % (where, n + 1), rep)]
    drills = []
    for n, d in enumerate(raw.get("drills", [])):
        dw = "%s drill #%d" % (where, n + 1)
        if check_fields(d, "drill", dw, rep):
            d = dict(d)
            d["metronome"] = _metronome(d.get("metronome"), dw, rep)
            d.setdefault("chords", [])
            d.setdefault("scales", [])
            d.setdefault("step", "")
            drills.append(d)
    pk["drills"] = drills
    sheets = []
    for n, s in enumerate(raw["sheets"]):
        sw = "%s sheet %d" % (where, n + 1)
        if not check_fields(s, "packet_sheet", sw, rep):
            continue
        s = dict(s)
        lo, hi = PACKET_MINUTES
        if not lo <= s["minutes"] <= hi:
            rep.error(sw, "minutes must be %d-%d (a side-packet sheet is a short routine); got %d" % (lo, hi, s["minutes"]))
        pairs = []
        for pn, p in enumerate(s["pairs"]):
            if check_fields(p, "pair", "%s pair %d" % (sw, pn + 1), rep):
                pairs.append(dict(p))
        s["pairs"] = pairs
        if not 1 <= len(pairs) <= 9:
            rep.error(sw, "a sheet has 1-9 pairs; got %d" % len(pairs))
        s.setdefault("vars", {})
        s.setdefault("shape_sets", {})
        blocks = []
        for bn, b in enumerate(s["blocks"]):
            bw = "%s block #%d" % (sw, bn + 1)
            if not check_fields(b, "block", bw, rep):
                continue
            if b.get("weeks"):
                rep.error(bw, "\"weeks\" overrides are for level sessions; a side-packet sheet has no weeks")
                continue
            if b["minutes"] <= 0:
                rep.error(bw, "minutes must be positive")
            blocks.append(dict(b))
        s["blocks"] = blocks
        sheets.append(s)
    if not sheets:
        rep.error(where, "a packet needs at least one sheet")
    pk["sheet_specs"] = sheets
    pk["sheets"] = []  # filled in by sheets.resolve_packet once every chord, song and scale is loaded
    return pk


# ------------------------------------------------------------------ project

class Project:
    """All loaded data. Attributes are dicts id -> normalised entry,
    in file order (chords, scales, songs) or by number (levels)."""

    def __init__(self, root):
        self.root = root
        self.rep = Report()
        self.chords, self.scales, self.songs, self.levels = {}, {}, {}, {}
        self.packets = {}  # side packets (data/packets/), printed like session sheets
        self.bench = []
        self.raw_counts = {}
        self.broken = set()  # (kind, id) of entries that exist but failed validation
        self._load()
        self._load_bench()
        self._check_refs()

    def _load(self):
        rep = self.rep
        for kind, store, norm in (("chords", self.chords, normalize_chord),
                                  ("scales", self.scales, normalize_scale),
                                  ("songs", self.songs, normalize_song),
                                  ("levels", self.levels, normalize_level),
                                  ("packets", self.packets, normalize_packet)):
            seen = {}
            items = load_dir(self.root, kind, rep)
            self.raw_counts[kind] = len(items)
            for raw, rel in items:
                w = _where(rel, kind[:-1], raw)
                if not isinstance(raw, dict):
                    rep.error(w, "each entry must be an object {...}")
                    continue
                if not _check_id(raw, w, rep, seen, kind[:-1]):
                    continue
                seen[raw["id"]] = rel
                e = norm(raw, rel, rep)
                if e is not None:
                    store[e["id"]] = e
                else:
                    self.broken.add((kind[:-1], raw["id"]))
        nums = {}
        for lv in self.levels.values():
            if lv["number"] in nums:
                self.rep.error(lv["where"], "level number %d already used by level '%s'" % (lv["number"], nums[lv["number"]]))
            nums[lv["number"]] = lv["id"]
        self.levels = dict(sorted(self.levels.items(), key=lambda kv: kv[1]["number"]))
        for pk in self.packets.values():  # both become practice/<id>.html and pdf/<id>.pdf
            if pk["id"] in self.levels:
                self.rep.error(pk["where"], "packet id '%s' is also a level id; the page and PDF names would clash" % pk["id"])

    def _load_bench(self):
        """data/song-bench.json: songs queued for later, listed on the Songs page without charts."""
        rel = os.path.join("data", "song-bench.json")
        path = os.path.join(self.root, rel)
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                items = json.load(fh)
        except json.JSONDecodeError as e:
            self.rep.error(rel, "invalid JSON at line %d column %d: %s" % (e.lineno, e.colno, e.msg))
            return
        if not isinstance(items, list):
            self.rep.error(rel, "must be a list of {title, artist, teaches}")
            return
        for n, b in enumerate(items):
            if check_fields(b, "bench", "%s entry #%d" % (rel, n + 1), self.rep):
                self.bench.append(b)

    def ref(self, kind, ident, where):
        """Check a reference; returns the entry or None (and records an error)."""
        store = {"chord": self.chords, "scale": self.scales, "song": self.songs, "level": self.levels,
                 "packet": self.packets}[kind]
        if ident in store:
            return store[ident]
        if (kind, ident) in self.broken:
            return None  # already reported where it is defined
        close = difflib.get_close_matches(ident, list(store), n=1)
        self.rep.error(where, "unknown %s id '%s'%s" % (kind, ident, (" — did you mean '%s'?" % close[0]) if close else ""))
        return None

    def _check_refs(self):
        for s in self.songs.values():
            pairs = list(s["chords"].items())
            pairs += [("%s: %s" % (g["label"], cid), cid) for g in s["alt_voicings"] for cid in g["chords"]]
            for sym, cid in pairs:
                ch = self.ref("chord", cid, s["where"] + " chords['%s']" % sym)
                if ch and [T.pc(x) for x in ch["tuning"]] != [T.pc(x) for x in s["tuning"]]:
                    self.rep.error(s["where"], "chord '%s' is for tuning %s but the song is in %s"
                                   % (cid, " ".join(ch["tuning"]), " ".join(s["tuning"])))
        from . import sheets  # noqa: E402  (sheets imports this module)
        for lv in self.levels.values():
            for d in lv["drills"]:
                for c in d["chords"]:
                    self.ref("chord", c, "%s drill '%s'" % (lv["where"], d["id"]))
                for c in d["scales"]:
                    self.ref("scale", c, "%s drill '%s'" % (lv["where"], d["id"]))
            for k, kind in (("chords", "chord"), ("scales", "scale"), ("songs", "song")):
                for i in lv.get(k, []):
                    self.ref(kind, i, lv["where"] + " " + k)
            for g in lv["chord_groups"]:
                for i in g["chords"]:
                    self.ref("chord", i, "%s chord_groups '%s'" % (lv["where"], g["label"]))
            for k in ("known", "extra"):
                for i in lv["flashcards"][k]:
                    self.ref("chord", i, "%s flashcards %s" % (lv["where"], k))
            sheets.resolve_level(self, lv)
        for pk in self.packets.values():
            sheets.resolve_packet(self, pk)

    def level_refs(self, lv):
        """Chord/scale/song ids for a level's reference pages: the level's own
        lists first (chord_groups, then chords), then everything its sheets and
        drills name, de-duplicated. Song chords are not added: every song chart
        in the packet prints its own chord row."""
        ids = {"chords": [i for g in lv["chord_groups"] for i in g["chords"]] + list(lv.get("chords", [])),
               "scales": list(lv.get("scales", [])), "songs": list(lv.get("songs", []))}
        for d in lv["drills"]:
            ids["chords"] += d.get("chords", [])
            ids["scales"] += d.get("scales", [])
        for sh in lv["sheets"]:
            for b in sh["blocks"]:
                for p in b["pairs"]:
                    for g in p["groups"]:
                        ids["chords"] += g["ids"]
                ids["chords"] += b["shapes"]
                for ln in b["lines"]:
                    ids["chords"] += ln["chords"]
                for _, bm in b["benchmarks"]:
                    ids["chords"] += bm["chords"]
                    if bm.get("scale"):
                        ids["scales"].append(bm["scale"])
                if b["scale"]:
                    ids["scales"].append(b["scale"])
                if b["song"]:
                    ids["songs"].append(b["song"]["id"])
        out = {}
        for k, store in (("chords", self.chords), ("scales", self.scales), ("songs", self.songs)):
            seen = []
            for i in ids[k]:
                if i in store and i not in seen:
                    seen.append(i)
            out[k] = seen
        return out

    def flashcard_deck(self, lv):
        """The level's chord flashcards, in order, as (chord id, deck tag): first the level's
        flashcards.known (tag "known"), then every chord of its chord page and session sheets
        (level_refs), any other chord a sheet's back draws, the chords of its core songs (chord row,
        then alt_voicings), then flashcards.extra (tag "L<number>"). One card per voicing id."""
        from . import sheets  # noqa: E402  (sheets imports this module)
        tag = "L%d" % lv["number"]
        ids = [(i, "known") for i in lv["flashcards"]["known"]]
        refs = self.level_refs(lv)
        ids += [(i, tag) for i in refs["chords"]]
        for sh in lv["sheets"]:
            ids += [(i, tag) for i in sorted(sheets.drawn_chords(sheets.back_items(self, lv, sh)))]
        for sid in refs["songs"]:
            s = self.songs[sid]
            if s.get("role") == "core":
                ids += [(i, tag) for i in s["chords"].values()]
                ids += [(i, tag) for g in s["alt_voicings"] for i in g["chords"]]
        ids += [(i, tag) for i in lv["flashcards"]["extra"]]
        out, seen = [], set()
        for i, t in ids:
            if i in self.chords and i not in seen:
                seen.add(i)
                out.append((i, t))
        return out

    def samples(self):
        out = []
        for kind, store in (("chord", self.chords), ("scale", self.scales), ("song", self.songs), ("level", self.levels)):
            out += ["%s %s (%s)" % (kind, e["id"], e["file"]) for e in store.values() if e.get("sample")]
        return out
