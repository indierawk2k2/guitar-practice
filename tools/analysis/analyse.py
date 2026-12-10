"""Run the neural analysis tools on recordings (offline; see tools/README.md).

    local/analysis/venv/bin/python tools/analysis/analyse.py [--only STAGE,...] [song-id ...]

Needs the stems from separate.py. For each song writes JSON to local/analysis/results/<song-id>/:

  beats_beatthis.json  Beat This! (full mix): beats, downbeats, per-beat and per-downbeat activation (0-1)
  beats_madmom.json    madmom RNN + DBN downbeat tracker (full mix, 3 or 4 beats per bar): beats with position
  chords_madmom.json   madmom deep-chroma CNN + CRF, major/minor vocabulary (full mix)
  chords_btc.json      BTC transformer, large vocabulary (170 classes) on bass + other stems (no vocals, no drums)
  structure.json       bar-level novelty segmentation with repeat labels (own method; see structure.py)
  summary.json         tempo, tempo curve per bar, meter, agreement between the two beat trackers

Never writes outside local/. Not used by build.py.
"""
import argparse, os, sys, time

from common import RESULTS, STEMS, audio_path, all_song_ids, result_dir, save_json, load_json

import numpy as np
import librosa
import soundfile as sf
import torch

BTC_DIR = os.path.join(os.path.dirname(STEMS), 'src', 'BTC-ISMIR19')
DEV = 'mps' if torch.backends.mps.is_available() else 'cpu'


def load_mix(sid, sr=44100):
    y, _ = librosa.load(audio_path(sid), sr=sr, mono=True)
    return y


def load_stems(sid, names, sr=44100):
    out = None
    for n in names:
        x, r = sf.read(os.path.join(STEMS, sid, n + '.flac'), dtype='float32')
        x = x.mean(1) if x.ndim == 2 else x
        if r != sr:
            x = librosa.resample(x, orig_sr=r, target_sr=sr)
        out = x if out is None else out[:len(x)] + x[:len(out)]
    return out


def tuning_cents(sid):
    """Tuning offset of the record (cents from A440 equal temperament), from 90 s of the 'other' stem."""
    x, sr = sf.read(os.path.join(STEMS, sid, 'other.flac'), dtype='float32', frames=44100 * 90, start=44100 * 20)
    x = librosa.resample(x.mean(1) if x.ndim == 2 else x, orig_sr=sr, target_sr=22050)
    return 100 * float(librosa.estimate_tuning(y=x, sr=22050, resolution=0.01))


def retune(y, sr, cents):
    """Records more than 25 cents off concert pitch (tape speed) confuse the chord recognisers: shift them back."""
    if abs(cents) <= 25:
        return y
    return librosa.effects.pitch_shift(y, sr=sr, n_steps=-cents / 100)


# ---------------------------------------------------------------- beats
_BT = None


def beatthis(y, sr):
    global _BT
    from beat_this.inference import Audio2Frames
    from beat_this.model.postprocessor import Postprocessor
    if _BT is None:
        try:
            _BT = Audio2Frames('final0', device=DEV)
        except Exception:
            _BT = Audio2Frames('final0', device='cpu')
    bl, dl = _BT(y, sr)
    beats, downs = Postprocessor('minimal')(bl, dl)
    bp = torch.sigmoid(bl).cpu().numpy()
    dp = torch.sigmoid(dl).cpu().numpy()
    fps = 50
    if ACT_PATH:  # frame activations (50 fps), for the meter-constrained grid in compare.py
        np.savez_compressed(ACT_PATH, beat=bp.astype(np.float32), downbeat=dp.astype(np.float32))

    def act(p, ts):
        return [float(p[max(0, int(round(t * fps)) - 2):int(round(t * fps)) + 3].max()) for t in ts]
    return {'tool': 'beat_this final0, minimal postprocessing, full mix', 'fps': fps,
            'beats': [round(float(t), 3) for t in beats], 'beat_act': [round(a, 3) for a in act(bp, beats)],
            'downbeats': [round(float(t), 3) for t in downs], 'downbeat_act': [round(a, 3) for a in act(dp, downs)]}


def madmom_beats(y, sr):
    from madmom.audio.signal import Signal
    from madmom.features.downbeats import RNNDownBeatProcessor, DBNDownBeatTrackingProcessor
    sig = Signal(y.astype(np.float32), sample_rate=sr, num_channels=1)
    act = RNNDownBeatProcessor()(sig)
    res = DBNDownBeatTrackingProcessor(beats_per_bar=[3, 4], fps=100)(act)
    fps = 100
    out = []
    for t, pos in res:
        i = int(round(t * fps))
        seg = act[max(0, i - 2):i + 3]
        out.append([round(float(t), 3), int(pos), round(float(seg[:, 0].max() + seg[:, 1].max()), 3),
                    round(float(seg[:, 1].max()), 3)])
    return {'tool': 'madmom RNNDownBeatProcessor + DBNDownBeatTrackingProcessor(beats_per_bar=[3,4]), full mix',
            'beats': out, 'columns': ['time', 'position', 'beat_act', 'downbeat_act']}


# ---------------------------------------------------------------- chords
def madmom_chords(y, sr):
    from madmom.audio.signal import Signal
    from madmom.features.chords import CNNChordFeatureProcessor, CRFChordRecognitionProcessor
    sig = Signal(y.astype(np.float32), sample_rate=sr, num_channels=1)
    feats = CNNChordFeatureProcessor()(sig)
    segs = CRFChordRecognitionProcessor()(feats)
    return {'tool': 'madmom CNNChordFeatureProcessor + CRFChordRecognitionProcessor (major/minor), full mix',
            'segments': [[round(float(a), 3), round(float(b), 3), str(c)] for a, b, c in segs]}


_BTC = None


def btc_chords(y22):
    """BTC large-vocabulary chord recognition on a 22.05 kHz mono signal (no vocals)."""
    global _BTC
    sys.path.insert(0, BTC_DIR)
    if not hasattr(np, 'float'):  # the 2019 BTC code uses the removed numpy alias
        np.float = float
    cwd = os.getcwd()
    os.chdir(BTC_DIR)
    try:
        from btc_model import BTC_model
        from utils.hparams import HParams
        from utils.mir_eval_modules import idx2voca_chord
        import yaml
        with open('run_config.yaml') as f:
            config = HParams(**yaml.safe_load(f))
        config.feature['large_voca'] = True
        config.model['num_chords'] = 170
        if _BTC is None:
            ck = torch.load('test/btc_model_large_voca.pt', map_location='cpu', weights_only=False)
            m = BTC_model(config=config.model)
            m.load_state_dict(ck['model'])
            m.eval()
            _BTC = (m, ck['mean'], ck['std'], idx2voca_chord())
    finally:
        os.chdir(cwd)
    m, mean, std, idx2 = _BTC
    sr = 22050
    hop, nb, bpo = config.feature['hop_length'], config.feature['n_bins'], config.feature['bins_per_octave']
    inst = int(sr * config.mp3['inst_len'])
    parts = [librosa.cqt(y22[i:i + inst], sr=sr, n_bins=nb, bins_per_octave=bpo, hop_length=hop)
             for i in range(0, len(y22), inst) if len(y22[i:i + inst]) > hop]
    feat = np.log(np.abs(np.concatenate(parts, axis=1)) + 1e-6).T
    feat = (feat - mean) / std
    T = config.model['timestep']
    unit = config.mp3['inst_len'] / T
    n = feat.shape[0]
    feat = np.pad(feat, ((0, (-n) % T), (0, 0)))
    preds, probs = [], []
    with torch.no_grad():
        x = torch.tensor(feat, dtype=torch.float32).unsqueeze(0)
        for t in range(feat.shape[0] // T):
            h, _ = m.self_attn_layers(x[:, t * T:(t + 1) * T, :])
            logits = m.output_layer.output_projection(h) if hasattr(m.output_layer, 'output_projection') else None
            p, _ = m.output_layer(h)
            preds += p.squeeze(0).tolist()
            if logits is not None:
                probs += torch.softmax(logits.squeeze(0), -1).max(-1).values.tolist()
    preds = preds[:n]
    segs = []
    s = 0
    for i in range(1, n + 1):
        if i == n or preds[i] != preds[s]:
            conf = float(np.mean(probs[s:i])) if probs else None
            segs.append([round(s * unit, 3), round(i * unit, 3), idx2[preds[s]]] + ([round(conf, 3)] if conf is not None else []))
            s = i
    return {'tool': 'BTC-ISMIR19 large vocabulary (170 classes), bass + other stems', 'frame': unit, 'segments': segs}


# ---------------------------------------------------------------- summary
def f_measure(a, b, tol=0.07):
    a, b = np.asarray(a), np.asarray(b)
    if not len(a) or not len(b):
        return 0.0
    used = set()
    hit = 0
    for t in a:
        j = int(np.argmin(np.abs(b - t)))
        if abs(b[j] - t) <= tol and j not in used:
            used.add(j); hit += 1
    p, r = hit / len(a), hit / len(b)
    return 2 * p * r / (p + r) if p + r else 0.0


def summarize(bt, mm):
    beats = np.array(bt['beats'])
    downs = np.array(bt['downbeats'])
    ibi = np.diff(beats)
    tempo = 60 / np.median(ibi) if len(ibi) else None
    # beats per bar from Beat This! downbeats
    bpb = [int(((beats >= a - 0.03) & (beats < b - 0.03)).sum()) for a, b in zip(downs, downs[1:])]
    vals, cnt = np.unique(bpb, return_counts=True) if bpb else ([], [])
    meter = int(vals[np.argmax(cnt)]) if len(vals) else None
    curve = []
    for a, b, k in zip(downs, downs[1:], bpb):
        if k:
            curve.append([round(float(a), 2), round(60 * k / (b - a), 1)])
    mmb = np.array([r[0] for r in mm['beats']])
    mmd = np.array([r[0] for r in mm['beats'] if r[1] == 1])
    mm_meter = int(np.bincount([r[1] for r in mm['beats']]).argmax()) if False else max((r[1] for r in mm['beats']), default=None)
    return {
        'tempo_beatthis': round(float(tempo), 1) if tempo else None,
        'tempo_madmom': round(float(60 / np.median(np.diff(mmb))), 1) if len(mmb) > 2 else None,
        'meter_beatthis': meter, 'meter_beats_per_bar_hist': {int(v): int(c) for v, c in zip(vals, cnt)},
        'meter_madmom': mm_meter,
        'beat_f_agree': round(f_measure(beats, mmb), 3),
        'downbeat_f_agree': round(f_measure(downs, mmd), 3),
        'downbeat_act_median': round(float(np.median(bt['downbeat_act'])), 3) if bt['downbeat_act'] else None,
        'beat_act_median': round(float(np.median(bt['beat_act'])), 3) if bt['beat_act'] else None,
        'first_downbeat': bt['downbeats'][0] if bt['downbeats'] else None,
        'tempo_curve': curve,
    }


ACT_PATH = None
STAGES = ['beatthis', 'madmom', 'mmchords', 'btc', 'structure', 'summary']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('songs', nargs='*')
    ap.add_argument('--only', default=','.join(STAGES))
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    only = a.only.split(',')
    for sid in a.songs or all_song_ids():
        d = result_dir(sid)
        t0 = time.time()
        need = lambda f, st: st in only and (a.force or not os.path.exists(os.path.join(d, f)))
        y = None
        if need('beats_beatthis.json', 'beatthis') or need('beats_madmom.json', 'madmom') or need('chords_madmom.json', 'mmchords'):
            y = load_mix(sid)
        global ACT_PATH
        ACT_PATH = os.path.join(d, 'beatthis_act.npz')
        if need('beats_beatthis.json', 'beatthis') or ('beatthis' in only and not os.path.exists(ACT_PATH)):
            y = load_mix(sid) if y is None else y
            save_json(os.path.join(d, 'beats_beatthis.json'), beatthis(y, 44100))
        if need('beats_madmom.json', 'madmom'):
            save_json(os.path.join(d, 'beats_madmom.json'), madmom_beats(y, 44100))
        cents = tuning_cents(sid)
        if need('chords_madmom.json', 'mmchords'):
            y = load_mix(sid) if y is None else y
            r = madmom_chords(retune(y, 44100, cents), 44100); r['tuning_cents'] = round(cents); r['retuned'] = abs(cents) > 25
            save_json(os.path.join(d, 'chords_madmom.json'), r)
        if need('chords_btc.json', 'btc'):
            y22 = load_stems(sid, ['bass', 'other'], sr=22050)
            r = btc_chords(retune(y22, 22050, cents)); r['tuning_cents'] = round(cents); r['retuned'] = abs(cents) > 25
            save_json(os.path.join(d, 'chords_btc.json'), r)
        if 'summary' in only:
            s = summarize(load_json(os.path.join(d, 'beats_beatthis.json')), load_json(os.path.join(d, 'beats_madmom.json')))
            save_json(os.path.join(d, 'summary.json'), s)
        if need('structure.json', 'structure'):
            import structure
            save_json(os.path.join(d, 'structure.json'), structure.segment(sid, d))
        print('%s: %.0f s' % (sid, time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
