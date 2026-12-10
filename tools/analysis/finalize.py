"""Turn reviewed proposal specs into proposal files with a timing map and evidence (offline; tools/README.md).

    local/analysis/venv/bin/python tools/analysis/finalize.py [song-id ...]

Reads local/analysis/proposals/specs.json, written by hand after reading the compare.py output:

  {"<song-id>": {
     "sections": [{"name", "bars", "repeat"?}],   optional: replaces the chart's sections (a re-chart)
     "chords": {"Sym": "chord_id"},                optional: added to the chart's chord map
     "form": [...],                                the proposed running order, AUTHORING.md §5 syntax
     "first_bar": 3,                               grid bar (1-based, from bars.json) where form bar 1 starts
     "skip": {"12": 1},                            optional: before form bar 12, skip 1 grid bar (a held/extra bar)
     "tempo": 104, "time": "4/4", "grade": "good|usable|poor", "notes": [...], "chart_flags": [...]}}

Writes local/analysis/proposals/<song-id>.json (form, sections, timing with one anchor per bar, per-occurrence
chord agreement, evidence).
"""
import json, os, sys

import numpy as np

from common import RESULTS, PROPOSALS, load_json, save_json, project
import compare as C


def parse_bars(bars):
    """Bar syntax -> list of bars, each a list of (fraction, symbol or None)."""
    items = bars if isinstance(bars, list) else [b.strip() for b in bars.split('|')]
    out = []
    for b in items:
        toks = b.split()
        if toks and toks[0].startswith('['):
            toks = toks[1:]
        if toks == ['%']:
            out.append(list(out[-1])); continue
        ev = []
        for i, t in enumerate(toks):
            if t == '.':
                continue
            ev.append((i / len(toks), None if t in ('N.C.', 'NC') else t))
        out.append(ev or [(0.0, None)])
    return out


def expand(form, sections):
    secs = {s['name']: s for s in sections}
    bars = []
    for o in form:
        if isinstance(o, str):
            o = {'section': o}
        if 'bars' in o:
            pat, rep = parse_bars(o['bars']), o.get('repeat', 1)
        else:
            s = secs[o['section']]
            pat, rep = parse_bars(s['bars']), o.get('repeat', s.get('repeat', 1))
        label = o.get('label', o.get('section'))
        for _ in range(rep):
            for b in pat:
                bars.append({'label': label, 'events': b})
    return bars


def main():
    specs = load_json(os.path.join(PROPOSALS, 'specs.json'))
    ids = sys.argv[1:] or list(specs)
    P = project()
    md = []
    for sid in ids:
        sp = specs[sid]
        s = P.songs[sid]
        raw = load_json(os.path.join(os.path.dirname(RESULTS), "..", "..", "data", "songs", sid + ".json"))
        sections = sp.get('sections') or [{k: v for k, v in x.items() if k in ('name', 'bars', 'repeat')} for x in raw['sections']]
        chords = dict(s['chords']); chords.update(sp.get('chords', {}))
        bars = expand(sp['form'], sections)
        grid = load_json(os.path.join(RESULTS, sid, 'grid.json'))
        auto = load_json(os.path.join(PROPOSALS, sid + '.auto.json'))
        C.EXTRA_SHIFT[sid] = auto['key_shift'].get('applied', 0)
        downs = grid['downbeats']
        _, _, _, btc, mmc, _ = C.load(sid)
        skip = {int(k): v for k, v in sp.get('skip', {}).items()}
        g = sp['first_bar'] - 1
        anchors, per, scores = [], {}, []
        for k, b in enumerate(bars):
            g += skip.get(k + 1, 0)
            if g + 1 >= len(downs):
                break
            t0, t1 = downs[g], downs[g + 1]
            anchors.append([k + 1, round(t0, 2)])
            ev = []
            for f, sym in b['events']:
                if sym is None:
                    tgt = (None, 'N')
                else:
                    c = P.chords[chords[sym]]
                    tgt = ((C.pc(c['root']) + C.song_shift(s)) % 12, C.chord_class(c))
                ev.append((f, tgt, sym))
            sc = C.bar_score([btc, mmc], t0, t1, {'events': ev})
            scores.append(sc)
            per.setdefault(b['label'], []).append(sc)
            g += 1
        if len(anchors) == len(bars) and g < len(downs):
            anchors.append([len(bars) + 1, round(downs[g], 2)])
        dur = anchors[-1][1] - anchors[0][1]
        q = len(anchors) - 1
        bpb = grid['beats_per_bar'] / grid['beat_scale']
        tempo = round(q * bpb / dur * 60, 1) if dur > 0 else None
        rec = s.get('recording') or {}
        out = {'id': sid, 'title': s['title'], 'grade': sp.get('grade'), 'tempo': sp.get('tempo', tempo),
               'measured_tempo': tempo, 'time': sp.get('time', s.get('time', '4/4')),
               'form': sp['form'], 'form_bars': len(bars), 'mapped_bars': q,
               'chord_agreement': round(float(np.mean(scores)), 3) if scores else None,
               'per_occurrence': {k: round(float(np.mean(v)), 2) for k, v in per.items()},
               'timing': {'recording': sp.get('recording', ''), 'tempo': tempo,
                          'anchors': anchors[:1] if sp.get('grade') == 'poor' else anchors},
               'key_shift_semitones': C.EXTRA_SHIFT[sid],
               'notes': sp.get('notes', []), 'chart_flags': sp.get('chart_flags', []),
               'evidence': sp.get('evidence', {})}
        if sp.get('sections'):
            out['sections'] = sp['sections']
        if sp.get('chords'):
            out['chords_added'] = sp['chords']
        for k in ('strum', 'form_note', 'key', 'capo', 'tuning', 'feel', 'changes_for_guitarist', 'play_tempo'):
            if k in sp:
                out[k] = sp[k]
        save_json(os.path.join(PROPOSALS, sid + '.json'), out)
        print('%-28s grade %-7s tempo %6s  bars %3d/%3d mapped  chord agreement %.2f  %s'
              % (sid, out['grade'], tempo, q, len(bars), out['chord_agreement'] or 0,
                 ' '.join('%s=%.2f' % kv for kv in out['per_occurrence'].items())))


if __name__ == '__main__':
    main()
