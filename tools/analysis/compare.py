"""Compare the neural analysis with the song charts and draft proposals (offline; see tools/README.md).

    local/analysis/venv/bin/python tools/analysis/compare.py calibrate          # step 4: committed maps vs neural
    local/analysis/venv/bin/python tools/analysis/compare.py propose [ids...]   # step 5: per-song proposals

Reads local/analysis/results/<id>/*.json and the song data (read-only, through the build engine).
Writes local/analysis/results/<id>/bars.json, local/analysis/calibration.json and
local/analysis/proposals/<id>.auto.json + <id>.auto.txt. Nothing in the repository is changed.

Chord comparison is at the level "root + major/minor" (and "root only"), at sounding pitch: chart shapes are
moved by capo - detune; alternate-tuning chords are named at sounding pitch already. Power chords and sus
chords match either quality.
"""
import json, os, sys
from collections import Counter, defaultdict

import numpy as np

from common import RESULTS, PROPOSALS, ANALYSIS, load_json, save_json, project

NOTES = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
NAMES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
GOOD = ['here-comes-the-sun', 'fake-plastic-trees', 'something', 'across-the-universe', 'in-my-life',
        'karma-police', 'while-my-guitar-gently-weeps', 'say-yes']
USABLE = ['michelle', 'ping-pong', 'norwegian-wood', 'harvest-moon']


def pc(note):
    v = NOTES[note[0]]
    for ch in note[1:]:
        v += 1 if ch == '#' else -1 if ch == 'b' else 0
    return v % 12


def parse_label(lab):
    """'A', 'A:min', 'E:7', 'C#:hdim7', 'A:maj', 'N', 'X' -> (root pc or None, class)."""
    if lab in ('N', 'X'):
        return None, 'N'
    root, _, q = lab.partition(':')
    q = q.split('/')[0]
    if q in ('', 'maj', 'maj7', '7', 'maj6', '9', 'maj9'):
        cls = 'maj'
    elif q in ('min', 'min7', 'min6', 'minmaj7', 'min9'):
        cls = 'min'
    elif q in ('sus2', 'sus4'):
        cls = 'sus'
    elif q in ('dim', 'dim7', 'hdim7'):
        cls = 'dim'
    elif q == 'aug':
        cls = 'aug'
    else:
        cls = 'maj'
    return pc(root), cls


def chord_class(c):
    f = c['formula']
    if 'b3' in f:
        return 'dim' if 'b5' in f else 'min'
    if '3' in f:
        return 'aug' if '#5' in f else 'maj'
    if '4' in f or '2' in f:
        return 'sus'
    return 'pow'


def label_name(r, cls):
    if r is None:
        return 'N'
    return NAMES[r] + {'maj': '', 'min': 'm', 'sus': 'sus', 'dim': 'dim', 'aug': '+', 'pow': '5'}[cls]


EXTRA_SHIFT = {}  # song id -> semitones the recording sounds above the chart (set by the key-shift test)


def song_shift(s):
    return (s.get('capo') or 0) - (s.get('detune') or 0) + EXTRA_SHIFT.get(s['id'], 0)


def chart_chord(P, s, sym):
    """Sounding (root pc, class) of a chart symbol."""
    if sym is None:
        return None, 'N'
    c = P.chords[s['chords'][sym]]
    return (pc(c['root']) + song_shift(s)) % 12, chord_class(c)


def match(a, b):
    """Score of recognised (root, cls) a against chart (root, cls) b: 1 exact, 0.6 root only, 0 else."""
    (ra, ca), (rb, cb) = a, b
    if rb is None:
        return 1.0 if ra is None else 0.3
    if ra is None:
        return 0.0
    if ra != rb:
        return 0.0
    if ca == cb or cb in ('pow', 'sus') or ca == 'sus':
        return 1.0
    return 0.6


# ---------------------------------------------------------------- recognised chords over intervals
class Chords:
    def __init__(self, segs):
        self.s = [(a, b, parse_label(l)) for a, b, l, *_ in segs]

    def dist(self, t0, t1):
        d = defaultdict(float)
        for a, b, lab in self.s:
            o = min(b, t1) - max(a, t0)
            if o > 0:
                d[lab] += o
        tot = sum(d.values()) or 1
        return {k: v / tot for k, v in d.items()}


def interval_score(chs, t0, t1, target, weights=(0.6, 0.4)):
    sc = 0.0
    for c, w in zip(chs, weights):
        sc += w * sum(p * match(lab, target) for lab, p in c.dist(t0, t1).items())
    return sc


def top(d):
    return max(d.items(), key=lambda kv: kv[1]) if d else ((None, 'N'), 1.0)


def load(sid):
    d = os.path.join(RESULTS, sid)
    bt = load_json(os.path.join(d, 'beats_beatthis.json'))
    mm = load_json(os.path.join(d, 'beats_madmom.json'))
    sm = load_json(os.path.join(d, 'summary.json'))
    btc = Chords(load_json(os.path.join(d, 'chords_btc.json'))['segments'])
    mmc = Chords(load_json(os.path.join(d, 'chords_madmom.json'))['segments'])
    st = load_json(os.path.join(d, 'structure.json')) if os.path.exists(os.path.join(d, 'structure.json')) else None
    return bt, mm, sm, btc, mmc, st


_ovp = os.path.join(ANALYSIS, 'overrides.json')
OVERRIDES = load_json(_ovp) if os.path.exists(_ovp) else {}


def f_measure_tol(a, b, tol=0.07):
    """F-measure of two onset lists (each reference matched once within tol seconds)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if not len(a) or not len(b):
        return 0.0
    used, hit = set(), 0
    for t in a:
        j = int(np.argmin(np.abs(b - t)))
        if abs(b[j] - t) <= tol and j not in used:
            used.add(j); hit += 1
    p, r = hit / len(a), hit / len(b)
    return 2 * p * r / (p + r) if p + r else 0.0


def dbn_grid(sid, beats_per_bar, bpm=None):
    """Meter-constrained beats/downbeats: madmom's DBN on the Beat This! frame activations (50 fps)."""
    from madmom.features.downbeats import DBNDownBeatTrackingProcessor
    a = np.load(os.path.join(RESULTS, sid, 'beatthis_act.npz'))
    bp, dp = a['beat'], a['downbeat']
    act = np.stack([np.clip(bp - dp, 0, 1), dp], axis=1).astype(np.float64)
    kw = {}
    if bpm:
        kw = {'min_bpm': bpm * 0.75, 'max_bpm': bpm * 1.3}
    res = DBNDownBeatTrackingProcessor(beats_per_bar=[beats_per_bar], fps=50, transition_lambda=300, **kw)(act)
    beats = [round(float(t), 3) for t, _ in res]
    pos = [int(p) for _, p in res]
    return beats, pos


def grid_for_song(sid, s, bt, sm, btc, mmc, P):
    """Choose beats per bar from the chart (scaled to the tracker's beat rate) and the bar phase that best fits
    the chart's chords. Returns a dict with downbeats, beats, beats_per_bar, phase, fit."""
    play = s['play']
    meter_q = Counter(play['meters'][b['m']]['q'] for b in play['bars']).most_common(1)[0][0]
    tempo = play['tempo']
    trk = sm['tempo_beatthis'] or tempo
    ratio = trk / tempo if tempo else 1.0
    scale = min((0.5, 1.0, 2.0), key=lambda r: abs(np.log(ratio / r)))
    ov = OVERRIDES.get(sid, {})
    scale = ov.get('beat_scale', scale)
    bpb = ov.get('beats_per_bar', max(1, int(round(meter_q * scale))))
    beats, pos = dbn_grid(sid, bpb, ov.get('bpm', trk))
    best = None
    for ph in ([ov['phase']] if 'phase' in ov else range(bpb)):
        downs = [b for b, p in zip(beats, pos) if (p - 1 - ph) % bpb == 0]
        g = dict(bt); g['downbeats'] = downs
        fx = score_against_form(P, s, g, btc, mmc)
        if best is None or fx['mean_match'] * fx['matched_bars'] > best['fit']['mean_match'] * best['fit']['matched_bars']:
            best = {'downbeats': downs, 'beats': beats, 'beats_per_bar': bpb, 'phase': ph, 'fit': fx,
                    'tracker_vs_chart_tempo': round(ratio, 3), 'beat_scale': scale}
    return best


def chart_bars(P, s):
    """Expanded form bars: list of dicts {occ, label, section, q (quarters), events [(frac, (root, cls), sym)]}."""
    play = s['play']
    out = []
    for b in play['bars']:
        o = play['occs'][b['o']]
        q = play['meters'][b['m']]['q']
        out.append({'occ': b['o'], 'label': o['label'], 'section': o.get('section'), 'q': q, 'm': b['m'],
                    'events': [(e[0], chart_chord(P, s, e[1]), e[1]) for e in b['c']]})
    return out


def bar_score(chs, t0, t1, bar):
    ev = bar['events'] or [(0.0, (None, 'N'), None)]
    sc = 0.0
    for k, (f, tgt, _) in enumerate(ev):
        g = ev[k + 1][0] if k + 1 < len(ev) else 1.0
        if g <= f:
            continue
        sc += (g - f) * interval_score(chs, t0 + f * (t1 - t0), t0 + g * (t1 - t0), tgt)
    return sc


# ---------------------------------------------------------------- calibration (step 4)
def calibrate():
    P = project()
    rows = {}
    for sid in GOOD + USABLE:
        s = P.songs[sid]
        tm = s.get('timing') or s['play'].get('timing')
        if not tm:
            continue
        bt, mm, sm, btc, mmc, st = load(sid)
        EXTRA_SHIFT[sid] = key_shift_test(P, s, btc, mmc, bt)['best_shift']
        downs = np.array(bt['downbeats'])
        beats = np.array(bt['beats'])
        mmd = np.array([r[0] for r in mm['beats'] if r[1] == 1])
        anc = tm['anchors']
        bars = chart_bars(P, s)
        offs, offs_mm, beat_offs, phase = [], [], [], Counter()
        for (bar, t) in anc:
            if bar > len(bars):
                continue
            j = int(np.argmin(np.abs(downs - t)))
            offs.append(downs[j] - t)
            offs_mm.append(mmd[int(np.argmin(np.abs(mmd - t)))] - t if len(mmd) else np.nan)
            k = int(np.argmin(np.abs(beats - t)))
            beat_offs.append(beats[k] - t)
            # phase: which beat of the neural bar the map's bar start falls on
            if abs(beats[k] - t) < 0.08:
                prev = downs[downs <= beats[k] + 0.03]
                if len(prev):
                    phase[int(((beats > prev[-1] - 0.03) & (beats < beats[k] - 0.03)).sum())] += 1
        offs = np.array(offs); beat_offs = np.array(beat_offs); offs_mm = np.array(offs_mm)
        # chord agreement per bar under the committed map
        times = [t for _, t in anc]
        agree, agree_root, agree_btc_mm, n = 0.0, 0.0, 0, 0
        at = {b: t for b, t in anc}
        for i, bar in enumerate(bars):
            if i + 1 not in at or i + 2 not in at:
                continue
            t0, t1 = at[i + 1], at[i + 2]
            agree += bar_score([btc, mmc], t0, t1, bar)
            ev = bar['events'] or [(0, (None, 'N'), None)]
            tgt = max(ev, key=lambda e: 1)[1] if len(ev) == 1 else ev[0][1]
            rb = top(btc.dist(t0, t1))[0]
            rm = top(mmc.dist(t0, t1))[0]
            agree_root += 1.0 if rb[0] == tgt[0] else 0.0
            agree_btc_mm += 1 if rb[0] == rm[0] else 0
            n += 1
        rows[sid] = {
            'bars': int(len(offs)),
            'median_abs_offset_ms': round(float(np.median(np.abs(offs))) * 1000, 1),
            'pct_within_80ms': round(float((np.abs(offs) <= 0.08).mean()) * 100, 1),
            'madmom_median_abs_offset_ms': round(float(np.nanmedian(np.abs(offs_mm))) * 1000, 1),
            'madmom_pct_within_80ms': round(float((np.abs(offs_mm) <= 0.08).mean()) * 100, 1),
            'pct_on_a_beat_80ms': round(float((np.abs(beat_offs) <= 0.08).mean()) * 100, 1),
            'map_bar_start_falls_on_neural_beat': {int(k): v for k, v in sorted(phase.items())},
            'median_signed_offset_ms': round(float(np.median(offs)) * 1000, 1),
            'chord_agreement': round(agree / max(1, n), 3),
            'first_chord_root_agreement': round(agree_root / max(1, n), 3),
            'btc_vs_madmom_root_agreement': round(agree_btc_mm / max(1, n), 3),
            'grade_committed': 'good' if sid in GOOD else 'usable', 'key_shift': EXTRA_SHIFT[sid],
            'tempo_map': tm.get('tempo'), 'tempo_neural': sm['tempo_beatthis'],
            'downbeat_f_agree': sm['downbeat_f_agree'], 'downbeat_act_median': sm['downbeat_act_median'],
        }
        r = rows[sid]
        print('%-30s %4d bars  |off| %5.1f ms  <=80ms %5.1f%%  (madmom %5.1f ms %5.1f%%)  on-beat %5.1f%%  phase %s  chords %.2f  root %.2f  btc~mm %.2f'
              % (sid, r['bars'], r['median_abs_offset_ms'], r['pct_within_80ms'], r['madmom_median_abs_offset_ms'],
                 r['madmom_pct_within_80ms'], r['pct_on_a_beat_80ms'], r['map_bar_start_falls_on_neural_beat'],
                 r['chord_agreement'], r['first_chord_root_agreement'], r['btc_vs_madmom_root_agreement']))
    save_json(os.path.join(ANALYSIS, 'calibration.json'), rows)


# ---------------------------------------------------------------- per-bar recognised chords
def neural_bars(sid, s, bt, btc, mmc, P):
    downs = bt['downbeats']
    beats = np.array(bt['beats'])
    sh = song_shift(s)
    out = []
    import soundfile as sf
    v, vsr = sf.read(os.path.join(os.path.dirname(RESULTS), 'stems', sid, 'vocals.flac'), dtype='float32')
    v = (v.mean(1) if v.ndim == 2 else v) ** 2
    vref = np.sqrt(np.percentile([v[int(a * vsr):int(b * vsr)].mean() for a, b in zip(downs, downs[1:])], 95)) + 1e-9
    for i, (a, b) in enumerate(zip(downs, downs[1:])):
        nb = int(((beats >= a - 0.03) & (beats < b - 0.03)).sum())
        row = {'bar': i + 1, 'start': a, 'end': b, 'beats': nb, 'bpm': round(60 * nb / (b - a), 1) if nb else None,
               'vocal': round(float(np.sqrt(v[int(a * vsr):int(b * vsr)].mean()) / vref), 2)}
        for name, c in (('btc', btc), ('madmom', mmc)):
            halves = []
            for h0, h1 in ((a, (a + b) / 2), ((a + b) / 2, b)):
                (r, cls), p = top(c.dist(h0, h1))
                halves.append(label_name(r, cls))
            row[name] = halves[0] if halves[0] == halves[1] else halves[0] + ' ' + halves[1]
            (r, cls), p = top(c.dist(a, b))
            row[name + '_shape'] = label_name(None if r is None else (r - sh) % 12, cls)
        out.append(row)
    return out


# ---------------------------------------------------------------- form alignment (step 5)
def align_form(P, s, bt, btc, mmc, sm, order_prior=True):
    """Viterbi over chart sections: decode which section bar each neural bar is, allowing any running order
    (with a prior favouring the charted one). Returns path [(neural bar, section idx, bar in section) or None]."""
    secs = s['sections']
    play = s['play']
    # one pass of each section, as chart bars (reuse expanded bars of the first occurrence of each section)
    first = {}
    for k, b in enumerate(play['bars']):
        o = play['occs'][b['o']]
        if o.get('section') and o['section'] not in first and b['p'] == 0:
            first[o['section']] = k
    allbars = chart_bars(P, s)
    sec_bars = {}
    for name, k in first.items():
        o = play['occs'][play['bars'][k]['o']]
        sec_bars[name] = allbars[k:k + o['per']]
    names = [n for n in (x['name'] for x in secs) if n in sec_bars]
    # charted successions
    occs = [o['section'] for o in play['occs'] if o.get('section')]
    succ = Counter(zip(occs, occs[1:]))
    for o in play['occs']:
        if o.get('section') and o['passes'] > 1:
            succ[(o['section'], o['section'])] += 1
    starts = Counter(occs[:1])
    downs = bt['downbeats']
    N = len(downs) - 1
    states = [(si, j) for si, n in enumerate(names) for j in range(len(sec_bars[n]))]
    X = len(states)  # free 'unmatched' state (intro noise, ad-lib, ending)
    S = X + 1
    em = np.zeros((N, S))
    for t in range(N):
        a, b = downs[t], downs[t + 1]
        for k, (si, j) in enumerate(states):
            em[t, k] = 1 - bar_score([btc, mmc], a, b, sec_bars[names[si]][j])
        em[t, X] = 0.55
    INF = 1e9
    D = np.full((N, S), INF)
    B = np.zeros((N, S), dtype=int)
    head = {si: states.index((si, 0)) for si in range(len(names))}
    tail = {si: states.index((si, len(sec_bars[n]) - 1)) for si, n in enumerate(names)}

    def jump(a, b):
        if not order_prior:
            return 0.3
        return 0.15 if succ[(names[a], names[b])] else 0.9
    for k in range(S):
        D[0, k] = em[0, k] + (0 if k == X or k in head.values() else 2.0)
    for t in range(1, N):
        for k in range(S):
            best, arg = D[t - 1, k] + (0 if k != X else 0.05) if k == X else INF, k
            if k == X:
                cands = [(D[t - 1, X] + 0.05, X)] + [(D[t - 1, tail[si]] + 0.6, tail[si]) for si in tail]
            else:
                si, j = states[k]
                if j > 0:
                    cands = [(D[t - 1, k - 1], k - 1)]
                else:
                    cands = [(D[t - 1, tail[sp]] + jump(sp, si), tail[sp]) for sp in tail] + [(D[t - 1, X] + 0.6, X)]
            best, arg = min(cands)
            D[t, k] = best + em[t, k]
            B[t, k] = arg
    k = int(np.argmin(D[N - 1]))
    path = [k]
    for t in range(N - 1, 0, -1):
        k = B[t, k]
        path.append(k)
    path.reverse()
    decoded = [None if k == X else (names[states[k][0]], states[k][1]) for k in path]
    cost = float(D[N - 1].min()) / max(1, N)
    # running order: collapse into occurrences
    order = []
    for t, d in enumerate(decoded):
        if d is None:
            if not order or order[-1]['section'] is not None:
                order.append({'section': None, 'first_bar': t + 1, 'bars': 0})
            order[-1]['bars'] += 1
            continue
        name, j = d
        if j == 0:
            if order and order[-1]['section'] == name and order[-1].get('open') is False:
                order[-1]['repeat'] += 1; order[-1]['open'] = True
            else:
                order.append({'section': name, 'first_bar': t + 1, 'repeat': 1, 'bars': 0, 'open': True})
        elif not order or order[-1]['section'] != name:
            order.append({'section': name, 'first_bar': t + 1, 'repeat': 1, 'bars': 0, 'open': True, 'partial_start': j})
        order[-1]['bars'] += 1
        if j == len(sec_bars[name]) - 1:
            order[-1]['open'] = False
    for o in order:
        o.pop('open', None)
    return {'decoded': decoded, 'order': order, 'cost_per_bar': round(cost, 3), 'sections': {n: len(sec_bars[n]) for n in names}}


def score_against_form(P, s, bt, btc, mmc):
    """Bar-by-bar DP of the charted form (fixed order) against the neural bars with skips/inserts."""
    bars = chart_bars(P, s)
    downs = bt['downbeats']
    N, M = len(downs) - 1, len(bars)
    em = np.array([[1 - bar_score([btc, mmc], downs[t], downs[t + 1], bars[m]) for m in range(M)] for t in range(N)])
    INF = 1e9
    D = np.full((N + 1, M + 1), INF)
    B = np.zeros((N + 1, M + 1, 2), dtype=int)
    D[0, :] = 0.5 * np.arange(M + 1)
    D[:, 0] = 0.3 * np.arange(N + 1)  # neural bars before bar 1 (count-in, noise)
    for t in range(1, N + 1):
        for m in range(1, M + 1):
            c = [(D[t - 1, m - 1] + em[t - 1, m - 1], (t - 1, m - 1)),
                 (D[t - 1, m] + 0.7, (t - 1, m)),      # extra neural bar
                 (D[t, m - 1] + 0.7, (t, m - 1))]      # chart bar with no neural bar
            v, arg = min(c)
            D[t, m] = v; B[t, m] = arg
    # allow trailing neural bars (fade/ending noise)
    tails = D[:, M] + 0.3 * (N - np.arange(N + 1))
    t = int(np.argmin(tails)); m = M
    pairs = []
    while t > 0 and m > 0:
        pt, pm = B[t, m]
        if pt == t - 1 and pm == m - 1:
            pairs.append((t - 1, m - 1))
        t, m = pt, pm
    pairs.reverse()
    matched = [1 - em[t, m] for t, m in pairs]
    per_occ = defaultdict(list)
    for (t, m), sc in zip(pairs, matched):
        per_occ[bars[m]['label']].append(sc)
    return {'pairs': pairs, 'chart_bars': M, 'neural_bars': N, 'matched_bars': len(pairs),
            'mean_match': round(float(np.mean(matched)) if matched else 0.0, 3),
            'per_occurrence': {k: round(float(np.mean(v)), 2) for k, v in per_occ.items()}}


def key_shift_test(P, s, btc, mmc, bt):
    """Root histogram of the recording vs the chart's sounding roots: best global semitone shift."""
    rec = np.zeros(12); ch = np.zeros(12)
    for c in (btc, mmc):
        for a, b, (r, cls) in c.s:
            if r is not None:
                rec[r] += b - a
    for b in chart_bars(P, s):
        for f, (r, cls), _ in b['events']:
            if r is not None:
                ch[r] += b['q'] / max(1, len(b['events']))
    sc = [float(np.dot(np.roll(ch, k), rec)) for k in range(12)]
    best = int(np.argmax(sc))
    return {'best_shift': best if best <= 6 else best - 12, 'score0': round(sc[0] / max(sc), 3)}


def propose(ids):
    P = project()
    os.makedirs(PROPOSALS, exist_ok=True)
    table = {}
    for sid in ids:
        s = P.songs[sid]
        bt0, mm, sm, btc, mmc, st = load(sid)
        EXTRA_SHIFT.pop(sid, None)
        ks = key_shift_test(P, s, btc, mmc, bt0)
        EXTRA_SHIFT[sid] = ks['best_shift'] if ks['score0'] < 0.9 else 0
        gr = grid_for_song(sid, s, bt0, sm, btc, mmc, P)
        bt = dict(bt0); bt['downbeats'] = gr['downbeats']; bt['beats'] = gr['beats']
        a = np.load(os.path.join(RESULTS, sid, 'beatthis_act.npz'))['downbeat']
        dact = [float(a[max(0, int(t * 50) - 2):int(t * 50) + 3].max()) for t in gr['downbeats']]
        nb = neural_bars(sid, s, bt, btc, mmc, P)
        for r, x in zip(nb, dact):
            r['downbeat_act'] = round(x, 2)
        save_json(os.path.join(RESULTS, sid, 'bars.json'), nb)
        save_json(os.path.join(RESULTS, sid, 'grid.json'), {k: v for k, v in gr.items() if k != 'fit'})
        al = align_form(P, s, bt, btc, mmc, sm)
        fx = gr['fit']
        agree_tools = np.mean([1.0 if r['btc'].split()[0] == r['madmom'].split()[0] else 0.0 for r in nb]) if nb else 0
        chart_q = sum(b['q'] for b in chart_bars(P, s))
        tempo = s.get('tempo') or s.get('play_tempo')
        res = {'id': sid, 'title': s['title'], 'artist': s['artist'], 'key': s['key'], 'capo': s.get('capo') or 0,
               'detune': s.get('detune') or 0, 'tuning': s.get('tuning'), 'time': s.get('time', '4/4'),
               'chart_tempo': tempo, 'neural': {k: v for k, v in sm.items() if k != 'tempo_curve'},
               'grid': {'beats_per_bar': gr['beats_per_bar'], 'phase': gr['phase'], 'beat_scale': gr['beat_scale'],
                        'bars': len(gr['downbeats']) - 1, 'first_downbeat': gr['downbeats'][0] if gr['downbeats'] else None,
                        'downbeat_act_mean': round(float(np.mean(dact)), 3) if dact else None,
                        'downbeat_act_low_pct': round(float(np.mean(np.array(dact) < 0.3)) * 100, 1) if dact else None,
                        'tempo': round(60 * (len(gr['beats']) - 1) / (gr['beats'][-1] - gr['beats'][0]) / gr['beat_scale'], 1)},
               'recording_duration': (s.get('recording') or {}).get('duration'),
               'chart_quarters': chart_q, 'chart_bars': len(s['play']['bars']),
               'chart_minutes_at_tempo': round(chart_q / (tempo or 1), 2) if tempo else None,
               'key_shift': dict(ks, applied=EXTRA_SHIFT[sid]), 'tool_root_agreement': round(float(agree_tools), 3),
               'fixed_form_fit': {k: v for k, v in fx.items() if k != 'pairs'},
               'free_form': {'order': al['order'], 'cost_per_bar': al['cost_per_bar'], 'sections': al['sections']},
               'structure': [{k: g[k] for k in ('start_bar', 'end_bar', 'label', 'vocal')} for g in (st or {}).get('segments', [])]}
        save_json(os.path.join(PROPOSALS, sid + '.auto.json'), res)
        with open(os.path.join(PROPOSALS, sid + '.auto.txt'), 'w') as f:
            f.write(render_txt(res, nb, al))
        table[sid] = res
        print('%-28s tempo %6s/%-5s meter %s/%s dbF %.2f dbAct %.2f  fixed-form fit %.2f (%d/%d bars)  free cost %.2f  key %+d  btc~mm %.2f'
              % (sid, sm['tempo_beatthis'], tempo, sm['meter_beatthis'], s.get('time', '4/4'), sm['downbeat_f_agree'],
                 sm['downbeat_act_median'] or 0, fx['mean_match'], fx['matched_bars'], fx['chart_bars'],
                 al['cost_per_bar'], ks['best_shift'], agree_tools))
    return table


def render_txt(res, nb, al):
    L = ['%s - %s   key %s  capo %s  detune %s  tuning %s  time %s  chart tempo %s'
         % (res['title'], res['artist'], res['key'], res['capo'], res['detune'],
            ' '.join(res['tuning']) if res['tuning'] else 'std', res['time'], res['chart_tempo']),
         'neural: tempo %(tempo_beatthis)s (madmom %(tempo_madmom)s)  meter %(meter_beatthis)s (madmom %(meter_madmom)s)  '
         'beat F %(beat_f_agree)s  downbeat F %(downbeat_f_agree)s  downbeat act %(downbeat_act_median)s  first downbeat %(first_downbeat)s' % res['neural'],
         'fixed-form fit: %s' % json.dumps(res['fixed_form_fit']),
         'key shift test: %s   tool root agreement %.2f' % (res['key_shift'], res['tool_root_agreement']),
         'free-form running order (cost %.2f/bar):' % al['cost_per_bar']]
    for o in al['order']:
        L.append('   bar %4d  %-34s x%s  (%d bars)%s' % (o['first_bar'], o['section'] or '-- unmatched --', o.get('repeat', ''), o['bars'],
                                                      '  starts mid-section at bar %d' % (o['partial_start'] + 1) if o.get('partial_start') else ''))
    L.append('structure (novelty): ' + ' '.join('%s@%d' % (g['label'], g['start_bar']) for g in res['structure']))
    L.append('')
    L.append('bar   time    bpm  beats  BTC (sounding)    madmom      | shape(BTC)  decoded chart bar')
    for r, d in zip(nb, al['decoded']):
        L.append('%4d %7.2f %6s %3d   %-16s %-12s | %-10s %s' % (r['bar'], r['start'], r['bpm'], r['beats'], r['btc'], r['madmom'],
                                                              r['btc_shape'], '%s:%d' % (d[0][:22], d[1] + 1) if d else '-'))
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'calibrate'
    if cmd == 'calibrate':
        calibrate()
    else:
        ids = sys.argv[2:] or sorted(os.listdir(RESULTS))
        propose(ids)
