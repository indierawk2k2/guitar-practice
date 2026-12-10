#!/usr/bin/env python3
"""Measure a timing map for a song from a recording (optional offline tool; build.py never uses it).

    python3 tools/timing_map.py <song-id> <audio file> [options]

Decodes the file with macOS's built-in `afconvert` (to mono 11 025 Hz WAV in a temporary folder), then, in pure
Python: an onset envelope (spectral flux) and per-frame chroma with a tuning estimate; a dynamic-programming beat
tracker at the song's pulse (allowing drift); and a dynamic-programming alignment of the song's form, bar by bar,
to the beats, matching each chart chord (sounding pitch: capo and detune applied) against the beat's chroma and
bass note. It prints a report (tempo, alignment score per section, inserted/skipped beats, a one-bar phase test,
a suggested grade) and the `timing` object to paste into data/songs/<id>.json. It writes nothing in the repository.

Options:
  --free-repeats      let the alignment choose the repeat count of every repeated or own-bars occurrence
                      (1 .. charted + 3) and print the counts it chose (put them in the form yourself)
  --tempo BPM         the pulse to track, in the song's beats per minute (default: the chart's tempo, refined
                      from the audio's tempo autocorrelation; give it when the chart's tempo is far off)
  --eighths           track eighth notes (default for songs with odd 7/8 or 11/8 bars)
  --bass W            weight of the bass note in the chord match, 0..1 (default 0.5; lower for bass-light mixes)
  --transpose N       force the key shift in semitones (default: the best of -1, 0, +1 from the audio)
  --recording TEXT    the timing map's "recording" label (no personal details), e.g. "The Bends (1995), 4:51"
  --cache DIR         keep the decoded features in DIR (as <song-id>.json) to re-run quickly

Grades (also see AUTHORING.md, "timing"): good = most bars match their chart chord, almost no inserted or skipped
beats, and shifting the chart by a bar scores far worse; usable = the same but weaker; poor = do not commit the map
(tap it in the player's Sync panel instead). Read the per-section report: a section that scores far below the rest
usually means the form is wrong there, not the audio. Python standard library only.
"""

import argparse, array, cmath, json, math, os, shutil, statistics, subprocess, sys, tempfile, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
PROJ = None


SR = 11025


def fft_plan(n):
    bits = n.bit_length() - 1
    rev = [int(format(i, '0%db' % bits)[::-1], 2) for i in range(n)]
    tw = [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)]
    return n, rev, tw


def fft(x, plan):
    n, rev, tw = plan
    a = [x[r] for r in rev]
    size = 2
    while size <= n:
        half = size // 2
        step = n // size
        tws = tw[::step][:half]
        for start in range(0, n, size):
            for k in range(half):
                i = start + k
                j = i + half
                t = tws[k] * a[j]
                u = a[i]
                a[i] = u + t
                a[j] = u - t
        size *= 2
    return a


def mags_pair(x, y, plan, nb):
    """Magnitudes (bins 0..nb-1) of two real frames with one complex FFT."""
    n = plan[0]
    z = fft([complex(a, b) for a, b in zip(x, y)], plan)
    mx, my = [0.0] * nb, [0.0] * nb
    for k in range(nb):
        zk = z[k]
        zc = z[-k % n].conjugate()
        mx[k] = abs(zk + zc) * 0.5
        my[k] = abs(zk - zc) * 0.5
    return mx, my


def read_wav(path):
    w = wave.open(path)
    assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2
    a = array.array('h', w.readframes(w.getnframes()))
    return [v / 32768.0 for v in a]


def stft_mags(x, n, hop, nb):
    plan = fft_plan(n)
    win = [0.5 - 0.5 * math.cos(2 * math.pi * i / n) for i in range(n)]
    frames = []
    starts = list(range(-n // 2, len(x) - n // 2, hop))  # centred frames

    def frame(s):
        if s >= 0 and s + n <= len(x):
            seg = x[s:s + n]
        else:
            seg = [x[i] if 0 <= i < len(x) else 0.0 for i in range(s, s + n)]
        return [a * b for a, b in zip(seg, win)]
    for i in range(0, len(starts), 2):
        f1 = frame(starts[i])
        f2 = frame(starts[i + 1]) if i + 1 < len(starts) else [0.0] * n
        m1, m2 = mags_pair(f1, f2, plan, nb)
        frames.append(m1)
        if i + 1 < len(starts):
            frames.append(m2)
    return frames


def onset_env(x):
    n, hop = 1024, 256
    nb = 1024 // 2 * 5000 // (SR // 2)  # up to ~5 kHz
    mags = stft_mags(x, n, hop, nb)
    prev = None
    out = []
    for m in mags:
        lm = [math.log(1 + 100.0 * v) for v in m]
        if prev is None:
            out.append(0.0)
        else:
            out.append(sum(max(0.0, a - b) for a, b in zip(lm, prev)))
        prev = lm
    return hop, out


def chroma(x):
    n, hop = 4096, 512
    fmin, fmax = 55.0, 2000.0
    kmax = int(fmax * n / SR) + 2
    mags = stft_mags(x, n, hop, kmax)
    freqs = [k * SR / n for k in range(kmax)]
    # tuning: peak deviations (cents) from the A440 grid, magnitude weighted
    hist = [0.0] * 100
    for m in mags[::4]:
        for k in range(int(100 * n / SR), kmax - 1):
            if m[k] > m[k - 1] and m[k] >= m[k + 1] and m[k] > 1e-3:
                a, b, c = m[k - 1], m[k], m[k + 1]
                den = a - 2 * b + c
                d = 0.5 * (a - c) / den if den else 0.0
                f = (k + d) * SR / n
                midi = 69 + 12 * math.log2(f / 440.0)
                cents = (midi - round(midi)) * 100  # -50..50
                hist[int(cents + 50) % 100] += b
    # circular smoothing, pick peak
    sm = [sum(hist[(i + j) % 100] for j in range(-3, 4)) for i in range(100)]
    tune = sm.index(max(sm)) - 50
    # bin -> pitch-class weights
    maps, bmaps = [], []
    for k in range(kmax):
        f = freqs[k]
        if f < fmin or f > fmax:
            maps.append(None)
            bmaps.append(None)
            continue
        midi = 69 + 12 * math.log2(f / 440.0) - tune / 100.0
        r = round(midi)
        d = abs(midi - r)
        w = max(0.0, 1.0 - d / 0.5) ** 2
        maps.append((r % 12, w))
        bmaps.append((r % 12, w) if f <= 200.0 else None)
    ch, bs = [], []
    for m in mags:
        c = [0.0] * 12
        b = [0.0] * 12
        for k in range(kmax):
            mp = maps[k]
            if mp is None:
                continue
            v = math.sqrt(m[k]) * mp[1]
            c[mp[0]] += v
            if bmaps[k] is not None:
                b[mp[0]] += v
        ch.append([round(v, 4) for v in c])
        bs.append([round(v, 4) for v in b])
    return hop, ch, bs, tune


def norm_onset(o, fps):
    w = int(fps)  # 1 s local mean
    n = len(o)
    pre = [0.0]
    for v in o:
        pre.append(pre[-1] + v)
    out = []
    for i in range(n):
        a, b = max(0, i - w // 2), min(n, i + w // 2 + 1)
        out.append(max(0.0, o[i] - (pre[b] - pre[a]) / (b - a)))
    sd = math.sqrt(sum(v * v for v in out) / n) or 1.0
    return [v / sd for v in out]


def autocorr(o, fps, bpm_lo=30, bpm_hi=320):
    n = len(o)
    lo, hi = int(fps * 60 / bpm_hi), int(fps * 60 / bpm_lo) + 1
    ac = {}
    for lag in range(lo, hi + 1):
        ac[lag] = sum(o[i] * o[i + lag] for i in range(0, n - lag)) / (n - lag)
    return ac


def ac_peaks(ac, fps):
    lags = sorted(ac)
    peaks = []
    for i in range(1, len(lags) - 1):
        l = lags[i]
        if ac[l] > ac[lags[i - 1]] and ac[l] >= ac[lags[i + 1]]:
            # parabolic interpolation
            a, b, c = ac[lags[i - 1]], ac[l], ac[lags[i + 1]]
            den = a - 2 * b + c
            d = 0.5 * (a - c) / den if den else 0.0
            peaks.append((b, 60.0 * fps / (l + d)))
    peaks.sort(reverse=True)
    return peaks


def best_period_near(ac, fps, bpm, tol=0.18):
    """Strongest AC peak (bpm) within bpm*(1-tol)..bpm*(1+tol)."""
    best = None
    for strength, b in ac_peaks(ac, fps):
        if bpm * (1 - tol) <= b <= bpm * (1 + tol):
            if best is None or strength > best[0]:
                best = (strength, b)
    return best


def track_beats(o, fps, bpm, tight=100.0):
    period = 60.0 * fps / bpm
    n = len(o)
    # local score: onset smoothed by a gaussian of width period/32
    sw = max(1, int(period / 32))
    win = [math.exp(-0.5 * (i / sw) ** 2) for i in range(-3 * sw, 3 * sw + 1)]
    loc = []
    for i in range(n):
        s = 0.0
        for j, w in enumerate(win):
            k = i + j - 3 * sw
            if 0 <= k < n:
                s += w * o[k]
        loc.append(s)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    txw = {d: -tight * (math.log(d / period)) ** 2 for d in range(max(1, lo), hi + 1)}
    cum = [0.0] * n
    back = [-1] * n
    for i in range(n):
        best, bi = 0.0, -1
        for d, w in txw.items():
            j = i - d
            if j < 0:
                break
            v = cum[j] + w
            if bi < 0 or v > best:
                best, bi = v, j
        cum[i] = loc[i] + (best if bi >= 0 else 0.0)
        back[i] = bi
    # end: the last local max of cum in the final period with high score
    tail = range(max(0, n - int(period * 2)), n)
    med = sorted(cum)[n // 2]
    end = max(tail, key=lambda i: cum[i])
    beats = [end]
    while back[beats[-1]] >= 0:
        beats.append(back[beats[-1]])
    beats.reverse()
    # trim weak leading beats (silence)
    return [b / fps for b in beats]


def sounding_pcs(proj, song, sym, transpose):
    cid = song['chords'][sym]
    c = proj.chords[cid]
    pcs = []
    for st in c['sounding']:
        if st:
            pcs.append((st['pc'] + transpose) % 12)
    bass = pcs[0] if pcs else None
    return sorted(set(pcs)), bass


def chart_ticks(song):
    """Expand the form into eighth-note ticks: list of (bar index, tick-in-bar, symbol)."""
    play = song['play']
    out = []
    for bi, b in enumerate(play['bars']):
        m = play['meters'][b['m']]
        nt = int(round(m['q'] * 2))
        evs = b['c']
        for t in range(nt):
            f = t / nt
            sym = None
            for e in evs:
                if e[0] <= f + 1e-6:
                    sym = e[1]
            out.append((bi, t, sym))
    return out


def song_transpose(song):
    return (song.get('capo') or 0) - (song.get('detune') or 0)


def grid_chroma(feat, grid):
    """Average chroma + bass chroma over each grid interval [g_i, g_i+1)."""
    fps = feat['sr'] / feat['chroma_hop']
    ch, bs = feat['chroma'], feat['bass']
    out, outb, energy = [], [], []
    for i in range(len(grid) - 1):
        a, b = int(grid[i] * fps), max(int(grid[i + 1] * fps), int(grid[i] * fps) + 1)
        a, b = min(a, len(ch) - 1), min(b, len(ch))
        c = [0.0] * 12
        cb = [0.0] * 12
        for k in range(a, max(b, a + 1)):
            for p in range(12):
                c[p] += ch[k][p]
                cb[p] += bs[k][p]
        energy.append(sum(c) / max(1, b - a))
        out.append(c)
        outb.append(cb)
    return out, outb, energy


def cos(a, b):
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def prep(v):
    # log compression + remove floor
    m = max(v) or 1.0
    w = [math.log(1 + 20 * x / m) for x in v]
    mn = min(w)
    return [x - mn for x in w]


def template(pcs, bass):
    t = [0.0] * 12
    for p in pcs:
        t[p] = 1.0
    return t


def btemplate(bass):
    t = [0.0] * 12
    if bass is not None:
        t[bass] = 1.0
    return t


INF = float('inf')


def build_graph(song, flex):
    """Nodes for every tick of every pass, with pass ranges. flex: {occ index: (lo, hi)}."""
    play = song['play']
    ticks = chart_ticks(song)
    occs = play['occs']
    nodes = []  # (occ, pass, tick-in-pass, symbol, chart bar index of pass 0, tick-in-bar)
    pred = []
    start_of = {}
    ends_of = {}
    tick_by_bar = {}
    for k, o in enumerate(occs):
        bars0 = list(range(o['first'], o['first'] + o['per']))
        pt = [t for t in ticks if t[0] in set(bars0)]
        lo, hi = flex.get(k, (o['passes'], o['passes']))
        start_of[k] = []
        ends_of[k] = []
        for q in range(hi):
            for j, (bi, tb, sym) in enumerate(pt):
                idx = len(nodes)
                nodes.append((k, q, j, sym, bi, tb))
                pred.append([])
                if j == 0:
                    start_of[k].append((q, idx))
                else:
                    pred[idx].append(idx - 1)
            if q + 1 >= lo:
                ends_of[k].append(len(nodes) - 1)
        # pass q>0 start <- end of pass q-1
        for q, idx in start_of[k]:
            if q > 0:
                pred[idx].append(idx - 1)
        for q in range(hi):
            pass
    # occurrence starts: pass 0 of occ k <- ends of k-1 (and through optional occurrences)
    K = len(occs)
    entry = {0: [-1]}  # -1 = PRE
    for k in range(K):
        lo = flex.get(k, (occs[k]['passes'],))[0]
        src = list(entry[k])
        s0 = start_of[k][0][1]
        for p in src:
            if p >= 0:
                pred[s0].append(p)
        nxt = list(ends_of[k])
        if lo == 0:
            nxt += src
        entry[k + 1] = nxt
    starts_from_pre = [start_of[k][0][1] for k in range(K) if -1 in entry[k]]
    finals = [p for p in entry[K] if p >= 0]
    return nodes, pred, starts_from_pre, finals


def align(song, grid_feats, transpose, flex, stay_pen=0.5, skip_pen=0.5, c0_bias=0.0, bass_w=0.2):
    ch, bs, energy = grid_feats
    G = len(ch)
    nodes, pred, starts, finals = build_graph(song, flex)
    syms = sorted({n[3] for n in nodes if n[3]})
    tmpl = {}
    for sy in syms:
        pcs, bass = sounding_pcs(PROJ, song, sy, transpose)
        tmpl[sy] = (template(pcs, bass), btemplate(bass))
    emax = sorted(energy)[int(len(energy) * 0.95)] or 1.0
    sims = []  # per g: {sym: sim}
    c0 = []
    for g in range(G):
        silent = energy[g] < 0.03 * emax
        pc, pb = prep(ch[g]), prep(bs[g])
        d = {}
        for sy in syms:
            d[sy] = -1.0 if silent else (1 - bass_w) * cos(pc, tmpl[sy][0]) + bass_w * cos(pb, tmpl[sy][1])
        sims.append(d)
    allc = [1 - sum(d.values()) / len(d) for d in sims if max(d.values()) > -1]
    base_c0 = sum(allc) / len(allc) + c0_bias
    c0 = [base_c0] * G
    N = len(nodes)
    nsym = [n[3] for n in nodes]
    pred2 = []
    for i in range(N):
        s = set()
        for p in pred[i]:
            s.update(pred[p])
        pred2.append(sorted(s))
    is_start = [False] * N
    for s in starts:
        is_start[s] = True
    D = [INF] * N
    back = []
    PRE = 0.0
    POST = INF
    post_back = []
    for g in range(G):
        cg = sims[g]
        Dn = [INF] * N
        bk = [-2] * N
        for i in range(N):
            sy = nsym[i]
            cost = (1 - cg[sy]) if sy else c0[g]
            best, bi = INF, -2
            if g == 0:
                if is_start[i]:
                    best, bi = 0.0, -1
            else:
                if is_start[i] and PRE < best:
                    best, bi = PRE, -1
                for p in pred[i]:
                    v = D[p]
                    if v < best:
                        best, bi = v, p
                v = D[i] + stay_pen
                if v < best:
                    best, bi = v, i
                for p in pred2[i]:
                    v = D[p] + skip_pen
                    if v < best:
                        best, bi = v, p
            if bi != -2:
                Dn[i] = best + cost
                bk[i] = bi
        # POST at g: from POST(g-1) or a final node at g-1
        pb_ = -2
        if g > 0:
            cand, src = POST, -3
            for f in finals:
                if D[f] < cand:
                    cand, src = D[f], f
            POST = cand + c0[g]
            pb_ = src
        post_back.append(pb_)
        PRE = PRE + c0[g]
        back.append(bk)
        D = Dn
    # end
    best, end = POST, ('post', G - 1)
    for f in finals:
        if D[f] < best:
            best, end = D[f], ('node', f)
    # backtrace
    path = [None] * G  # node index per g, or -1 pre / -3 post
    g = G - 1
    state = end
    while g >= 0:
        if state[0] == 'post':
            path[g] = -3
            src = post_back[g]
            g -= 1
            if src == -3:
                state = ('post', g)
            else:
                state = ('node', src)
        elif state[0] == 'node':
            i = state[1]
            path[g] = i
            b = back[g][i]
            g -= 1
            if b == -1:
                state = ('pre',)
            else:
                state = ('node', b)
        else:
            path[g] = -1
            g -= 1
    return {'cost': best, 'G': G, 'path': path, 'nodes': nodes, 'sims': sims, 'syms': syms, 'c0': base_c0}


def odd_meter(song):
    return any(m['sig'] not in (song['play']['time'],) and m['sig'].endswith('/8') for m in song['play']['meters'].values())


def key_shift(song, feat, transpose):
    ticks = chart_ticks(song)
    tot = [0.0] * 12
    for (_, _, sym) in ticks:
        if sym:
            pcs, _ = sounding_pcs(PROJ, song, sym, transpose)
            for p in pcs:
                tot[p] += 1
    avg = [0.0] * 12
    for c in feat['chroma']:
        m = max(c) or 1
        for p in range(12):
            avg[p] += c[p] / m
    res = {}
    for sh in range(-6, 6):
        rot = [tot[(p - sh) % 12] for p in range(12)]
        res[sh] = cos(avg, rot)
    return res


def make_grid(beats, sub, dur):
    g = []
    for i in range(len(beats) - 1):
        a, b = beats[i], beats[i + 1]
        for k in range(sub):
            g.append(a + (b - a) * k / sub)
    g.append(beats[-1])
    return g


def summarize(song, res, grid):
    play = song['play']
    nodes, path, sims, syms = res['nodes'], res['path'], res['sims'], res['syms']
    occs = play['occs']
    # passes used per occurrence, tick->g
    first_g = {}
    passes = {}
    stays = skips = 0
    prev = None
    for g, i in enumerate(path):
        if i is None or i < 0:
            prev = i
            continue
        k, q, j, sym, bi, tb = nodes[i]
        passes[k] = max(passes.get(k, 0), q + 1)
        if i not in first_g:
            first_g[i] = g
        if prev is not None and prev >= 0:
            if prev == i:
                stays += 1
            elif nodes[prev][2] + 2 == j and nodes[prev][0] == k and nodes[prev][1] == q:
                skips += 1
        prev = i
    # matched stats per occurrence
    per = {}
    for g, i in enumerate(path):
        if i is None or i < 0:
            continue
        k, q, j, sym, bi, tb = nodes[i]
        if not sym:
            continue
        d = sims[g]
        top = max(d.values())
        hit = d[sym] >= top - 0.02
        others = [v for s, v in d.items() if s != sym]
        margin = d[sym] - (sum(others) / len(others) if others else 0)
        e = per.setdefault(k, [0, 0, 0.0, 0.0])
        e[0] += 1
        e[1] += hit
        e[2] += d[sym]
        e[3] += margin
    # bar times in the *new* form numbering: walk occurrences with passes used
    bar_times = []
    for k, o in enumerate(occs):
        n_used = passes.get(k, 0)
        for q in range(n_used):
            for b in range(o['per']):
                # the node with (k, q, first tick of bar b)
                bt = None
                for i, gg in first_g.items():
                    nk, nq, nj, _, nbi, ntb = nodes[i]
                    if nk == k and nq == q and nbi == o['first'] + b and ntb == 0:
                        bt = grid[gg]
                        break
                bar_times.append((k, q, b, bt))
    pre = sum(1 for i in path if i == -1)
    post = sum(1 for i in path if i == -3)
    return {'passes': passes, 'stays': stays, 'skips': skips, 'per_occ': per, 'bar_times': bar_times,
            'pre_s': grid[pre] if pre < len(grid) else None, 'post_from_s': grid[len(path) - post] if post else None}


def anchors_from(song, h):
    """[bar, seconds] for every bar start the alignment visited, numbered through the (revised) form, + the end."""
    res, grid = h['_res'], h['_grid']
    nodes, path = res['nodes'], res['path']
    occs = song['play']['occs']
    first = {}
    last_g = None
    for g, i in enumerate(path):
        if i is None or i < 0:
            continue
        k, q, j, sym, bi, tb = nodes[i]
        key = (k, q, bi - occs[k]['first'])
        if key not in first:
            first[key] = (g, tb)
        last_g = g
    passes = h['passes']
    out = []
    n = 0
    for k, o in enumerate(occs):
        for q in range(passes.get(k, 0)):
            for b in range(o['per']):
                n += 1
                v = first.get((k, q, b))
                if v and v[1] == 0:
                    out.append([n, round(grid[v[0]], 2)])
    if last_g is not None and last_g + 1 < len(grid):
        out.append([n + 1, round(grid[last_g + 1], 2)])
    # strictly rising
    clean = []
    for a in out:
        if not clean or (a[0] > clean[-1][0] and a[1] > clean[-1][1] + 0.05):
            clean.append(a)
    return clean, n


# ------------------------------------------------------------------ driver

def features(path, cache=None, sid=None):
    if cache and sid and os.path.exists(os.path.join(cache, sid + '.json')):
        return json.load(open(os.path.join(cache, sid + '.json')))
    tmp = tempfile.mkdtemp(prefix='gp-timing-')
    try:
        wav = os.path.join(tmp, 'mono.wav')
        subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@%d' % SR, '-c', '1', path, wav], check=True)
        x = read_wav(wav)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    oh, on = onset_env(x)
    chh, ch, bs, tune = chroma(x)
    f = {'sr': SR, 'onset_hop': oh, 'onset': [round(v, 4) for v in on], 'chroma_hop': chh, 'chroma': ch, 'bass': bs,
         'tuning_cents': tune, 'dur': len(x) / SR}
    if cache and sid:
        os.makedirs(cache, exist_ok=True)
        json.dump(f, open(os.path.join(cache, sid + '.json'), 'w'))
    return f


def free_repeats(song):
    return {k: (1, o['passes'] + 3) for k, o in enumerate(song['play']['occs']) if o['passes'] > 1 or not o['section']}


def analyse(song, feat, tempo=None, eighths=None, bass_w=0.5, transpose=None, flex=None):
    fps = feat['sr'] / feat['onset_hop']
    o = norm_onset(feat['onset'], fps)
    ac = autocorr(o, fps)
    tq = (tempo or song['play']['tempo']) * song['play']['qpb']  # quarter notes per minute
    base = song_transpose(song)
    ks = key_shift(song, feat, base)
    sh = transpose if transpose is not None else max((-1, 0, 1), key=lambda s: ks[s])
    odd = odd_meter(song) if eighths is None else eighths
    r = 2 * tq if odd else tq
    while not odd and r < 65:
        r *= 2
    while not odd and r > 190:
        r /= 2
    sub = int(round(2 * tq / r))
    pk = best_period_near(ac, fps, r)
    beats = track_beats(o, fps, pk[1] if pk else r)
    grid = make_grid(beats, sub, feat['dur'])
    res = align(song, grid_chroma(feat, grid), base + sh, flex or {}, bass_w=bass_w)
    h = summarize(song, res, grid)
    h.update({'_res': res, '_grid': grid, 'sub': sub, 'shift': sh, 'track_bpm': pk[1] if pk else r,
              'cost_per_g': res['cost'] / res['G']})
    return h


def phase_test(h):
    res = h['_res']
    nodes, path, sims = res['nodes'], res['path'], res['sims']
    seq = [(g, nodes[i][3]) for g, i in enumerate(path) if i is not None and i >= 0]
    out = {}
    for sh in (-16, -8, 0, 8, 16):
        hit = n = 0
        for idx, (g, _) in enumerate(seq):
            j = idx + sh
            if 0 <= j < len(seq) and seq[j][1]:
                d = sims[g]
                n += 1
                hit += d[seq[j][1]] >= max(d.values()) - 0.02
        out[sh] = hit / n if n else 0.0
    return out


def main():
    global PROJ
    ap = argparse.ArgumentParser(description='Measure a timing map for a song from a recording (see the module docstring).')
    ap.add_argument('song'); ap.add_argument('audio')
    ap.add_argument('--free-repeats', action='store_true'); ap.add_argument('--tempo', type=float)
    ap.add_argument('--eighths', action='store_true', default=None); ap.add_argument('--bass', type=float, default=0.5)
    ap.add_argument('--transpose', type=int); ap.add_argument('--recording', default='')
    ap.add_argument('--cache')
    a = ap.parse_args()
    from engine import model
    PROJ = model.Project(ROOT)
    if a.song not in PROJ.songs:
        sys.exit('no song with id %r (or it does not validate: run python3 build.py check)' % a.song)
    song = PROJ.songs[a.song]
    if shutil.which('afconvert') is None and not (a.cache and os.path.exists(os.path.join(a.cache, a.song + '.json'))):
        sys.exit('afconvert not found: this tool decodes audio with macOS\'s built-in afconvert')
    feat = features(a.audio, a.cache, a.song)
    flex = free_repeats(song) if a.free_repeats else {}
    h = analyse(song, feat, a.tempo, a.eighths, a.bass, a.transpose, flex)
    occs = song['play']['occs']
    if a.free_repeats:
        changed = {occs[k]['label']: (occs[k]['passes'], h['passes'].get(k, 0)) for k in flex if h['passes'].get(k, 0) != occs[k]['passes']}
        print('repeat counts the record suggests (charted -> measured): %s' % (changed or 'as charted'))
        print('put them in the form, then run again without --free-repeats for the map')
        if changed:
            return
    anchors, n = anchors_from(song, h)
    ints = [b - a for a, b in zip(h['_grid'], h['_grid'][1:])]
    q = sum(song['play']['meters'][b['m']]['q'] for b in song['play']['bars'][anchors[0][0] - 1:anchors[-1][0] - 1])
    tempo = q / song['play']['qpb'] / (anchors[-1][1] - anchors[0][1]) * 60
    tot = sum(v[0] for v in h['per_occ'].values())
    hit = sum(v[1] for v in h['per_occ'].values()) / max(1, tot)
    ph = phase_test(h)
    bar_margin = ph[0] - max(ph[-8], ph[8], ph[-16], ph[16])
    warps = (h['stays'] + h['skips']) / max(1, n)
    grade = ('good' if hit >= 0.6 and bar_margin >= 0.25 and warps < 0.15 else
             'usable' if hit >= 0.45 and bar_margin >= 0.1 and warps < 0.4 else 'poor')
    print('%s: %.1f s, tuning %+d cents, key shift %+d, tempo %.1f, %d bars from %.2f s to %.2f s'
          % (a.song, feat['dur'], feat['tuning_cents'], h['shift'], tempo, n, anchors[0][1], anchors[-1][1]))
    print('chord match %.2f; inserted beats %d, skipped %d; one-bar phase test: %.2f in phase vs %.2f shifted -> %s'
          % (hit, h['stays'], h['skips'], ph[0], max(ph[-8], ph[8]), grade.upper()))
    for k, o in enumerate(occs):
        e = h['per_occ'].get(k)
        print('  %-30s %s' % (o['label'], ('%.2f' % (e[1] / e[0])) if e else '-'))
    tm = {'recording': a.recording, 'tempo': round(tempo, 1), 'anchors': anchors}
    print('\n"timing": ' + json.dumps(tm, ensure_ascii=False))
    if grade == 'poor':
        print('\n(grade poor: do not commit this map; fix the form, try --tempo/--eighths/--bass, or tap it in the player)')


if __name__ == '__main__':
    main()
