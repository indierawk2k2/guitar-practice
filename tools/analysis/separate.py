"""Separate recordings into stems with Demucs (offline analysis tool; see tools/README.md).

    local/analysis/venv/bin/python tools/analysis/separate.py [song-id ...]

Reads local/audio/<song-id>.<ext>, writes local/analysis/stems/<song-id>/{drums,bass,other,vocals}.flac
(44.1 kHz, 16-bit). Both folders are git-ignored: stems reproduce the recording and must never leave local/.
Not used by build.py.
"""
import os, sys, time

from common import ROOT, AUDIO, STEMS, audio_path, all_song_ids

import numpy as np
import soundfile as sf
import torch
from demucs.pretrained import get_model
from demucs.apply import apply_model
from demucs.audio import AudioFile

MODEL = os.environ.get('DEMUCS_MODEL', 'htdemucs')


def main():
    ids = sys.argv[1:] or all_song_ids()
    dev = 'mps' if torch.backends.mps.is_available() else 'cpu'
    model = get_model(MODEL)
    model.eval()
    for sid in ids:
        out = os.path.join(STEMS, sid)
        if all(os.path.exists(os.path.join(out, s + '.flac')) for s in model.sources):
            print(sid, 'already separated'); continue
        src = audio_path(sid)
        t0 = time.time()
        wav = AudioFile(src).read(streams=0, samplerate=model.samplerate, channels=model.audio_channels)
        ref = wav.mean(0)
        wav = (wav - ref.mean()) / ref.std()
        with torch.no_grad():
            try:
                stems = apply_model(model, wav[None], device=dev, shifts=1, split=True, overlap=0.25, progress=False)[0]
            except Exception as e:  # MPS can lack an op; fall back to CPU
                print(sid, 'MPS failed (%s); using CPU' % e)
                stems = apply_model(model, wav[None], device='cpu', shifts=1, split=True, overlap=0.25, progress=False)[0]
        stems = stems * ref.std() + ref.mean()
        os.makedirs(out, exist_ok=True)
        for name, s in zip(model.sources, stems):
            x = s.cpu().numpy().T
            x = np.clip(x, -1, 1)
            sf.write(os.path.join(out, name + '.flac'), x, model.samplerate, subtype='PCM_16')
        print('%s: %.0f s' % (sid, time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
