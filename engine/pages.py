"""Generate every HTML page into site/. All links are relative so the site works
from file://, from `build.py serve`, and under a GitHub Pages project sub-path."""

import json
import os
from html import escape

from . import components as C
from . import sheets as sheets_mod
from . import theory as T

# The named drills of the "Changing chords" Learn chapter; a level drill with one of these ids is marked
# "(Ch. N)", N being that chapter's current position in the Learn sequence.
DRILLS_CHAPTER = "changing-chords"
NAMED_DRILLS = {"one-minute", "air-shape", "place-lift", "slow-motion", "anchor", "bass-first", "leave-early",
              "groove-loop", "tempo-ladder", "eyes-closed", "barre-pulse", "random-pairs", "song-loop"}

SCALE_LEGEND = ('Fretboard: high E string on top, low E at the bottom (like TAB); nut on the left; string numbers on '
                'the right. <strong>The number in a dot is its scale degree</strong> (1 = the root, also drawn as a '
                '<span class="sq"></span> square); the ringed 1 is START. <strong>Solid</strong> dots = the octave from '
                'START; <strong>hollow</strong> dots = the rest of the position. Under the fret numbers: which finger '
                'plays each fret. <strong>TAB</strong> under each diagram: six lines = six strings, high E on top; each '
                'number is a fret, played left to right; the small numbers under it are the degrees to say.')

NAV = [("home", "index.html", "Home"), ("learn", "learn/index.html", "Learn"),
       ("chords", "chords/index.html", "Chords"), ("scales", "scales/index.html", "Scales"),
       ("songs", "songs/index.html", "Songs"), ("practice", "practice/index.html", "Practice")]


def load_site(root):
    p = os.path.join(root, "data", "site.json")
    site = {"title": "Guitar Practice", "tagline": ""}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            site.update(json.load(fh))
    return site


def layout(site, title, body, depth, active, body_class=""):
    p = C.rel(depth)
    nav = "".join('<a href="%s%s"%s>%s</a>' % (p, href, ' aria-current="page"' if key == active else "", label)
                  for key, href, label in NAV)
    full_title = title if active == "home" else "%s · %s" % (title, site["title"])
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>%s</title>
<link rel="stylesheet" href="%sstyle.css">
</head>
<body class="%s">
<header class="site-nav"><nav aria-label="Main">%s</nav></header>
<main>
%s
</main>
<footer class="site-foot"><p>%s &middot; generated from plain data files &middot; works offline once loaded</p></footer>
</body>
</html>
""" % (escape(full_title), p, body_class, nav, body, escape(site["title"]))


class SiteWriter:
    def __init__(self, root, proj, chapters, renderer, pdf_links=False):
        self.root = root
        self.out = os.path.join(root, "site")
        self.proj = proj
        self.chapters = chapters
        self.r = renderer
        self.site = load_site(root)
        self.pdf_links = pdf_links
        self.written = []
        self.back_force = {}  # (level id, week, session) -> density 0-4, set by build.py after measuring the print
        self.back_wide = set()  # (level id, week, session) whose print measured a bar running over: songs in one column

    def write(self, relpath, html):
        path = os.path.join(self.out, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        self.written.append(relpath)

    def page(self, relpath, title, body, active, body_class=""):
        depth = relpath.count("/")
        self.write(relpath, layout(self.site, title, body, depth, active, body_class))

    def fragment(self, name, depth):
        """Optional authorable intro fragment content/pages/<name>.html (shortcodes allowed)."""
        rel = os.path.join("content", "pages", name + ".html")
        path = os.path.join(self.root, rel)
        if not os.path.exists(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return self.r.render(fh.read(), rel, depth)

    # ---------------------------------------------------------------- all

    def build_all(self):
        self.home()
        self.learn()
        self.chord_library()
        self.scale_library()
        self.songs()
        self.practice()
        self.play_pages()

    # ---------------------------------------------------------------- home

    def roadmap(self, depth, flashcards=False):
        if not self.proj.levels:
            return "<p>No levels yet.</p>"
        items = []
        for lv in self.proj.levels.values():
            pdf = ""
            if self.pdf_links:
                pdf = ' &middot; <a href="%spdf/%s.pdf">PDF</a>' % (C.rel(depth), lv["id"])
            if flashcards:
                pdf += ' &middot; %s' % self.flashcards_link(lv, depth)
            items.append('<li><a href="%s"><strong>Level %d:</strong> %s</a>%s%s<br><span class="muted">%s</span></li>'
                         % (C.level_href(depth, lv["id"]), lv["number"], escape(lv["title"]), C.sample_badge(lv),
                            pdf, C.inline(lv["summary"])))
        return '<ol class="roadmap">%s</ol>' % "".join(items)

    def home(self):
        body = ['<h1>%s</h1>' % escape(self.site["title"])]
        if self.site.get("tagline"):
            body.append('<p class="lede">%s</p>' % escape(self.site["tagline"]))
        body.append(self.fragment("home", 0))
        body.append("<h2>Roadmap</h2>")
        body.append(self.roadmap(0))
        self.page("index.html", self.site["title"], "\n".join(body), "home", "prose")

    # ---------------------------------------------------------------- learn

    def learn(self):
        items = []
        for c in self.chapters:
            items.append('<li><a href="%s.html">%s</a>%s%s<br><span class="muted">%s</span></li>'
                         % (c["slug"], escape(c["title"]), self._lvl(c), C.sample_badge(c), escape(c["summary"])))
        body = '<h1>Learn</h1>%s<ol class="toc">%s</ol>' % (self.fragment("learn", 1), "".join(items))
        self.page("learn/index.html", "Learn", body, "learn", "prose")
        for n, c in enumerate(self.chapters):
            prev = self.chapters[n - 1] if n > 0 else None
            nxt = self.chapters[n + 1] if n + 1 < len(self.chapters) else None
            html = self.r.render(c["body"], c["file"], 1, c["line_offset"])
            pn = '<nav class="prevnext" aria-label="Chapters">'
            pn += ('<a class="prev" href="%s.html"><span>Previous</span>%s</a>' % (prev["slug"], escape(prev["title"]))) if prev else "<span></span>"
            pn += ('<a class="next" href="%s.html"><span>Next</span>%s</a>' % (nxt["slug"], escape(nxt["title"]))) if nxt else "<span></span>"
            pn += "</nav>"
            head = '<p class="crumb"><a href="index.html">Learn</a>%s</p><h1>%s%s</h1>' % (
                self._lvl(c), escape(c["title"]), C.sample_badge(c))
            if c["summary"]:
                head += '<p class="lede">%s</p>' % escape(c["summary"])
            self.page("learn/%s.html" % c["slug"], c["title"], head + html + pn, "learn", "prose chapter")

    @staticmethod
    def _lvl(c):
        lv = str(c.get("level") or "").strip()
        if not lv:
            return ""
        return ' <span class="badge">%s</span>' % escape(("Level " + lv) if lv.isdigit() else lv)

    # ---------------------------------------------------------------- chords

    def chord_library(self):
        groups = {}
        for ch in self.proj.chords.values():
            groups.setdefault(ch["group"], []).append(ch)
        order = [g for g in T.GROUP_ORDER if g in groups] + sorted(g for g in groups if g not in T.GROUP_ORDER)
        body = ['<h1>Chord library</h1>', self.fragment("chords", 1)]
        body.append('<p class="legend">Low E string on the left, nut at the top. Numbers in dots are fingers '
                    '(1 index … 4 little, T thumb). <span class="sq"></span> square = root. '
                    'Under each string: the interval it plays (R = root). x = don’t play, o = open.</p>')
        body.append('<nav class="jump">%s</nav>' % " ".join('<a href="#g-%s">%s</a>' % (_slug(g), escape(g)) for g in order))
        for g in order:
            body.append('<h2 id="g-%s">%s</h2><div class="card-grid">' % (_slug(g), escape(g)))
            for ch in groups[g]:
                snd = " ".join("x" if s is None else T.pretty_acc(s["name"]) for s in ch["sounding"])
                tags = "".join('<span class="tag">%s</span>' % escape(t) for t in ch["tags"])
                body.append(
                    '<article class="chord-card" id="chord-%s">%s<div class="cinfo"><h3>%s%s</h3>'
                    '<p><span class="k">Formula</span> %s</p><p><span class="k">Notes</span> %s</p>'
                    '<p><span class="k">Strings 6→1</span> %s</p>%s%s%s</div></article>'
                    % (ch["id"], C.chord_figure(ch, 1, link=False).replace("<figcaption>", '<figcaption class="vh">'),
                       escape(T.pretty_symbol(ch["name"])), C.sample_badge(ch),
                       escape(T.pretty_formula(ch["formula"])) + ((" (no %s)" % ", ".join(T.pretty_interval(o, False) for o in ch["omits"])) if ch["omits"] else ""),
                       escape(" ".join(T.pretty_acc(n) for n in ch["notes_spelled"])), escape(snd),
                       ('<p><span class="k">Tuning</span> %s</p>' % escape(T.tuning_label(ch["tuning"])))
                       if ch["tuning"] != T.STANDARD_TUNING else "",
                       ('<p class="tags">%s</p>' % tags) if tags else "",
                       ('<p class="cnote">%s</p>' % C.inline(ch["notes"])) if ch["notes"] else ""))
            body.append("</div>")
        self.page("chords/index.html", "Chord library", "\n".join(body), "chords", "wide")

    # ---------------------------------------------------------------- scales

    def scale_library(self):
        body = ['<h1>Scales &amp; fretboard</h1>', self.fragment("scales", 1),
                C.practise_box(),
                '<p class="legend">%s Wide diagrams scroll sideways.</p>' % SCALE_LEGEND]
        for sc in self.proj.scales.values():
            body.append('<section class="scale-entry" id="scale-%s"><h2>%s%s</h2><p class="meta">%s%s &middot; Formula %s &middot; Notes %s</p>%s%s</section>'
                        % (sc["id"], escape(sc["name"]), C.sample_badge(sc),
                           escape(sc["scale"]) + (" &middot; " + escape(sc["position"]) if sc["position"] else ""),
                           " &middot; frets %d–%d" % tuple(sc["window"]),
                           escape(T.pretty_formula(sc["formula"])),
                           escape(" ".join(T.pretty_acc(n) for n in sc["notes_spelled"])),
                           C.scale_figure(sc, 1, heading=False),
                           ('<p>%s</p>' % C.inline(sc["description"])) if sc["description"] else ""))
        self.page("scales/index.html", "Scales & fretboard", "\n".join(body), "scales", "wide")

    # ---------------------------------------------------------------- songs

    def song_sheet(self, s, depth, heading_level=1):
        chords = [self.proj.chords[c] for c in s["chords"].values() if c in self.proj.chords]
        h = "h%d" % heading_level
        out = ['<%s class="song-title">%s%s%s</%s>' % (h, escape(s["title"]), C.sample_badge(s), C.song_badges(s), h),
               '<p class="meta"><strong>%s</strong> &middot; %s</p>' % (escape(s["artist"]), C.song_meta(s)),
               '<div class="song-chords">%s' % C.chord_row(chords, depth, labels="none")]
        for g in s["alt_voicings"]:
            gch = [self.proj.chords[c] for c in g["chords"] if c in self.proj.chords]
            out.append('<div class="alt-voicings"><p class="alt-label"><strong>%s</strong>%s</p>%s</div>'
                       % (C.inline(g["label"]), (": " + C.inline(g["note"])) if g["note"] else "",
                          C.chord_row(gch, depth, labels="none")))
        out.append("</div>")
        out.append(C.song_sections(s))
        teach = ['<p><strong>Why this song:</strong> %s</p>' % C.inline(s["why"]),
                 '<p><strong>The hard change:</strong> %s</p>' % C.inline(s["hard_change"])]
        if s.get("theory"):
            teach.append('<p><strong>Theory:</strong> %s</p>' % C.inline(s["theory"]))
        if s["steps"]:
            teach.append('<p class="steps-h"><strong>Learn it in %d steps:</strong></p><ol class="steps">%s</ol>'
                         % (len(s["steps"]), "".join("<li>%s</li>" % C.inline(t) for t in s["steps"])))
        if s["tips"]:
            teach.append("<ul>%s</ul>" % "".join("<li>%s</li>" % C.inline(t) for t in s["tips"]))
        if s.get("caveat"):
            teach.append('<p class="caveat"><strong>Caveat:</strong> %s</p>' % C.inline(s["caveat"]))
        out.append('<div class="teach">%s</div>' % "".join(teach))
        if s["sources"]:
            out.append('<p class="sources noprint">Sources: %s</p>' % " &middot; ".join(
                '<a href="%s" rel="noopener">%s</a>' % (escape(u, quote=True), escape(_host(u))) for u in s["sources"]))
        return "".join(out)

    def songs(self):
        by_level = {}
        for s in self.proj.songs.values():
            by_level.setdefault(s.get("level") or 0, []).append(s)
        role_order = {"core": 0, "alternate": 1}
        body = ['<h1>Songs</h1>', self.fragment("songs", 1),
                '<p class="muted">Chord charts only — no lyrics. Each chart prints on one page. '
                '<span class="badge core">Core</span> songs are the ones each level is built around; '
                '<span class="badge">Alternate</span> songs teach the same things. '
                '<span class="badge">From your mixes</span> marks songs from your own mixes. '
                'Within each level, songs run from easiest to hardest. '
                '<a href="../play/index.html">Play along</a> with any of them: chords, strum and sections in time, '
                'with a metronome or your own recording.</p>']
        levels = sorted(by_level)
        if len(levels) > 1:
            body.append('<nav class="jump">%s%s</nav>' % (" ".join(
                '<a href="#level-%d">%s</a>' % (n, ("Level %d" % n) if n else "Other") for n in levels),
                ' <a href="#next-up">Next up</a>' if self.proj.bench else ""))
        for n in levels:
            songs = sorted(by_level[n], key=lambda s: (s.get("order", 99), role_order.get(s.get("role"), 2)))
            lv = next((l for l in self.proj.levels.values() if l["number"] == n), None)
            head = ("Level %d" % n) if n else "Other songs"
            if lv and not lv.get("sample"):
                head += ': <a href="%s">%s</a>' % (C.level_href(1, lv["id"]), escape(lv["title"]))
            items = []
            for s in songs:
                items.append('<li><a href="%s.html"><strong>%s</strong></a> — %s%s%s<br><span class="muted">%s &middot; chords: %s</span></li>'
                             % (s["id"], escape(s["title"]), escape(s["artist"]), C.sample_badge(s),
                                C.song_badges(dict(s, level=None)), C.song_meta(s),
                                escape(", ".join(T.pretty_symbol(k) for k in s["chords"]))))
            body.append('<h2 id="level-%d">%s</h2><ul class="toc">%s</ul>' % (n, head, "".join(items)))
        if self.proj.bench:
            items = "".join('<li><strong>%s</strong> — %s%s%s<br><span class="muted">%s</span></li>'
                            % (escape(b["title"]), escape(b["artist"]),
                               (' <span class="badge">%s</span>' % escape(b["level"])) if b.get("level") else "",
                               ' <span class="badge">From your mixes</span>' if b.get("mix") else "",
                               C.inline(b["teaches"])) for b in self.proj.bench)
            body.append('<h2 id="next-up">Next up</h2><p class="muted">Songs on the bench: good candidates whose '
                        'charts aren’t verified yet, so there are no charts for them here.</p><ul class="toc">%s</ul>' % items)
        self.page("songs/index.html", "Songs", "\n".join(body), "songs", "prose")
        for s in self.proj.songs.values():
            pdf = ""
            if self.pdf_links:
                pdf = ' <a href="../pdf/song-%s.pdf">Download PDF</a>' % s["id"]
            body = ('<p class="crumb noprint"><a href="index.html">Songs</a> &middot; <a href="../play/%s.html">'
                    '<strong>Play along</strong></a></p>'
                    '<p class="print-hint noprint">Prints on one US Letter page.%s</p>'
                    '<article class="sheet song-sheet">%s</article>' % (s["id"], pdf, self.song_sheet(s, 1)))
            self.page("songs/%s.html" % s["id"], s["title"], body, "songs", "wide packet")

    # ---------------------------------------------------------------- practice

    def practice(self):
        body = ('<h1>Practice</h1>%s<h2>Levels</h2>%s<p class="muted">%s</p>%s%s'
                % (self.fragment("practice", 1), self.roadmap(1, flashcards=True), FLASHCARD_HOWTO,
                   self.packets_list(1), PLAY_LINK))
        self.page("practice/index.html", "Practice", body, "practice", "prose")
        for pk in self.proj.packets.values():
            self.page("practice/%s.html" % pk["id"], pk["title"], self.packet_page(pk), "practice", "wide packet")
        for lv in self.proj.levels.values():
            self.page("practice/%s.html" % lv["id"], "Level %d: %s" % (lv["number"], lv["title"]),
                      self.level_page(lv), "practice", "wide packet")
            self.page("practice/%s.html" % flashcards_name(lv), "Level %d chord flashcards" % lv["number"],
                      self.flashcards_page(lv), "practice", "wide packet flashcards")
            for w in range(1, len(lv["week_plan"]) + 1):
                self.page("practice/%s-week-%d.html" % (lv["id"], w),
                          "Level %d, week %d" % (lv["number"], w), self.week_page(lv, w), "practice", "wide packet")

    # ---------------------------------------------------------------- play along (screen only; static/player.js)

    def level_play(self, lv):
        """On the level page (screen only): play-along links for the level's songs."""
        ids = [i for i in self.proj.level_refs(lv)["songs"] if i in self.proj.songs]
        if not ids:
            return ""
        return ('<p class="print-hint"><strong><a href="../play/index.html">Play along</a></strong> with this level’s '
                'songs (chords, strum and sections in time, slowed down and looped): %s</p>'
                % " &middot; ".join('<a href="../play/%s.html">%s</a>' % (i, escape(self.proj.songs[i]["title"])) for i in ids))

    def play_data(self, s):
        """Everything the player needs for one song, as JSON (see engine/play.py for the bar format)."""
        from . import svg
        p = s["play"]
        diagrams, names = {}, {}
        for sym in p["symbols"]:
            names[sym] = T.pretty_symbol(sym)
            ch = self.proj.chords.get(s["chords"].get(sym))
            if ch:
                diagrams[sym] = svg.chord_svg(ch, labels="none")
        st = s.get("strum") or {}
        d = {"id": s["id"], "title": s["title"], "tempo": p["tempo"], "qpb": p["qpb"], "time": p["time"],
             "bars": p["bars"], "occs": p["occs"], "lines": p["lines"], "meters": p["meters"], "strums": p["strums"],
             "names": names, "diagrams": diagrams, "timing": p["timing"], "formConfidence": s["form_confidence"],
             "strumStyle": st.get("style", "")}
        return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    @staticmethod
    def play_setup(s):
        bits = []
        if s.get("capo"):
            bits.append("Capo %d: chord shapes as written, sounding in %s" % (s["capo"], T.pretty_acc(s["key"])))
        if s.get("detune"):
            down = s["detune"]
            notes = " ".join(T.pretty_acc(T.pc_name(T.pc(n) - down, prefer_flat=True)) for n in s["tuning"])
            bits.append("Tune down %s (%s); shapes as written" % ({1: "a half step", 2: "a whole step"}.get(down, "%d half steps" % down), notes))
        elif s["tuning"] != T.STANDARD_TUNING:
            bits.append("Tuning: " + T.tuning_label(s["tuning"]))
        return " · ".join(bits)

    def play_pages(self):
        by_level = {}
        for s in self.proj.songs.values():
            by_level.setdefault(s.get("level") or 0, []).append(s)
        role_order = {"core": 0, "alternate": 1}
        body = ['<p class="crumb"><a href="../songs/index.html">Songs</a> &middot; <a href="../practice/index.html">Practice</a></p>',
                '<h1>Play along</h1>', self.fragment("play", 1)]
        body.append(RECORDINGS_HTML % self.rec_folder_html())
        rec = []
        for n in sorted(by_level):
            songs = sorted(by_level[n], key=lambda s: (s.get("order", 99), role_order.get(s.get("role"), 2)))
            lv = next((l for l in self.proj.levels.values() if l["number"] == n), None)
            head = ("Level %d" % n) if n else "Other songs"
            if lv:
                head += ': <a href="%s">%s</a>' % (C.level_href(1, lv["id"]), escape(lv["title"]))
            items = []
            for s in songs:
                expect = (s.get("recording") or {}).get("file", "")
                rec.append({"id": s["id"], "title": s["title"], "artist": s["artist"], "level": s.get("level") or 0,
                            "file": expect})
                st = s.get("strum") or {}
                kind = ("suggested strum" if st.get("style", "strum") == "strum" else st["style"]) if st else "no strum"
                approx = ' <span class="badge">structure approximate</span>' if s["form_confidence"] != "high" else ""
                synced = ' &middot; synced to the record' if s["play"]["timing"] else ''
                items.append('<li><a href="%s.html"><strong>%s</strong></a> — %s%s%s <span class="rec-has" data-rec="%s"></span>'
                             '<br><span class="muted">%d bars &middot; %s &middot; ♩ = %d &middot; %s%s</span>%s</li>'
                             % (s["id"], escape(s["title"]), escape(s["artist"]), C.song_badges(dict(s, level=None, mix=None)),
                                approx, s["id"], len(s["play"]["bars"]), escape(s["time"]), s["play"]["tempo"], kind, synced,
                                ('<br><span class="muted small rec-file">File: <code>%s</code></span>' % escape(expect)) if expect else ''))
            body.append('<h2 id="level-%d">%s</h2><ul class="toc">%s</ul>' % (n, head, "".join(items)))
        body.append('<script type="application/json" id="rec-data">%s</script><script src="../recordings.js" defer></script>'
                    % json.dumps(rec, ensure_ascii=False).replace("</", "<\\/"))
        self.page("play/index.html", "Play along", "\n".join(body), "songs", "prose")
        for s in self.proj.songs.values():
            self.page("play/%s.html" % s["id"], "Play along: %s" % s["title"], self.play_page(s), "songs", "wide play")

    def rec_where(self, s):
        """The player page's line saying which file to pick and where (empty without a recording descriptor)."""
        rec = s.get("recording")
        if not rec:
            return ""
        folder = self.rec_folder_html()
        sync = (" This player is synced to that recording (%s)." % escape(s["play"]["timing"]["recording"])) if s["play"]["timing"] else ""
        return ('<p class="rec-where">Pick <strong>%s</strong>%s.%s</p>'
                % (escape(rec["file"]), (" from " + folder) if folder else "", sync))

    def rec_folder_html(self):
        """Where the player is told to look for their recordings (data/site.json), as HTML."""
        place, folder = self.site.get("recordings_place", ""), self.site.get("recordings_folder", "")
        if not folder:
            return ""
        path = ("%s › %s" % (place, folder)) if place else folder
        iphone = (" (on iPhone: Files › %s)" % escape(place)) if place else ""
        return '<strong>%s</strong>%s' % (escape(path), iphone)

    def play_page(self, s):
        p = s["play"]
        meta = ["Key of %s" % T.pretty_acc(s["key"]), "♩ = %d%s" % (p["tempo"], "" if s.get("tempo") else " (estimate)"),
                s["time"]]
        setup = self.play_setup(s)
        notes = []
        approx = []
        if setup:
            notes.append('<p class="play-setup"><strong>%s</strong></p>' % escape(setup))
        if s["form_confidence"] != "high":
            approx.append('<p class="play-approx"><span class="badge">Structure approximate</span> %s</p>' % C.inline(s["form_note"]))
        elif s["form_note"]:
            approx.append('<p class="play-approx muted">%s</p>' % C.inline(s["form_note"]))
        return PLAY_HTML % {
            "id": s["id"], "title": escape(s["title"]), "artist": escape(s["artist"]),
            "meta": escape(" · ".join(meta)), "notes": "".join(notes), "approx": "".join(approx), "data": self.play_data(s), "nbars": len(p["bars"]),
            "where": self.rec_where(s)}

    def packets_list(self, depth):
        """The side packets on the Practice index: short routines to print alongside a level."""
        if not self.proj.packets:
            return ""
        items = []
        for pk in self.proj.packets.values():
            pdf = (' &middot; <a href="%spdf/%s.pdf">PDF</a>' % (C.rel(depth), pk["id"])) if self.pdf_links else ""
            items.append('<li><a href="%spractice/%s.html"><strong>%s</strong></a>%s<br><span class="muted">%s · %s</span></li>'
                         % (C.rel(depth), pk["id"], escape(pk["title"]), pdf, C.inline(pk["summary"]),
                            escape(" · ".join("%d %s (%d min)" % (n + 1, sh["title"], sh["minutes"])
                                              for n, sh in enumerate(pk["sheets"])))))
        return ('<h2>Side packets</h2><p>Short routines to print and use alongside any level: each is a few '
                'session-style sheets, what to do on the front and every diagram on the back.</p><ul class="roadmap">%s</ul>'
                % "".join(items))

    def packet_page(self, pk):
        """A side packet on screen and in print: a short head (screen only), then its sheets, front and back."""
        pdf = (' <a href="../pdf/%s.pdf">Download the packet (PDF)</a>' % pk["id"]) if self.pdf_links else ""
        howto = "".join("<li>%s</li>" % C.inline(x) for x in pk["howto"])
        reading = ""
        if pk["reading"]:
            idx = {c["slug"]: (n + 1, c) for n, c in enumerate(self.chapters)}
            reading = "<p><strong>Read first, on the site:</strong> %s</p>" % "; ".join(
                '<a href="../learn/%s.html">Ch. %d %s</a>%s' % (r["chapter"], idx[r["chapter"]][0], escape(idx[r["chapter"]][1]["title"]),
                                                             (" — " + C.inline(r["note"])) if r["note"] else "")
                for r in pk["reading"] if r["chapter"] in idx)
        head = ('<div class="noprint level-head"><p class="crumb"><a href="index.html">Practice</a></p>'
                '<h1>%s%s</h1><p class="lede">%s</p>%s'
                '<p class="print-hint"><strong>Print for the music stand</strong>, double-sided (flip on the long edge): '
                '%d sheets, one per routine — what to do on the front, every diagram it needs on the back.%s '
                '<button type="button" onclick="window.print()">Print…</button></p>%s%s</div>'
                % (escape(pk["title"]), C.sample_badge(pk), C.inline(pk["summary"]),
                   ('<ol>%s</ol>' % howto) if howto else "", len(pk["sheets"]), pdf, reading,
                   '<ol class="weeks-nav">%s</ol>' % "".join(
                       '<li><a href="#%s"><strong>Sheet %d</strong> · %s</a> — %d min<br><span class="muted">Changes: %s</span></li>'
                       % (sh["id"], n + 1, escape(sh["title"]), sh["minutes"],
                          " &middot; ".join(escape(p["text"]) for p in sh["week_r"]["pairs"]))
                       for n, sh in enumerate(pk["sheets"]))))
        return head + self.sheets(pk)

    @staticmethod
    def kicker(lv):
        if lv.get("packet"):
            return "Side packet · %s" % lv["title"]
        return "Level %d%s · %s" % (lv["number"], " · SAMPLE" if lv["sample"] and "SAMPLE" not in lv["title"] else "", lv["title"])

    # ---------------------------------------------------------------- level page (screen) and packet (print)

    def weeks_nav(self, lv):
        """On screen only: the four weeks, each with its changes and a link to that week's sheets and PDF."""
        items = []
        for rw in lv["weeks_resolved"]:
            n = rw["n"]
            pdf = (' &middot; <a href="../pdf/%s-week-%d.pdf">PDF of week %d</a>' % (lv["id"], n, n)) if self.pdf_links else ""
            changes = " &middot; ".join(("<strong>%s</strong>" % escape(p["text"])) if i == 0 else escape(p["text"])
                                        for i, p in enumerate(rw["pairs"]))
            songs = " &middot; ".join("%s: %s" % (escape(x["song"]["title"]),
                                                   escape(" + ".join(x["sections"]) if len(x["sections"]) < len(x["song"]["sections"]) else "whole song"))
                                      for x in rw["songs"])
            sess = " ".join('<a href="#w%d-%s">%s</a>' % (n, s["name"], s["name"]) for s in lv["sessions"])
            items.append('<li><strong>Week %d</strong>%s — sheets %s &middot; <a href="%s-week-%d.html">week %d only</a>%s'
                         '<br><span class="muted">Changes: %s%s%s</span></li>'
                         % (n, (" · " + C.inline(rw["theme"])) if rw["theme"] else "", sess, lv["id"], n, n, pdf, changes,
                            ("<br>Scale: %s" % escape(self.proj.scales[rw["scale"]]["name"])) if rw["scale"] else "",
                            ("<br>Songs: %s" % songs) if songs else ""))
        return '<h2>The four weeks</h2><ol class="weeks-nav">%s</ol>' % "".join(items)

    def flashcards_link(self, lv, depth, text="Chord flashcards"):
        """The level's flashcard deck: the PDF when PDFs are built, else its printable page."""
        name = flashcards_name(lv)
        if self.pdf_links:
            return '<a href="%spdf/%s.pdf">%s (PDF)</a>' % (C.rel(depth), name, text)
        return '<a href="%spractice/%s.html">%s</a>' % (C.rel(depth), name, text)

    def level_page(self, lv):
        pdf = (' <a href="../pdf/%s.pdf">Download the whole packet (PDF)</a>' % lv["id"]) if self.pdf_links else ""
        head = ('<div class="noprint level-head"><p class="crumb"><a href="index.html">Practice</a></p>'
                '<h1>Level %d: %s%s</h1><p class="lede">%s</p>'
                '<p class="print-hint"><strong>Print for the music stand</strong>, double-sided (flip on the long edge): '
                'one sheet per session — what to do on the front, every diagram it needs on the back.%s '
                '<button type="button" onclick="window.print()">Print…</button><br>'
                '<span class="muted">Or print one week at a time (links below). US Letter, default margins, '
                '“Headers and footers” off. The packet: cover, the month at a glance, 16 session sheets '
                '(weeks 1–4 × A–D), then the songs, chords, scales and drills for reference, the practice log and '
                'the check-in sheet.</span></p><p class="print-hint"><strong>%s</strong>: %d cards, 8 to a page. %s</p>%s%s</div>'
                % (lv["number"], escape(lv["title"]), C.sample_badge(lv), C.inline(lv["summary"]), pdf,
                   self.flashcards_link(lv, 1), len(self.proj.flashcard_deck(lv)), FLASHCARD_HOWTO,
                   self.level_play(lv), self.weeks_nav(lv)))
        return head + self.packet(lv)

    def week_page(self, lv, w):
        pdf = (' <a href="../pdf/%s-week-%d.pdf">Download week %d (PDF)</a>' % (lv["id"], w, w)) if self.pdf_links else ""
        head = ('<div class="noprint level-head"><p class="crumb"><a href="index.html">Practice</a> &rsaquo; '
                '<a href="%s.html">Level %d</a></p><h1>Level %d, week %d</h1>'
                '<p class="print-hint">Four sheets, one per session: print double-sided (flip on the long edge).%s '
                '<button type="button" onclick="window.print()">Print…</button></p></div>'
                % (lv["id"], lv["number"], lv["number"], w, pdf))
        return head + self.sheets(lv, week=w)

    def packet(self, lv):
        k = self.kicker(lv)
        out = [self.cover_sheet(lv, k), self.glance_sheet(lv, k), self.sheets(lv)]
        out.append(self.reference(lv, k))
        out.append(self.log_sheet(lv, k))
        out.append(self.checkin_sheet(lv, k))
        return "\n".join(out)

    def front_matter(self, lv):
        k = self.kicker(lv)
        return self.cover_sheet(lv, k) + self.glance_sheet(lv, k)

    def sheets(self, lv, week=None, only=None):
        """The session sheets (front + back each), for one week or all four. `only` = (week, session, face)
        prints a single page (used by the PDF check)."""
        k = self.kicker(lv)
        out = []
        for sh in lv["sheets"]:
            if week and sh["week"] != week:
                continue
            if only and (sh["week"], sh["session"]) != only[:2]:
                continue
            if not only or only[2] == "front":
                out.append(self.sheet_front(lv, sh, k))
            if not only or only[2] == "back":
                out.append(self.sheet_back(lv, sh, k))
        return "\n".join(out)

    # ---------------------------------------------------------------- cover + month at a glance

    def _exit_list(self, lv):
        return '<ul class="checklist">%s</ul>' % "".join(
            "<li>%s %s</li>" % (C.checkbox(), C.inline(x)) for x in lv["exit_criteria"])

    def _rules(self, lv):
        out = ""
        if lv["stuck"]:
            out += '<p class="rule"><strong>Stuck?</strong> %s</p>' % C.inline(lv["stuck"])
        if lv["skip_ahead"]:
            out += '<p class="rule"><strong>Too easy?</strong> %s</p>' % C.inline(lv["skip_ahead"])
        return out

    def _weakest(self, lv):
        """The weakest-pair pair of week 4 (the rule for weeks 5-6 is built from it)."""
        if not lv["weeks_resolved"]:
            return None
        return next((p for p in lv["weeks_resolved"][-1]["pairs"] if p["kind"] == "weakest"), None)

    def weeks56_rule(self, lv):
        wp = self._weakest(lv)
        last = len(lv["week_plan"])
        txt = ("<strong>Weeks %d–%d</strong> (only if boxes are still open after week %d): use the week-%d sheets again. "
               % (last + 1, lv["weeks"], last, last))
        if wp:
            pool = wp.get("pool") or []
            txt += ("Your pair is the weakest benchmark pair — the lowest of benchmarks %s on last week's Session D "
                    "sheet; write it on the “My pair this week” line (no numbers yet: %s). "
                    % (_range_text(pool), escape(wp["default"])))
        txt += "After week %d, move on anyway." % lv["weeks"]
        return '<p class="rule">%s</p>' % txt

    def cover_sheet(self, lv, kicker):
        days = " · ".join("<strong>%s</strong> %s" % (escape(s["name"]), escape(s["title"])) for s in lv["sessions"])
        how = [
            "<strong>Print double-sided</strong> (flip on the long edge): each session is one sheet — what to do on the "
            "front, every diagram it needs on the back. Single-sided? Lay each session's two pages side by side.",
            "<strong>Four sessions a week</strong> — %s — any order, but A before C. Take one sheet, a timer and a "
            "metronome to the stand; nothing else, except a full song chart (Songs, at the back) when a block plays a "
            "whole song." % days,
            "<strong>Do the blocks in order</strong> at the clock times. Tick each box; write every tempo, count and stop "
            "in its blank.",
            "<strong>Session D measures</strong> the benchmarks on its own sheet: copy the numbers into the practice "
            "log at the back, and tick the boxes below as you pass them.",
            "<strong>After week %d</strong>, not every box ticked? Weeks %d–%d repeat the week-%d sheets (rule below)."
            % (len(lv["week_plan"]), len(lv["week_plan"]) + 1, lv["weeks"], len(lv["week_plan"])),
        ]
        status = ('<p class="status">%s</p>' % C.inline(lv["status"])) if lv["status"] else ""
        reading = ""
        if lv["reading"]:
            idx = {c["slug"]: (n + 1, c) for n, c in enumerate(self.chapters)}
            items = []
            for r in lv["reading"]:
                if r["chapter"] in idx:
                    num, c = idx[r["chapter"]]
                    items.append("<li>%s <strong>Ch. %d</strong> %s%s</li>" % (
                        C.checkbox(), num, escape(c["title"]), (" — " + C.inline(r["note"])) if r["note"] else ""))
            reading = ('<h3>Read this month, on the site</h3><ul class="checklist reading">%s</ul>'
                       % "".join(items))
        songs = ""
        sids = [i for i in (lv.get("songs") or self.proj.level_refs(lv)["songs"]) if i in self.proj.songs]
        if sids:
            items = []
            for sid in sids:
                s = self.proj.songs[sid]
                role = {"core": "Core", "alternate": "Alternate"}.get(s.get("role"), "")
                items.append("<li>%s<strong>%s</strong> — %s</li>" % (
                    ('<span class="role">%s</span> ' % role) if role else "", escape(s["title"]), escape(s["artist"])))
            songs = '<h3>Songs</h3><ul class="songlist">%s</ul>' % "".join(items)
        return ('<section class="sheet cover"><p class="kicker">%s · practice packet</p><h2>Level %d: %s</h2>%s'
                '<p class="summary">%s</p><div class="howto"><h3>How to use the sheets</h3><ol>%s</ol></div>'
                '<div class="cover-cols"><div><h3>Goals</h3><ul>%s</ul>%s</div>'
                '<div><h3>Ready to move on when…</h3>%s%s<p class="muted">Stuck after week 6, or finding it too easy: '
                'the rules are overleaf.</p></div></div>%s</section>'
                % (escape(kicker), lv["number"], escape(lv["title"]), status, C.inline(lv["summary"]),
                   "".join("<li>%s</li>" % x for x in how),
                   "".join("<li>%s</li>" % C.inline(g) for g in lv["goals"]), songs,
                   self._exit_list(lv), self.weeks56_rule(lv), reading))

    def glance_sheet(self, lv, kicker):
        rows = []
        for rw in lv["weeks_resolved"]:
            changes = "".join('<li>%s%s</li>' % (("<strong>%s</strong>" % escape(p["text"])) if i == 0 else escape(p["text"]),
                                                  "" if p["kind"] != "weakest" else " (default %s)" % escape(p["default"]))
                              for i, p in enumerate(rw["pairs"]))
            fret = escape(self.proj.scales[rw["scale"]]["name"]) if rw["scale"] else ""
            songs = "".join("<li><strong>%s</strong>: %s%s</li>" % (
                escape(x["song"]["title"]),
                escape(" + ".join(x["sections"]) if len(x["sections"]) < len(x["song"]["sections"]) else "whole song"),
                (" · " + escape(sheets_mod.song_tempo_text(x["song"], x["spec"]))) if sheets_mod.song_tempo_text(x["song"], x["spec"]) else "")
                for x in rw["songs"])
            rows.append('<tr><th>Week %d%s</th><td><ol class="pairs">%s</ol></td><td>%s</td><td><ul class="plain">%s</ul></td></tr>'
                        % (rw["n"], ('<br><span class="theme">%s</span>' % C.inline(rw["theme"])) if rw["theme"] else "",
                           changes, fret, songs))
        table = ('<table class="weekplan glance"><colgroup><col style="width:17%%"><col style="width:33%%"><col style="width:17%%">'
                 '<col style="width:33%%"></colgroup><thead><tr><th></th><th>Changes (pair 1 = the hard one)</th><th>Fretboard</th>'
                 '<th>Songs: section · tempo</th></tr></thead><tbody>%s</tbody></table>' % "".join(rows))
        songs = ('<h3>Songs: when to switch</h3><p>%s</p>' % C.inline(lv["song_plan"])) if lv["song_plan"] else ""
        return ('<section class="sheet plan"><p class="kicker">%s</p><h2>The month at a glance</h2>'
                '<p class="muted">Each session sheet already has its week written out; this page is the overview. '
                'Week 1 Session A starts overleaf.</p>%s%s%s</section>' % (escape(kicker), table, songs, self._rules(lv)))

    # ---------------------------------------------------------------- the session sheet: front

    @staticmethod
    def rich(text):
        """inline() plus the loop-bars marker from sheets.py."""
        h = C.inline(text)
        return h.replace("⟦", '<span class="bars">').replace("⟧", "</span>")

    def setup_line(self, sh):
        setups = []
        for b in sh["blocks"]:
            sg = b["song"]
            if sg and sg["setup"] and (sg["title"], sg["setup"]) not in setups:
                setups.append((sg["title"], sg["setup"]))
        if not setups:
            return "No capo today."
        parts = []
        for title, setup in setups:
            if "tuning" in setup and "tune down" not in setup:
                parts.append("<strong>%s</strong> all session unless a block says so" % escape(setup[0].upper() + setup[1:]))
            else:
                parts.append("<strong>%s</strong> for %s only" % (escape(setup[0].upper() + setup[1:]), escape(title)))
        parts = list(dict.fromkeys(parts))
        return " · ".join(parts) + "."

    def sheet_front(self, lv, sh, kicker):
        self._weak_done = None
        self._front_blocks = []
        rows = []
        t = 0
        for b in sh["blocks"]:
            body = []
            body.append(self.pair_heads(lv, b["pairs"]))
            sg = b["song"]
            if sg:
                bits = ["<strong>%s</strong>" % escape(sg["title"])]
                if sg["sections"]:
                    bits.append(escape(" + ".join(sg["sections"]) if len(sg["sections"]) < len(self.proj.songs[sg["id"]]["sections"]) else "the whole song"))
                if sg["tempo"]:
                    bits.append(escape(sg["tempo"]))
                if sg["setup"]:
                    bits.append("<strong>%s</strong>" % escape(sg["setup"][0].upper() + sg["setup"][1:]))
                body.append('<p class="songline">%s</p>' % " · ".join(bits))
            body += ["<p>%s</p>" % self.rich(x) for x in b["paras"]]
            if b["lines"]:
                body.append('<ul class="clines">%s</ul>' % "".join(
                    '<li><span class="lid">%s:</span> %s</li>' % (escape(ln.get("label") or "Line %s" % ln["id"]),
                                                           escape(" → ".join(sheets_mod.cname(self.proj.chords[c]) for c in ln["chords"] if c in self.proj.chords)))
                    for ln in b["lines"]))
            if b["steps"]:
                body.append('<ol class="steps">%s</ol>' % "".join("<li>%s</li>" % self.rich(x) for x in b["steps"]))
            if b["find"]:
                body.append('<p class="findnote"><strong>Working out these shapes is the exercise:</strong> they are not '
                            'drawn on the back.</p>')
            if len(b["benchmarks"]) == 1:
                bm = b["benchmarks"][0][1]
                body.append('<p class="bres1"><strong>Benchmark %s</strong> · target %s · today %s</p>'
                            % (C.inline(bm["name"]), C.inline(bm["target"]), C.blank("4em")))
            elif b["benchmarks"]:
                body.append('<table class="bres"><thead><tr><th>Benchmark</th><th>Target</th><th>Today</th></tr></thead>'
                            '<tbody>%s</tbody></table>' % "".join(
                                '<tr><td>%s</td><td class="tgt">%s</td><td class="today"></td></tr>'
                                % (C.inline(bm["name"]), C.inline(bm["target"])) for _, bm in b["benchmarks"]))
            fill = []
            met = ""
            if b["metronome"]:
                m = b["metronome"]
                met = '<span class="b-met">♩ %s · top today %s</span>' % (
                    " → ".join(str(x) for x in (m.get("start"), m.get("target")) if x), C.blank("2.4em", "today's tempo"))
            if b["record"]:
                fill.append('<span class="rec">%s %s</span>' % (C.inline(b["record"]), C.blank("3.4em")))
            if b["target"]:
                fill.append('<span class="rec">Target: %s</span>' % C.inline(b["target"]))
            if b["record_each"]:
                for p in b["pairs"]:
                    if p["kind"] == "random":
                        fill.append('<span class="rec">Pair %s ↔ %s: %s a minute</span>'
                                    % (C.blank("3.6em"), C.blank("3.6em"), C.blank("2.4em")))
                    elif len(p["chords"]) < 2:
                        fill.append('<span class="rec">%s: %s %s</span>' % (escape(p["text"]), "seconds" if not p["chords"] else "done", C.blank("2.6em")))
                    else:
                        fill.append('<span class="rec">%s: clean %s in 1 min %s</span>'
                                    % (escape(p["text"]), "passes" if p.get("line") else "changes", C.blank("2.6em")))
            if fill:
                body.append('<p class="metro">%s</p>' % " &nbsp;·&nbsp; ".join(fill))
            if b["writein"]:
                body.append('<div class="writein">%s</div>' % "".join(
                    '<p class="wl"><span class="wl-lbl">%s</span>%s</p>' % (C.inline(x), C.blank("100%")) for x in b["writein"]))
            inline_w = ""
            if b["writein"] and len(b["writein"]) <= 3 and not (b["steps"] or b["pairs"] or b["song"] or b["benchmarks"] or b["lines"]):
                inline_w = '<span class="b-w">%s</span>' % "".join(
                    '<span class="wl-lbl">%s</span>%s' % (C.inline(x), C.blank("6.5em")) for x in b["writein"])
                body = [x for x in body if not x.startswith('<div class="writein">')]
            rows.append('<li class="block"><div class="b-head">%s<h3>%s</h3>%s%s<span class="b-clock"><b>%d min</b> %d:%02d–%d:%02d</span></div>'
                        '<div class="b-body">%s</div></li>'
                        % (C.checkbox(), C.inline(b["title"]), inline_w, met, b["minutes"], t // 60, t % 60, (t + b["minutes"]) // 60,
                           (t + b["minutes"]) % 60, "".join(body)))
            self._front_blocks.append((b, rows[-1]))
            t += b["minutes"]
        if lv.get("packet"):
            title = "Sheet %d of %d · <span>%s</span>" % (sh["week"], len(lv["sheets"]), escape(sh["title"]))
        else:
            title = "Week %d · Session %s <span>%s</span>" % (sh["week"], escape(sh["session"]), escape(sh["title"]))
        focus = ""
        if lv.get("packet"):  # a side-packet sheet: its length and what it is for, under the title
            focus = '<p class="setup"><strong>%d minutes.</strong> %s</p>' % (sh["minutes"], C.inline(sh["focus"]))
        return ('<section class="sheet face front session" id="%s"><header class="sheet-head"><p class="kicker">%s</p>'
                '<div class="sh-row"><h2>%s</h2><p class="date">Date %s</p></div>%s'
                '<p class="setup">%s Timer and metronome. <strong>Every diagram you need is on the back.</strong></p>'
                '</header><ol class="blocks">%s</ol></section>'
                % (sh["id"], escape(kicker), title, C.blank("6em", "date"), focus,
                   self.setup_line(sh), "".join(rows)))

    def pair_heads(self, lv, pairs):
        """All of a block's transitions: plain ones side by side on one large bold line, then their notes."""
        if not pairs:
            return ""
        plain = [p for p in pairs if p["kind"] == "chords"]
        randoms = [p for p in pairs if p["kind"] == "random"]
        if len(randoms) > 1:
            pairs = [p for p in pairs if p["kind"] != "random" or p is randoms[0]]
        if len(plain) < 2:
            return "".join(self.pair_head(lv, p, len(randoms)) for p in pairs)
        out = '<p class="xfer">%s</p>' % '<span class="xsep"> · </span>'.join(escape(p["text"]) for p in plain)
        notes = []
        for p in plain:
            bits = [x for x in (("<em>%s</em>" % escape(p["where"])) if p["where"] else "", C.inline(p["how"]) if p["how"] else "") if x]
            if bits:
                notes.append("<strong>%s:</strong> %s" % (escape(p["text"]), " ".join(bits)))
        if notes:
            out += "".join('<p class="pnote">%s</p>' % n for n in notes)
        return out + "".join(self.pair_head(lv, p, len(randoms)) for p in pairs if p["kind"] != "chords")

    def pair_head(self, lv, p, nrandom=1):
        """The transition, large and bold, as the first thing in its block."""
        if p["kind"] == "weakest":
            if getattr(self, "_weak_done", None) == id(p):
                return '<p class="xfer">My pair this week <span class="where">(written above)</span></p>'
            self._weak_done = id(p)
            return ('<p class="xfer">My pair this week: %s ↔ %s</p><p class="pnote">Pick it: the lowest of benchmark '
                    'counts %s on last week’s Session D sheet. No numbers yet? Use <strong>%s</strong>.</p>'
                    % (C.blank("4.6em"), C.blank("4.6em"), _range_text(p.get("pool") or []), escape(p["default"])))
        if p["kind"] == "random":
            names = " · ".join(sheets_mod.cname(self.proj.chords[c]) for c in p["chords"] if c in self.proj.chords)
            return ('<p class="xfer">%s</p><p class="pnote">Draw two at a time from: <strong>%s</strong></p>'
                    % ("Random pairs ×%d" % nrandom if nrandom > 1 else "Random pair", escape(names)))
        out = '<p class="xfer">%s%s</p>' % (escape(p["text"]), (' <span class="where">%s</span>' % escape(p["where"])) if p["where"] else "")
        if p["how"]:
            out += '<p class="pnote">%s</p>' % C.inline(p["how"])
        return out

    # ---------------------------------------------------------------- the session sheet: back

    BACK_BUDGET = 9.55  # inches of diagrams below the back's header

    def back_plan(self, lv, sh):
        """The back's items and its density. Chords and scales are never dropped: when the estimate runs over a
        page the boxes get smaller ("dense"), and only then may a whole-song chart become a pointer to the song's
        own one-page chart (the one exception the design rule allows)."""
        items = sheets_mod.back_items(self.proj, lv, sh)
        pointers = []
        key = (lv["id"], sh["week"], sh["session"])
        force = self.back_force.get(key)
        wide = key in self.back_wide
        dense = 0
        if force is not None:
            dense = min(force, 2)
        else:
            while _estimate_back(self.proj, items, dense, wide) > self.BACK_BUDGET and dense < 2:
                dense += 1
        drops = 0
        while (force is None and _estimate_back(self.proj, items, dense, wide) > self.BACK_BUDGET) or (force is not None and drops < force - 2):
            drops += 1
            songs = [i for i in items if i["kind"] == "song" and len(i["sections"]) == len(self.proj.songs[i["song"]]["sections"])
                     and len(i["sections"]) > 1]
            if not songs:
                break
            worst = max(songs, key=lambda i: _estimate(self.proj, i, dense))
            items.remove(worst)
            s = self.proj.songs[worst["song"]]
            # the one pointer a back may carry: to the song's own one-page chart (out/pdf/song-<id>.pdf), which is
            # printed for every song, whether the sheet comes from the level packet or a week's PDF
            pointers.append("Whole chart of <strong>%s</strong>: not on this sheet; play it from its one-page song "
                            "chart (song-%s.pdf)." % (escape(s["title"]), escape(s["id"])))
            focus = [x for x in (worst["focus"] or []) if x in worst["sections"]]
            if focus and len(focus) < len(worst["sections"]):  # the sections this week works stay on the sheet
                items.insert(next((k for k, i in enumerate(items) if i["kind"] == "answer"), len(items)),
                             dict(worst, sections=focus))
        return items, pointers, dense

    def sheet_back(self, lv, sh, kicker):
        self._shape_caps = bool(lv.get("packet"))  # a side-packet back names each box's CAGED shape under it
        items, pointers, dense = self.back_plan(lv, sh)
        out = []
        marked = False
        cells = back_cells(self.proj, items, dense)
        if cells:
            out.append('<div class="cgrid">%s</div>' % "".join(
                '<div class="cell" style="grid-column: span %d">%s</div>' % (c["span"], self.cell_html(c)) for c in cells))
            marked = any(c["kind"] == "l" or (c["kind"] == "x" and c["group"].get("marks")) for c in cells)
        scales = [it for it in items if it["kind"] == "scale"]
        songs = [it for it in items if it["kind"] == "song"]
        mix = []
        for it in scales:
            st = "combined" if it["stage"] == "both" else it["stage"]  # on a back: one diagram, both TABs
            mix.append('<div class="bscale st-%s">%s</div>' % (st, C.scale_figure(self.proj.scales[it["scale"]], 1, stage=st, meta=False)))
        plan = song_plan(self.proj, scales, songs, (lv["id"], sh["week"], sh["session"]) in self.back_wide)
        blocks = [self.song_block(it, w, c) for it, w, c in zip(songs, plan["w"], plan["cols"])]
        side = plan["mode"] == "side"
        if side:
            mix += blocks
        elif blocks:
            mix.append('<div class="bsongs %s">%s</div>' % (plan["mode"], "".join(blocks)))
        if mix:  # scales and song strips share the lower part of the page: interleaved when the song fits beside
            out.append('<div class="bmix%s">%s</div>' % ((" side side-" + scales[0]["stage"]) if side else "", "".join(mix)))
        for it in items:
            if it["kind"] == "answer":
                out.append('<div class="answer"><strong>Answers:</strong> %s</div>' % " ".join(C.inline(x) for x in it["text"]))
        if pointers:
            out.append('<div class="pointers">%s</div>' % " &nbsp;·&nbsp; ".join(pointers))
        legend = ('Chord boxes: low E left, nut on top · numbers = fingers (T = thumb) · <span class="sq"></span> '
                  'square = root · x = don’t play, o = open')
        if marked:
            legend += ' · <span class="mk-ring"></span> ringed = finger moves in · <span class="mk-ghost"></span> dashed = finger lifts off'
        where = ("sheet %d" % sh["week"]) if lv.get("packet") else ("week %d · session %s" % (sh["week"], escape(sh["session"])))
        return ('<section class="sheet face back%s" id="%s-back"><header class="back-head"><p class="kicker">%s · %s · '
                'back</p><p class="legend">%s</p></header>%s</section>'
                % ((" dense%d" % dense) if dense else "", sh["id"], escape(kicker), where, legend, "".join(out)))

    def cell_html(self, c):
        if c["kind"] == "l":
            return self.line_group(c["line"], c.get("label"))
        return self.chord_group(c["group"], c["kind"])

    def song_block(self, it, width=None, cols=2):
        """A song on a back, `width` inches wide (default: the page) with its sections in `cols` columns (song_plan
        picks both)."""
        width = width or PAGE_W
        s = self.proj.songs[it["song"]]
        secs = [sec for sec in s["sections"] if sec["name"] in it["sections"]]
        inner = bar_inner(width, cols)
        grids = "".join(bar_strip(sec, s, sec["name"] in it["focus"] and len(it["focus"]) < len(s["sections"]), inner)
                        for sec in secs)
        meta = " · ".join(x for x in [it["setup"][0].upper() + it["setup"][1:] if it["setup"] else "", "Key of %s" % T.pretty_acc(s["key"]),
                                      s["time"]] if x)
        form = ""
        if s.get("form_print") and len(it["sections"]) == len(s["sections"]):
            form = '<p class="bform"><strong>Form:</strong> %s</p>' % " → ".join(escape(f) for f in s["form_print"])
        return ('<div class="bsong c%d"><h3>%s <span class="gnote">%s</span></h3>%s<div class="strips">%s</div></div>'
                % (cols, escape(s["title"]), escape(meta), form, grids))

    def chord_group(self, g, kind):
        figs = "".join(C.chord_figure(self.proj.chords[i], 1, "none", "compact", link=False, marks=g.get("marks", {}).get(i),
                                      sub=C.shape_name(self.proj.chords[i]) if getattr(self, "_shape_caps", False) else None)
                       for i in g["ids"])
        note = ('<p class="gnote2">%s</p>' % C.inline(g["note"])) if g.get("note") else ""
        return ('<div class="cgrp %s%s"><p class="glabel">%s</p><div class="cfigs">%s</div>%s</div>'
                % (kind, " pool" if g.get("pool") else "", escape(g["label"]), figs, note))

    @staticmethod
    def moves_list(ln):
        notes = ('<li class="lnote">%s</li>' % C.inline(ln["note"])) if ln.get("note") else ""
        return '<ul class="moves">%s%s</ul>' % ("".join("<li>%s</li>" % C.inline(c["text"]) for c in ln["changes"]), notes)

    def line_group(self, ln, pair_label=None):
        """A colour line (or a pair that is one): its chords in playing order, the finger that moves ringed, and one
        caption per change."""
        marks = {c["to"]: c["marks"] for c in ln["changes"]}
        figs = "".join(C.chord_figure(self.proj.chords[i], 1, "none", "compact", link=False, marks=marks.get(i))
                       for i in ln["row"])
        seq = " → ".join(sheets_mod.cname(self.proj.chords[c]) for c in ln["chords"] if c in self.proj.chords)
        name = escape(ln["label"] or "Line %s" % ln["id"])
        if pair_label:
            head = '%s <span class="lref">= %s</span>' % (escape(pair_label), name)
        else:
            head = '%s <span class="lref">%s</span>' % (name, escape(seq))
        return ('<div class="cgrp l%s"><p class="glabel">%s</p><div class="cfigs">%s</div>%s</div>'
                % (" x" if pair_label else "", head, figs, self.moves_list(ln)))

    # ---------------------------------------------------------------- every chord a front names is on its back

    def check_named_chords(self, lv):
        """Validation: each chord symbol printed on a sheet's front must be drawn on that sheet's back, unless the
        block declares it in "find_chords" (working out the shape is the exercise, and the sheet says so)."""
        for sh in lv["sheets"]:
            shw = ("sheet %d" % sh["week"]) if lv.get("packet") else ("week %d session %s" % (sh["week"], sh["session"]))
            drawn = {sheets_mod.symbol_key(self.proj.chords[i]["name"])
                     for i in sheets_mod.drawn_chords(sheets_mod.back_items(self.proj, lv, sh))}
            self.sheet_front(lv, sh, "")
            for b, html in self._front_blocks:
                text = _plain(html)
                exempt = {sheets_mod.symbol_key(x) for x in b["find"]}
                missing = []
                for sym in sheets_mod.named_chords(text):
                    k = sheets_mod.symbol_key(sym)
                    if k not in drawn and k not in exempt and sym not in missing:
                        missing.append(sym)
                for sym in missing:
                    ids = [c["id"] for c in self.proj.chords.values() if sheets_mod.symbol_key(c["name"]) == sheets_mod.symbol_key(sym)]
                    self.proj.rep.error("%s %s block '%s'" % (lv["where"], shw, _plain(C.inline(b["title"]))),
                                        "the front names %s but the back does not draw it. Add a chord id to the block's "
                                        "\"shapes\" (%s), or, if finding the shape is the exercise, list it in \"find_chords\""
                                        % (sym, ("e.g. " + ", ".join(ids[:4])) if ids else "no chord with that name in data/chords yet"))
                for sym in b["find"]:
                    if sheets_mod.symbol_key(sym) not in {sheets_mod.symbol_key(x) for x in sheets_mod.named_chords(text)}:
                        self.proj.rep.error("%s %s block '%s'" % (lv["where"], shw, _plain(C.inline(b["title"]))),
                                            "find_chords lists %s, which the block's text does not name" % sym)

    # ---------------------------------------------------------------- reference section

    def reference(self, lv, kicker):
        refs = self.proj.level_refs(lv)
        out = []
        for sid in refs["songs"]:
            out.append('<section class="sheet song-sheet"><p class="kicker">%s</p>%s</section>'
                       % (escape(kicker), self.song_sheet(self.proj.songs[sid], 1, heading_level=2)))
        legend = ('<p class="legend">Low E left, nut on top · numbers = fingers (T = thumb) · square = root · '
                  'under strings = intervals</p>')
        grouped = {i for g in lv["chord_groups"] for i in g["chords"]}
        groups = [(g["label"], g["note"], g["chords"]) for g in lv["chord_groups"]]
        rest = [i for i in refs["chords"] if i not in grouped]
        if rest:
            groups.append(("Also on the session sheets", "", rest))
        body = []
        for label, note, ids in groups:
            body.append('<div class="cgroup"><h3>%s%s</h3><div class="chord-row big">%s</div></div>' % (
                C.inline(label), (' <span class="gnote">%s</span>' % C.inline(note)) if note else "",
                "".join(C.chord_figure(self.proj.chords[i], 1, "intervals", "large", link=False, detail=True)
                        for i in ids if i in self.proj.chords)))
        out.append('<section class="sheet ref-sheet grouped"><p class="kicker">%s · reference</p><h2>Chord shapes</h2>%s%s</section>'
                   % (escape(kicker), legend, "".join(body)))
        scales = [self.proj.scales[i] for i in refs["scales"]]
        if scales:
            scales = [sc for sc in scales if sc["run"]] + [sc for sc in scales if not sc["run"]]
            out.append('<section class="sheet ref-sheet scale-sheet"><p class="kicker">%s · reference</p><h2>Scales &amp; fretboard</h2>'
                       '%s<p class="legend">%s</p>%s</section>'
                       % (escape(kicker), C.practise_box(), SCALE_LEGEND, "".join(C.scale_figure(sc, 1) for sc in scales)))
        if lv["drills"]:
            out.append(self.drills_sheet(lv, kicker))
        return "\n".join(out)

    def drills_sheet(self, lv, kicker):
        num = next((n + 1 for n, c in enumerate(self.chapters) if c["slug"] == DRILLS_CHAPTER), None)
        tag = ("(Ch. %d)" % num) if num else "(Learn)"
        items = []
        for d in lv["drills"]:
            extra = []
            if d["chords"]:
                extra.append("Chords: " + ", ".join(T.pretty_symbol(self.proj.chords[c]["name"]) for c in d["chords"] if c in self.proj.chords))
            if d["scales"]:
                extra.append("Scales: " + ", ".join(self.proj.scales[c]["name"] for c in d["scales"] if c in self.proj.scales))
            m = d.get("metronome")
            if m:
                extra.append("Metronome " + " → ".join(str(x) for x in (m.get("start"), m.get("target")) if x))
            items.append('<li><strong>%s</strong>%s %s%s</li>'
                         % (escape(d["title"]), (' <span class="drill-id">%s</span>' % tag) if d["id"] in NAMED_DRILLS else "",
                            C.inline(d["instructions"]),
                            ('<br><span class="muted">%s</span>' % escape(" · ".join(extra))) if extra else ""))
        return ('<section class="sheet drills-sheet"><p class="kicker">%s · reference</p><h2>Drill glossary</h2>'
                '<p class="muted">Every drill the sheets use, in full. The sheets already print the steps you need, so '
                'this page is for reading away from the guitar. %s = one of the named drills in the Learn chapter on '
                'changing chords.</p><ol class="drills">%s</ol></section>'
                % (escape(kicker), tag, "".join(items)))

    def log_sheet(self, lv, kicker):
        weeks = lv["weeks"]
        head = "".join("<th>Session %s</th>" % s["name"] for s in lv["sessions"])
        rows = "".join('<tr><th>Week %d</th>%s</tr>' % (w + 1, "".join(
            '<td>%s <span class="lbl">date</span>%s<br><span class="lbl">minutes</span>%s</td>'
            % (C.checkbox(), C.blank("4.2em"), C.blank("3em")) for _ in lv["sessions"]))
            for w in range(weeks))
        out = ['<section class="sheet log"><p class="kicker">%s</p><h2>Practice log</h2>' % escape(kicker),
               '<p class="muted">Tick each session when done; write the date and how many minutes it really took.</p>'
               '<table class="logt"><thead><tr><th></th>%s</tr></thead><tbody>%s</tbody></table>' % (head, rows)]
        if lv["benchmarks"]:
            bh = "".join("<th>Wk %d</th>" % (w + 1) for w in range(weeks))
            br = "".join('<tr><th>%s</th><td class="tgt">%s</td>%s</tr>' % (C.inline(b["name"]), C.inline(b["target"]), "<td></td>" * weeks)
                         for b in lv["benchmarks"])
            out.append('<h3>Benchmarks — Session D, every week</h3><table class="bench"><thead><tr><th>Benchmark</th><th>Target</th>%s</tr></thead><tbody>%s</tbody></table>' % (bh, br))
        out.append('<p class="muted">Copy each Session D sheet’s numbers into its week’s column. The exit checklist is '
                   'on the cover. Leaving the level? Fill in the check-in sheet overleaf.</p>')
        out.append("</section>")
        return "".join(out)

    def checkin_sheet(self, lv, kicker):
        """One page the player fills in at the end of a level; it is what the next level is revised from."""
        def line(label, width="100%"):
            return '<p class="wl"><span class="wl-lbl">%s</span>%s</p>' % (label, C.blank(width))
        bench = ""
        if lv["benchmarks"]:
            bench = ('<table class="bench checkin-bench"><thead><tr><th>Benchmark</th><th>Target</th><th>Final</th>'
                     '<th>Felt (easy / OK / hard)</th></tr></thead><tbody>%s</tbody></table>'
                     % "".join('<tr><th>%s</th><td class="tgt">%s</td><td></td><td></td></tr>'
                               % (C.inline(b["name"]), C.inline(b["target"])) for b in lv["benchmarks"]))
        extra = "".join(line(C.inline(q)) for q in lv["checkin"])
        return ('<section class="sheet checkin"><p class="kicker">%s</p><h2>Level %d check-in</h2>'
                '<p class="muted">Fill this in when you leave the level (or at week 6) and bring it to the check-in. '
                'The next level is re-tuned from it.</p>'
                '<p class="wl3"><span>Finished %s</span><span>Weeks taken %s</span><span>Sessions done %s</span>'
                '<span>Exit boxes ticked %s of %d</span></p>%s%s%s%s%s%s%s%s%s</section>'
                % (escape(kicker), lv["number"], C.blank("5.5em"), C.blank("2.5em"), C.blank("2.5em"),
                   C.blank("2em"), len(lv["exit_criteria"]), bench,
                   line("Chords or changes that still feel bad"), line(""),
                   line("Songs I loved"), line("Songs I disliked, and why"),
                   line("Sessions really took about %s min. Blocks that ran long or got skipped" % C.blank("2.5em")),
                   line("I want more of"), line("I want less of"), extra + line("Anything else")))

    # ---------------------------------------------------------------- chord flashcards

    def flashcards_page(self, lv):
        """The level's chord flashcards: 8 equal cards per US Letter page (2 columns x 4 rows), each with the
        chord name large and bold on the left and its chord box on the right. Every page has the same fixed
        grid, so a stack of pages can be cut together; unused slots on the last page are left blank."""
        deck = self.proj.flashcard_deck(lv)
        pages = []
        for k in range(0, max(len(deck), 1), FLASH_PER_PAGE):
            cards = [self.flashcard(self.proj.chords[i], tag) for i, tag in deck[k:k + FLASH_PER_PAGE]]
            cards += ['<div class="fc-card fc-empty"></div>'] * (FLASH_PER_PAGE - len(cards))
            pages.append('<section class="fc-page"><div class="fc-grid">%s</div>%s</section>' % ("".join(cards), FLASH_MARKS))
        pdf = (' <a href="../pdf/%s.pdf">Download (PDF)</a>' % flashcards_name(lv)) if self.pdf_links else ""
        head = ('<div class="noprint level-head"><p class="crumb"><a href="index.html">Practice</a> &rsaquo; '
                '<a href="%s.html">Level %d</a></p><h1>Level %d chord flashcards</h1>'
                '<p class="print-hint">%d cards, 8 to a page (%d page%s). %s Print single-sided, US Letter, no scaling '
                '(“Actual size”), headers and footers off; cut on the dashed lines and trim the outside edges at the '
                'corner marks.%s <button type="button" onclick="window.print()">Print…</button></p></div>'
                % (lv["id"], lv["number"], lv["number"], len(deck), len(pages), "" if len(pages) == 1 else "s",
                   FLASHCARD_HOWTO, pdf))
        return head + '<div class="fc-pages">%s</div>' % "".join(pages)

    @staticmethod
    def flashcard(ch, tag):
        lines, size = flash_name_layout(T.pretty_symbol(ch["name"]))
        name = "<br>".join(escape(x) for x in lines)
        frets = "".join("x" if f is None else str(f) for f in ch["frets"])
        if any(f is not None and f > 9 for f in ch["frets"]):
            frets = " ".join("x" if f is None else str(f) for f in ch["frets"])
        meta = ['<p class="fc-frets">%s</p>' % escape(frets)]
        if ch["tuning"] != T.STANDARD_TUNING:
            meta.append('<p class="fc-note">Tuning %s</p>' % escape(T.tuning_label(ch["tuning"])))
        note = first_sentence(ch.get("notes") or "")
        if note:
            meta.append('<p class="fc-note">%s</p>' % C.inline(note))
        return ('<div class="fc-card"><span class="fc-tag">%s</span><div class="fc-text"><p class="fc-name%s" '
                'style="font-size:%gpt">%s</p>%s</div><div class="fc-box">%s</div></div>'
                % (escape(tag), " two" if len(lines) > 1 else "", size, name, "".join(meta),
                   svg_chord(ch)))


FLASH_PER_PAGE = 8  # 2 columns x 4 rows
FLASHCARD_HOWTO = ('Shuffle the cards, draw two, and do one-minute changes between them (count the clean changes); '
                   'print on card stock if you have it.')
# the cut lines (dashed, between cards only: one line per cut, never doubled) and crop marks just outside the grid at
# both ends of every cut line and at the outer edges, so the outside margin can be trimmed square
FLASH_MARKS = '<div class="fc-marks">%s</div>' % "".join(
    ['<b class="cv" style="left:50%"></b>'] + ['<b class="ch" style="top:%d%%"></b>' % y for y in (25, 50, 75)]
    + ['<i class="v t" style="left:%d%%"></i><i class="v b" style="left:%d%%"></i>' % (x, x) for x in (0, 50, 100)]
    + ['<i class="h l" style="top:%d%%"></i><i class="h r" style="top:%d%%"></i>' % (y, y) for y in (0, 25, 50, 75, 100)])

PLAY_LINK = ('<h2>Play along</h2><p>Every song in the program has a <a href="../play/index.html">play-along player</a>: the chords '
             'bar by bar, a suggested strum, the sections to loop, from 50% to 100% speed, with a click or with your own '
             'recording (it stays on your device).</p>')

RECORDINGS_HTML = """<section class="rec-box" id="recordings">
<h2>Add my recordings</h2>
<p>Do this once on each device: choose the folder %s and every song is matched by its exact file name (listed under each
song below); other files are matched by their tags or a looser reading of the name. They are kept in this browser, on this device
only; <strong>nothing is uploaded</strong>. Every player then opens with its recording loaded. Without recordings the players run in
metronome mode.</p>
<noscript><p>Adding recordings needs JavaScript.</p></noscript>
<div id="rec-app" class="rec-app" hidden>
<div class="rec-pick">
<label class="btn primary">Choose audio files<input type="file" id="rec-files" accept="audio/*,.mp3,.m4a,.aac,.wav,.aif,.aiff,.flac,.ogg" multiple hidden></label>
<label class="btn" id="rec-folder-btn">Choose a folder<input type="file" id="rec-folder" webkitdirectory multiple hidden></label>
<span class="muted">or drop files or a folder here</span>
</div>
<p id="rec-msg" class="rec-msg" role="status"></p>
<div id="rec-pending" hidden>
<ol id="rec-rows" class="rec-rows"></ol>
<p><button type="button" id="rec-save" class="primary">Save matched recordings on this device</button> <button type="button" id="rec-cancel">Clear list</button></p>
</div>
<p><span id="rec-have"></span> <span id="rec-quota" class="muted"></span></p>
<details id="rec-missing-box" class="rec-missing" hidden><summary id="rec-missing-sum"></summary><ul id="rec-missing"></ul></details>
<p><button type="button" id="rec-clear" hidden>Remove recordings from this device</button></p>
</div>
</section>"""

PLAY_HTML = """<p class="crumb"><a href="index.html">Play along</a> &middot; <a href="../songs/%(id)s.html">Chart</a> &middot; <a href="index.html#recordings">Add my recordings</a></p>
<h1 class="play-title">%(title)s</h1>
<p class="meta"><strong>%(artist)s</strong> &middot; %(meta)s</p>
%(notes)s
<noscript><p>The player needs JavaScript. The <a href="../songs/%(id)s.html">chart</a> works without it.</p></noscript>
<div id="pl-app" class="player" hidden>
<section class="stage" id="pl-stage" aria-label="Now playing">
 <div class="banner"><span class="sec" id="pl-sec"></span><span class="pass" id="pl-pass"></span><span class="count" id="pl-count" hidden></span></div>
 <div class="lines"><div class="line cur" id="pl-line0"></div><div class="line nxt" id="pl-line1"></div></div>
 <div class="strum" id="pl-strum"></div>
 <div class="dgms"><figure class="dgm" id="pl-dnow"></figure><figure class="dgm nxt" id="pl-dnext"></figure></div>
</section>
<section class="transport" aria-label="Transport">
 <div class="tbtns">
  <button type="button" id="pl-restart" aria-label="Back to the start (of the loop)"></button>
  <button type="button" id="pl-prev" aria-label="Previous bar"></button>
  <button type="button" id="pl-play" class="big" aria-label="Play"></button>
  <button type="button" id="pl-next" aria-label="Next bar"></button>
  <button type="button" id="pl-loop" aria-pressed="false" aria-label="Loop this section"></button>
  <button type="button" id="pl-click" aria-pressed="true" aria-label="Metronome click"></button>
 </div>
 <p class="posline"><span id="pl-pos"></span> &middot; <span id="pl-time"></span> <span id="pl-loopname" class="loopname"></span></p>
 <div class="speed">
  <button type="button" id="pl-slower" aria-label="Slower by 1%%">−</button>
  <input type="range" id="pl-speed" min="50" max="100" step="1" value="100" aria-label="Speed, percent">
  <button type="button" id="pl-faster" aria-label="Faster by 1%%">+</button>
  <output id="pl-speedout" for="pl-speed"></output>
 </div>
 <div class="presets" role="group" aria-label="Speed presets"><button type="button" data-speed="50">50%%</button><button type="button" data-speed="60">60%%</button><button type="button" data-speed="70">70%%</button><button type="button" data-speed="80">80%%</button><button type="button" data-speed="90">90%%</button><button type="button" data-speed="100">100%%</button></div>
</section>
<section class="rec" id="pl-rec" aria-label="Recording">
 <div class="rec-row">
  <label class="btn file">Choose your recording<input type="file" id="pl-file" accept="audio/*,.mp3,.m4a,.aac,.wav,.aif,.aiff,.flac,.ogg" hidden></label>
  <span class="rec-now"><strong id="pl-recname">No recording loaded</strong> <span id="pl-recsrc" class="muted">metronome mode</span></span>
  <button type="button" id="pl-forget" hidden>Forget</button>
 </div>
 <div class="modes" id="pl-modes" role="group" aria-label="Play with" hidden>
  <button type="button" data-mode="audio" aria-pressed="false">Recording</button><button type="button" data-mode="metro" aria-pressed="true">Metronome</button>
 </div>
%(where)s
 <p class="rec-hint muted">Your own file, played in this browser: nothing is uploaded. Drop a file here, or <a href="index.html#recordings">add all your recordings at once</a>.</p>
 <p id="pl-status" class="status" role="status"></p>
</section>
%(approx)s
<section class="occs" aria-label="Sections">
 <h2>Sections</h2>
 <p class="muted small">In the song's running order (%(nbars)s bars). Tap a name to jump there, <strong>Loop</strong> to repeat it; tap any bar to jump to it.</p>
 <ol id="pl-occs" class="occ-list"></ol>
</section>
<details class="panel" id="pl-loopbox">
 <summary>Loop a range</summary>
 <p><label>From <select id="pl-from"></select></label> <label>to <select id="pl-to"></select></label> <button type="button" id="pl-loopsecs">Loop sections</button></p>
 <p><label>Bars <input type="number" id="pl-bara" min="1" value="1" inputmode="numeric"></label> <label>to <input type="number" id="pl-barb" min="1" inputmode="numeric"></label> <button type="button" id="pl-loopbars">Loop bars</button></p>
 <p><label class="check"><input type="checkbox" id="pl-countin"> One-bar count-in before each pass (and when you press play)</label></p>
 <p><span id="pl-loopstate" class="muted"></span> <button type="button" id="pl-loopoff">Stop looping</button></p>
</details>
<details class="panel" id="pl-sync">
 <summary>Sync to your recording</summary>
 <div id="pl-sync-off"><p class="muted">Load a recording first. The bars of a recording only line up with the chart once the player knows where bar 1 starts and the tempo, or a tapped timing map.</p></div>
 <div id="pl-sync-on" hidden>
  <p>Timing: <span id="pl-mapsrc"></span> <button type="button" id="pl-undo" hidden>Undo</button> <button type="button" id="pl-reset" hidden>Forget my timing</button></p>
  <h3>Check it by ear</h3>
  <p class="muted small">Turn on the beat click and play the recording: a high click on beat 1 of every bar and quieter clicks on the other beats, placed by the timing. If the high click lands where the record's bars begin, the timing is right. The <strong>Click</strong> button by the play button does the same.</p>
  <div class="checkrow">
   <label class="check"><input type="checkbox" id="pl-recclick"> Beat click over the recording</label>
   <label class="vol">Click volume <input type="range" id="pl-recvol" min="0" max="100" step="5" value="60"></label>
   <button type="button" id="pl-play2">Play</button>
  </div>
  <h3>Fix a bar that is off</h3>
  <p class="muted small">If the chart (the highlight and the click) is ahead of the record or behind it from some bar on, play or step to that bar and tap a fix. It moves this bar and every bar after it; the bars before stay where they are. Not right? Undo.</p>
  <p id="pl-fixfrom" class="fixfrom"></p>
  <div class="fix">
   <p class="fix-lbl">The chart comes in <strong>too early</strong>:</p>
   <button type="button" data-fix="1,beat">Later by 1 beat</button><button type="button" data-fix="1,bar">Later by 1 bar</button>
   <p class="fix-lbl">The chart comes in <strong>too late</strong>:</p>
   <button type="button" data-fix="-1,beat">Earlier by 1 beat</button><button type="button" data-fix="-1,bar">Earlier by 1 bar</button>
  </div>
  <h3>Bar 1</h3>
  <p>Starts at <strong id="pl-offset"></strong> <button type="button" id="pl-bar1">Tap: bar 1 starts now</button></p>
  <p class="nudge"><button type="button" data-nudge="-0.5">−0.5 s</button><button type="button" data-nudge="-0.05">−0.05 s</button><button type="button" data-nudge="0.05">+0.05 s</button><button type="button" data-nudge="0.5">+0.5 s</button></p>
  <h3>Tempo</h3>
  <p>♩ = <strong id="pl-tempo"></strong><span id="pl-tempo-h" class="muted"></span></p>
  <p class="nudge"><button type="button" data-tempo="-1">−1</button><button type="button" data-tempo="-0.1">−0.1</button><button type="button" data-tempo="0.1">+0.1</button><button type="button" data-tempo="1">+1</button></p>
  <h3>Tap along</h3>
  <p class="muted small">Play the recording and tap on each downbeat (or each section's first downbeat). The taps become the timing map, saved on this device. Space or T also taps.</p>
  <p><label>Tap <select id="pl-tapmode"><option value="bars">every bar</option><option value="sections">each section start</option></select></label> <button type="button" id="pl-tapstart">Start tapping</button></p>
  <p id="pl-tapnext" role="status"></p>
  <p><button type="button" id="pl-tap" class="tap" hidden>Tap</button> <button type="button" id="pl-tapundo" hidden>Undo</button> <button type="button" id="pl-tapdone" hidden>Finish</button> <button type="button" id="pl-tapcancel" hidden>Cancel</button></p>
  <h3>Export</h3>
  <p class="muted small">This is the timing in use, your fixes included. To keep it, paste it into the song's data as <code>"timing"</code> (AUTHORING.md). Or paste one here and use it.</p>
  <textarea id="pl-json" rows="3" spellcheck="false" aria-label="Timing map as JSON"></textarea>
  <p><button type="button" id="pl-copy">Copy</button> <button type="button" id="pl-download">Download</button> <button type="button" id="pl-import">Use pasted timing</button></p>
 </div>
</details>
<details class="panel">
 <summary>Keys and tips</summary>
 <ul class="small">
  <li><kbd>Space</kbd> play / pause · <kbd>←</kbd> <kbd>→</kbd> previous / next bar · <kbd>↑</kbd> <kbd>↓</kbd> (or <kbd>Shift</kbd>+arrows) previous / next section · <kbd>L</kbd> loop this section · <kbd>M</kbd> click on/off (with a recording: the beat click) · <kbd>−</kbd> <kbd>+</kbd> speed.</li>
  <li>The strum row is a <strong>suggested</strong> pattern to play along with, not a transcription.</li>
  <li>The screen stays awake while playing where the browser allows it.</li>
 </ul>
</details>
</div>
<script type="application/json" id="play-data">%(data)s</script>
<script src="../player.js" defer></script>
"""



def flashcards_name(lv):
    """'level-01' -> 'flashcards-level-01' (the page and PDF name)."""
    return "flashcards-" + lv["id"]


def svg_chord(ch):
    from . import svg
    return svg.chord_svg(ch, labels="none", size="compact")


def first_sentence(text):
    """The note's first sentence, for a one-line note under a flashcard's name."""
    import re as _re
    m = _re.match(r"(.+?[.!?])(?:\s|$)", text.strip())
    return (m.group(1) if m else text).strip()


# Arial Bold advance widths (1/1000 em) for the characters of chord symbols; anything else counts as 0.72 em
_ARIAL_BOLD = dict(zip("ABCDEFG", (722, 722, 722, 722, 667, 611, 778)))
_ARIAL_BOLD.update({c: 556 for c in "0123456789asx"})
_ARIAL_BOLD.update({"m": 889, "b": 611, "d": 611, "u": 611, "g": 611, "o": 611, "n": 611, "i": 278, "j": 278,
                    "l": 278, "(": 333, ")": 333, "/": 278, "+": 584, "-": 333, " ": 278, "°": 400, "ø": 611,
                    "♯": 720, "♭": 600})
FLASH_NAME_PT = 0.92 * 1.68 * 72  # usable width of the name column (pt); see .fc-text in style.css
FLASH_NAME_MAX = 58  # largest name size (pt)


def _name_pt(text):
    return min(FLASH_NAME_MAX, FLASH_NAME_PT / (sum(_ARIAL_BOLD.get(c, 720) for c in text) / 1000.0))


def flash_name_layout(name):
    """(lines, font size in pt) for a flashcard's chord name: one line as large as fits the name column; a long
    name ('Bm7(add11)', 'Am(maj7)/G♯') may break before '/' or '(' onto two lines when that is clearly larger."""
    best = ([name], _name_pt(name))
    if best[1] >= 30:
        return best[0], round(best[1], 1)
    one = best[1]
    for marks in ("/", "("):  # a slash chord breaks before its bass; otherwise before a bracket
        for k in range(1, len(name)):
            if name[k] in marks:
                parts = [name[:k], name[k:]]
                size = min(min(_name_pt(p) for p in parts), 36)
                if size > max(best[1], one * 1.15):
                    best = (parts, size)
        if len(best[0]) > 1:
            break
    return best[0], round(best[1], 1)


def _bar_parts(bar):
    """(meter text or '', [chord names as printed]) of one bar; a % repeat is the name '%'."""
    toks = list(bar)
    meter = ""
    if toks and toks[0].startswith("["):
        meter = toks.pop(0)[1:-1].split("=")[0]
    if toks == ["%"]:
        return meter, ["%"]
    return meter, [("N.C." if t in ("NC", "N.C.") else T.pretty_symbol(t)) for t in toks if t != "."]


# ---- how wide a bar's text prints on a back (the chord-name legibility rule, "Fitting a sheet" in AUTHORING.md)
# advance widths of the bold system sans, per 1000 em (Helvetica Bold metrics, rounded up a little)
_GLYPH_W = {" ": 278, ".": 278, "/": 278, "(": 333, ")": 333, "%": 889, "+": 584, "♯": 600, "♭": 560,
            "m": 889, "i": 278, "j": 278, "l": 278, "f": 333, "t": 333, "r": 389, "I": 278, "J": 556,
            "M": 833, "W": 944, "G": 778, "O": 778, "Q": 778, "E": 667, "F": 611, "L": 611}
BAR_PT = (12, 9.4, 8.2)  # a back's bar text: .bar, .bar.l, .bar.xl (pt); never smaller than the last
BAR_LH = (1.55, 1.4, 1.3)  # their line heights
BAR_PAD = 0.1  # a bar cell's padding and border (in)
STRIP_GAP = 0.22  # between strip columns, and between songs side by side (in)
SIDE_SONG_W = 7.5 - 3.05 - 0.22  # the song beside a scale diagram (.bmix.side)


def _text_w(s, pt):
    """Printed width (inches) of bold text at `pt` points: a slight overestimate, so a name that fits does."""
    w = 0
    for ch in s:
        w += _GLYPH_W.get(ch, 556 if ch.isdigit() else 722 if ch.isupper() else 611)
    return w / 1000.0 * pt / 72 * 1.08


def _bar_fit(bar, inner):
    """How a bar prints in a cell `inner` inches wide (text area): (size index into BAR_PT, lines), the largest size
    that keeps the bar on one line, else the largest at which it wraps only between chord names (each name whole);
    None if some chord name (or the meter) cannot fit whole even at the smallest size."""
    meter, names = _bar_parts(bar)

    def lines_at(pt):
        sp = _text_w(" ", pt)
        seq = ([(_text_w(meter, pt * 0.7) + 0.11, 0)] if meter else []) + \
            [(_text_w(n, pt), sp if k else 0) for k, n in enumerate(names)]  # (width, space before it)
        if max(w for w, _ in seq) > inner:
            return None
        n, cur = 1, 0
        for w, gap in seq:
            if cur and cur + gap + w > inner:
                n, cur = n + 1, w
            else:
                cur += (gap if cur else 0) + w
        return n
    fits = [lines_at(pt) for pt in BAR_PT]
    for k, n in enumerate(fits):
        if n == 1:
            return k, 1
    for k, n in enumerate(fits):
        if n:
            return k, n
    return None


def bar_inner(song_w, cols):
    """Text width (in) of one bar cell when a song is `song_w` inches wide with its sections in `cols` columns."""
    return ((song_w - STRIP_GAP * (cols - 1)) / cols - 0.02) / 4 - BAR_PAD


def song_fits(proj, it, song_w, cols):
    """True when every bar of the song's printed sections keeps its chord names whole at this width."""
    s = proj.songs[it["song"]]
    inner = bar_inner(song_w, cols)
    return all(_bar_fit(bar, inner) for sec in s["sections"] if sec["name"] in it["sections"] for bar in sec["bars"])


def bar_strip(sec, song, focus=False, inner=None):
    """A song section as a compact strip of bar cells (four to a row): chord names, % repeats, meter changes. Each
    chord name is one unbreakable span; `inner` (the cell's text width on a back, inches) picks the type size."""
    cells = []
    for bar in sec["bars"]:
        m, names = _bar_parts(bar)
        meter = ('<span class="meter">%s</span>' % escape(m)) if m else ""
        if names == ["%"]:
            txt = '<span class="pct">%</span>'
        else:
            txt = " ".join('<span class="cs">%s</span>' % escape(n) for n in names)
        if inner is not None:
            fit = _bar_fit(bar, inner) or (len(BAR_PT) - 1, 1)
            cls = "bar" + ("", " l", " xl")[fit[0]] + (" w%d" % fit[1] if fit[1] > 1 else "")
        else:
            n = len(" ".join(names)) + (4 if m else 0)
            cls = "bar" + (" l" if n > 7 else "") + (" xl" if n > 11 else "")
        cells.append('<span class="%s">%s%s</span>' % (cls, meter, txt))
    rep = (' <span class="rep">×%d</span>' % sec["repeat"]) if sec["repeat"] > 1 else ""
    note = ('<p class="snote">%s</p>' % C.inline(sec["note"])) if sec["note"] else ""
    return ('<div class="strip"><p class="stitle">%s%s%s</p><div class="bars4">%s</div>%s</div>'
            % (escape(sec["name"]), rep, ' <span class="wk-mark">★ this week</span>' if focus else "", "".join(cells), note))


def _range_text(nums):
    """[1, 2, 3, 4] -> '1–4'; [1, 3] -> '1 and 3'; [1, 2, 5] -> '1, 2 and 5'."""
    nums = list(nums)
    if not nums:
        return ""
    if len(nums) > 2 and nums == list(range(nums[0], nums[-1] + 1)):
        return "%d–%d" % (nums[0], nums[-1])
    if len(nums) == 1:
        return str(nums[0])
    return ", ".join(str(n) for n in nums[:-1]) + " and %d" % nums[-1]


# rough printed heights (inches) of the back-page items; the PDF check is the real test
PAGE_W = 7.5


def _pack(widths, page=PAGE_W):
    rows, cur = 0, page + 1
    for w in widths:
        if cur + w > page:
            rows += 1
            cur = 0
        cur += w
    return rows


# compact chord boxes on the backs, printed width in inches by density (0 normal, 1 dense, 2 denser)
BOX_W = {"x": (0.92, 0.84, 0.76), "s": (0.72, 0.66, 0.6), "l": (0.76, 0.68, 0.6)}


def _box_h(w):
    return 0.95 * w + 0.19  # the box (about square) plus the chord name


GRID_COLS = 12  # the back's chord grid: 12 columns across 7.5 in


def back_cells(proj, items, dense):
    """The chord groups of a back as grid cells, each with a column span: the transitions (big boxes), the colour
    lines (half the page each: boxes plus captions) and the other shapes. Dense auto-flow packs small groups into
    the holes the others leave."""
    cells = []
    col = PAGE_W / GRID_COLS
    order = {"changes": 0, "lines": 1, "shapes": 2}  # small shape groups last: dense flow drops them into holes
    for it in sorted((i for i in items if i["kind"] in order), key=lambda i: order[i["kind"]]):
        if it["kind"] == "changes":
            for g in it["groups"]:
                if g.get("line"):
                    cells.append({"kind": "l", "line": g["line"], "label": g["label"]})
                else:
                    cells.append({"kind": "x", "group": g})
        elif it["kind"] == "lines":
            for ln in it["lines"]:
                cells.append({"kind": "l", "line": ln})
        elif it["kind"] == "shapes":
            for g in it["groups"]:
                if g.get("merged") and len(g["ids"]) > 3:  # odds and ends: in threes, to fill the holes
                    for k in range(0, len(g["ids"]), 3):
                        cells.append({"kind": "s", "group": dict(g, ids=g["ids"][k:k + 3])})
                else:
                    cells.append({"kind": "s", "group": g})
    for c in cells:
        if c["kind"] == "l":
            n = len(c["line"]["row"])
            w = max(PAGE_W / 2 - 0.1, n * (BOX_W["l"][dense] + 0.08) + 0.2)
        else:  # wide enough for the boxes; a long label may wrap onto two lines
            g = c["group"]
            w = max(len(g["ids"]) * (BOX_W["s" if g.get("pool") else c["kind"]][dense] + 0.08) + 0.22,
                    len(g["label"]) * (0.1 if c["kind"] == "x" else 0.075) / (1 if c["kind"] == "x" and not g.get("note") else 2) + 0.25)
        c["span"] = min(GRID_COLS, max(2, int(-(-(w - 0.05) // col))))
    return cells


def _cell_h(c, dense):
    if c["kind"] == "l":
        col_w = c["span"] * PAGE_W / GRID_COLS - 0.2
        caps = sum(1 + int(len(ch["text"]) * 0.066 // col_w) for ch in c["line"]["changes"])
        return 0.24 + _box_h(BOX_W["l"][dense]) + 0.15 * caps + 0.1
    w = c["span"] * PAGE_W / GRID_COLS
    per_row = max(1, int((w - 0.2) // (BOX_W[c["kind"]][dense] + 0.08)))
    rows = -(-len(c["group"]["ids"]) // per_row)
    label = 0.24 if c["kind"] == "x" else 0.2
    return label + rows * _box_h(BOX_W[c["kind"]][dense]) + 0.1


def _pack_h(cells, dense):
    """Height of the dense-packed grid: each cell goes in the first row with room for it."""
    rows = []  # [free columns, height]
    for c in cells:
        h = _cell_h(c, dense)
        for r in rows:
            if r[0] >= c["span"]:
                r[0] -= c["span"]
                r[1] = max(r[1], h)
                break
        else:
            rows.append([GRID_COLS - c["span"], h])
    return sum(r[1] for r in rows) + 0.06 * len(rows)


def _estimate(proj, it, dense=0):
    """Rough printed height (inches) of a back's scale, song or answer item; the chord grid is _pack_h."""
    if it["kind"] == "scale":
        sc = proj.scales[it["scale"]]
        if not sc.get("run"):
            return 2.3
        return {"octave": 2.35, "position": 2.55, "both": 3.3}[it["stage"]] + 0.15 * len(sc["run"]["notes"])
    if it["kind"] == "song":  # one song across the page, in two columns where its chord names fit
        return song_h(proj, it, PAGE_W, 2 if song_fits(proj, it, PAGE_W, 2) else 1)
    if it["kind"] == "answer":
        return 0.45
    return 0


def song_h(proj, it, song_w, cols):
    """Printed height (in) of a song's strips `song_w` inches wide in `cols` columns: rows grow where a bar wraps."""
    s = proj.songs[it["song"]]
    inner = bar_inner(song_w, cols)
    col_w = (song_w - STRIP_GAP * (cols - 1)) / cols
    hs = []
    for sec in s["sections"]:
        if sec["name"] not in it["sections"]:
            continue
        rows = 0
        for k in range(0, len(sec["bars"]), 4):
            row = 0.29
            for bar in sec["bars"][k:k + 4]:
                fit = _bar_fit(bar, inner) or (len(BAR_PT) - 1, 1)
                row = max(row, fit[1] * BAR_PT[fit[0]] * BAR_LH[fit[0]] / 72 + 0.03)
            rows += row
        note = 0.15 * (1 + int(len(sec["note"]) * 0.06 // col_w)) if sec["note"] else 0
        hs.append(0.24 + rows + note + 0.06)
    form = 0
    if s.get("form_print") and len(it["sections"]) == len(s["sections"]):
        form = 0.2 * (1 + int(len(" → ".join(s["form_print"])) * 0.078 // song_w))
    body = max(sum(hs) / cols + (0.25 if cols > 1 else 0), max(hs) if hs else 0)
    return body + 0.34 + form


def song_plan(proj, scales, songs, wide=False):
    """How a back prints its song charts, chosen so that every chord name stays whole (song_fits):
    "side" (one song beside the one scale diagram), "pair" (two or three songs side by side, one column each) or
    "stack" (each song across the page, its sections in two columns, or one where the names need the width).
    Side wins when it is legible; otherwise the shorter of pair and stack. `wide` (set when the print measured a bar
    running over) stacks every song in one column, the widest bars there are. Returns {"mode", "w", "cols", "h"}:
    widths and strip columns per song, and the height of the songs (for side: of the scale and song together)."""
    if not songs:
        return {"mode": "stack", "w": [], "cols": [], "h": 0}
    if wide:
        return {"mode": "stack", "w": [PAGE_W] * len(songs), "cols": [1] * len(songs),
                "h": sum(song_h(proj, it, PAGE_W, 1) for it in songs)}
    if _side(proj, scales, songs) and song_fits(proj, songs[0], SIDE_SONG_W, 1):
        return {"mode": "side", "w": [SIDE_SONG_W], "cols": [1],
                "h": max(_estimate(proj, scales[0]), song_h(proj, songs[0], SIDE_SONG_W, 1) + 1.0)}
    cols = [2 if song_fits(proj, it, PAGE_W, 2) else 1 for it in songs]
    plans = [{"mode": "stack", "w": [PAGE_W] * len(songs), "cols": cols,
              "h": sum(song_h(proj, it, PAGE_W, c) for it, c in zip(songs, cols))}]
    if 2 <= len(songs) <= 3:
        w = (PAGE_W - STRIP_GAP * (len(songs) - 1)) / len(songs)
        if all(song_fits(proj, it, w, 1) for it in songs):
            plans.append({"mode": "pair", "w": [w] * len(songs), "cols": [1] * len(songs),
                          "h": max(song_h(proj, it, w, 1) for it in songs)})
    return min(plans, key=lambda p: p["h"])


def _estimate_back(proj, items, dense=0, wide=False):
    scales = [i for i in items if i["kind"] == "scale"]
    songs = [i for i in items if i["kind"] == "song"]
    h = _pack_h(back_cells(proj, items, dense), dense) + sum(_estimate(proj, i, dense) for i in items if i["kind"] == "answer")
    plan = song_plan(proj, scales, songs, wide)
    if plan["mode"] == "side":
        return h + plan["h"]
    return h + sum(_estimate(proj, i, dense) for i in scales) + plan["h"]


def _side(proj, scales, songs):
    """One playable position (one stage) and one song: the song's bars may go beside the diagram."""
    return (len(scales) == 1 and len(songs) == 1 and scales[0]["stage"] != "both"
            and bool(proj.scales[scales[0]["scale"]].get("run")))


def _plain(html_text):
    import re as _re
    from html import unescape
    # inline emphasis joins up; any other tag ends a run of chord symbols (a paragraph, a list item, a span)
    t = _re.sub(r"</?(?:strong|em|b|i)>", "", html_text)
    return _re.sub(r"[ \t\n]+", " ", unescape(_re.sub(r"<[^>]+>", " ¦ ", t)))


def _host(url):
    """'https://www.example.com/a/b' -> 'example.com' (link text for sources)."""
    h = url.split("://", 1)[-1].split("/", 1)[0]
    return h[4:] if h.startswith("www.") else h


def _slug(s):
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in s).strip("-")
