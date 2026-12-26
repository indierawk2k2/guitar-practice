"""HTML building blocks shared by the page generator and the shortcodes."""

import re
from html import escape

from . import svg
from . import theory as T


def rel(depth):
    return "../" * depth


def inline(text):
    """Plain text from JSON -> safe HTML. Supports **bold** and *italic* only."""
    s = escape(text)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return s


def sample_badge(e):
    return ' <span class="badge sample">SAMPLE</span>' if e.get("sample") else ""


def chord_href(depth, cid):
    return "%schords/index.html#chord-%s" % (rel(depth), cid)


def scale_href(depth, sid):
    return "%sscales/index.html#scale-%s" % (rel(depth), sid)


def song_href(depth, sid):
    return "%ssongs/%s.html" % (rel(depth), sid)


def level_href(depth, lid):
    return "%spractice/%s.html" % (rel(depth), lid)


def chord_figure(ch, depth, labels="intervals", size="normal", link=True, detail=False, marks=None, sub=None):
    """sub: a small second caption line under the name (the CAGED shape on a side-packet back)."""
    pic = svg.chord_svg(ch, labels=labels, size=size, marks=marks)
    if link:
        pic = '<a href="%s" class="dg-link">%s</a>' % (chord_href(depth, ch["id"]), pic)
    nm = T.pretty_symbol(ch["name"])
    cap = '<span class="cname%s">%s</span>' % (" long" if len(nm) > 8 else "", escape(nm))
    if sub:
        cap += '<span class="cshape">%s</span>' % escape(sub)
    if detail:
        cap += '<span class="cmeta">%s</span>' % escape(T.pretty_formula(ch["formula"]))
    return '<figure class="chord%s">%s<figcaption>%s</figcaption></figure>' % (
        {"large": " large", "compact": " compact"}.get(size, ""), pic, cap)


def shape_name(ch):
    """The CAGED shape a major or minor voicing is, from its tags: 'E shape', 'G shape', or for an open C, A, G,
    E or D chord 'C shape (open)'. '' when it is none of the five."""
    tags = ch.get("tags", [])
    for t in tags:
        if len(t) == 7 and t.endswith("-shape") and t[0] in "CAGED":
            return "%s shape" % t[0]
    if "open" in tags and ch.get("quality") in ("maj", "m") and ch["root"] in ("C", "A", "G", "E", "D") \
            and not ch.get("bass"):
        return "%s shape (open)" % ch["root"]
    return ""


def chord_row(chs, depth, labels="intervals", size="normal"):
    cls = "chord-row compact" if labels == "none" else "chord-row"
    return '<div class="%s">%s</div>' % (cls, "".join(chord_figure(c, depth, labels, size) for c in chs))


MAP_NOTE = "Map — for finding notes, not for running up and down."


STAGE_HEAD = {
    "octave": "Stage 1 · one octave",
    "position": "Stage 2 · the whole position",
}


def degree_legend(sc):
    """'1 = C · 2 = D · 3 = E …' (the numbers in the dots, as notes)."""
    return " · ".join("%s = %s" % (T.pretty_interval(t, False), T.pretty_acc(n))
                      for t, n in zip(sc["formula"], sc["notes_spelled"]))


def stage_rows(run, stage):
    """The TAB staves of a stage: one octave on one staff (up, back down); the whole position on two (up from
    START; down to the lowest note and back up to the root)."""
    if stage == "octave":
        return [[("up from START", run["octave"]), ("back down to START", list(reversed(run["octave"]))[1:])]]
    rows = [[("up from START to the highest note", run["up"])], [("down to the lowest note", run["down"])]]
    if run["back"]:
        rows[1].append(("back up to the root", run["back"]))
    return rows


def stage_route(sc, stage):
    run = sc["run"]
    nums = " ".join(run["degree"][d] for d in run["octave"])
    if stage == "octave":
        if run["octave_full"]:
            return ("<strong>Play the numbers in order:</strong> %s up from START, then back down to START. "
                    "Only the one octave is drawn." % escape(nums))
        return ("<strong>Play the numbers in order</strong> from START (%s) up to the top note, then back down. "
                "This position has no full octave above START." % escape(nums))
    if stage == "combined":
        return ("<strong>First the solid dots only,</strong> in number order: %s up from START, then back down. "
                "<strong>Then the whole position:</strong> START up to the highest note, down to the lowest, back up "
                "to the root. Hollow = the notes above and below the octave." % escape(nums))
    return ("<strong>Route:</strong> START up to the highest note, down to the lowest, back up to the root. "
            "Solid = the octave from START (%s); hollow = the notes above and below it." % escape(nums))


TAB_PER_IN = 112.0


def tab_html(sc, stage):
    run = sc["run"]
    blocks = []
    for st in (["octave", "position"] if stage == "combined" else [stage]):
        staves = []
        for row in stage_rows(run, st):  # one SVG per staff: side by side where there is room, else stacked
            t = svg.tab_svg([row], sc["tuning"], run["degree"], label="%s, %s, as TAB" % (sc["name"], STAGE_HEAD[st]))
            width = svg.tab_width([row]) / TAB_PER_IN
            staves.append(t.replace('<svg class="dg tab"', '<svg class="dg tab" style="width:%.2fin"' % width, 1))
        head = ('<p class="tab-h">TAB, %s</p>' % ("stage 1 (the solid dots)" if st == "octave" else "stage 2")) \
            if stage == "combined" else ""
        blocks.append('%s<div class="staves">%s</div>' % (head, "".join(staves)))
    return '<div class="tabwrap">%s</div>' % "".join(blocks)


def scale_figure(sc, depth, heading=True, map_note=True, stage="both", meta=True):
    """A scale diagram. A playable position (sc["run"]) is drawn in its stages: "octave" (one octave, the degree
    numbers are the playing order), "position" (every note; the octave solid, the rest hollow), "both" (the two
    diagrams one after the other) or "combined" (where space is short: the whole-position diagram once, with the
    TAB of each stage), each with its route as TAB; then the number legend and any stretches."""
    cap = ""
    if heading and not meta:
        cap = '<figcaption><span class="sname">%s</span></figcaption>' % escape(sc["name"])
    elif heading:
        cap = ('<figcaption><span class="sname">%s</span> <span class="smeta">%s &middot; %s</span></figcaption>'
               % (escape(sc["name"]), escape(T.pretty_formula(sc["formula"])),
                  escape(" ".join(T.pretty_acc(n) for n in sc["notes_spelled"]))))
    if sc.get("run"):
        stages = ["octave", "position"] if stage == "both" else [stage]
        parts = []
        for st in stages:
            head = "Stage 1, then stage 2" if st == "combined" else STAGE_HEAD[st]
            parts.append('<div class="stage %s"><p class="stage-h"><strong>%s.</strong> %s</p><div class="stage-body">'
                         '<div class="scroll neckwrap">%s</div>%s</div></div>'
                         % (st, head, stage_route(sc, st), svg.neck_svg(sc, "position" if st == "combined" else st),
                            tab_html(sc, st)))
        foot = ['<p class="say"><strong>Numbers:</strong> %s</p>' % escape(degree_legend(sc))]
        for n in sc["run"]["notes"]:
            foot.append('<p class="stretch"><strong>Stretch:</strong> %s</p>' % escape(n))
        return '<figure class="scale run">%s%s<div class="sfoot">%s</div></figure>' % (cap, "".join(parts), "".join(foot))
    pic = '<div class="scroll">%s</div>' % svg.neck_svg(sc)
    note = ('<p class="map-note">%s</p>' % MAP_NOTE) if (map_note and sc.get("layout") == "neck") else ""
    return '<figure class="scale">%s%s%s</figure>' % (cap, pic, note)


# The box printed at the top of every packet's scale pages and on the scale library page. Same words everywhere;
# the Learn chapter "Scales to practise" explains each line.
PRACTISE_TITLE = "How to practise a scale"
PRACTISE_LINES = [
    "**Fingers:** one finger per fret — index on the position's lowest fret, then middle, ring, little. "
    "The **finger** row under each diagram says which; 0 = open string, no finger. A small number in a solid box "
    "beside a dot overrides the row: that note is a stretch, explained under the order.",
    "**Order — stage 1, one octave:** start on the ringed root marked **START**. The number in each dot is its "
    "scale degree, and in the one-octave diagram the numbers are also the order: 1 2 3 4 5 6 7 1 up, then back "
    "down to START. **Stage 2, the whole position:** from START up to the highest note, down to the lowest, back up "
    "to the root; solid dots are the octave you know, hollow ones the notes above and below it. "
    "The TAB under each diagram spells out every note in order.",
    "**Pick:** alternate, strictly down-up-down-up, starting with a downstroke, even when you change strings.",
    "**Metronome:** one note per click (quarters) at 60 until it is even and memorised; then two notes per click "
    "(eighths). Raise the tempo only after three clean passes: +4; after a miss: −8.",
    "**Say or sing** each note's number (the number in its dot: 1, 2, 3 …) or its name as you play it, at least on the slow passes.",
    "**Eyes off** your hand once it is memorised.",
    "**Finish on the root,** then strum the key's I chord, so your ear ties the scale to its key.",
    "**When the straight scale is easy:** play it in 3rds (1–3, 2–4, 3–5 …), in groups of three "
    "(1\u20112\u20113, 2\u20113\u20114, 3\u20114\u20115 …), and between the chords of the key — "
    "the scale drills on the Drills page build these in.",
]


def practise_box():
    return ('<div class="practise-box"><h3>%s</h3><ol>%s</ol></div>'
            % (PRACTISE_TITLE, "".join("<li>%s</li>" % inline(x) for x in PRACTISE_LINES)))


def grid_html(bars, beats=4, repeat=1, title=None, note=None):
    h = '<div class="prog">'
    if title:
        h += '<h4 class="prog-title">%s%s</h4>' % (escape(title), (' <span class="rep">play %d times</span>' % repeat) if repeat > 1 else "")
    h += '<div class="scroll">%s</div>' % svg.grid_svg(bars, beats=beats, repeat=repeat,
                                                     label=(title or "Chord progression"))
    if note:
        h += '<p class="prog-note">%s</p>' % inline(note)
    return h + "</div>"


def song_meta(s):
    bits = ["Key of %s" % T.pretty_acc(s["key"])]
    if s.get("capo"):
        bits.append("Capo %d" % s["capo"])
    if s.get("detune"):
        down = s["detune"]
        notes = " ".join(T.pretty_acc(T.pc_name(T.pc(n) - down, prefer_flat=True)) for n in s["tuning"])
        bits.append("Tune down %s (%s); shapes as written" % (
            {1: "a half step", 2: "a whole step"}.get(down, "%d half steps" % down), notes))
    else:
        bits.append(T.tuning_label(s["tuning"]) if s["tuning"] != T.STANDARD_TUNING else "Standard tuning")
    if s.get("tempo"):
        bits.append("♩ = %d" % s["tempo"])
    bits.append(s["time"])
    if s.get("feel"):
        bits.append(s["feel"])
    return " &middot; ".join(escape(b) for b in bits)


def song_badges(s):
    """Level / core-or-alternate / from-the-mixes pills for a song."""
    out = []
    if s.get("level"):
        out.append("Level %d" % s["level"])
    if s.get("role"):
        out.append("Core" if s["role"] == "core" else "Alternate")
    if s.get("mix"):
        out.append("From your mixes")
    return "".join(' <span class="badge%s">%s</span>' % (" core" if b == "Core" else "", escape(b)) for b in out)


def song_sections(s):
    out = []
    if s.get("form_print"):
        out.append('<p class="form"><strong>Form:</strong> %s</p>' % " &rarr; ".join(escape(f) for f in s["form_print"]))
    out.append('<div class="sections">%s</div>' % "".join(
        grid_html(sec["bars"], s["beats"], sec["repeat"], sec["name"], sec["note"]) for sec in s["sections"]))
    return "".join(out)


def song_card(s, proj, depth):
    chords = [proj.chords[c] for c in s["chords"].values() if c in proj.chords]
    return ('<section class="song-card"><h3><a href="%s">%s</a>%s</h3><p class="meta">%s &middot; %s</p>%s%s</section>'
            % (song_href(depth, s["id"]), escape(s["title"]), sample_badge(s), escape(s["artist"]),
               song_meta(s), chord_row(chords, depth, labels="none"), song_sections(s)))


CALLOUTS = {"try": "Try it on the guitar", "why": "Why it's named that", "tip": "Tip"}


def callout_open(kind, title=None):
    return '<aside class="callout %s"><p class="callout-title">%s</p>' % (kind, escape(title or CALLOUTS[kind]))


def checkbox():
    return '<span class="cb" aria-hidden="true"></span>'


def blank(width="5em", label=None):
    return '<span class="blank" style="width:%s"%s></span>' % (width, (' aria-label="%s"' % escape(label)) if label else "")


def metronome_line(m):
    parts = []
    if m.get("start"):
        parts.append("start %d" % m["start"])
    if m.get("target"):
        parts.append("target %d" % m["target"])
    return ('<p class="metro"><span class="metro-icon" aria-hidden="true">♩</span> Metronome: %s &middot; today %s bpm</p>'
            % (" &rarr; ".join(parts), blank("3.2em", "today's tempo")))
