# tools/

Optional offline tools. None of them is run or imported by `build.py`, which stays Python standard library
only. Recordings are commercial: audio, stems and anything that reproduces them stay in the git-ignored
`local/` folder and are never committed, uploaded or sent to a service.

| Tool | Needs | What it does |
|---|---|---|
| `timing_map.py` | stdlib + macOS `afconvert` | Pure-Python beat tracking and chart alignment: prints a `timing` map (AUTHORING.md §5). |
| `analysis/` | the venv below | Neural analysis: stems, beats/downbeats, chords, structure, and proposals checked against the charts. |

## The neural analysis tool set (`tools/analysis/`)

| Script | Output (all under `local/analysis/`) |
|---|---|
| `separate.py [ids]` | `stems/<id>/{drums,bass,other,vocals}.flac` with Demucs `htdemucs` |
| `analyse.py [ids]` | `results/<id>/`: `beats_beatthis.json` (Beat This!, full mix), `beats_madmom.json` (madmom RNN+DBN downbeats), `chords_madmom.json` (madmom CNN+CRF, major/minor), `chords_btc.json` (BTC, 170 chord classes, on bass+other stems), `structure.json` (bar novelty segmentation), `summary.json` (tempo, tempo curve, meter, tracker agreement) |
| `compare.py calibrate` | `calibration.json`: committed timing maps vs the neural downbeats and chords |
| `compare.py propose [ids]` | `results/<id>/bars.json` and `proposals/<id>.auto.{json,txt}`: chords per bar, a free running-order decode against the chart's sections, a fixed-form fit, key-shift test |

Song ids are the file names in `local/audio/` (`<song-id>.mp3`). Model weights are cached in
`local/analysis/cache/` (set by `common.py`).

### Setup (macOS, Apple Silicon; about 2 GB including weights)

Needs Homebrew `python@3.12` and `ffmpeg` (both already present on the development Mac) and the Xcode
command-line tools (for madmom's Cython extensions). Nothing is installed system-wide.

```sh
cd GuitarPractice
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv local/analysis/venv
local/analysis/venv/bin/pip install --upgrade pip
local/analysis/venv/bin/pip install torch==2.15.0 torchaudio==2.11.1 Cython==3.3.2 numpy==2.5.5
local/analysis/venv/bin/pip install --no-build-isolation -r tools/analysis-requirements.txt
git clone https://github.com/jayg996/BTC-ISMIR19 local/analysis/src/BTC-ISMIR19
git -C local/analysis/src/BTC-ISMIR19 checkout 2682317be668032e6e4b269ded36adaa2ad57df0
```

Weights download on first use from the projects' own hosts: Demucs `htdemucs` (Hugging Face,
`adefossez/HTDemucs`), Beat This! `final0` (cloud.cp.jku.at, the authors' server); madmom's and BTC's ship
inside their repositories.

### Run

```sh
V=local/analysis/venv/bin/python
caffeinate -i $V tools/analysis/separate.py            # ~20 s per song on MPS
caffeinate -i $V tools/analysis/analyse.py             # ~1-2 min per song (madmom on CPU is the slow part)
$V tools/analysis/compare.py calibrate
$V tools/analysis/compare.py propose
```

### All-In-One (structure, beats, downbeats) — separate venv

`run_allin1.py` writes `results/<id>/allin1.json` (bpm, beats, downbeats, labelled segments: intro / verse /
chorus / bridge / inst / solo / outro). allin1 needs NATTEN's old neighbourhood-attention ops, which only NATTEN
≤ 0.17.1 has; that must be compiled, and it does not compile against torch 2.15 (torch's headers need C++20), so
it gets its own venv with torch 2.4.1 (pins at the end of `tools/analysis-requirements.txt`):

```sh
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv local/analysis/venv-allin1
A=local/analysis/venv-allin1/bin
$A/pip install torch==2.4.1 torchaudio==2.4.1 numpy==1.26.4 scipy==1.13.1 librosa==0.10.2.post1 \
    cmake==4.5.1 ninja==1.13.2 Cython allin1==1.1.0 demucs==4.1.0
$A/pip install --no-build-isolation "madmom @ git+https://github.com/CPJKU/madmom@27f032e8947204902c675e5e341a3faf5dc86dae"
PATH=$PWD/$A:$PATH $A/pip install --no-build-isolation natten==0.17.1     # compiles CPU kernels, several minutes
caffeinate -i $A/python tools/analysis/run_allin1.py                        # ~3-4 min per song on CPU
```

NATTEN 0.17.1 needs no patches on a CPU-only Mac (0.17.5 compiled too, but lacks the old ops and needed two
import patches; 0.20+ installs from a wheel but has dropped the old ops).

### Proposals

`compare.py propose` writes an automatic first pass; a reviewed `proposals/specs.json` (form, sections, the grid bar
where form bar 1 starts) is turned into `proposals/<id>.json` with a one-anchor-per-bar timing map and per-occurrence
chord agreement by `finalize.py`; `report.py` writes `proposals/SUMMARY.md`. `local/analysis/overrides.json` can fix a
song's grid (`beats_per_bar`, `beat_scale`, `phase`, `bpm`) when the automatic choice is wrong. Records more than 25
cents off concert pitch are pitch-shifted before chord recognition (`analyse.py`).

### What did not install

Chordino (NNLS-chroma) is a Vamp plug-in binary, not a pip package, and was not installed; BTC and madmom are the
two independent chord recognisers instead. MSAF was not tried (allin1 plus `structure.py` cover structure).
