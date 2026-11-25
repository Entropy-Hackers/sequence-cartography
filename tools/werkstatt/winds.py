"""Which instrument leads: oboe, cor anglais, bassoon and the others AudioSet
does not know or mixes up.

    python -I winds.py embed MUSICNET_DIR      once, about half an hour
    python -I winds.py train MUSICNET_DIR      models/winds.npz, and how good it is

AST's inner layers (it was trained on AudioSet) hear more than its 527
labels say. A small net on top learns who plays the melody, from

    MusicNet (CC BY 4.0)       chamber music, which instrument plays when;
                               the highest sounding one is taken to lead
    Philharmonia (CC BY-SA)    single notes, made into melodies and laid
                               over the strings and pianos of MusicNet
    VSCO 2 CE (CC0)            the same, only to test: other players, other room

MUSICNET_DIR holds <id>.wav, <id>.csv, phil/*.mp3, vsco/*.wav, and in
streicher/ recordings of strings alone (Vivaldi), so that no wind is heard in
an orchestra of strings.
"""

from __future__ import annotations

import csv
import logging
import os
import re
import sys
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
logging.disable(logging.WARNING)

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
RATE, CHUNK = 16000, 10.24
NAMES = ["Flöte", "Oboe", "Englischhorn", "Klarinette", "Fagott", "Horn", "Trompete, Posaune", "Streicher", "Klavier"]  # cor anglais counts as oboe where it is shown
MUSICNET = {1: 8, 7: 8, 41: 7, 42: 7, 43: 7, 44: 7, 61: 5, 69: 1, 71: 4, 72: 3, 74: 0}
PHIL = {"flute": 0, "oboe": 1, "english-horn": 2, "clarinet": 3, "bassoon": 4, "french-horn": 5, "trumpet": 6, "trombone": 6}
VSCO = {"Woodwinds__Flute": 0, "Woodwinds__Oboe": 1, "Woodwinds__Clarinet": 3, "Woodwinds__Bassoon": 4, "Brass__F_Horn": 5, "Brass__Trumpet": 6, "Brass__Tenor_Trombone": 6}
LAYERS = (6, 9, 12)
_model = {}


def load(path):
    import librosa
    return librosa.load(path, sr=RATE, mono=True)[0]


def embed(y):
    """One vector per second: what AST makes of the second, knowing the
    10 s around it. `y` at 16 kHz."""
    import torch
    from transformers import ASTFeatureExtractor, ASTModel
    if not _model:
        where = HERE / "models/ast"
        _model["x"] = ASTFeatureExtractor.from_pretrained(where)
        _model["m"] = ASTModel.from_pretrained(where, use_safetensors=True).eval()
    n = int(CHUNK * RATE)
    seconds = int(np.ceil(len(y) / RATE))
    out = np.zeros((seconds, 768 * len(LAYERS)), np.float32)
    step = 8  # windows overlap: no second at an edge unless it must be
    starts = list(range(0, max(1, seconds - 2), step))
    for i in range(0, len(starts), 12):
        some = starts[i:i + 12]
        pieces = []
        for s in some:
            p = y[max(0, s - 1) * RATE:][:n]
            p = p / max(np.abs(p).max(), 1e-3) * .5
            pieces.append(np.pad(p, (0, n - len(p))))
        x = _model["x"](pieces, sampling_rate=RATE, return_tensors="pt")
        with torch.inference_mode():
            h = _model["m"](**x, output_hidden_states=True).hidden_states
        h = np.stack([h[l][:, 2:].numpy() for l in LAYERS], 1)  # window, layer, 12 x 101 patches, 768
        h = h.reshape(len(some), len(LAYERS), 12, 101, 768).mean(2)
        for w, s in enumerate(some):
            base = max(0, s - 1)
            for sec in range(s, min(seconds, s + step)):
                a = (sec - base) * 101 / CHUNK
                v = h[w][:, int(a):max(int(a) + 1, int(a + 101 / CHUNK) + 1)]
                if v.shape[1]:
                    out[sec] = v.mean(1).reshape(-1)
    return out


def embed_clips(ys):
    """The same for many clips of CHUNK s: 10 vectors each."""
    import torch
    embed(np.zeros(RATE, np.float32)) if not _model else None
    n = int(CHUNK * RATE)
    x = _model["x"]([y[:n] / max(np.abs(y).max(), 1e-3) * .5 for y in ys], sampling_rate=RATE, return_tensors="pt")
    with torch.inference_mode():
        h = _model["m"](**x, output_hidden_states=True).hidden_states
    h = np.stack([h[l][:, 2:].numpy() for l in LAYERS], 1).reshape(len(ys), len(LAYERS), 12, 101, 768).mean(2)
    k = 101 / CHUNK
    return np.stack([np.stack([h[w][:, int(s * k):int(s * k + k) + 1].mean(1).reshape(-1) for s in range(10)]) for w in range(len(ys))]).astype(np.float16)


def labels(path, seconds):
    """From MusicNet: share of every second an instrument has the highest
    note (its time stamps count samples at 44.1 kHz)."""
    top = np.full((seconds * 20, len(NAMES)), -1.0)
    for r in csv.DictReader(open(path)):
        k = MUSICNET.get(int(r["instrument"]))
        if k is not None:
            a, b = int(int(r["start_time"]) / 44100 * 20), int(int(r["end_time"]) / 44100 * 20) + 1
            top[a:b, k] = np.maximum(top[a:b, k], int(r["note"]))
    best = np.where(top.max(1) > 0, top.argmax(1), -1)
    return np.stack([[np.mean(best[s * 20:s * 20 + 20] == k) for k in range(len(NAMES))] for s in range(seconds)]).astype(np.float32)


def note_of(name):
    m = re.search(r"_([A-G])(#|s|b)?(-?\d)(?:_|\.)", name)
    if not m:
        return None
    return 12 * (int(m[3]) + 1) + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m[1]] + {"#": 1, "s": 1, "b": -1, None: 0}[m[2]]


def samples(folder, table, long=False):
    import librosa
    out = {}
    for p in sorted(folder.iterdir()):
        k = next((v for q, v in table.items() if p.name.startswith(q)), None)
        pitch = note_of(p.name)
        if k is None or (long and "stac" in p.name.lower()):
            continue
        y = load(p)
        y = librosa.effects.trim(y, top_db=35)[0]
        if len(y) > .3 * RATE and np.abs(y).max() > 1e-3:
            if pitch is None:
                f = librosa.yin(y[:RATE], fmin=50, fmax=2000, sr=RATE)
                pitch = int(round(librosa.hz_to_midi(np.median(f))))
            out.setdefault(k, {}).setdefault(pitch, []).append(y / np.abs(y).max())
    return out


def melody(bank, rng, n):
    """A melody of single notes, at random but singable."""
    y, on = np.zeros(n + 4 * RATE, np.float32), np.zeros(n + 4 * RATE, bool)
    pitches = sorted(bank)
    t, i = int(rng.uniform(0, 1.5) * RATE), int(rng.integers(len(pitches)))
    level = rng.uniform(.5, 1)
    while t < n:
        s = bank[pitches[i]][rng.integers(len(bank[pitches[i]]))]
        d = int(rng.choice([.22, .35, .5, .8, 1.2]) * rng.uniform(.85, 1.2) * RATE)
        s = s[:min(len(s), d + int(.08 * RATE))].copy()
        fade = min(len(s) // 2, int(.07 * RATE))
        s[-fade:] *= np.linspace(1, 0, fade)
        y[t:t + len(s)] += s * level
        on[t:t + len(s)] = True
        t += max(int(.1 * RATE), min(d, len(s)))
        if rng.random() < .08:
            t += int(rng.uniform(.5, 3) * RATE)
        level = float(np.clip(level * np.exp(rng.normal(0, .12)), .3, 1))
        i = int(np.clip(i + rng.choice([-4, -2, -1, -1, 1, 1, 2, 4]), 0, len(pitches) - 1))
    return y[:n], on[:n]


def hall(y, rng):
    """A room: an exponentially dying noise, and a tilt of the spectrum."""
    from scipy.signal import fftconvolve, lfilter
    d = rng.uniform(.6, 2.6)
    k = np.arange(int(d * RATE)) / RATE
    ir = rng.normal(size=len(k)) * np.exp(-6.9 * k / d) * .03 * rng.uniform(.3, 1.6)
    ir[0] = 1
    y = fftconvolve(y, ir)[:len(y)]
    c = rng.uniform(-.35, .35)
    return lfilter([1, c], [1], y).astype(np.float32)


def tilt(y, rng):
    """Another microphone: three bands, louder or softer."""
    from scipy.signal import butter, sosfilt
    out = y.copy()
    for lo, hi in ((60, 400), (400, 1800), (1800, 7000)):
        out += sosfilt(butter(2, [lo, hi], "bandpass", fs=RATE, output="sos"), y) * (10 ** (rng.uniform(-5, 5) / 20) - 1)
    return out.astype(np.float32)


def mixtures(bank, grounds, count, seed):
    """(sound, who leads per second): one wind over strings, piano or
    nothing, loud enough to lead or not."""
    rng = np.random.default_rng(seed)
    n = int(CHUNK * RATE)
    winds = sorted(bank)
    for _ in range(count):
        L = np.zeros((10, len(NAMES)), np.float32)
        y = np.zeros(n, np.float32)
        kind = None
        if rng.random() < .9:
            g, kinds = grounds[rng.integers(len(grounds))]
            a = int(rng.integers(0, max(1, len(g) - n)))
            y = g[a:a + n].copy()
            y = np.pad(y, (0, n - len(y)))
            y /= np.sqrt((y ** 2).mean()) + 1e-4
            kind = kinds[0] if len(kinds) == 1 else (8 if rng.random() < .5 else 7)
            if len(kinds) == 1:
                L[:, kind] = 1
        if rng.random() < .85:
            k = int(rng.choice(winds))
            m, on = melody(bank[k], rng, n)
            rms = np.sqrt((m[on] ** 2).mean()) + 1e-4 if on.any() else 1
            db = rng.uniform(-9, 10) if kind is not None else 6
            y = y + hall(m, rng) / rms * 10 ** (db / 20)
            for s in range(10):
                share = on[s * RATE:(s + 1) * RATE].mean()
                if db > -3 and share > .5:
                    L[s] = 0
                    L[s, k] = 1
                elif share > .1:
                    L[s] = 0  # neither one nor the other: no lesson
            if rng.random() < .25:  # a second one, behind
                j = int(rng.choice(winds))
                m2, on2 = melody(bank[j], rng, n)
                y = y + hall(m2, rng) / (np.sqrt((m2[on2] ** 2).mean()) + 1e-4 if on2.any() else 1) * 10 ** ((db - rng.uniform(5, 12)) / 20)
        y = tilt(y, rng)
        yield (hall(y, rng) if rng.random() < .5 else y), L


def split(data):
    """Pieces with winds: every fourth only to test."""
    winds = {p.stem for p in data.glob("[0-9]*.csv") if {int(r["instrument"]) for r in csv.DictReader(open(p))} & {61, 69, 71, 72, 74}}
    have = sorted(p.stem for p in data.glob("[0-9]*.wav"))
    test = set([i for i in have if i in winds][::4]) | set([i for i in have if i not in winds][::6])
    return have, winds, test


def make_embeddings(data):
    import torch
    torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS", 16)))
    have, winds, test = split(data)
    out = data / "embedded"
    out.mkdir(exist_ok=True)
    part, parts = int(os.environ.get("PART", 0)), int(os.environ.get("PARTS", 1))
    for i in have[part::parts]:
        if not (out / f"{i}.npz").exists():
            y = load(data / f"{i}.wav")
            np.savez(out / f"{i}.npz", E=embed(y).astype(np.float16))
            print(i, flush=True)
    strings = sorted((data / "streicher").glob("*.mp3"))  # an orchestra of strings only
    for what, table, ids, more, count in (("phil", PHIL, [i for i in have if i not in test], strings[:2], 3000), ("vsco", VSCO, sorted(test), strings[2:], 600)):
        path = out / f"lead-{what}-{part}.npz"
        if path.exists():
            continue
        bank = samples(data / what, table, long=what == "vsco")
        grounds = [(load(p), [7]) for p in more]
        for i in ids:
            kinds = {MUSICNET[int(r["instrument"])] for r in csv.DictReader(open(data / f"{i}.csv"))}
            if not kinds - {7, 8}:
                grounds.append((load(data / f"{i}.wav")[:240 * RATE], sorted(kinds)))
        grounds = grounds + [g for g in grounds if g[1] == [7]][:3] * 2
        Es, Ls, ys = [], [], []
        for y, L in mixtures(bank, grounds, count // parts, 500 + 100 * part + (what == "vsco")):
            ys.append(y)
            Ls.append(L)
            if len(ys) == 8:
                Es.append(embed_clips(ys))
                ys = []
        if ys:
            Es.append(embed_clips(ys))
        np.savez(path, E=np.concatenate(Es).reshape(-1, Es[0].shape[-1]), L=np.concatenate(Ls))
        print(path.name, {NAMES[k]: sum(len(v) for v in b.values()) for k, b in bank.items()}, len(grounds), flush=True)


def train(data):
    import torch
    have, winds, test = split(data)
    E = {i: np.load(data / "embedded" / f"{i}.npz")["E"] for i in have}
    L = {i: labels(data / f"{i}.csv", len(E[i])) for i in have}
    syn = {w: [np.load(p) for p in sorted((data / "embedded").glob(f"lead-{w}-*.npz"))] for w in ("phil", "vsco")}
    final = len(sys.argv) > 3 and sys.argv[3] == "alles"
    learn = [i for i in have if final or i not in test]
    X = np.concatenate([E[i] for i in learn] + [s["E"] for w in (("phil", "vsco") if final else ("phil",)) for s in syn[w]]).astype(np.float32)
    Y = np.concatenate([L[i] for i in learn] + [s["L"] for w in (("phil", "vsco") if final else ("phil",)) for s in syn[w]])
    clear = Y.max(1) > .7
    X, y = X[clear], Y[clear].argmax(1)
    mean, std = X.mean(0), X.std(0) + 1e-3
    X, y = torch.tensor((X - mean) / std), torch.tensor(y)
    count = torch.bincount(y, minlength=len(NAMES)).float()
    weight = (count.sum() / len(NAMES) / count.clamp(min=50)).clamp(max=6).sqrt()
    nets = []
    for seed in range(4):  # several agree better than one knows
        torch.manual_seed(seed)
        net = torch.nn.Sequential(torch.nn.Dropout(.4), torch.nn.Linear(X.shape[1], 128), torch.nn.GELU(), torch.nn.Dropout(.4), torch.nn.Linear(128, len(NAMES)))
        opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=.1)
        epochs = 10
        for ep in range(epochs):
            net.train()
            for g in opt.param_groups:
                g["lr"] = 1e-3 * (1 - ep / epochs)
            for idx in torch.randperm(len(X)).split(256):
                loss = torch.nn.functional.cross_entropy(net(X[idx] + .05 * torch.randn_like(X[idx])), y[idx], weight=weight, label_smoothing=.05)
                opt.zero_grad()
                loss.backward()
                opt.step()
        nets.append(net.eval())
    def say(e):
        with torch.inference_mode():
            x = torch.tensor((e.astype(np.float32) - mean) / std)
            return np.mean([torch.softmax(n(x), 1).numpy() for n in nets], 0)
    for name, (e, l) in {"MusicNet, nicht gelernte Stücke": (np.concatenate([E[i] for i in sorted(test)]), np.concatenate([L[i] for i in sorted(test)])),
                         "VSCO über Streichern und Klavier": (np.concatenate([s["E"] for s in syn["vsco"]]), np.concatenate([s["L"] for s in syn["vsco"]]))}.items():
        keep = l.max(1) > .7
        g, w = say(e[keep]).argmax(1), l[keep].argmax(1)
        fold = np.array([0, 1, 1, 3, 4, 5, 6, 7, 8])
        g, w = fold[g], fold[w]
        print(f"{name}: richtig {np.mean(g == w):.0%} von {len(w)} s" + (" (davon gelernt)" if final else ""))
        for k in range(len(NAMES)):
            m = w == k
            if m.any():
                print(f"   {NAMES[k]:18} {m.sum():5} s -> " + ", ".join(f"{NAMES[j]} {np.mean(g[m] == j):.0%}" for j in np.argsort(-np.bincount(g[m], minlength=9))[:3] if (g[m] == j).any()))
    np.savez(HERE / "models/winds.npz", mean=mean, std=std, names=np.array(NAMES), **{f"p{i}_{j}": p.detach().numpy() for i, n in enumerate(nets) for j, p in enumerate(n.parameters())})


def lead(y):
    """Who leads, every second, as probabilities (`y` at 16 kHz)."""
    from scipy.special import erf, softmax
    m = np.load(HERE / "models/winds.npz")
    x = (embed(y) - m["mean"]) / m["std"]
    out = []
    for i in range(4):
        h = x @ m[f"p{i}_0"].T + m[f"p{i}_1"]
        h = h * .5 * (1 + erf(h / np.sqrt(2)))
        out.append(softmax(h @ m[f"p{i}_2"].T + m[f"p{i}_3"], 1))
    return np.mean(out, 0).astype(np.float32), [str(n) for n in m["names"]]


if __name__ == "__main__":
    {"embed": make_embeddings, "train": train}[sys.argv[1]](Path(sys.argv[2]))
