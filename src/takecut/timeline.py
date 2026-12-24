"""Turn a cut list into a frame-accurate timeline and an edited voice track."""

from __future__ import annotations

import numpy as np

from .media import SAMPLE_RATE
from .transcript import DTW_LAG, align, find_phrase

HOP = 0.005  # seconds between energy measurements


def energy(samples: np.ndarray, window: float = 0.02) -> np.ndarray:
    hop, size = int(HOP * SAMPLE_RATE), int(window * SAMPLE_RATE)
    if len(samples) < size:
        raise ValueError("audio is too short to analyse")
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::hop]
    return 20 * np.log10(np.sqrt((frames**2).mean(axis=1) + 1e-12))


def silence_threshold(levels: np.ndarray) -> float:
    floor, peak = np.percentile(levels, 8), np.percentile(levels, 99)
    return max(floor + 10, peak - 38)


def silent_runs(levels: np.ndarray, start: int, stop: int, threshold: float) -> list[tuple[int, int]]:
    """Half-open index ranges below `threshold` within levels[start:stop]."""
    start = max(0, start)
    quiet = levels[start : max(start, stop)] < threshold
    edges = np.flatnonzero(np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]])))
    return [(int(a) + start, int(b) + start) for a, b in edges.reshape(-1, 2)]


def boundary(levels: np.ndarray, threshold: float, t0: float, t1: float, kind: str) -> float:
    """Best cut point in [t0, t1]: inside the longest silence, else at the energy minimum."""
    a, b = max(0, int(t0 / HOP)), min(len(levels) - 1, int(t1 / HOP))
    if b <= a + 2:
        return (a + b) / 2 * HOP
    runs = [r for r in silent_runs(levels, a, b, threshold) if (r[1] - r[0]) * HOP >= 0.06]
    if runs:
        lo, hi = max(runs, key=lambda r: r[1] - r[0])
        return max(lo, hi - round(0.07 / HOP)) * HOP if kind == "in" else min(hi, lo + round(0.11 / HOP)) * HOP
    return (a + int(np.argmin(levels[a : b + 1]))) * HOP + 0.01


def build(config: dict, audio: dict[str, np.ndarray], words: dict[str, list[dict]]) -> tuple[dict, list, np.ndarray]:
    """Return (timeline, caption words, voice samples)."""
    fps = config["fps"]
    max_pause, keep = config["max_pause"], config["keep_pause"] / 2
    levels = {c: energy(x) for c, x in audio.items()}
    thresholds = {c: silence_threshold(e) for c, e in levels.items()}
    next_word: dict[str, int] = {}
    segments, spoken, chunks = [], [], []
    cursor = 0

    for number, item in enumerate(config["segments"], 1):
        clip, name = item["clip"], item.get("id", str(number))
        x, e, thr, wl = audio[clip], levels[clip], thresholds[clip], words[clip]
        search = next_word.get(clip, 0)
        if "after" in item:  # jump to a later take, or back to an earlier one
            search = next((i for i, w in enumerate(wl) if w["t"] >= item["after"]), len(wl))
        try:
            first = find_phrase(wl, item["start"], search)
            last_start = find_phrase(wl, item["end"], first)
        except ValueError as err:
            raise type(err)(f"segment {name}, clip {clip}: {err}") from None
        last = last_start + len(item["end"].split()) - 1
        next_word[clip] = last + 1

        before = wl[first - 1]["t"] + 0.16 if first else 0.0
        after = wl[last + 1]["t"] - 0.03 if last + 1 < len(wl) else len(x) / SAMPLE_RATE - 0.05
        t_in = item.get("in", boundary(e, thr, before, wl[first]["t"] - 0.03, "in"))
        t_out = item.get("out", boundary(e, thr, wl[last]["t"] + 0.16, after, "out"))
        if t_out <= t_in:
            raise ValueError(f"segment {name}: ends ({t_out:.2f}s) before it starts ({t_in:.2f}s)")

        spans, start = [], t_in
        for lo, hi in silent_runs(e, int((t_in + 0.1) / HOP), int((t_out - 0.1) / HOP), thr):
            if (hi - lo) * HOP > max_pause:
                spans.append((start, lo * HOP + keep))
                start = hi * HOP - keep
        spans.append((start, t_out))

        cursor += round(item.get("gap", 0) * fps)
        seg_from, pieces = cursor, []
        for a, b in spans:
            src, frames = round(a * fps), round(b * fps) - round(a * fps)
            if frames <= 0:
                continue
            s0 = round(src / fps * SAMPLE_RATE)
            chunk = x[s0 : s0 + round(frames / fps * SAMPLE_RATE)].copy()
            fade = min(int(0.010 * SAMPLE_RATE), len(chunk) // 2)
            if fade:  # short fades avoid clicks at the joins
                chunk[:fade] *= np.linspace(0, 1, fade)
                chunk[-fade:] *= np.linspace(1, 0, fade)
            chunks.append((cursor, chunk))
            pieces.append({"srcInFrame": src, "durFrames": frames, "from": cursor})
            cursor += frames
        if not pieces:
            raise ValueError(f"segment {name}: shorter than one frame")

        said = wl[first : last + 1]
        text = item.get("text") or " ".join(w["w"] for w in said)
        segments.append(
            {"id": name, "clip": clip, "text": text, "from": seg_from, "durFrames": cursor - seg_from, "pieces": pieces}
        )
        for w, t in align(text, said):
            spoken.append({"seg": name, "w": w, "t": round(to_timeline(t - DTW_LAG, pieces, fps), 3)})

    total = cursor + round(config["tail"] * fps)
    voice = np.zeros(round(total / fps * SAMPLE_RATE), dtype=np.float32)
    for frame, chunk in chunks:
        s = round(frame / fps * SAMPLE_RATE)
        room = voice[s : s + len(chunk)]
        room += chunk[: len(room)]
    return {"fps": fps, "totalFrames": total, "segments": segments}, spoken, voice


def to_timeline(t: float, pieces: list[dict], fps: int) -> float:
    """Map a time in the source clip to the edited timeline."""
    for p in pieces:
        if t < (p["srcInFrame"] + p["durFrames"]) / fps:
            return p["from"] / fps + max(0.0, t - p["srcInFrame"] / fps)
    return (pieces[-1]["from"] + pieces[-1]["durFrames"]) / fps
