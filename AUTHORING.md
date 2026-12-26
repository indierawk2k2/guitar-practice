# Authoring guide

This is the contract for anyone adding content to GuitarPractice: chords,
scales, songs, Learn chapters, practice levels. Everything is plain files;
`python3 build.py` validates them and generates the site. If the build passes,
the content is structurally and musically consistent (chord frets really make
the named chord, scale dots really are in the scale, every reference exists,
every resolved session sheet is exactly 45 minutes).

Python 3 standard library only. No packages to install.

---

## 1. Commands

| Command | What it does |
|---|---|
| `python3 build.py` | Validate everything, then build the website into `site/`. |
| `python3 build.py check` | Validate only (including chapter shortcodes); writes nothing. |
| `python3 build.py pdf` | Build, then print every level packet to `out/pdf/<level-id>.pdf`, each week's four session sheets to `out/pdf/<level-id>-week-<n>.pdf`, each level's chord flashcards to `out/pdf/flashcards-<level-id>.pdf` (§6, "Chord flashcards"), each side packet to `out/pdf/<packet-id>.pdf` (§6, "Side packets"), and every song chart to `out/pdf/song-<song-id>.pdf`; copy them into `site/pdf/` and add the download links. Before printing it measures every sheet's back in the browser, makes any back that runs over denser and re-lays out any back where a song bar's chord names do not fit (see "Fitting a sheet"). **Fails if a song bar's chord names cannot be fitted whole, or if any session sheet's front or back prints on more than one page** (or the cover / glance page does, or a side packet does not print on exactly two pages per sheet), or if a flashcard deck does not print on exactly ceil(cards / 8) pages. |
| `python3 build.py serve [PORT]` | Serve `site/` at `http://localhost:8000/` (builds first if `site/` is missing). Also serves your own recordings from the git-ignored `local/audio/` to the play-along player (§5, "Local audio"). |
| `python3 build.py samples` | List every entry still marked as a sample. |
| `python3 build.py clean` | Delete `site/` and `out/`. |

`site/` and `out/` are build output and are git-ignored. Never commit them.

**PDF browser.** `pdf` uses a headless Chromium-family browser. It looks for, in
order: the `CHROME` environment variable; `/Applications/Google Chrome.app/…`;
`google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`,
`microsoft-edge` on `PATH`; then Chromium.app or Microsoft Edge.app on macOS.
If none is found it stops with a message listing what it tried.

**Deploy.** `.github/workflows/pages.yml` runs `python3 build.py pdf` on every
push to `main` (the Ubuntu runner has Chrome) and publishes `site/`, PDFs
included, to GitHub Pages. A validation error or an over-long sheet fails the
workflow, and nothing is deployed.

---

## 2. File layout

```
build.py                    the build command
engine/                     the build engine (no content here)
  theory.py                   notes, intervals, chord qualities, spelling
  model.py                    JSON loading, schemas, all data validation
  svg.py                      chord box / fretboard / bar-grid SVG renderers
  components.py               HTML snippets shared by pages and shortcodes
  content.py                  chapter front matter + shortcodes
  pages.py                    every generated page, incl. the print packet
  pdf.py                      headless-browser PDF printing
  play.py                     the play-along player's view of a song: form, strum, timing (§5)
static/style.css            the one stylesheet (screen light/dark + print)
static/player.js            the play-along player (plain JavaScript, no dependencies)
static/recordings.js        "Add my recordings" on the Play along index page
local/audio/                YOUR recordings for `build.py serve` — git-ignored, never committed or deployed
local/onedrive/             a staged copy of the recordings for your cloud folder (git-ignored; see "The recordings folder")
tools/timing_map.py         optional offline tool: measure a song's timing map from a recording (not used by build.py)
tools/analysis/             optional offline neural analysis (stems, beats, chords, structure) that grades maps and
                            proposes chart fixes; its own venv, results only in local/analysis/ (tools/README.md)
data/
  site.json                   site title, tagline, and the recordings folder the player points to
  chords/*.json               chord shapes
  scales/*.json               scale patterns and whole-neck diagrams
  songs/*.json                song charts (one song per file)
  song-bench.json             songs queued for later ("Next up" on the Songs page)
  levels/*.json               practice levels (one level per file)
  packets/*.json              side packets: short session-style routines outside the levels (§6, "Side packets")
content/
  learn/*.html                Learn chapters (front matter + HTML + shortcodes)
  pages/*.html                optional intro text for generated pages (see §8)
.github/workflows/pages.yml GitHub Pages deploy
```

Every `*.json` file in a `data/<kind>/` folder is read, in filename order. A
file may contain **one object or a list of objects** — group chords however you
like (`open-chords.json`, `barre-E-shape.json`, …). Songs and levels are
clearest one per file.

### IDs

Every chord, scale, song, level and side packet has an `id`. IDs must be unique within their
kind and use only letters, digits, `_`, `-`, `.` — no spaces and **no `#`**
(it breaks links). Write sharps out: `Fsharp_m_E2`, `D_over_Fsharp`. Flats are
fine as `b`: `Bb_A1`. Song, level and packet ids become file names
(`songs/<id>.html`, `practice/<id>.html`, `pdf/<id>.pdf`), so keep them short
and lowercase-with-dashes for those.

#### Chord id conventions

`<Sym>_<form>`, where `<Sym>` is the chord symbol with `#` written `sharp`
and `/` written `_over_` (flats stay `b`): `Fsharpm`, `E7sharp9`, `Gm7b5`,
`Ammaj7` for Am(maj7), `Emadd9` for Em(add9). `<form>` says what kind of
shape it is; the number is the fret of the root (or lowest fret):

| Form | Meaning | Examples |
|---|---|---|
| `open`, `open2`, `open3` | Open position (alternates numbered) | `C_open`, `G_open2`, `Em7_open3` |
| `<Sym>_over_<Bass>` | Slash chord (open unless suffixed) | `D_over_Fsharp`, `Am_over_Gsharp` |
| `barre_E<f>` / `barre_A<f>` | Movable, root on string 6 / 5 at fret f — barred or not | `G7_barre_E3`, `Cm7b5_barre_A3` |
| `part_E<f>` / `part_A<f>` / `thumb_E<f>` | Economy (partial) version of an E/A-shape | `G_part_E3`, `G_thumb_E3` |
| `s4_<f>` / `s5_<f>` | Other movable shapes rooted on string 4 / 5 | `Fdim7_s4_3`, `Bdim_s5_2` |
| `caged_<Shape><f>` | CAGED C-, G- or D-shape (E/A-shapes use `barre_`); `_part` = the playable part of a shape | `C_caged_G5`, `A_caged_C9`, `C_caged_G5_part` |
| `tri123_` / `tri234_` / `tri345_` + `root` / `inv1` / `inv2` | Triad on that string set, in that inversion | `G_tri123_inv1` (G/B) |
| `shell643_<f>` etc. | Shell voicing on the listed strings, root at fret f | `Gmaj7_shell643_3` |
| `dropD`, `ddropD`, `dadgad`, `openG`, `openD` | Alternate tuning (chord sets `tuning`) | `G5_dropD`, `C_openG` |

Library shapes are stored at one representative root: E-shapes mostly at G
(fret 3), A-shapes mostly at C (fret 3), triads at G, modes and pentatonics on
A, major-scale positions in G. Commonly needed pitches also get their own entry
(`F_barre_E1`, `Bm_barre_A2`, `Fsharpm_barre_E2`).

Chord files are grouped by family and numbered to fix the library order:
`01-open-major-minor`, `02-open-colour`, `03-open-slash`, `04-barre-E-shape`,
`05-barre-A-shape`, `06-triads`, `07-caged`, `08-tension`, `09-shells`,
`10-alt-tunings`.

#### Scale id conventions

`<Root>_<scale>_<where>`: `G_major_pos_E` (G major, E-shape CAGED position),
`A_minor_pent_pos1` … `pos5` (boxes), `A_dorian_pos5` (position at fret 5),
`G_major_neck` (whole-neck map), `interval_M3_C` (interval-shape diagrams),
`D_major_dadgad_neck` (alternate tuning).

### Notes, intervals, strings — conventions used everywhere

- **Notes:** a letter A–G plus `b`, `bb`, `#`, `##` (`C`, `F#`, `Bb`). The site
  displays them as ♭/♯ automatically; always type `b`/`#` in data.
- **Interval tokens:** `1 b2 2 #2 b3 3 4 #4 b5 5 #5 b6 6 bb7 b7 7 9 b9 #9 11 #11 13 b13`.
  `R` is accepted for `1`. Notes are spelled from the root with correct letter
  names (B♭ not A♯ in F major; `bb7` of C is B𝄫).
- **Per-string lists of six** (`frets`, `fingers`, `tuning`) are always written
  **low string first**: low E, A, D, G, B, high E.
- **String numbers** (in `barre` and scale `dots`) use guitar numbering:
  **6 = low E … 1 = high E.**
- **Frets are absolute fret numbers** as you'd say them on the guitar, never
  relative to the diagram's top.

These two orderings (lists low→high; string numbers 6→1) are the most common
source of mistakes. Validation catches almost all of them because the notes
come out wrong.

### Samples

Entries with `"sample": true` (and chapter front matter `sample: true`) show a
SAMPLE badge and are listed by `python3 build.py samples`. All sample content
has been replaced by real content (the former sample chords keep their ids,
e.g. `C_open`, `G_barre_E3`, `D_over_Fsharp`); `samples` should print nothing.

---

## 3. Chords — `data/chords/*.json`

```json
{
  "id": "C_open",
  "name": "C",
  "root": "C",
  "quality": "maj",
  "frets": "x32010",
  "fingers": "x32010",
  "tags": ["open"]
}
```

| Field | Req. | Meaning |
|---|---|---|
| `id` | yes | Unique id (see IDs). |
| `name` | yes | Chord symbol shown on the page: `C`, `Am7`, `D/F#`, `Bbmaj7`. Displayed with ♭/♯. |
| `root` | yes | Root note, e.g. `C`, `F#`, `Bb`. |
| `quality` | one of these two | A built-in quality name (table below). Supplies the formula and the library group. |
| `formula` | " | Interval tokens, `"1 3 5 b7"` or `["1","3","5","b7"]`. If `quality` is also given, the two must contain the same intervals. Required if `quality` isn't built in. |
| `omits` | no | Intervals of the formula deliberately absent from this voicing, e.g. `"5"` or `"5 9"`. Each must be in the formula. |
| `bass` | no | Slash-chord bass note: `D/F#` → `"bass": "F#"`. The lowest sounding string must be this note. May be outside the chord (`C/Bb`). |
| `frets` | yes | Six values low E → high E. `x` = muted, `0` = open, `N` = fret N (absolute). Three spellings: `"x32010"` (only when every fret is 0–9), `"x 3 2 0 1 0"` / `"x,3,2,0,1,0"`, or a list `["x", 3, 2, 0, 1, 0]`. **Use the list or spaced form for any fret ≥ 10.** |
| `fingers` | no (recommended) | Six values like `frets`: `1` index, `2` middle, `3` ring, `4` little, `T` thumb; `0`/`x`/`-` for open or muted strings. Every fretted string needs a finger and no open/muted string may have one. |
| `barre` | no | Usually leave it out — barres are **inferred from fingers** (same finger on the same fret on 2+ strings, with nothing lower fretted between them). Give it explicitly as `{"fret": 3, "from": 6, "to": 1, "finger": "1"}` (string numbers 6–1) or a list of those; `"barre": false` disables inference. |
| `base_fret` | no | Fret shown at the top of the diagram. Default: 1 (diagram shows the nut) if the highest fret is ≤ 4, else the lowest fretted fret (diagram shows "5fr"). |
| `tuning` | no | Six notes low → high, `"D A D G B E"` or a list. Default standard E A D G B E. A non-standard tuning is shown on the chord's library card (chord boxes don't print string names, so say the tuning in surrounding text too). |
| `tags` | no | Free labels shown as pills: `open`, `barre`, `E-shape`, `A-shape`, `slash`, `movable`, … |
| `group` | no | Override the library heading (default comes from `quality`; "Other" if unknown). Extra standard headings: `Slash chords`, `Triads & inversions`, `Shell voicings`, `Alternate tunings`. |
| `notes` | no | One or two sentences shown in the library (supports `**bold**`, `*italic*`). |
| `sample` | no | `true` for sample content. |

### Built-in qualities

| `quality` | formula | library group |
|---|---|---|
| `maj` | 1 3 5 | Major |
| `m` | 1 b3 5 | Minor |
| `7` | 1 3 5 b7 | Dominant 7th |
| `maj7` | 1 3 5 7 | Major 7th |
| `m7` | 1 b3 5 b7 | Minor 7th |
| `mmaj7` | 1 b3 5 7 | Minor 7th |
| `6` / `m6` / `6/9` | 1 3 5 6 / 1 b3 5 6 / 1 3 5 6 9 | Sixth |
| `sus2` / `sus4` / `7sus4` | 1 2 5 / 1 4 5 / 1 4 5 b7 | Suspended |
| `add9` / `madd9` | 1 3 5 9 / 1 b3 5 9 | Added tone |
| `9` / `maj9` / `m9` / `7#9` / `13` | 1 3 5 b7 9 / 1 3 5 7 9 / 1 b3 5 b7 9 / 1 3 5 b7 #9 / 1 3 5 b7 9 13 | Extended |
| `dim` / `dim7` / `m7b5` / `aug` | 1 b3 b5 / 1 b3 b5 bb7 / 1 b3 b5 b7 / 1 3 #5 | Diminished & augmented |
| `5` | 1 5 | Power chords |

Add a new quality by adding a line to `QUALITIES` in `engine/theory.py`, or
just give `quality` + `formula` in the entry (it goes in the "Other" group
unless you set `group`).

### What chord validation checks

1. The **set of pitch classes** sounding from the frets (in the chord's tuning)
   equals exactly root + formula − `omits` (+ `bass`). Octaves and doublings
   don't matter; a missing or extra note is an error. For 9/11/13 chords you
   will usually need `omits` (commonly `5`, sometimes `1` or `11`).
2. **Bass:** the lowest sounding string must be `bass` if given, otherwise the
   root (unless `"1"` is in `omits`). So open C played with the low E ringing
   fails — either mute it (`x32010`) or call it `C/E` with `"bass": "E"`.
3. Fingers agree with frets (see table); barres cover only strings fretted at
   or above the barre fret and both ends sit exactly on the barre fret.
4. All fretted notes fit one diagram (≤ 6 frets from `base_fret`), and no fret
   is below `base_fret`.
5. `formula` agrees with `quality`; `omits` are in the formula; notes,
   intervals, tuning are well-formed; no unknown fields (typos are caught,
   with a "did you mean" hint).

### How it is drawn

Chord box: **low E on the left, nut (thick bar) at the top**, or "Nfr" on the
left when `base_fret` > 1. `x`/`o` above the strings. Fingers in the dots.
**Roots are squares** (an open root is a hollow square above the nut; a root
under a barre is a small square window in the bar). Under the strings: interval
labels (`R 3 5 ♭7`) by default, or note names (shortcode option).

---

## 4. Scales and fretboard diagrams — `data/scales/*.json`

Two layouts share one schema.

**Pattern** — you list the dots (a box/position, a fingering):

```json
{
  "id": "A_minor_pent_pos1",
  "name": "A minor pentatonic — position 1",
  "scale": "Minor pentatonic",
  "root": "A",
  "formula": "1 b3 4 5 b7",
  "position": "Position 1 (root on string 6, fret 5)",
  "frets": [4, 8],
  "dots": {"6": [5, 8], "5": [5, 7], "4": [5, 7], "3": [5, 7], "2": [5, 8], "1": [5, 8]},
  "labels": "intervals"
}
```

**Neck** — every note of root + formula inside a fret window is drawn for you:

```json
{
  "id": "A_minor_pent_neck",
  "name": "A minor pentatonic — whole neck",
  "scale": "Minor pentatonic",
  "root": "A",
  "formula": "1 b3 4 5 b7",
  "layout": "neck",
  "frets": [0, 15],
  "labels": "intervals"
}
```

| Field | Req. | Meaning |
|---|---|---|
| `id`, `name` | yes | As for chords. `name` is the diagram heading. |
| `root`, `formula` | yes | E.g. `"A"`, `"1 b3 4 5 b7"`. A single-note formula `"1"` shows every occurrence of one note; `"1 3 5"` shows a triad. |
| `scale` | no | Family name for grouping/meta ("Major", "Minor pentatonic"). |
| `layout` | no | `"pattern"` (default; needs `dots`) or `"neck"` (computes dots; must not have `dots`). |
| `frets` | no | Window `[first, last]`, 0–24. `0` as first shows open strings left of the nut. Neck default `[0, 15]`; pattern default is the span of the dots (at least 4 frets). |
| `dots` | pattern only | Object: **string number** `"6"` (low E) … `"1"` (high E) → list of fret numbers. Strings with no notes can be left out. |
| `labels` | no | Text inside dots: `"intervals"` (default; R, ♭3 …), `"notes"` (A, C …), `"none"`. |
| `position`, `description` | no | Shown on the scales page. |
| `tuning` | no | As for chords. |
| `fingering` | no | Pattern scales only. Overrides the computed fingering (below): string number → one finger per dot, in the same order as `dots`, `1`–`4`, `0` for an open string, e.g. `{"4": [1, 2, 4]}`. Strings left out keep the computed fingers. Leave it out unless the computed fingering is wrong. |
| `sample` | no | |

Roots are found automatically (always **squares**), so there is no "which dots
are roots" field — it can't get out of sync. Maps and interval shapes draw the
other notes as rings with `labels` inside; playable positions (below) put the
scale degree in every dot instead.

**Validation:** every dot's note must be in root + formula (the error names the
string, fret and the note it actually is), dots must be inside the window, and
string keys must be `"1"`–`"6"`.

**Drawing:** horizontal neck, **high E on top, low E at the bottom** (like tab),
nut on the left, fret numbers underneath (inlay frets bold), string names at
the left. Wide diagrams scroll sideways on a phone and scale to fit in print.

### Playable positions: stages, fingering and order (computed)

A **pattern** diagram of a scale with five or more notes is a *position* and is
drawn with everything needed to play it from paper. Nothing is typed by hand;
it is all worked out from `dots`, so it cannot disagree with the picture:

- **Degree numbers in the dots.** Every dot shows its degree in the scale
  (`1 2 3 4 5 6 7`; `1 ♭3 4 5 ♭7` for minor pentatonic; `1 2 ♭3 4 5 6 ♭7` for
  Dorian …), whatever `labels` says. Within one octave the numbers rise in
  playing order. A **Numbers** line under the diagram gives the note names
  (`1 = C · 2 = D …`).
- **START**: the lowest root, ringed and labelled.
- **Two stages.** *Stage 1, one octave*: only the dots from START up to the next
  root (the octave), all solid, so the numbers are the order — 1 up to 1, then
  back down to START. If the position has no root an octave above START, stage 1
  runs from START to the top note and says so. *Stage 2, the whole position*:
  every dot; the octave from START solid, the notes above and below it hollow;
  the route is START up to the highest note, down to the lowest, back up to the
  root.
- **TAB** under each stage: a six-line staff (high E on top), one fret number per
  note, left to right, the degree to say printed under each note; segments are
  labelled (up from START / back down; up to the highest note / down to the
  lowest note / back up to the root). Stage 2 is two staves.
- **Finger row** under the fret numbers: one finger per fret. In open position
  (window from 0, nothing above fret 4) the finger is the fret number. Otherwise
  the hand position is the four-fret span covering the most dots (ties: the fret
  most strings start on). A string that doesn't fit is played with the hand
  moved for that string only (index reaching back, or little finger reaching
  up); its dots get a small solid finger badge, and a "Stretch:" line says
  which finger reaches and to which fret.
- String numbers at the right edge.

Where a position is shown: the scale library and the packet's scale pages draw
both stages; a session sheet's back draws the stage its block asks for
(`scale_stage`, §6). When a sheet asks for both, the back draws the whole
position once (the solid dots are the octave) with both TABs, to save room.

Validation: the string-by-string order must rise in pitch (a note duplicated
on two strings is an error), every string must fit four frets (or have a
`fingering` override), the first octave from START must contain every scale
note, and an override must give one finger per dot, rising with the frets, `0`
exactly on open strings. Whole-neck (`"layout": "neck"`) diagrams and interval
shapes (fewer than five notes) are not positions: neck diagrams print with
"Map — for finding notes, not for running up and down."

The "How to practise a scale" box (`PRACTISE_LINES` in `engine/components.py`)
prints at the top of every packet's scale page and on the scale library page;
the Learn chapter "Scales to practise" explains the notation (degree numbers,
solid and hollow, TAB) once, in full. Session text names the route literally —
use the `{route}` placeholder, which matches the stage the back draws — rather
than "the order beside the diagram".

---

## 5. Songs — `data/songs/<id>.json`

**No lyrics, ever** — charts are chords and structure only. There is no field
for lyrics and unknown fields are rejected.

```json
{
  "id": "blues-in-a",
  "title": "Twelve-Bar Shuffle in A",
  "artist": "Traditional",
  "key": "A",
  "capo": 0,
  "tempo": 84,
  "feel": "Shuffle (swung eighths)",
  "time": "4/4",
  "level": 1,
  "chords": {"A7": "A7_open", "D7": "D7_open", "E7": "E7_open"},
  "form": ["Intro", "Chorus", "Ending"],
  "sections": [
    {"name": "Intro", "bars": "E7 | %"},
    {"name": "Chorus", "bars": "A7 | D7 | A7 | % | D7 | % | A7 | % | E7 | D7 | A7 | E7", "repeat": 3,
     "note": "Quick-change: bar 2 goes to the IV."},
    {"name": "Ending", "bars": "A7 . . E7 | A7"}
  ],
  "why": "Why this song is in the program.",
  "hard_change": "The change that will trip you up, and how to practise it.",
  "tips": ["Optional extra bullet points."]
}
```

| Field | Req. | Meaning |
|---|---|---|
| `id`, `title`, `artist` | yes | |
| `key` | yes | The key you hear (as on the recording). |
| `capo` | no | Capo fret (default 0). Chord shapes in `chords` are what you **finger** with the capo on. |
| `tuning` | no | As for chords. Every chord used must declare the same tuning. |
| `tempo` | no | BPM of the record (shown as ♩ = N). Session sheets print each week's practice tempo as a percentage of it, so give every core song one. |
| `feel` | no | "Straight eighths", "Shuffle", "Ballad"… |
| `time` | no | `"4/4"` (default), `"3/4"`, `"6/8"`… The top number = beat slashes per bar. |
| `level` | no | Level number this song belongs to (informational). |
| `chords` | yes | Map **symbol used in the bars → chord id**. The grid shows the symbol; the diagram row shows the chord. One symbol can map to any voicing (e.g. `"G": "G_barre_E3"`). |
| `sections` | yes | Ordered list; each `{name, bars, repeat?, note?}`. |
| `form` | no (give it) | The running order, for the play-along player: a list of section occurrences (see "The play-along player" below). Without it the player runs the sections once each, marked approximate. |
| `print_form` | no | `true` = print the Form line (the `section` names of `form`, in order) on the chart. Set on the charts that printed a form before the player existed; leave it off elsewhere so charts don't change. |
| `form_confidence` | no | `"high"` (default when `form` is given), `"medium"` or `"low"`: how sure the running order and repeat counts are. Not high → the player shows "Structure approximate" and `form_note`. |
| `form_note` | with medium/low | One line saying what is approximate ("Repeat counts of the vamp are by ear"). |
| `strum` | no (give it) | The suggested play-along strum, or a style instead of one (below). A section may carry its own `strum`. |
| `timing` | no | A timing map for a recording (below). |
| `recording` | no (give it) | The recording the player is expected to have, as facts only (below). |
| `play_tempo` | if no `tempo` | BPM the player runs at, for songs with no printed `tempo` (not printed). |
| `why`, `hard_change` | yes | Teaching notes. `**bold**` / `*italic*` allowed. |
| `tips` | no | List of strings. |
| `sample` | no | |
| `order` | no | Position within its level on the Songs page (1 = easiest). Songs without it sort last. |
| `role` | no | `"core"` (a song the level is built around) or `"alternate"`. Shown as a badge. |
| `mix` | no | `true` = from the owner's own mixes; shown as a "From your mixes" badge. |
| `confidence` | no | `"high"`, `"medium"` or `"low"`: how well the chart is sourced. Informational (not displayed); give a `caveat` for medium/low. |
| `caveat` | no | One honest line shown in italics under the teaching notes, e.g. "Voicings vary between transcriptions — trust your ear and your teacher's version." |
| `theory` | no | A short roman-numeral note ("I–IV–V in A; the bridge is ♭III–♭VII–IV–I"). |
| `steps` | no | List of strings: a suggested way to learn the song, printed as a numbered list ("Changes alone, slowly", "With the rhythm at 70%", "With the record"). |
| `sources` | no | List of URLs. Shown small at the bottom of the web page only — **not printed**. |
| `detune` | no | Semitones the *whole guitar* is tuned down (1–3), e.g. `2` = D G C F A D. The chords stay ordinary standard-tuning shapes (validated and named as shapes, like with a capo); the page says "Tune down a whole step (D G C F A D); shapes as written". Set `key` to the key you hear. For other tunings (drop D, open G…) use `tuning` instead. |
| `alt_voicings` | no | Extra chord rows next to the main one, each `{"label": "Decorations", "chords": ["Dsus4_open", …], "note": "optional"}`: colour chords, a second way to play a riff, a simplification. The chords need not appear in the bars, and must be in the song's tuning. |

### Bar syntax (`bars`)

Write bars separated by `|` (or give a JSON list, one string per bar). 4 bars
per row are drawn.

- `A7` — one chord for the whole bar.
- `C G` — two tokens split the bar in halves; `C . . G` — four slots: 3 beats
  of C, 1 of G. A token's position in the bar is where the chord starts; `.`
  means "keep the previous chord for this slot".
- `%` — repeat the previous bar (must be alone in its bar, not bar 1).
- `N.C.` or `NC` — no chord.
- `C G Am` — three tokens split the bar in thirds; with `C . G Am` (four slots)
  you choose the beats. Use a section `note` when the rhythm is approximate.
- `[7/8]` or `[11/8=3+3+3+2]` as the **first token of a bar** — a time
  signature change. It applies to that bar and the rest of the section (the
  next section starts again in the song's `time`); write `[4/4] D` to switch
  back. It is drawn stacked at the left of the bar. With `=a+b+…` (eighth-note
  groups, which must add up to the top number) the bar shows one slash per
  group, spaced by length, with the group lengths underlined; without it, one
  slash per beat. Slots split the bar evenly, so for 11/8 use 11 slots:
  `[11/8=3+3+3+2] F . . C . . G . . D .` puts one chord on each group.
  `[1/4] Am | Asus4 | Am | Asus2` draws one-beat boxes (useful for a figure of
  four one-beat chords that would be unreadable in one box; say so in a note).
- Every other token must be a key of `chords`.

`"repeat": 3` draws repeat barlines around the section with "×3". Validation
warns about symbols in `chords` that no bar uses. There are no 1st/2nd endings:
write the second ending as its own section ("Bridge, 2nd time").

### The play-along player

Every song gets a player at `play/<id>.html` (linked from the song page, the Songs and Practice indexes and the
level pages; listed by level on `play/index.html`). It runs the chart bar by bar in the song's real running order
— section banner, the current and next line of bars with the chord being played highlighted, the strum row with
the current stroke, the current and next chord diagrams — against a clock: a Web Audio metronome (**metronome
mode**, always available) or the player's **own recording**, played from a file on their device. Speed 50–100 %
in 1 % steps (pitch preserved), jump to any bar or section, loop a section, a range of sections or a bar range,
optional one-bar count-in, keyboard shortcuts, wake lock. Nothing is printed: the packets and song charts are
unchanged (only `print_form` puts a Form line on a chart).

**No audio in the repository or on the site, ever.** The recordings are commercial; the site only plays files the
player chooses on their own device, and nothing is uploaded.

**`form` — the running order.** A list; each item is a section name, or an object:

```json
"form": [
  {"section": "Section A (the verse)", "label": "Verse 1"},
  {"section": "Section B (the turn)", "label": "Turn 1"},
  {"section": "Section B (the turn)", "label": "Outro", "repeat": 4},
  {"label": "Ending", "bars": "A"}
],
"form_confidence": "medium",
"form_note": "The passes of the outro are by ear."
```

| Key | Meaning |
|---|---|
| `section` | A section name. The occurrence plays that section's bars. |
| `bars` | Instead of `section`: the occurrence's own bars (bar syntax), for an ending or tag the chart doesn't draw. Needs `label`. Not printed. **With** `section`: this pass of that section plays differently on the record (a shorter first refrain, a varied last one); the player uses these bars, and the printed Form line still names the section. `repeat` then defaults to 1. |
| `label` | What the player shows ("Verse 2", "Chorus 1", "Solo"). Default: the section name, numbered when the section occurs more than once. **Section names only, never lyric lines.** |
| `repeat` | Passes of the bars in this occurrence (default: the section's `repeat`). |
| `strum` | A strum for this occurrence only. |

Each occurrence is listed in the player and can be looped; its bars are numbered through the whole song (bar
1 … N), which is what a timing map refers to. A section's time signature resets at each pass, as on the chart.

**`strum` — a suggested strum, not a transcription.** Keep it simple and idiomatic for the song's feel and tempo.

```json
"strum": {"unit": 8, "pattern": "D-DU-UDU", "patterns": {"7/8": "D-D-D-U", "11/8": "D-UD-UD-UD-"},
          "note": "Light and bouncy."}
```

`pattern` is one bar of the song's `time` in steps of `unit` (8 = eighth notes, 16 = sixteenths): `D` down, `U` up,
`-` no stroke (spaces and `|` are ignored). The step count must fill the bar: 4/4 = 8 eighths or 16 sixteenths,
3/4 = 6 eighths, 6/8 = 6. `patterns` covers bars in other time signatures (`[7/8]` bars and so on), keyed by
signature; an odd bar with no pattern gets one down-stroke per beat or group, marked as such. The counts under
the steps are computed: `1 + 2 +` / `1 e + a 2 e + a` in x/4, and each eighth-note group counted from 1 in x/8
(`[7/8=2+2+3]` → `1 2 1 2 1 2 3`). For a part that is not strummed, give a style and say what to play instead:
`{"style": "fingerpicked" | "arpeggio" | "riff", "note": "Thumb on the bass, fingers on top."}`. A section's
own `strum` (in its section object) overrides the song's.

**Tempo.** The player runs at `tempo` (or `play_tempo`). It counts quarter notes in x/4, dotted quarters for a
song whose `time` is 6/8, 9/8 or 12/8, and the bar's own eighths inside an odd bar (a 7/8 bar is 3½ quarters).

**`timing` — a timing map for a recording.** Bar times depend on the recording, so a map belongs to one recording:

```json
"timing": {"recording": "Album version, 4:50", "tempo": 73.6,
           "anchors": [[1, 2.35], [5, 15.31], [17, 54.2]]}
```

`anchors` are `[bar, seconds]`: the downbeat of form bar *bar* (1-based; N + 1 = the end of the last bar) is at
*seconds* in the recording. At least one; both numbers rise. Between two anchors the bars share the time in
proportion to their length; before the first and after the last the map's `tempo` carries on (else the tempo of
the nearest pair of anchors, else the song's). One anchor = "bar 1 starts here, at this tempo"; one per bar =
a tapped map. `recording` says which recording it fits (no personal details).

**Measured maps.** The committed maps (one anchor per bar) were measured from the exact files in the recordings
folder, with `tools/timing_map.py` (below) or the neural tool set in `tools/analysis/` (below), and graded: *good*
(the bar grid sits on the trackers' downbeats, most bars match their chart chord, a one-bar shift scores far worse)
or *usable* (the same, weaker: a soft downbeat, chords only roughly recognised). A *poor* fit is never committed as
a map: such a song gets at most one anchor, bar 1 with the measured tempo, its `form_note` says the rest must be
tapped in the player's Sync panel, and its chart is not restructured on that evidence. A map belongs to one file:
another master, edit or fade of the same song needs its own map (the start is what matters most; a single anchor at
bar 1 with a tempo is a fair start). When a map changes the `form` to match the record (repeat counts, a varied
pass), say so in `form_note`. `form_confidence` follows the grade: usually `high` for a good map, `medium` for a
usable one or where a detail is still uncertain (the note says what), `low` when only bar 1 is measured.

**`recording` — the file the player is expected to have.** Facts only, never a path on anyone's computer:

```json
"recording": {"artist": "Radiohead", "title": "Fake Plastic Trees", "album": "The Bends", "duration": 290.6,
              "file": "Radiohead - Fake Plastic Trees.mp3"}
```

`file` is the exact file name in the recordings folder (`"<Artist> - <Title>.<ext>"`, no folders; MP3 or M4A so
every browser plays it); `duration` is its length in seconds (it tells two edits of a song apart). The Play along
index lists each song's `file`, *Add my recordings* matches files by exactly that name first, and the player page
says which file to pick from which folder.

The player's **Sync** panel makes maps on the device: set where bar 1 starts ("Tap: bar 1 starts now", ± nudges),
fine-tune the tempo, or **tap along** with the recording on every downbeat or every section start. A map is saved
in that browser (`localStorage`, per song) and used before the one in the data; **Export** copies or downloads it
in exactly this format, to paste into the song file as `timing`.

To check a map by ear, the **beat click** (the Click button in recording mode, or "Beat click over the recording"
in the Sync panel; off by default, remembered per device with its own volume) plays a high click on beat 1 of every
bar and a quieter one on the other beats, placed by the map. It runs on the recording's own clock, so it follows
the map at any speed, through loops and jumps, and stops on pause; the first click after play or a jump can sound
a few hundredths of a second late. **Fix a bar that is off** moves the bar playing and every bar after it, keeping
the bars before: *Later by 1 beat / 1 bar* when the chart comes in too early, *Earlier by 1 beat / 1 bar* when it
comes in too late. A beat is one beat of that bar, in seconds; the bar before gains or loses it. Later by a bar
starts each bar where the next one did (the bar before then spans two bars of the record); earlier by a bar starts
the next bar where this one did (this bar and the one before share one bar of the record — if the record really
leaves a bar out, fix the `form`). Repeated taps keep acting on the same bar while the playhead is next to it. A
fix rewrites the anchors from the bar before it on as one per bar (straight runs merged), keeps the earlier anchors
as they were, and is saved like any other edit; **Undo** takes back the last 30 timing edits of any kind (kept on
the device too), and Export holds the fixed map.

**The recordings folder.** `data/site.json` names the folder the player is pointed to — `"recordings_folder":
"Guitar Practice Songs"` and `"recordings_place": "OneDrive"` — so the Play along index and every player say:
choose **OneDrive › Guitar Practice Songs** (on iPhone: Files › OneDrive). A static public site cannot read
anyone's OneDrive and must not link to a share: this is guidance plus exact name matching, nothing more. The folder
is filled from `local/onedrive/Guitar Practice Songs/` (git-ignored), which holds one file per song under its
`recording.file` name, with a `README.txt` listing them; upload it through the OneDrive website. Change the two
keys to point at another folder or service; keep the file names.

**Recordings on the device.** The player looks for a recording in this order (`SOURCES` in `static/player.js`;
a new kind of source is one more entry there): the browser's own store (IndexedDB `gp-play` / `recordings`,
keyed by song id), then the local folder below. "Choose your recording" (or dropping a file on the page) loads a
file with an object URL and stores it for that song. **Add my recordings** on `play/index.html` takes many files
or a whole folder at once, matches each to a song by its exact expected file name (`recording.file`; case and
Unicode form ignored), then by its ID3 title/artist (MP3) or a looser reading of its file name ("07 Fake Plastic
Trees.m4a"), shows the matches to fix or skip (and which expected files were not in the choice), stores them, and
shows which songs have one, which are still missing (with their expected file names), the storage used and a
"remove recordings from this device" button. If storage is unavailable or full, everything
still works in metronome mode, and a picked file plays for that visit.

**Local audio (on the Mac).** Put files named `<song-id>.<ext>` (`fake-plastic-trees.m4a`; mp3, m4a, aac, wav,
aiff, flac, ogg…) in `local/audio/` (git-ignored) and run `python3 build.py serve`: it serves them at
`/local-audio/` (with HTTP Range requests, so the player can seek) and a generated `/local-audio/manifest.json`, and each player opens with its file loaded. The
folder is never built into `site/`, so nothing of it reaches GitHub Pages; the player only asks for it on
`localhost`.

**Measuring a timing map (optional, on a Mac).** `python3 tools/timing_map.py <song-id> <audio file>` decodes the
file with macOS's built-in `afconvert` into a temporary folder and, in plain Python, tracks the beats and aligns the
song's form bar by bar to them (each chart chord, at sounding pitch, against the beat's pitch classes and bass
note). It prints the tempo, a match score per section, the beats it had to insert or skip, a one-bar phase test, a
grade (good / usable / poor) and the `timing` object to paste; it writes nothing in the repository and is never
run by `build.py`. Useful options: `--free-repeats` (let the record choose each repeated occurrence's pass count and
print them: put them in the `form`, then run again), `--tempo` (when the chart's tempo is far off), `--eighths`
(odd-meter songs; automatic with 7/8 or 11/8 bars), `--bass` (weight of the bass note), `--cache DIR` (keep the
decoded features outside the repository for quick re-runs), `--recording "Album (year), m:ss"`. A section that
scores far below the rest usually means the form is wrong there. Commit only good or usable maps.

**Neural analysis (optional, on a Mac).** `tools/analysis/` runs open-source models offline on the files in
`local/audio/`: Demucs stems, two beat/downbeat trackers (Beat This!, madmom) and All-In-One's segment labels, two
chord recognisers (BTC, madmom), and a bar-novelty structure pass. It compares the charts with them bar by bar and
writes proposals (form, re-barred sections, tempo, a one-anchor-per-bar `timing`, a grade) and a summary to
`local/analysis/proposals/`. Grading uses the trackers' agreement on the downbeats, the mean downbeat activation on
the chosen bar grid, and the per-bar chord agreement at sounding pitch. Everything it writes stays in the
git-ignored `local/`; proposals are applied to the song files by hand, after review. It needs its own virtual
environment (`tools/analysis-requirements.txt`; setup and commands in `tools/README.md`) and is never run or imported
by `build.py`.

**Validation** (`python3 build.py`): `form` sections exist, own-bars use the song's chord symbols, labels are
given where needed, repeats ≥ 1; strum styles, units, step characters and step counts per time signature; timing
anchors in range and rising; every song has a tempo for the player; `recording` has a duration and a bare audio
file name. Warnings: a song with no `form` or no `strum`,
and medium/low confidence without a `form_note`. For testing in a browser console, `GPPlayer.info()` reports the
position, chord, loop and timing (also `seekBar`, `play`, `pause`, `setSpeed`, `setLoop`, `map`, `fix`, `undo`,
`setRecClick`, and `clickLog` for the beat clicks scheduled: bar, beat, song time, audio-clock time).

### The song page and its print

The page shows: title with Level / Core-or-Alternate / From-your-mixes badges;
the meta line (key, capo, tuning or detune, tempo, time, feel); the chord row
plus any `alt_voicings` rows; the form; the section grids (two columns on wide
screens and in print); then why / hard change / theory / steps / tips / caveat
(two columns in print) and, on screen only, the sources. Every chart should
print on **one Letter page** — `build.py pdf` warns otherwise. If one doesn't
fit: merge identical sections ("Intro / Verse"), use `%` and `repeat`, keep
notes to one line, and keep the chord row to about ten shapes.

### Songs page and the bench — `data/song-bench.json`

The Songs index groups songs by `level` (sorted by `order`), with badges.
Songs queued for later go in `data/song-bench.json` (optional) and are listed
under "Next up" without charts:

```json
[{"title": "Wild World", "artist": "Cat Stevens", "level": "Level 1/4", "mix": false,
  "teaches": "What it would teach, and why it is benched."}]
```

`title`, `artist`, `teaches` are required; `level` (free text) and `mix` are optional.

### Song voicings

Song-specific shapes the chord library lacks live in
`data/chords/song-voicings.json` (standard tuning) and
`data/chords/song-voicings-alt-tunings.json` (drop D, double drop D, open G —
each chord declares its `tuning`, which must match the song's). Before adding
one, look for an identical library chord (same name and frets) and use its id.
A chord with open strings drawn at a higher fret ("10fr") states its
`base_fret` explicitly, which acknowledges the open strings and silences the
warning.

---

## 6. Practice levels — `data/levels/<id>.json`

A level = one printable packet. Its heart is **sixteen session sheets**: weeks
1–4 × sessions A, B, C, D, each printed on one sheet of paper.

### The design rule: one self-contained sheet per session

The player practises from paper on a music stand. **Everything one session
needs is on one sheet** — what to do on the front, every diagram it needs on the
back — so nothing else is opened during the 45 minutes (the one exception: a
back too full for a *whole* song's chart points to that song's own one-page
chart, `song-<id>.pdf`; the bars being drilled are always on the sheet).
Concretely:

- **No indirection.** A sheet never says "this week's pair", "see the drill
  page", "lines 1–5 from page 3". Templates may say "this week's…"; the engine
  resolves it into literal chords, scale, section and tempo for each week.
- **The exact chord changes come first, in large bold type**, as the first thing
  in every chord-change block (`A ↔ Dmaj9/F♯`, `D → Dsus4 → D → Dsus2`).
- **The method is printed as short numbered steps** (the drill's own `step`
  text, inline), including the answer for this pair where a drill asks a
  question (the anchor hunt prints what stays, slides and jumps).
- **Every block answers: what exactly do I play, how (strum / picking), how
  fast (metronome), for how long (minutes and clock times), and what do I
  record (a blank).** Capo or tuning for the day is printed at the top of the
  sheet and in the song's line.
- **No abbreviations for song names** (write *Fake Plastic Trees*, never *FPT*).
- **Every chord named on the front is drawn on the back** — new grips and the
  open chords the player has known for years alike. Validation scans each
  printed front for chord symbols and fails if one is not drawn on that back
  (see "Chords named on a front" below). The only exemption is a block whose
  exercise is finding the shapes (`find_chords`); the sheet then says so.
- **Transition-first.** Chords are learned by changing between them in time, not
  by holding them still. Static shape work (air shapes, a barre pulse) is at most
  about two minutes of a session and only for grips that are new: land it once,
  check every string, then put it in motion. Every other chord minute is an
  in-rhythm change loop: the new grip next to a chord the player already owns,
  the week's pairs, or the song bars they come from, strummed to the metronome
  without stopping (the `groove-loop` drill: 2–4 unbroken minutes per loop,
  the last minute with eyes off the fretting hand). One-minute changes are a
  measurement: use them where a number is recorded (Session D, a `record_each`
  blank), after a loop, never as the main practice of a pair. Lines, family
  walks and line clichés are looped in time too. A loop on chords that are not
  week pairs names them with the block's `changes`, so they print in large bold
  type and are drawn on the back.
- **One-finger exercises show what moves.** A colour line (a level `line`) is
  drawn as a row of its chords in playing order, the finger that moves into
  each chord ringed (a dashed circle where a finger lifts off), with one caption
  per change: "A → Asus4: add little finger, string 2 fret 3 (ring may stay)".
  Captions are computed from the fingerings; a line's `moves` replaces them
  where the computed text is poor. A week pair that is a one-finger chain gets
  the same rings; a pair that is exactly a line is drawn once, as the line.
- **Scales show the order explicitly**: degree numbers in the dots, one octave
  first (stage 1), the whole position later (stage 2), each with its route as
  TAB (§4).
- **The back holds every diagram the front names and nothing else**: chord
  boxes grouped by transition (pairs, large), the colour lines (half a page
  each), the other shapes (primer grips, the key's chords, chords a step names;
  small groups of these are merged and packed into the gaps), the scale in its
  stage(s), the bar strips of the song sections worked that day, and any
  answers. Nothing named is ever dropped: when a back runs long the boxes get
  smaller (two steps, never below legibility), and only then may a *whole-song*
  chart become "Whole chart of …: not on this sheet; play it from its one-page
  song chart (song-<id>.pdf)" (the sections the week works stay on the sheet).
  If a back still does not fit, shorten that session in the data.

### Fields

```json
{
  "id": "level-02", "number": 2, "title": "…", "summary": "…",
  "goals": ["…"], "exit_criteria": ["…"], "weeks": 6,
  "drills": [{"id": "change-loop", "title": "Change loop", "instructions": "Full text for the glossary.",
              "step": "strum, change, strum, stop — until 10 clean in a row (a miss resets to 0)."}],
  "benchmarks": [{"name": "1 · Bm (A2) ↔ F♯m (E2), changes/min", "target": "35",
                  "chords": ["Bm_barre_A2", "Fsharpm_barre_E2"]}],
  "lines": [{"id": "E3", "label": "E-shape family, fret 3", "chords": ["G_barre_E3", "Gm_barre_E3"], "note": "barre never lifts"}],
  "week_plan": [ {week 1}, {week 2}, {week 3}, {week 4} ],
  "sessions": [ {A}, {B}, {C}, {D} ]
}
```

| Field | Req. | Meaning |
|---|---|---|
| `id`, `number`, `title`, `summary`, `goals` | yes | As before; `id` becomes `practice/<id>.html` and `pdf/<id>.pdf`. |
| `exit_criteria` | yes | 4–6 checkable items, printed as a checklist on the cover. |
| `weeks` | no | Rows in the practice log (default 4; the six levels use 6). Must be ≥ 4. Weeks 5–6 repeat week 4's sheets (rule printed on the cover). |
| `week_plan` | yes | **Exactly four weeks** of structured content (below). |
| `sessions` | yes | Exactly A, B, C, D: the session **templates** (below). |
| `drills` | no | `{id, title, instructions, step?}`. `instructions` is the full text printed in the drill glossary; `step` is the one-line version printed inline on the sheets (it may use `{anchor}`, `{pair}`, `{how}`, `{loop}`, `{song}`, `{sections}`, `{tempo}`, `{bpm}`, `{slow}`). Named drills of the "Changing chords" chapter are marked "(Ch. N)" in the glossary. |
| `benchmarks` | no | `{name, target, chords?, label?, scale?, anchor?}`. Session D measures them; `chords` (ids) puts the pair's diagrams on the back of the sheets that measure or primer it, and lets a "weakest pair" refer to it; `anchor` is its stays/slides/jumps note (default: the hand-written anchor of a week pair with the same chords, else computed). |
| `lines` | no | Named chord lines (colour lines, shape-family walks, line clichés — any exercise where one finger moves): `{id, label?, chords, note?, moves?}`. A block lists them by id; the front prints the chord names in order; the back draws the line's chords in playing order (each chord once; returns to a chord already played are not new changes), rings the finger that moves into each, and prints one caption per change, computed from the fingerings. `moves` replaces the computed captions: one string per change to a new chord, in order, without the "X → Y:" (the engine adds it); the build says how many it expects. `note` prints after the captions. |
| `chord_groups`, `chords`, `scales`, `songs` | no | Reference-section content: the curated chord page and the overview's song list. |
| `reading`, `song_plan`, `stuck`, `skip_ahead`, `checkin`, `status` | no | As before (cover, glance page, check-in sheet). |
| `flashcards` | no | `{"known": [ids], "extra": [ids]}`: chords added to the level's flashcard deck (below). `known` cards come first and are tagged "known" (chords the player already has); `extra` cards go last. |

#### A week — `week_plan[n]`

```json
{"theme": "One line for the at-a-glance page",
 "pairs": [
   {"chords": ["A_open", "Dmaj9_over_Fsharp_open"],
    "anchor": "Middle and ring stay (strings 3 and 2, fret 2); the index lifts; the thumb comes over…",
    "song": "fake-plastic-trees", "loop": "A | A Asus4 | Dmaj9/F#", "where": "Fake Plastic Trees, Section A bars 1–3"},
   {"chords": ["D_open", "Dsus4_open", "D_open", "Dsus2_open"], "how": "hammer-ons in a held D: …"},
   {"chords": ["Cmaj7_open", "G7_open"]}],
 "scale": "C_major_open",
 "key_chords": "C = **I** · Dm = **ii** · …",
 "vars": {"key": "C", "prog": "C Am F G"},
 "songs": [{"song": "fake-plastic-trees", "sections": ["Section A (the verse)"], "tempo": 52},
           {"song": "here-comes-the-sun", "sections": ["Intro / Verse"], "tempo": 77}]}
```

- `pairs` — **exactly three**; pair 1 is the hard one. Each pair is one of:
  - `{"chords": [ids…]}` — two chords print as `A ↔ B`, three or more as a line
    `A → B → C` (or set `"join"`). Optional: `label` (display text instead of
    the names; a pair with no chords needs one — e.g. a retuning task),
    `anchor` (what stays / slides / jumps; computed from the fingerings if
    omitted — write it by hand for the pairs that matter), `how` (the strum or
    technique, printed under the name), `song` + `loop` (the song it comes from
    and the bars around it, in bar syntax, validated against the song's chord
    symbols), `where` (where it sits, printed beside the name).
  - `{"weakest": [default ids], "pool": [benchmark numbers]}` — "your weakest
    pair": the sheet prints a write-in line *My pair this week: ____ ↔ ____*,
    how to pick it (the lowest of those benchmarks on last week's Session D
    sheet) and the default when there is no data; the back draws every pool
    benchmark's chords with its anchor.
  - `{"random": [ids]}` — random pairs drawn from the pool (listed on the front,
    drawn on the back).
- `scale` — the week's scale id (blocks use it with `"scale": "week"`).
- `key_chords`, `vars` — free text placeholders (`{key_chords}`, `{v:name}`).
- `shape_sets` — named lists of chord ids for this week, `{"key": [...], "sevenths": [...]}`. A block's
  `shapes` may name one as `"@key"`, so a block whose text changes key each week draws the right voicings
  each week (the barre A at fret 5, not the open A, when the text says "A (E-shape, fret 5)").
- `songs` — the week's songs in order (`song: 1` in a block = the first), each
  `{song, sections?, tempo?, record?, note?}`. `sections` are section names
  (validated) or `["all"]`; `tempo` is this week's bpm, printed with its
  percentage of the song's own `tempo` (give every core song a `tempo` = the
  record's); `record: true` = play with the record.

#### A session template — `sessions[n]`

`{name, title, focus?, blocks}`. Every block, after the week is applied, must
leave the session at **exactly 45 minutes**.

| Block field | Meaning |
|---|---|
| `minutes`, `title` | Required. Title may use placeholders (`"Fretboard: {scale}"`). |
| `pairs` | Week pair numbers this block works on, e.g. `[1]` or `[2, 3]`: their names are printed first, large and bold; their chords go on the back. |
| `changes` | Transitions the block loops that are not week pairs (a new grip next to a chord the player owns, a warm-up progression): a list of chord-id lists, or pair objects (`{"chords": [...], "how": …, "anchor": …}`, as in `week_plan`). Printed and drawn exactly like `pairs`, after them; `{pair}` and `{anchor}` use them when the block has no `pairs`. |
| `steps` | The method as numbered steps. Each item is text, `{"drill": id, "count": "×10 on each chord"}` (the drill's `step` inline, headed by its title and count; a drill already spelled out earlier on the sheet prints "— as above"), or `{"text": …}`. Any step may carry `"if"` (`thumb`, `no_thumb`, `line`, `two`, `pair_song`, `not_pair_song`, `record`, `no_record`) and/or `"weeks": [2, 3]`. |
| `instructions` | Plain paragraph(s) before the steps. |
| `shapes` | Chord ids named on the front (primer grips, the key's chords, the chords a step spells out…); drawn on the back. `"@name"` = the week's `shape_sets[name]`. Chords a block's text names that are chords of its song are drawn from the song's own voicings without listing them. |
| `find_chords` | Chord symbols the block names but deliberately does not draw, because working out the shape is the exercise (a chord-call list). Each must appear in the block's text; the front prints "Working out these shapes is the exercise: they are not drawn on the back." Use for nothing else. |
| `scale_stage` | With `scale`: which stage the back draws — `"octave"` (one octave, numbers = order), `"position"` (the whole position; the default) or `"both"`. `{route}` in the block's text prints the matching route. A new scale appears first as one octave. |
| `lines` | Line ids (from the level's `lines`). |
| `scale` | `"week"` or a scale id: drawn on the back with fingering and order. |
| `song` | `1`/`2` (the week's songs), `"pair1"` (the song pair 1 comes from) or a song id. Prints the song line (title · section · tempo · capo/tuning); the back gets the section's bar strip. `sections` overrides the week's sections; `"show": "all"` puts the whole chart on the back (a whole-song play-through). |
| `benchmarks` | Benchmark numbers measured here: printed with target and a *today* blank. |
| `metronome` | `{"start", "target"}`, a number, or `"song"` (this week's song tempo). Printed in the block's title row with a *top today* blank. |
| `record` | A write-in label. `record_each: true` prints one blank per pair (clean changes, or passes for a line, in a minute). |
| `writein` | Labels of write-in lines (minutes, notes, the keeper…). |
| `answer` | Text printed at the foot of the back (e.g. keys from memory). |
| `weeks` | Per-week overrides of any field: `{"4": {…}, "3-4": {…}}`. `"song": null` removes the song; `"minutes": 0` drops the block. |
| `drill` | The drill the block is built on (validated; informational). |

**Placeholders** (text, titles, step texts): `{week}`, `{session}`, `{pair1}`
`{pair2}` `{pair3}` (bold names), `{pair}` `{anchor}` `{how}` `{where}` `{loop}`
(the block's first pair, or pair 1), `{scale}`, `{key_chords}`, `{song}`
`{sections}` `{tempo}` `{bpm}` `{slow}` (= tempo − 10) `{capo}` (the block's song),
`{song1}` `{song1.tempo}` … (the week's songs), `{v:name}`, `{route}` (the block's scale route for its
stage: "the dots in number order, 1 2 3 4 5 6 7 1, then back down to START" / "the whole position, START up
to the highest note, down to the lowest, back up to the root"). An unknown or empty placeholder is a build
error, so nothing can print unresolved.

### What validation checks (`python3 build.py`)

Every chord named in a pair, line, shape list or benchmark exists; every song,
section, scale and drill exists; loop bars use the song's chord symbols; every
placeholder resolves in every week; every one of the 16 resolved sheets totals
exactly 45 minutes; four weeks, three pairs a week, sessions A–D; a line's
`moves` has one caption per change.

**Chords named on a front.** Each printed front is scanned for chord symbols,
block by block, and every one must be drawn on that sheet's back (matched by
name, so `C♯°7` matches a chord named `C#dim7`). A symbol with a quality,
extension or bass (`Am`, `G7`, `Dsus2`, `D/F♯`, `Bm7(add11)`) is always a
chord. A bare letter is a chord only in chord context: in a run of symbols
joined by spaces, commas, `·`, `→`, `↔`, `|`, "and", "then" that contains a
chord (`C Am F G`), or followed by `= <roman numeral>` (`F C G D = ♭III ♭VII IV
I`, `A (E-shape, fret 5) = I`). "The key of C", "Section A", note lists
(`F B♭ D A♭`), intervals (`C–E`) and shape labels (`(E3)`) are not chords. The
error names the block and suggests chord ids; add one to the block's `shapes`
(or the week's `shape_sets`), or, if finding it is the exercise, to
`find_chords`. To write a note name next to chords without it being read as a
chord, write "the note F" or "F and C".
`python3 build.py pdf` then **fails unless** the cover and the at-a-glance page
are one page each and **every sheet's front prints on one page and its back on
one page** (it names the week, session and face that overflow), and each
per-week PDF is exactly eight pages.

### The printed packet

1. **Cover** (one page): purpose, *How to use the sheets* (5 lines, including
   "print double-sided"), goals, songs, exit checklist, the weeks 5–6 rule,
   stuck / too-easy rules, reading list.
2. **The month at a glance** (the cover's back): each week's three changes,
   scale and song sections with tempos; when to switch songs.
3. **The 16 session sheets**, W1-A … W4-D. Pages 1–2 are the cover sheet, so
   every session front is an odd (right-hand) page and double-sided printing
   gives one sheet per session; printed single-sided, each session is two
   pages to lay side by side. Front: header (level, week, session, date, the
   day's capo/tuning), then the timed blocks. Back: the diagrams.
4. **Reference**: every song chart, the chord page (`chord_groups` first), the
   scale pages with the *How to practise a scale* box, the drill glossary.
5. **Practice log** (weekly ticks and the benchmark table the Session D
   numbers are copied into) and the **check-in sheet**.

Per-week PDFs `pdf/<id>-week-<n>.pdf` (that week's four sheets) are built
alongside and linked from the level page, which lists the four weeks with
their changes.

### Chord flashcards

Each level also prints a deck of chord flashcards, `practice/flashcards-<id>.html`
→ `pdf/flashcards-<id>.pdf`, linked from the level page and the Practice index:
cut them out, shuffle, draw two, and do one-minute changes between them. The deck
is derived from the level, one card per chord id, in this order: `flashcards.known`
(tagged "known"), then every chord on the level's chord page and session sheets
(`chord_groups` first), then the chords of its `core` songs (chord row, then
`alt_voicings`), then `flashcards.extra` (all tagged "L<number>"). Nothing is
hand-listed except `known` and `extra`.

Layout: US Letter portrait, 0.25 in page margins, eight equal 3.8 × 2.5 in cards
(2 columns × 4 rows) at the same place on every page, light dashed cut lines
between cards and crop marks outside the grid; unused slots on the last page are
blank. Each card: the name large and bold on the left (sized to fit its column; a
long name breaks before `/` or `(`), the fret string and the first sentence of the
chord's `notes` (and its tuning, if not standard) under it in small type, the chord
box on the right, and the deck tag in the top-left corner. Sizes live in the
`.fc-*` rules of `static/style.css` and `FLASH_NAME_PT` in `engine/pages.py`.

### Fitting a sheet

The front keeps the session type size (12 pt). Budget roughly 45 printed lines:
seven blocks, one line per step. Keep drill `step` texts to one line, anchors
to two, and put long explanations in the drill's glossary `instructions`.
`build.py pdf` names any face that overflows; shorten its text (or trim a
`how`) rather than fighting the layout.

The back is laid out as a 12-column grid of chord groups (packed densely so
small groups fill gaps), then the scale and the song strips. `build.py pdf`
measures each back as printed and steps it down until it fits: 0 roomy, 1 and
2 smaller chord boxes, 3 and 4 also turn whole-song charts into pointers to the
song's own chart. A back that does not fit at step 4 fails the build: shorten
that session (fewer colour lines that week, one fewer song section, a step that
names fewer chords). Keep line captions to one printed line (about 55
characters).

**Song charts stay legible.** A bar is a cell four to a row; a chord name in it
never breaks inside itself (each name is one unbreakable span) and a bar's text
never runs past its cell. The engine estimates each bar's printed width from
the glyph widths of the bold sans (`_bar_fit` in `engine/pages.py`) and prints
it at the largest of three sizes (12, 9.4, 8.2 pt) that keeps it on one line;
failing that, at the largest size where it wraps only *between* chord names
(the row grows taller); a bar is legible only if every name fits whole at
8.2 pt. `song_plan` then picks how a back's songs are arranged, taking only
arrangements in which every bar is legible:

- **side**: one song beside one scale stage (bars about 1 in wide), when legible;
- **pair**: two or three songs side by side, each in one column (about 0.9 in);
- **stack**: each song across the page, its sections in two columns (about
  0.9 in), or in one column (about 1.8 in) where a name needs the room.

Side wins when legible; otherwise the shorter of pair and stack. A song's
sections are never put in sub-columns inside a half-page song. As a backstop
the measuring pass also checks every bar in the browser: a back where any bar's
text runs over is re-laid out with every song stacked in one column, and if a
bar still runs over, the build fails naming the sheet.

### Side packets — `data/packets/<id>.json`

A side packet is a few short routines (5–20 minutes each) to print and use
alongside any level, outside the four-week plan: the CAGED packet
(`data/packets/caged.json`) is the first. Each routine is **one sheet in exactly
the form of a session sheet** (instructions on the front, every diagram on the
back, one page each), built by the same engine: the sheet resolver, the
chord-on-back check, the measured back fitting and the PDF printing all apply
unchanged. There is no cover, glance page, log or reference section: the PDF is
the sheets only, so it must print on exactly 2 × sheets pages.

```json
{"id": "caged", "title": "CAGED: the five shapes, in time", "summary": "…",
 "howto": ["**Print double-sided** …"],
 "reading": [{"chapter": "fretboard-map", "note": "…"}],
 "sheets": [
   {"title": "One chord, five shapes", "minutes": 13, "focus": "One or two sentences under the sheet's title.",
    "scale": "C_major_triad_neck",
    "pairs": [{"chords": ["C_open", "C_barre_A3", "C_caged_G5_part", "C_barre_E8", "C_caged_D10"],
               "label": "C: open C shape → A shape (fret 3) → …"},
              {"chords": ["C_open", "C_barre_A3"], "label": "open C ↔ A shape (fret 3)",
               "where": "shared root: string 5, fret 3"}],
    "blocks": [{"minutes": 3, "title": "The four seams of C", "pairs": [2], "metronome": {"start": 60, "target": 72},
                "steps": ["…"], "record": "Seams clean at 72 (of 4):"}]}]}
```

| Field | Req. | Meaning |
|---|---|---|
| `id`, `title`, `summary` | yes | `id` becomes `practice/<id>.html` and `pdf/<id>.pdf`, so it must not be a level id. `title` heads every sheet's kicker ("Side packet · …"). |
| `howto` | no | Bullet lines (bold/italic allowed) on the packet's web page, above the sheets; not printed. |
| `reading` | no | Learn chapters to read first, as for a level (`{chapter, note?}`, validated slugs); listed on the web page. |
| `drills`, `lines` | no | As for a level (§6, "Fields"): drill steps and one-finger lines the sheets' blocks may use. |
| `sheets` | yes | The routines, in order. Each prints as one sheet: "Sheet *n* of *N* · title · *m* minutes". |

A sheet: `title` and `minutes` (5–20; the blocks must add up to exactly this),
`focus` (printed under the title), `pairs` (1–9 pair objects, exactly as a
week's pairs: `chords` + optional `label`, `join`, `how`, `where`, …),
optional `scale` (the sheet's scale: a block's `"scale": "week"` means it),
`vars` and `shape_sets` (as for a week), and `blocks`. Blocks use the session
block schema (§6, "A session template") with `pairs` numbering the sheet's own
pairs (`{pair1}` … `{pair9}` resolve to them) and no `weeks` overrides. Every
design rule of a session sheet applies: the transitions first in large bold
type, what / how / how fast / how long / what to record in every block, no
indirection, every chord named on the front drawn on the back.

Two things differ in print. The header reads "Sheet *n* of *N*" instead of
week and session, with the `focus` line under it. On the back, every chord box
also names its CAGED shape under the chord name ("G shape", "C shape (open)"),
taken from the chord's `X-shape` tag (or, for an open C, A, G, E or D major or
minor chord, its root), because a side packet often draws several voicings of
one chord side by side. Validation (`python3 build.py`) checks the schema,
every id, the pair numbers, the minutes and the chords named on each front;
`python3 build.py pdf` checks each face is one page. The Practice index lists
the side packets ("Side packets") with their PDFs; a chapter links one with
`{{link:packet:<id>}}`.

---

## 7. Learn chapters — `content/learn/*.html`

```html
---
title: How chords are built
order: 20
summary: Stacking thirds; why C major is C–E–G.
level: 1
---
<p>Plain HTML body. Use h2/h3 for headings (h1 is the title).</p>

{{chord: C_open}}

<p>More text…</p>
```

- **File name** → URL: `20-how-chords-are-built.html` becomes
  `learn/how-chords-are-built.html` (a leading number and `-`/`_` is stripped;
  use it to keep files sorted). `slug:` in the front matter overrides it.
- **Front matter** (between the first two `---` lines, `key: value`, `#`
  comments allowed): `title` (required), `order` (required number; chapters are
  listed and prev/next-linked in this order), `summary` (one line for the index),
  `level` (a number → "Level 1" badge, or any short text like `Reference`),
  `sample` (`true`/`false`), `slug`. Unknown keys are errors.
- The body is trusted HTML: `<p>`, `<h2>`, `<h3>`, `<ul>`, `<ol>`, `<table>`,
  `<strong>`, `<em>`, `<code>`… Don't use `<h1>`; don't add `<style>`/`<script>`.
  Type ♭/♯ directly or use `b`/`#`.
- **Tables** go inside `<div class="table-wrap">…</div>` so a wide table
  scrolls in its own box on a phone; add `wide` (`class="table-wrap wide"`)
  for tables with many columns — it gives the table a minimum width instead
  of squashing it.
- **Self-check questions** use `<details><summary>Question</summary><p>Answer</p></details>`;
  answers stay hidden until tapped.
- Chapter convention: end with a `{{try: What to take to the guitar}}` box
  (3–5 bullets), then `<h2>Check yourself</h2>` and 3–4 `<details>` questions.

### Shortcodes

Put block shortcodes **on their own line, between paragraphs** (a block
shortcode wrapped alone in `<p>…</p>` is also unwrapped automatically). Spaces
inside `{{ }}` are optional. Errors report `file:line`.

| Shortcode | Renders |
|---|---|
| `{{chord: C_open}}` | One chord box with name and formula. |
| `{{chord: C_open \| notes}}` | Options after `\|`: `intervals` (default under-string labels), `notes`, `fingers` (finger numbers under the strings instead of in dots), `none`, and `large`. Also as `labels=notes size=large`. |
| `{{chords: C_open, Am_open, G_open}}` | A row of chord boxes (same options after `\|`). |
| `{{scale: A_minor_pent_pos1}}` | A scale/neck diagram from `data/scales`. |
| `{{neck: root=C formula="1" frets=0-12 labels=notes title="Every C"}}` | An ad-hoc fretboard: every note of root+formula in the window. Options: `root`, `formula` (default `"1"`), or `notes="C E G"` instead of both (first note = root); `frets=A-B` (default `0-15`); `labels=notes\|intervals\|none` (default `notes`); `title`. Quote values containing spaces. |
| `{{grid: C \| Am \| F \| G}}` | An ad-hoc bar grid using the song bar syntax (symbols aren't checked against chord ids). Options after `;`: `{{grid: C \| G ; repeat=2 beats=3 title="Verse"}}`. |
| `{{song: in-my-life}}` | A song card: title link, meta, chord row, every section grid. |
| `{{try}} … {{/try}}` | Callout "Try it on the guitar". |
| `{{why}} … {{/why}}` | Callout "Why it's named that". |
| `{{tip}} … {{/tip}}` | Callout "Tip". Any callout takes a custom title: `{{try: Find every C}}`. Put HTML (`<p>…</p>`) inside; callouts can't nest. |
| `{{link:song:ID}}` | Inline link. Kinds: `learn:<slug>`, `song:<id>`, `level:<id>`, `packet:<id>` (a side packet's page), `chord:<id>` (its card in the chord library), `scale:<id>`, `page:home\|learn\|chords\|scales\|songs\|practice`. Custom text: `{{link:chord:Cmaj7_open \| the Cmaj7 shape}}`. |

Write `\{{…}}` to print a shortcode literally. Inside a shortcode, `|` is the
option separator (for `grid`, the bar separator; options go after `;`).

`content/learn/010-start-here.html` and `020-the-raw-material.html` between them use the chord, chords, scale, neck and grid shortcodes and every callout.

---

## 8. Site text

- `data/site.json`: `{"title": "...", "tagline": "...", "recordings_folder": "Guitar Practice Songs",
  "recordings_place": "OneDrive"}`. The last two name the folder the play-along pages tell the player to choose
  (§5, "The recordings folder"); leave them out and the pages just say "choose your recording". No personal details.
- Optional intro fragments (HTML + shortcodes, no front matter), placed at the
  top of generated pages: `content/pages/home.html`, `learn.html`,
  `chords.html`, `scales.html`, `songs.html`, `practice.html`, `play.html` (the Play along index: "How to use
  the player"). The home page
  also lists the level roadmap automatically.

---

## 9. Reading build errors

The build never stops at the first problem; it lists every error and exits
non-zero. Each line starts with where the problem is:

```
ERROR data/chords/open.json [chord 'C_open']: frets x 3 2 0 2 0 sound {C C#/Db E G}
      but root C + formula '1 3 5' needs {C E G}: C#/Db is not in the chord (from string 2 (B) fret 2)
ERROR data/chords/open.json [chord 'G_open']: lowest sounding note is B (string 5 (A) fret 2) but the
      bass should be G. Mute that string, or if the inversion is intended name it as a slash chord with "bass": "B"
ERROR data/scales/pent.json [scale 'A_minor_pent_pos1']: dot on string 5 (A) fret 6 is D#/Eb, which is
      not in A Minor pentatonic (A C D E G)
ERROR data/songs/x.json [song 'x'] section 'Verse': bar 3 uses chord symbol 'D9' which is not a key in the
      song's "chords" map (A7, D7, E7)
ERROR data/levels/level-02.json [level 'level-02'] session B: blocks add up to 50 minutes; a session must be
      exactly 45 (5 + 10 + 15 + 15 + 5)
ERROR data/levels/level-02.json [level 'level-02'] session A block #2 'Changes': unknown chord id 'E7_opn'
      — did you mean 'E7_open'?
ERROR content/learn/20-chords.html:14: unknown shortcode '{{chrd}}' (known: …)
ERROR data/songs/x.json [song 'x']: unknown field 'lyrics' (allowed: …)
```

How to act on the common ones:

- **"frets … sound {…} but … needs {…}"** — the message lists each extra note
  with the string and fret it comes from, and each missing note with its
  interval. Usually a wrong fret, a list written high-to-low, or a string that
  should be muted. If the voicing really drops a note, add it to `omits`.
- **"lowest sounding note is …"** — mute the low string(s) or declare `bass`.
- **"is fretted at N but has no finger"** — `fingers` doesn't line up with
  `frets` (often a missing `x`/`0`).
- **"fret N is below base_fret"** — frets are absolute; don't subtract the base.
- An entry with errors is skipped, and references to it are not reported again
  (fix the entry's own error first).

Warnings (`warning: …`) don't fail the build: long sessions, unused song
chord symbols, non-standard chord groups.

---

## 10. Recipes

**Add a chord.** Append an object to any `data/chords/*.json` (or a new file).
Fill `id`, `name`, `root`, `quality`, `frets`, `fingers`, `tags`. Run
`python3 build.py`. Look at it on the Chords page.

**Add a scale / position.** Add an object to `data/scales/*.json`. For a box,
list `dots` per string number; for "show all of these notes", use
`"layout": "neck"`. Build.

**Add a song.** Create `data/songs/<id>.json`. Make sure every chord it needs
exists in `data/chords/` (add shapes first). Map the symbols you write in the
bars to chord ids in `chords`. No lyrics. Build, then check the song page fits
one page with `python3 build.py pdf`.

**Add a chapter.** Create `content/learn/NN-slug.html` with front matter;
choose `order` to slot it between existing chapters (use gaps of 10). Build.

**Add a level.** Copy `data/levels/level-02.json` to `data/levels/level-NN.json`;
change `id`, `number`, the text, the four weeks of `week_plan` (three pairs each,
as chord ids) and the session templates. Run `python3 build.py`, then
`python3 build.py pdf`, and look at `out/pdf/level-NN-week-1.pdf` page by page:
each session must be one sheet that a player can use without any other page.

---

## 11. Changing the engine (future evolution)

- New chord quality → `QUALITIES` in `engine/theory.py` (and `GROUP_ORDER` for
  a new library heading).
- New data field → add it to the schema in `SCHEMAS` (`engine/model.py`),
  normalise it in the matching `normalize_*` function, render it in
  `engine/pages.py`, and document it here. Unknown fields are rejected, so a
  field that isn't in `SCHEMAS` can't be used by authors.
- The play-along player: data → `engine/play.py` (validation and the bar-by-bar expansion), the page and its
  JSON → `play_page` / `play_data` in `engine/pages.py`, behaviour → `static/player.js`, the bulk recording
  picker → `static/recordings.js`, styles → the "play along" block of `static/style.css` (every rule scoped
  under `.player`, so nothing reaches the packets). New static files go in `STATIC_FILES` in `build.py`.
- Level `reading` slugs are checked in `build.py` `validate()`, because chapters
  load after the data files.
- New shortcode → `BLOCK_CODES`/`INLINE_CODES` and `Renderer.block_code` /
  `inline_code` in `engine/content.py`.
- Diagram look → `engine/svg.py`. SVG colours are CSS classes (`.ink`, `.stk`,
  `.bgf`, `.mut`, `.mstk`, `.faint`) styled in `static/style.css`, so light,
  dark and print all follow the page palette. Never hard-code a colour that
  should change in dark mode, and never distinguish things by colour alone
  (roots are squares).
- Print layout → `@media print` in `static/style.css`; each `.sheet` is one
  printed page (`break-after: page`); session faces use the `facepage` page
  box. Week resolution, the back-page contents (`back_items`), the one-finger
  move analysis (`move_info`, `line_walk`), the scale routes (`route_text`) and
  the front chord scan (`named_chords`) → `engine/sheets.py`; rendering, the
  chord grid (`back_cells`), the song-chart legibility rule and layout
  (`_bar_fit`, `song_plan`), the first-guess estimate (`_estimate_back`,
  `BACK_BUDGET`) and the named-chord check (`check_named_chords`) →
  `engine/pages.py`; the measured fit (`fit_backs`) → `build.py`, using
  `pdf.measure`. Chord boxes on backs use `chord_svg(size="compact")` (bigger
  dots and numbers for the width) and its `marks`; scale stages and TAB are
  `neck_svg(sc, stage)` and `tab_svg` in `engine/svg.py`. After any change run
  `python3 build.py pdf` and look at the PDF.
- Side packets → `normalize_packet` (`engine/model.py`) loads them;
  `resolve_packet` (`engine/sheets.py`) resolves each sheet as a one-sheet
  "week" through the level `Resolver` (any number of pairs, the sheet's own
  minutes), so a packet has the shape of a level (`lv["packet"]` is true,
  `sheets` with `week` = sheet number and `session` = ""). The page is
  `packet_page` and the index list `packets_list` in `engine/pages.py`;
  `sheet_front` / `sheet_back` switch the header on `lv.get("packet")`; the
  shape caption under each box is `shape_name` in `engine/components.py`.
- Constraints: Python standard library only; no JS frameworks, CDNs or web
  fonts (system font stacks); all links relative (the site must work from
  `file://` and under `https://USER.github.io/REPO/`).
