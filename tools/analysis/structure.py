"""Bar-level structure segmentation (own simple method, used because All-In-One would not install; see README).

Bars come from the Beat This! downbeats. Each bar gets a harmonic feature (CQT chroma of the bass + other
stems, 4 beat-slices so chord rhythm counts) and a timbre feature (MFCC + vocal-stem energy of the bar).
A Foote checkerboard novelty on the bar self-similarity matrix gives boundaries; segments are then labelled
A, B, C ... by clustering their harmonic sequences (resampled to a fixed length), so repeated sections share
a letter. Output: bars [[start, end]], novelty per bar, segments [{start_bar, end_bar, start, end, label}].
"""
import os

import numpy as np
import librosa
import soundfile as sf

from common import STEMS, load_json


def _load(sid, names, sr=22050):
    out = None
    for n in names:
        x, r = sf.read(os.path.join(STEMS, sid, n + '.flac'), dtype='float32')
        x = x.mean(1) if x.ndim == 2 else x
        x = librosa.resample(x, orig_sr=r, target_sr=sr)
        out = x if out is None else out[:len(x)] + x[:len(out)]
    return out


def bar_features(sid, downs, sr=22050, hop=512):
    harm = _load(sid, ['bass', 'other'], sr)
    voc = _load(sid, ['vocals'], sr)
    full = harm[:len(voc)] + voc[:len(harm)] + _load(sid, ['drums'], sr)[:min(len(harm), len(voc))]
    ch = librosa.feature.chroma_cqt(y=harm, sr=sr, hop_length=hop)
    mf = librosa.feature.mfcc(y=full, sr=sr, hop_length=hop, n_mfcc=13)
    ve = librosa.feature.rms(y=voc, hop_length=hop)[0]
    fps = sr / hop
    H, T, V = [], [], []
    for a, b in zip(downs, downs[1:]):
        i, j = int(a * fps), max(int(b * fps), int(a * fps) + 4)
        q = np.linspace(i, j, 5).astype(int)
        H.append(np.concatenate([ch[:, q[k]:max(q[k + 1], q[k] + 1)].mean(1) for k in range(4)]))
        T.append(mf[1:, i:j].mean(1))
        V.append(ve[i:j].mean())
    H = np.array(H); T = np.array(T); V = np.array(V)
    H = H / (np.linalg.norm(H, axis=1, keepdims=True) + 1e-9)
    T = (T - T.mean(0)) / (T.std(0) + 1e-9)
    return H, T, V


def novelty(S, w=4):
    n = len(S)
    k = np.ones((2 * w, 2 * w)); k[:w, w:] = -1; k[w:, :w] = -1
    g = np.exp(-0.5 * ((np.arange(2 * w) - w + 0.5) / (w / 2)) ** 2)
    k = k * np.outer(g, g)
    P = np.pad(S, w, mode='edge')
    return np.array([(P[i:i + 2 * w, i:i + 2 * w] * k).sum() for i in range(n)])


def segment(sid, rdir, min_len=4):
    bt = load_json(os.path.join(rdir, 'beats_beatthis.json'))
    downs = bt['downbeats']
    if len(downs) < 8:
        return {'bars': [], 'segments': []}
    H, T, V = bar_features(sid, downs)
    SH = H @ H.T
    Tn = T / (np.linalg.norm(T, axis=1, keepdims=True) + 1e-9)
    ST = Tn @ Tn.T
    S = 0.6 * SH + 0.4 * (ST + 1) / 2
    nov = novelty(S, 4) + 0.5 * novelty(S, 8)
    nov = (nov - nov.min()) / (np.ptp(nov) + 1e-9)
    # peak picking: local max over +-min_len/2 bars and above an adaptive threshold
    bounds = [0]
    thr = np.median(nov) + 0.5 * nov.std()
    for i in range(1, len(nov)):
        lo, hi = max(0, i - min_len // 2), min(len(nov), i + min_len // 2 + 1)
        if nov[i] == nov[lo:hi].max() and nov[i] > thr and i - bounds[-1] >= min_len and len(nov) - i >= 2:
            bounds.append(i)
    bounds.append(len(nov))
    segs = list(zip(bounds, bounds[1:]))
    # label by harmonic-sequence similarity
    L = 16
    def sig(a, b):
        idx = np.linspace(a, b - 1, L).round().astype(int)
        v = H[idx].ravel(); return v / (np.linalg.norm(v) + 1e-9)
    sigs = [sig(a, b) for a, b in segs]
    labels = [None] * len(segs)
    reps = []
    for i, s in enumerate(sigs):
        best, bj = 0, None
        for j, r in enumerate(reps):
            c = float(s @ sigs[r])
            lr = (segs[i][1] - segs[i][0]) / (segs[r][1] - segs[r][0])
            if c > best and 0.5 <= lr <= 2:
                best, bj = c, j
        if bj is not None and best >= 0.8:
            labels[i] = chr(65 + bj)
        else:
            reps.append(i); labels[i] = chr(65 + len(reps) - 1)
    out = []
    for (a, b), lab in zip(segs, labels):
        out.append({'start_bar': a + 1, 'end_bar': b, 'bars': b - a, 'start': downs[a], 'end': downs[b] if b < len(downs) else downs[-1],
                    'label': lab, 'vocal': round(float(V[a:b].mean() / (V.max() + 1e-9)), 2)})
    return {'method': 'Foote novelty on bar SSM (chroma of bass+other, MFCC) + harmonic-sequence clustering; bars from Beat This! downbeats',
            'bars': [[downs[i], downs[i + 1]] for i in range(len(downs) - 1)],
            'novelty': [round(float(x), 3) for x in nov], 'segments': out}
