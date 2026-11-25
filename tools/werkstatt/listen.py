"""Listening to a recording: beats and bars, notes, instruments. Slow, so
every result is kept (`<name>.<what>.npz`): beside the recording, or in abgeleitet/
where the recording lies in the roh/ of a sequence.

    python -I listen.py RECORDING...

beats, bars   beat_this (CPJKU, MIT licence), models/beat_this/final0.ckpt
notes         basic-pitch (Spotify, Apache 2.0): start, end, pitch, loudness
instruments   AST trained on AudioSet (MIT, BSD-3), models/ast: how present
              each instrument is, every second
who leads     winds.py, models/winds.npz, every second

None of them knows the score. They guess.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
logging.disable(logging.WARNING)

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))

HERE = Path(__file__).resolve().parent
HOP_S = 1.0
WINDOW_S = 4.0


def kept(recording: Path, what: str, compute):
    folder = recording.parent.with_name("abgeleitet") if recording.parent.name == "roh" else recording.parent
    path = folder / f"{recording.stem}.{what}.npz"
    if path.exists() and path.stat().st_mtime > recording.stat().st_mtime:
        return dict(np.load(path, allow_pickle=False))
    result = compute(recording)
    np.savez_compressed(path, **result)
    return result


def load(recording, rate):
    import librosa
    return librosa.load(recording, sr=rate, mono=True)[0]


_models = {}


def _beats(recording):
    import torch
    from beat_this.inference import Audio2Beats
    if "beats" not in _models:
        _models["beats"] = Audio2Beats(checkpoint_path=str(HERE / "models/beat_this/final0.ckpt"), device="cpu", dbn=False)
    with torch.inference_mode():
        b, d = _models["beats"](load(recording, 22050), 22050)
    return {"beats": np.asarray(b, float), "bars": np.asarray(d, float)}


def _notes(recording):
    from basic_pitch import ICASSP_2022_MODEL_PATH, inference
    if "notes" not in _models:
        _models["notes"] = inference.Model(ICASSP_2022_MODEL_PATH)
    _, _, events = inference.predict(recording, _models["notes"], onset_threshold=.36, frame_threshold=.22, minimum_note_length=58)
    n = np.array(sorted((s, e, p, a) for s, e, p, a, _ in events), float).reshape(-1, 4)
    return {"notes": n}


def _instruments(recording):
    import torch
    from transformers import ASTFeatureExtractor, ASTForAudioClassification
    if "ast" not in _models:
        where = HERE / "models/ast"
        _models["ast"] = (ASTFeatureExtractor.from_pretrained(where), ASTForAudioClassification.from_pretrained(where, use_safetensors=True).eval())
    extract, model = _models["ast"]
    y = load(recording, 16000)
    half, out = int(WINDOW_S * 8000), []
    centres = np.arange(0, len(y) / 16000, HOP_S)
    y = np.pad(y, half)
    for i in range(0, len(centres), 16):
        pieces = [y[int(c * 16000):int(c * 16000) + 2 * half] for c in centres[i:i + 16]]
        pieces = [p if len(p) == 2 * half else np.pad(p, (0, 2 * half - len(p))) for p in pieces]
        # the same loudness for quiet solos
        pieces = [p / max(np.abs(p).max(), 1e-3) * .5 for p in pieces]
        x = extract(pieces, sampling_rate=16000, return_tensors="pt")
        with torch.inference_mode():
            out.append(torch.sigmoid(model(**x).logits).numpy())
    names = [model.config.id2label[i] for i in range(model.config.num_labels)]
    return {"presence": np.concatenate(out).astype(np.float32), "times": centres, "names": np.array(names)}


def _leads(recording):
    import winds
    p, names = winds.lead(load(recording, winds.RATE))
    return {"lead": p, "lead_names": np.array(names)}


def listen(recording: Path) -> dict:
    return {**kept(recording, "takt", _beats), **kept(recording, "noten2", _notes), **kept(recording, "instrumente", _instruments), **kept(recording, "fuehrung", _leads)}


if __name__ == "__main__":
    import time
    for arg in sys.argv[1:]:
        t = time.time()
        r = listen(Path(arg))
        print(f"{Path(arg).name}: {len(r['beats'])} Schläge, {len(r['bars'])} Takte, {len(r['notes'])} Noten, {len(r['times'])} Instrumentproben, {time.time() - t:.0f} s", flush=True)
