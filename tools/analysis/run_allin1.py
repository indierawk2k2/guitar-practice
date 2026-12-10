"""Run All-In-One (allin1) structure/beat analysis on the Demucs stems (offline; see tools/README.md).

    local/analysis/venv-allin1/bin/python tools/analysis/run_allin1.py [song-id ...]

Runs in its own venv (torch 2.4.1 + a locally built NATTEN 0.17.1). Re-uses the stems from separate.py
(converted to WAV under local/analysis/allin1/demix/) and writes local/analysis/results/<id>/allin1.json:
bpm, beats, downbeats, beat positions and labelled segments (intro/verse/chorus/bridge/inst/solo/outro...).
"""
import json, os, sys

from common import ANALYSIS, STEMS, RESULTS, audio_path, all_song_ids

import soundfile as sf
from pathlib import Path


def main():
    import allin1
    ids = sys.argv[1:] or all_song_ids()
    base = Path(ANALYSIS) / 'allin1'
    demix = base / 'demix'
    for sid in ids:
        out = Path(RESULTS) / sid / 'allin1.json'
        if out.exists():
            print(sid, 'done'); continue
        src = Path(audio_path(sid))
        d = demix / 'htdemucs' / src.stem
        d.mkdir(parents=True, exist_ok=True)
        for s in ('bass', 'drums', 'other', 'vocals'):
            w = d / (s + '.wav')
            if not w.exists():
                x, r = sf.read(os.path.join(STEMS, sid, s + '.flac'), dtype='int16')
                sf.write(w, x, r, subtype='PCM_16')
        r = allin1.analyze(src, out_dir=base / 'out', demix_dir=demix, spec_dir=base / 'spec', device='cpu',
                           keep_byproducts=True, multiprocess=False)
        res = {'tool': 'allin1 harmonix-all (8-fold ensemble), CPU', 'bpm': r.bpm,
               'beats': [round(float(t), 3) for t in r.beats], 'downbeats': [round(float(t), 3) for t in r.downbeats],
               'beat_positions': [int(p) for p in r.beat_positions],
               'segments': [{'start': round(float(g.start), 2), 'end': round(float(g.end), 2), 'label': g.label} for g in r.segments]}
        with open(out, 'w') as f:
            json.dump(res, f, indent=1)
        print(sid, 'bpm', r.bpm, ' '.join('%s@%.0f' % (g.label, g.start) for g in r.segments), flush=True)


if __name__ == '__main__':
    main()
