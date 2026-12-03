"""Inline SVG renderers: chord boxes, fretboard/scale diagrams, bar grids.

All colours come from CSS classes defined in static/style.css so the same SVG
is correct in light mode, dark mode and print:

    .ink   fill = text colour          .stk  stroke = text colour
    .bgf   fill = page background      .mut  fill = muted text colour
    .faint fill = rule colour          .mstk stroke = muted colour

Presentation attributes (fill="#000" etc.) are kept as a fallback for viewers
without the stylesheet. Roots are always drawn as squares (never by colour).
"""

from html import escape

from . import theory as T

FONT = "font-family=\"-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,'Liberation Sans',sans-serif\""


def _f(x):
    return ("%.1f" % x).rstrip("0").rstrip(".")


def _svg(w, h, body, label, cls, fixed=False):
    size = 'width="%s" height="%s"' % (_f(w), _f(h))
    return ('<svg class="%s" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %s %s" %s '
            'role="img" aria-label="%s" %s><title>%s</title>%s</svg>'
            % (cls, _f(w), _f(h), size, escape(label), FONT, escape(label), "".join(body)))


def _text(x, y, s, size, cls="ink", anchor="middle", weight="normal", extra=""):
    return ('<text x="%s" y="%s" font-size="%s" text-anchor="%s" font-weight="%s" class="%s" fill="#000"%s>%s</text>'
            % (_f(x), _f(y), _f(size), anchor, weight, cls, extra, escape(str(s))))


def _line(x1, y1, x2, y2, w, cls="stk", extra=""):
    return ('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke-width="%s" class="%s" stroke="#000"%s/>'
            % (_f(x1), _f(y1), _f(x2), _f(y2), _f(w), cls, extra))


def _dot(cx, cy, r, root, filled=True):
    """Filled circle, or filled square for a root. filled=False -> ring."""
    if root:
        s = r * 0.92
        if filled:
            return ('<rect x="%s" y="%s" width="%s" height="%s" rx="2" class="ink" fill="#000"/>'
                    % (_f(cx - s), _f(cy - s), _f(2 * s), _f(2 * s)))
        return ('<rect x="%s" y="%s" width="%s" height="%s" rx="1.5" class="bgf stk" fill="#fff" stroke="#000" stroke-width="1.6"/>'
                % (_f(cx - s), _f(cy - s), _f(2 * s), _f(2 * s)))
    if filled:
        return '<circle cx="%s" cy="%s" r="%s" class="ink" fill="#000"/>' % (_f(cx), _f(cy), _f(r))
    return ('<circle cx="%s" cy="%s" r="%s" class="bgf stk" fill="#fff" stroke="#000" stroke-width="1.6"/>'
            % (_f(cx), _f(cy), _f(r)))


# ------------------------------------------------------------------ chord box

def chord_svg(ch, labels="intervals", size="normal", marks=None):
    """Vertical chord box. Low E string on the LEFT, nut at the TOP.

    labels: "intervals" (R, 3, ♭7 under each string), "notes" (note names),
            "fingers" (finger numbers under strings, dots left blank),
            "none".
    Dots show finger numbers (except labels="fingers"). Root notes are squares.
    size "compact": tight margins and bigger dots and numbers for the same printed width (session-sheet backs).
    marks: {"ring": {(string index 0-5, fret)}, "ghost": [(string index, fret, finger)]} — a thick ring round a
    dot whose finger has just arrived, a dashed circle where a finger has just lifted off.
    """
    compact = size == "compact"
    if compact:
        S, F, r = 19, 23, 9.2
    else:
        S, F, r = 22, 26, 8.6
    nf, base = ch["nfrets"], ch["base_fret"]
    left = 27 if compact else 42
    top = 27 if compact else 34
    bottom = 24 if labels != "none" else (5 if compact else 8)
    W = left + 5 * S + (11 if compact else 18)
    H = top + nf * F + bottom
    X = lambda i: left + i * S  # noqa: E731  (i = 0 low E .. 5 high E)
    Y = lambda f: top + (f - base + 0.5) * F  # noqa: E731
    body = []
    root_pc = None if "1" in ch["omits"] else T.pc(ch["root"])
    # frets
    for k in range(nf + 1):
        body.append(_line(X(0), top + k * F, X(5), top + k * F, 1.2))
    for i in range(6):
        body.append(_line(X(i), top, X(i), top + nf * F, 1.2))
    if base == 1:
        body.append('<rect x="%s" y="%s" width="%s" height="5" class="ink" fill="#000"/>'
                    % (_f(X(0) - 0.6), _f(top - 5), _f(5 * S + 1.2)))
    else:
        body.append(_text(left - r - (1.5 if compact else 3), Y(base) + 4.5, "%dfr" % base, 10.5 if compact else 12.5,
                          anchor="end", weight="700" if compact else "600"))
    # open / muted markers
    for i, s in enumerate(ch["sounding"]):
        cx, cy = X(i), top - (12.5 if compact else 15)
        if s is None:
            d = 4.6
            body.append(_line(cx - d, cy - d, cx + d, cy + d, 1.7))
            body.append(_line(cx - d, cy + d, cx + d, cy - d, 1.7))
        elif s["fret"] == 0:
            body.append(_dot(cx, cy, 5.2, s["pc"] == root_pc, filled=False))
    # barres
    fs = 14.5 if compact else 12
    covered = set()
    for b in ch["barres"]:
        x1, x2 = X(6 - b["hi"]), X(6 - b["lo"])
        cy = Y(b["fret"])
        body.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" class="ink" fill="#000"/>'
                    % (_f(x1 - r), _f(cy - r), _f(x2 - x1 + 2 * r), _f(2 * r), _f(r)))
        on_bar = [6 - sn for sn in range(b["lo"], b["hi"] + 1) if ch["frets"][6 - sn] == b["fret"]]
        roots = [i for i in on_bar if ch["sounding"][i]["pc"] == root_pc]
        for i in on_bar:
            covered.add((i, b["fret"]))
        for i in roots:  # roots under a barre: a small square "window" in the bar
            body.append('<rect x="%s" y="%s" width="7" height="7" class="bgf" fill="#fff"/>' % (_f(X(i) - 3.5), _f(cy - 3.5)))
        if labels != "fingers" and b.get("finger"):
            free = [i for i in range(6 - b["hi"], 6 - b["lo"] + 1) if i not in roots]
            mid = (x1 + x2) / 2
            fx = min((X(i) for i in free), key=lambda x: abs(x - mid)) if free else mid
            body.append(_text(fx, cy + (5 if compact else 4.3), b["finger"], fs, cls="bgf", weight="700"))
    # fretted dots
    for i, s in enumerate(ch["sounding"]):
        if not s or s["fret"] == 0:
            continue
        cx, cy = X(i), Y(s["fret"])
        is_root = s["pc"] == root_pc
        if (i, s["fret"]) in covered:
            continue
        body.append(_dot(cx, cy, r, is_root))
        fg = ch["fingers"][i] if ch["fingers"] else None
        if fg and labels != "fingers":
            body.append(_text(cx, cy + (5 if compact else 4.3), fg, fs, cls="bgf", weight="700"))
    # what just moved: rings round arriving fingers, dashed circles where a finger lifted off
    if marks:
        rings = set(marks.get("ring", ()))
        for b in ch["barres"]:  # a finger that has just laid a barre: outline the whole bar
            on = {(6 - sn, b["fret"]) for sn in range(b["lo"], b["hi"] + 1) if ch["frets"][6 - sn] == b["fret"]}
            if on and on <= rings:
                rings -= on
                x1, x2 = X(6 - b["hi"]), X(6 - b["lo"])
                body.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" class="stk" fill="none" stroke="#000" '
                            'stroke-width="2.3"/>' % (_f(x1 - r - 3.4), _f(Y(b["fret"]) - r - 3.4), _f(x2 - x1 + 2 * r + 6.8),
                                                      _f(2 * r + 6.8), _f(r + 3.4)))
        for i, f in sorted(rings):
            if ch["frets"][i] != f:
                continue
            body.append('<circle cx="%s" cy="%s" r="%s" class="stk" fill="none" stroke="#000" stroke-width="2.3"/>'
                        % (_f(X(i)), _f(Y(f)), _f(r + 3.6)))
        for i, f, fg in marks.get("ghost", ()):
            if not (base <= f < base + nf):
                continue
            body.append('<circle cx="%s" cy="%s" r="%s" class="bgf stk" fill="#fff" stroke="#000" stroke-width="1.5" '
                        'stroke-dasharray="3 2.2"/>' % (_f(X(i)), _f(Y(f)), _f(r - 0.6)))
            body.append(_text(X(i), Y(f) + 4.3, fg, fs - 2, cls="mut", weight="700"))
    # labels under strings
    if labels != "none":
        ly = top + nf * F + 17
        for i, s in enumerate(ch["sounding"]):
            if labels == "fingers":
                v = (ch["fingers"][i] if ch["fingers"] else None) or ("" if s is None else ("0" if s["fret"] == 0 else ""))
            elif s is None:
                v = ""
            elif labels == "notes":
                v = T.pretty_acc(s["name"])
            else:
                v = T.pretty_interval(s["token"]) if s["token"] else "?"
            if v:
                body.append(_text(X(i), ly, v, 12.5, cls="mut", weight="600"))
    label = "%s chord diagram: %s" % (ch["name"], " ".join("x" if f is None else str(f) for f in ch["frets"]))
    cls = "dg chordbox" + (" large" if size == "large" else "") + (" compact" if compact else "")
    return _svg(W, H, body, label, cls)


# ------------------------------------------------------------------ fretboard

INLAYS = {3, 5, 7, 9, 15, 17, 19, 21}


def neck_svg(sc, stage=None):
    """Horizontal fretboard. High E string on TOP (like tab), low E at the bottom,
    nut on the left, fret numbers below. Roots are filled squares; other notes are
    rings. Labels inside dots: intervals, note names or none (sc["labels"]).

    stage (playable positions only): "octave" draws only the one octave from START, every dot solid and labelled
    with its degree (1 2 3 … 1), which is the playing order; "position" draws every dot with its degree, the
    octave from START solid and the notes above and below it hollow."""
    lo, hi = sc["window"]
    run = sc.get("run")
    if not run:
        stage = None
    shown = sc["dots"]
    if stage == "octave":
        shown = {}
        for sn, f in run["octave"]:
            shown.setdefault(sn, []).append(f)
    in_octave = set(run["octave"]) if stage else set()
    label_side = None
    if run:
        # the START label goes in an empty cell beside the start dot; widen the window by a fret if it must
        ssn, sf = run["start"]
        used = sc["dots"].get(ssn, [])
        if sf == 0 or (sf + 1 <= hi and sf + 1 not in used):
            label_side = "right"
        elif sf - 1 >= max(lo, 1) and sf - 1 not in used:
            label_side = "left"
        elif sf + 1 > hi and hi < 24:
            hi, label_side = hi + 1, "right"
        elif sf - 1 >= 1 and sf - 1 < lo:
            lo, label_side = sf - 1, "left"
        else:
            label_side = "right"  # both neighbours hold dots: overlap is unavoidable
    first = max(lo, 1)
    ncell = hi - first + 1
    FW = 46 if ncell <= 6 else 42
    SG = 23
    r = 9.8
    show_open = lo == 0
    pad = 22 if run else 0  # room for the "fret" / "finger" row labels
    names_x = 12 + pad
    left = 30 + pad + (30 if show_open else 0)
    top = 16
    W = left + ncell * FW + 12 + (12 if run else 0)
    H = top + 5 * SG + 34 + (17 if run else 0)
    tun = sc["tuning"]
    Ys = lambda sn: top + (sn - 1) * SG  # noqa: E731  string 1 (high) on top
    Xc = lambda f: (left - 17) if f == 0 else left + (f - first + 0.5) * FW  # noqa: E731
    body = []
    # inlays (faint)
    def has(sn, f):
        return f in shown.get(sn, [])
    for f in range(first, hi + 1):
        if f in INLAYS:
            if has(3, f) or has(4, f):
                continue
            body.append('<circle cx="%s" cy="%s" r="4.5" class="faint" fill="#ddd"/>' % (_f(Xc(f)), _f((Ys(3) + Ys(4)) / 2)))
        elif f % 12 == 0:
            for a, yy in ((2, (Ys(2) + Ys(3)) / 2), (4, (Ys(4) + Ys(5)) / 2)):
                if has(a, f) or has(a + 1, f):
                    continue
                body.append('<circle cx="%s" cy="%s" r="4.5" class="faint" fill="#ddd"/>' % (_f(Xc(f)), _f(yy)))
    # strings
    for sn in range(1, 7):
        body.append(_line(left - (30 if show_open else 0) + 4, Ys(sn), left + ncell * FW, Ys(sn), 1 + (sn - 1) * 0.16))
        body.append(_text(names_x, Ys(sn) + 4, T.pretty_acc(tun[6 - sn]), 11, cls="mut", weight="600"))
    # frets / nut
    for k in range(ncell + 1):
        x = left + k * FW
        w = 5 if (k == 0 and first == 1) else 1.2
        body.append(_line(x, Ys(1) - (0.5 if w > 2 else 0), x, Ys(6) + (0.5 if w > 2 else 0), w))
    # fret numbers
    ny = Ys(6) + 26
    for f in range(first, hi + 1):
        bold = f in INLAYS or f % 12 == 0
        body.append(_text(Xc(f), ny, f, 11.5, cls="ink" if bold else "mut", weight="700" if bold else "normal"))
    if show_open:
        body.append(_text(Xc(0), ny, "0", 11.5, cls="mut"))
    if run:
        # finger row: one finger per fret of the hand position; string numbers at the right
        fy = ny + 17
        body.append(_text(2, ny, "fret", 10, cls="mut", anchor="start"))
        body.append(_text(2, fy, "finger", 10, cls="ink", anchor="start", weight="700"))
        for f in range(max(first, run["base"]), min(hi, run["base"] + 3) + 1):
            body.append(_text(Xc(f), fy, f - run["base"] + 1, 12, weight="700"))
        for sn in range(1, 7):
            body.append(_text(left + ncell * FW + 12, Ys(sn) + 4, sn, 10, cls="mut", weight="600"))
        # START: a ring round the lowest root, and the word in a free cell beside it
        ssn, sf = run["start"]
        sx, sy = Xc(sf), Ys(ssn)
        body.append('<circle cx="%s" cy="%s" r="%s" class="stk" fill="none" stroke="#000" stroke-width="2.2"/>'
                    % (_f(sx), _f(sy), _f(r + 4.6)))
        if label_side == "right":
            tx, anchor = sx + r + 6.5, "start"
        else:
            tx, anchor = sx - r - 6.5, "end"
        tw = 31
        body.append('<rect x="%s" y="%s" width="%s" height="12" rx="2" class="bgf" fill="#fff"/>'
                    % (_f(tx - (0 if anchor == "start" else tw) - 1), _f(sy - 6), _f(tw + 2)))
        body.append(_text(tx, sy + 3.6, "START", 9.5, anchor=anchor, weight="800"))
    # dots
    root = T.pc(sc["root"])
    for sn, frets in shown.items():
        for f in frets:
            p = (T.pc(tun[6 - sn]) + f) % 12
            cx, cy = Xc(f), Ys(sn)
            is_root = p == root
            solid = ((sn, f) in in_octave) if stage else is_root
            body.append(_dot(cx, cy, r, is_root, filled=solid))
            if run and (sn, f) in run["marked"]:
                # finger badge for a note played off the finger row (stretch/shift)
                bx, by = cx + r + 2, cy - r + 1.5
                body.append('<rect x="%s" y="%s" width="12" height="13" rx="2" class="ink" fill="#000"/>'
                            % (_f(bx - 6), _f(by - 6.5)))
                body.append(_text(bx, by + 4, run["fingers"][(sn, f)], 11, cls="bgf", weight="800"))
            if stage:
                lab = run["degree"][(sn, f)]
            elif sc["labels"] == "notes":
                lab = T.pretty_acc(sc["names"].get(p, T.pc_name(p)))
            elif sc["labels"] == "intervals":
                lab = T.pretty_interval(sc["tokens"].get(p, "?"))
            else:
                lab = ""
            if lab:
                fs = (12.5 if len(lab) == 1 else 10.5) if stage else (10.5 if len(lab) <= 2 else 8.8)
                body.append(_text(cx, cy + (4.4 if stage else 3.8), lab, fs, cls="bgf" if solid else "ink", weight="700"))
    label = "%s fretboard diagram, frets %d to %d%s" % (sc.get("name") or sc["root"], lo, hi,
                                                       {"octave": ", one octave", "position": ", whole position"}.get(stage, ""))
    return _svg(W, H, body, label, "dg neck" + ((" stage-" + stage) if stage else ""))


# ------------------------------------------------------------------ TAB

TAB_CW = 19  # one note column, in SVG units (the page prints TAB at a fixed 112 units per inch)


def tab_width(rows):
    return 22 + max(sum(len(seq) for _, seq in row) * TAB_CW + (len(row) - 1) * 8 for row in rows) + 8


def tab_svg(rows, tuning, degree=None, label="TAB"):
    """Six-line guitar TAB of a route, one note per column, read left to right, staff after staff.

    rows: staves, each a list of segments [("up from START", [(string, fret), …]), ("down", […]), …]; a thin bar
    and the segment's name separate segments. degree: {(string, fret): "1"} prints each note's number under the
    staff (what to say). High E on the top line, as in every TAB."""
    CW, SG, left, top = TAB_CW, 11, 22, 17
    W = tab_width(rows)
    ST = top + 5 * SG + (19 if degree else 6) + 6  # one staff's height
    H = ST * len(rows)
    body = []
    for r, row in enumerate(rows):
        y0 = r * ST
        Ys = lambda sn: y0 + top + (sn - 1) * SG  # noqa: E731
        n = sum(len(seq) for _, seq in row)
        xe = left + n * CW + (len(row) - 1) * 8 + 4
        for sn in range(1, 7):
            body.append(_line(left - 4, Ys(sn), xe, Ys(sn), 0.8, cls="mstk"))
            name = T.pretty_acc(tuning[6 - sn])
            body.append(_text(9, Ys(sn) + 3.6, name.lower() if sn == 1 and tuning[0] == tuning[5] else name, 9.5,
                              cls="mut", weight="700"))
        body.append(_line(left - 4, Ys(1), left - 4, Ys(6), 1.6))
        body.append(_line(xe, Ys(1), xe, Ys(6), 1.6))
        x = left
        for k, (name, seq) in enumerate(row):
            if k:
                body.append(_line(x - 1, Ys(1), x - 1, Ys(6), 1))
                x += 8
            body.append(_text(x + 1, y0 + top - 7, name, 9.5, anchor="start", weight="700"))
            for sn, f in seq:
                cx = x + CW / 2
                txt = str(f)
                w = 7.5 * len(txt) + 3
                body.append('<rect x="%s" y="%s" width="%s" height="11" class="bgf" fill="#fff"/>'
                            % (_f(cx - w / 2), _f(Ys(sn) - 5.5), _f(w)))
                body.append(_text(cx, Ys(sn) + 4.4, txt, 12.5, weight="700"))
                if degree:
                    body.append(_text(cx, Ys(6) + 16, degree.get((sn, f), ""), 10, cls="mut", weight="700"))
                x += CW
    return _svg(W, H, body, label, "dg tab")


# ------------------------------------------------------------------ bar grid

def _meter(tok):
    """'[11/8=3+3+3+2]' -> (11, 8, [3, 3, 3, 2]) or None (kept here so svg has no model import)."""
    import re
    m = re.match(r"^\[(\d{1,2})/(\d{1,2})(?:=(\d{1,2}(?:\+\d{1,2})*))?\]$", tok)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), ([int(x) for x in m.group(3).split("+")] if m.group(3) else None)


def grid_svg(bars, beats=4, repeat=1, display=None, label="chord progression"):
    """Bar grid, 4 bars per row. `bars` is a list of slot lists (see
    model.parse_bars). `display` maps a symbol to the text shown (default:
    the symbol with ♭/♯). Repeat > 1 draws |: ... :| with "×N".

    A bar starting with a time signature token ("[7/8]", "[11/8=3+3+3+2]")
    switches the meter from that bar on: the signature is drawn stacked at the
    left of the bar, and the slashes show the beats (or one slash per eighth-
    note group, spaced by group length, when a grouping is given)."""
    BW, BH, GAP = 94, 54, 12
    left, right = 8, 8
    top = 17 if repeat > 1 and len(bars) <= 4 else 6
    rows = (len(bars) + 3) // 4
    W = left + 4 * BW + right
    H = top + rows * BH + (rows - 1) * GAP + 6
    disp = display or (lambda s: T.pretty_symbol(s))
    body = []
    prev_last = None
    meter = (beats, 4, None)
    for bi, bar in enumerate(bars):
        show_meter = None
        if bar and _meter(bar[0]):
            new_m = _meter(bar[0])
            bar = bar[1:]
            if new_m != meter or bi == 0:
                show_meter = new_m
            meter = new_m
        row, col = divmod(bi, 4)
        x0 = left + col * BW
        y0 = top + row * (BH + GAP)
        # top & bottom rules of the cell
        body.append(_line(x0, y0, x0 + BW, y0, 0.8, cls="mstk"))
        body.append(_line(x0, y0 + BH, x0 + BW, y0 + BH, 0.8, cls="mstk"))
        # left barline (repeat start on very first bar)
        if bi == 0 and repeat > 1:
            body.append(_line(x0 + 1.5, y0, x0 + 1.5, y0 + BH, 3))
            body.append(_line(x0 + 6, y0, x0 + 6, y0 + BH, 1))
            for dy in (-7, 7):
                body.append('<circle cx="%s" cy="%s" r="2.3" class="ink" fill="#000"/>' % (_f(x0 + 11), _f(y0 + BH / 2 + dy)))
        else:
            body.append(_line(x0, y0, x0, y0 + BH, 1.2))
        last = bi == len(bars) - 1
        end_of_row = col == 3 or last
        if end_of_row:
            xe = x0 + BW
            if last and repeat > 1:
                for dy in (-7, 7):
                    body.append('<circle cx="%s" cy="%s" r="2.3" class="ink" fill="#000"/>' % (_f(xe - 11), _f(y0 + BH / 2 + dy)))
                body.append(_line(xe - 6, y0, xe - 6, y0 + BH, 1))
                body.append(_line(xe - 1.5, y0, xe - 1.5, y0 + BH, 3))
                body.append(_text(xe - 2, y0 - 4, "×%d" % repeat, 12.5, anchor="end", weight="700"))
            elif last:
                body.append(_line(xe - 5, y0, xe - 5, y0 + BH, 1))
                body.append(_line(xe - 1.5, y0, xe - 1.5, y0 + BH, 3))
            else:
                body.append(_line(xe, y0, xe, y0 + BH, 1.2))
        inner_l = x0 + (19 if (bi == 0 and repeat > 1) else 7)
        inner_r = x0 + BW - (19 if (last and repeat > 1) else 7)
        if show_meter:
            mx = inner_l + 5
            body.append(_text(mx, y0 + BH / 2 - 3, show_meter[0], 13, weight="800"))
            body.append(_text(mx, y0 + BH / 2 + 11, show_meter[1], 13, weight="800"))
            inner_l += 13
        if bar == ["%"]:
            body.append(_text((inner_l + inner_r) / 2, y0 + BH / 2 + 8, "%", 24, weight="700"))
            continue
        m = len(bar)
        slot_w = (inner_r - inner_l) / m
        for k, tok in enumerate(bar):
            if tok == ".":
                continue
            s = "N.C." if tok in ("N.C.", "NC") else disp(tok)
            fs = 17 if m == 1 else (15 if m == 2 else 13)
            span = 1
            while k + span < m and bar[k + span] == ".":
                span += 1
            room = slot_w * span - 3
            est = len(s) * fs * 0.62
            fit = ' textLength="%s" lengthAdjust="spacingAndGlyphs"' % _f(room) if est > room else ""
            body.append(_text(inner_l + k * slot_w + 1, y0 + 23, s, fs, anchor="start", weight="700", extra=fit))
        # beat slashes (one per beat, or one per eighth-note group of an odd meter)
        n_beats, _, groups = meter
        if groups:
            unit = (inner_r - inner_l) / sum(groups)
            starts = [sum(groups[:g]) for g in range(len(groups))]
            centres = [inner_l + (st + 0.5) * unit for st in starts]
            for st, g in zip(starts, groups):  # a faint underline shows each group's length
                body.append(_line(inner_l + st * unit + 1.5, y0 + BH - 5, inner_l + (st + g) * unit - 1.5, y0 + BH - 5, 1, cls="mstk"))
        else:
            bw = (inner_r - inner_l) / n_beats
            centres = [inner_l + (b + 0.5) * bw for b in range(n_beats)]
        sl = 3.5 if len(centres) <= 6 else 2.2
        for cx in centres:
            body.append(_line(cx - sl, y0 + BH - 9, cx + sl, y0 + BH - 25, 1.6, cls="mstk"))
        prev_last = bar
    del prev_last
    return _svg(W, H, body, label, "dg grid")
