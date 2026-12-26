#!/usr/bin/env python3
"""GuitarPractice build.

    python3 build.py            validate everything, then build the site into site/
    python3 build.py check      validate only (no output written)
    python3 build.py pdf        build, then print every level packet, side packet, chord flashcard deck
                                and song chart to out/pdf/*.pdf (and copy them into site/pdf/)
    python3 build.py serve [PORT]   serve site/ at http://localhost:8000/
    python3 build.py samples    list entries still marked "sample": true
    python3 build.py clean      delete site/ and out/

Python 3 standard library only. See AUTHORING.md.
"""

import functools
import http.server
import json
import os
import re
import shutil
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from engine import content, model, pdf  # noqa: E402
from engine.pages import FLASH_PER_PAGE, SiteWriter, flashcards_name, layout  # noqa: E402

SITE = os.path.join(ROOT, "site")
LOCAL_AUDIO = os.path.join(ROOT, "local", "audio")  # the player's own recordings; git-ignored, served by `serve` only
AUDIO_EXTS = (".mp3", ".m4a", ".aac", ".mp4", ".wav", ".aif", ".aiff", ".flac", ".ogg", ".oga", ".opus", ".webm", ".caf")
STATIC_FILES = ("style.css", "player.js", "recordings.js")
OUT = os.path.join(ROOT, "out")


def validate():
    proj = model.Project(ROOT)
    chapters = content.load_chapters(ROOT, proj.rep)
    slugs = [c["slug"] for c in chapters]
    for lv in list(proj.levels.values()) + list(proj.packets.values()):  # reading lists name Learn chapters by slug
        for r in lv["reading"]:
            if r["chapter"] not in slugs:
                proj.rep.error(lv["where"], "reading: no Learn chapter with slug '%s' (have: %s)"
                               % (r["chapter"], ", ".join(slugs)))
    renderer = content.Renderer(proj, chapters)
    checker = SiteWriter(ROOT, proj, chapters, renderer)
    for lv in list(proj.levels.values()) + list(proj.packets.values()):  # every chord a front names is on its back
        checker.check_named_chords(lv)
    return proj, chapters, renderer


def report(proj, stage):
    rep = proj.rep
    for w in rep.warnings:
        print("warning: " + w)
    rep.warnings = []
    if rep.errors:
        print("\n%d error(s) found during %s:\n" % (len(rep.errors), stage), file=sys.stderr)
        for e in rep.errors:
            print("  ERROR " + e, file=sys.stderr)
        print("\nBuild failed. Nothing is published until these are fixed.", file=sys.stderr)
        sys.exit(1)


def build(pdf_links=False):
    proj, chapters, renderer = validate()
    report(proj, "validation")
    if os.path.isdir(SITE):
        shutil.rmtree(SITE)
    w = SiteWriter(ROOT, proj, chapters, renderer, pdf_links=pdf_links)
    w.build_all()  # shortcode errors are found while rendering
    report(proj, "rendering content")
    for name in STATIC_FILES:
        shutil.copy(os.path.join(ROOT, "static", name), os.path.join(SITE, name))
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    print("OK  %d chords, %d scales, %d songs, %d levels, %d side packets, %d chapters -> %d pages in site/"
          % (len(proj.chords), len(proj.scales), len(proj.songs), len(proj.levels), len(proj.packets), len(chapters),
             len(w.written)))
    samples = proj.samples() + ["chapter %s (%s)" % (c["slug"], c["file"]) for c in chapters if c["sample"]]
    if samples:
        kinds = {}
        for s in samples:
            kinds[s.split()[0]] = kinds.get(s.split()[0], 0) + 1
        print("note: SAMPLE entries still present (%s); `python3 build.py samples` lists them"
              % ", ".join("%d %s%s" % (n, k, "s" if n > 1 else "") for k, n in kinds.items()))
    return proj, w


def build_pdfs():
    try:
        browser = pdf.find_browser()
    except pdf.PdfError as e:
        print("ERROR " + str(e), file=sys.stderr)
        sys.exit(1)
    proj, w = build(pdf_links=True)
    print("printing with %s" % browser)
    out_dir = os.path.join(OUT, "pdf")
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    errors = []
    try:
        for lv in list(proj.levels.values()) + list(proj.packets.values()):
            errors += fit_backs(browser, w, lv)
        w.practice()  # the level, week and side-packet pages again, with the fitted backs
        for lv in proj.levels.values():
            errors += check_sheets(browser, w, lv)
            target = os.path.join(out_dir, lv["id"] + ".pdf")
            pdf.print_pdf(browser, os.path.join(SITE, "practice", lv["id"] + ".html"), target)
            print("  %s  (%d pages)" % (os.path.relpath(target, ROOT), pdf.page_count(target)))
            for n in range(1, len(lv["week_plan"]) + 1):
                name = "%s-week-%d" % (lv["id"], n)
                target = os.path.join(out_dir, name + ".pdf")
                pdf.print_pdf(browser, os.path.join(SITE, "practice", name + ".html"), target)
                k = pdf.page_count(target)
                print("  %s  (%d pages)" % (os.path.relpath(target, ROOT), k))
                if k != 2 * len(lv["sessions"]):
                    errors.append("%s week %d prints on %d pages (must be %d: a front and a back per session)"
                                  % (lv["where"], n, k, 2 * len(lv["sessions"])))
            name = flashcards_name(lv)  # the chord flashcards: 8 to a page, so exactly ceil(cards / 8) pages
            target = os.path.join(out_dir, name + ".pdf")
            pdf.print_pdf(browser, os.path.join(SITE, "practice", name + ".html"), target)
            k, cards = pdf.page_count(target), len(proj.flashcard_deck(lv))
            want = max(1, -(-cards // FLASH_PER_PAGE))
            print("  %s  (%d cards, %d pages)" % (os.path.relpath(target, ROOT), cards, k))
            if k != want:
                errors.append("%s chord flashcards print on %d pages (must be %d: %d cards, %d to a page)"
                              % (lv["where"], k, want, cards, FLASH_PER_PAGE))
        for pk in proj.packets.values():  # a side packet: its sheets only, a front and a back each
            errors += check_sheets(browser, w, pk)
            target = os.path.join(out_dir, pk["id"] + ".pdf")
            pdf.print_pdf(browser, os.path.join(SITE, "practice", pk["id"] + ".html"), target)
            k = pdf.page_count(target)
            print("  %s  (%d pages)" % (os.path.relpath(target, ROOT), k))
            if k != 2 * len(pk["sheets"]):
                errors.append("%s prints on %d pages (must be %d: a front and a back per sheet)"
                              % (pk["where"], k, 2 * len(pk["sheets"])))
        for s in proj.songs.values():
            target = os.path.join(out_dir, "song-%s.pdf" % s["id"])
            pdf.print_pdf(browser, os.path.join(SITE, "songs", s["id"] + ".html"), target)
            n = pdf.page_count(target)
            print("  %s  (%d page%s)" % (os.path.relpath(target, ROOT), n, "" if n == 1 else "s"))
            if n != 1:
                print("warning: song chart '%s' prints on %d pages; aim for one" % (s["id"], n))
    except pdf.PdfError as e:
        print("ERROR " + str(e), file=sys.stderr)
        sys.exit(1)
    if errors:
        for e in errors:
            print("  ERROR " + e, file=sys.stderr)
        print("\nPDF check failed: shorten the sheets above (see AUTHORING.md, \"Fitting a sheet\").", file=sys.stderr)
        sys.exit(1)
    shutil.copytree(out_dir, os.path.join(SITE, "pdf"))
    print("OK  PDFs in out/pdf/ and copied to site/pdf/")


BACK_PAGE_IN = 11 - 0.38 - 0.36 - 0.05  # Letter height minus the facepage margins, less a little slack


# a back's printed height (in) and its song bars whose text runs past the bar (a chord name too wide to fit whole)
BACK_PROBE = ('[e.scrollHeight/96, [].filter.call(e.querySelectorAll(".bar"), function(b){'
              'return b.scrollWidth > b.clientWidth + 1;}).length]')


def fit_backs(browser, w, lv):
    """Measure every back of a level as printed. Where a song bar's text runs over its cell, print that back's
    songs one above the other in one column (the widest bars); where the back runs over a page, make it denser:
    smaller chord boxes (twice), then whole-song charts become a pointer to the song's own chart. Chords and
    scales are never dropped; a back that still runs over is reported by check_sheets, and one whose bars still
    run over fails here."""
    css = open(os.path.join(ROOT, "static", "style.css"), encoding="utf-8").read().replace("@media print", "@media all")
    tmp = os.path.join(SITE, "practice", ".measure-%s.html" % lv["id"])
    errors = []
    for sh in lv["sheets"]:  # start from the roomiest layout and step down only where the print runs over
        w.back_force[(lv["id"], sh["week"], sh["session"])] = 0
    for _ in range(7):  # one step for the wide songs, four for density, and a last look
        body = "".join(w.sheet_back(lv, sh, "").replace('class="sheet face back', 'data-k="%d%s" class="sheet face back'
                                                         % (sh["week"], sh["session"]), 1) for sh in lv["sheets"])
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write('<!doctype html><html><head><meta charset="utf-8"><style>%s\n.sheet.face{width:7.5in;margin:0;'
                     'border:0;padding:0;display:flow-root}</style></head><body class="wide packet"><main>%s</main>'
                     '</body></html>' % (css, body))
        try:
            got = pdf.measure(browser, tmp, ".face.back", "data-k", BACK_PROBE)
        finally:
            os.remove(tmp)
        bumped = False
        for sh in lv["sheets"]:
            key = (lv["id"], sh["week"], sh["session"])
            if got.get("%d%s" % (sh["week"], sh["session"]), [0, 0])[1]:
                if key in w.back_wide:
                    errors.append("%s %s: a song bar's chord names do not fit its cell even with the songs in one "
                                  "column" % (lv["where"], sheet_name(lv, sh)))
                else:
                    w.back_wide.add(key)
                    bumped = True
        over = [sh for sh in lv["sheets"] if got.get("%d%s" % (sh["week"], sh["session"]), [0])[0] > BACK_PAGE_IN]
        for sh in over:
            key = (lv["id"], sh["week"], sh["session"])
            cur = w.back_force[key]
            if cur < 4:
                w.back_force[key] = cur + 1
                bumped = True
        if not bumped:
            break
    return sorted(set(errors))


def sheet_name(lv, sh):
    return ("sheet %d" % sh["week"]) if lv.get("packet") else ("week %d session %s" % (sh["week"], sh["session"]))


def check_sheets(browser, w, lv):
    """The cover and the month-at-a-glance page are one page each (so week 1 Session A's front is page 3, an odd,
    right-hand page), and every session sheet prints as exactly two pages: one front, one back."""
    tmp_html = os.path.join(SITE, "practice", ".check-%s.html" % lv["id"])
    tmp_pdf = os.path.join(OUT, "check", lv["id"] + "-sheets.pdf")
    errors = []

    def pages_for(body):
        with open(tmp_html, "w", encoding="utf-8") as fh:
            fh.write(layout(w.site, "check", body, 1, "practice", "wide packet"))
        pdf.print_pdf(browser, tmp_html, tmp_pdf)
        return pdf.page_count(tmp_pdf)

    try:
        if not lv.get("packet"):  # a side packet has no cover: its sheets only
            n = pages_for(w.front_matter(lv))
            if n != 2:
                errors.append("%s: the cover and the month at a glance print on %d pages (must be 2: one each)" % (lv["where"], n))
        n = pages_for(w.sheets(lv))
        if n != 2 * len(lv["sheets"]):
            for sh in lv["sheets"]:
                for face in ("front", "back"):
                    k = pages_for(w.sheets(lv, only=(sh["week"], sh["session"], face)))
                    if k != 1:
                        errors.append("%s %s: the %s prints on %d pages (must be 1)"
                                      % (lv["where"], sheet_name(lv, sh), face, k))
            if not errors:
                errors.append("%s: the sheets print on %d pages instead of %d" % (lv["where"], n, 2 * len(lv["sheets"])))
    finally:
        if os.path.exists(tmp_html):
            os.remove(tmp_html)
        shutil.rmtree(os.path.join(OUT, "check"), ignore_errors=True)
    return errors


class Handler(http.server.SimpleHTTPRequestHandler):
    """site/, plus /local-audio/: the git-ignored local/audio/<song-id>.<ext> files and a manifest of them, so the
    play-along player opens with the recording loaded on this machine. Nothing under local/ is ever built into
    site/ or deployed."""

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/local-audio/manifest.json":
            songs = {}
            if os.path.isdir(LOCAL_AUDIO):
                for f in sorted(os.listdir(LOCAL_AUDIO)):
                    sid, ext = os.path.splitext(f)
                    if ext.lower() in AUDIO_EXTS:
                        songs.setdefault(sid, f)
            body = json.dumps({"songs": songs}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/local-audio/"):
            self.send_audio(self.translate_path(path))
            return
        super().do_GET()

    def send_audio(self, fpath):
        """A recording, with HTTP Range support so the player can seek in it."""
        if not os.path.isfile(fpath):
            self.send_error(404, "No such recording in local/audio/")
            return
        size = os.path.getsize(fpath)
        start, end = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "") or "")
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = min(int(rng.group(2)), size - 1) if rng.group(2) else size - 1
            else:
                start = max(0, size - int(rng.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        else:
            self.send_response(200)
        self.send_header("Content-Type", self.guess_type(fpath))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        with open(fpath, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def translate_path(self, path):
        p = urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0])
        if p.startswith("/local-audio/"):
            name = os.path.basename(p[len("/local-audio/"):])
            return os.path.join(LOCAL_AUDIO, name) if name else LOCAL_AUDIO + os.sep
        return super().translate_path(path)


def serve(port):
    if not os.path.isdir(SITE):
        build()
    handler = functools.partial(Handler, directory=SITE)
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print("Serving site/ at http://localhost:%d/  (Ctrl+C to stop)" % port)
        if os.path.isdir(LOCAL_AUDIO):
            print("Play-along recordings from local/audio/ at /local-audio/")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "build"
    if cmd == "build":
        build()
    elif cmd == "check":
        proj, chapters, renderer = validate()
        # render content in memory too, so shortcode errors are caught
        for c in chapters:
            renderer.render(c["body"], c["file"], 1, c["line_offset"])
        report(proj, "validation")
        print("OK  everything validates")
    elif cmd == "samples":
        proj, chapters, _ = validate()
        for s in proj.samples() + ["chapter %s (%s)" % (c["slug"], c["file"]) for c in chapters if c["sample"]]:
            print(s)
    elif cmd == "pdf":
        build_pdfs()
    elif cmd == "serve":
        serve(int(argv[2]) if len(argv) > 2 else 8000)
    elif cmd == "clean":
        shutil.rmtree(SITE, ignore_errors=True)
        shutil.rmtree(OUT, ignore_errors=True)
        print("removed site/ and out/")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv)
