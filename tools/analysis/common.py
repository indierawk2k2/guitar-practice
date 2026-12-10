"""Shared paths and song-data helpers for the offline analysis tools (tools/analysis/*).

Everything these tools write goes under local/ (git-ignored). Song data is read through the build
engine (read-only), so form expansion, capo, detune and tuning are exactly what the player uses.
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCAL = os.path.join(ROOT, 'local')
AUDIO = os.path.join(LOCAL, 'audio')
ANALYSIS = os.path.join(LOCAL, 'analysis')
STEMS = os.path.join(ANALYSIS, 'stems')
RESULTS = os.path.join(ANALYSIS, 'results')
PROPOSALS = os.path.join(ANALYSIS, 'proposals')

# Model weights (Demucs via Hugging Face, Beat This! via torch.hub) are cached inside local/ too.
os.environ.setdefault('TORCH_HOME', os.path.join(ANALYSIS, 'cache', 'torch'))
os.environ.setdefault('HF_HOME', os.path.join(ANALYSIS, 'cache', 'huggingface'))

EXTS = ('.mp3', '.m4a', '.aac', '.wav', '.aiff', '.aif', '.flac', '.ogg')


def audio_path(sid):
    for e in EXTS:
        p = os.path.join(AUDIO, sid + e)
        if os.path.exists(p):
            return p
    raise SystemExit('no recording for %s in local/audio/' % sid)


def all_song_ids():
    return sorted(os.path.splitext(f)[0] for f in os.listdir(AUDIO) if f.endswith(EXTS))


def result_dir(sid):
    d = os.path.join(RESULTS, sid)
    os.makedirs(d, exist_ok=True)
    return d


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        json.dump(obj, f, indent=1)


def load_json(path):
    with open(path) as f:
        return json.load(f)


_PROJ = None


def project():
    """The build engine's validated project (songs with their expanded 'play' view)."""
    global _PROJ
    if _PROJ is None:
        sys.path.insert(0, ROOT)
        from engine import model
        _PROJ = model.Project(ROOT)
    return _PROJ
