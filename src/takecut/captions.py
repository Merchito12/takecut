"""Group timed words into balanced subtitles of at most two lines."""

from __future__ import annotations

import re


def _length(words: list[dict]) -> int:
    return len(" ".join(w["w"] for w in words))


def _sentences(words: list[dict], seg_end: dict[str, float]) -> list[list[dict]]:
    out: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if cur and w["seg"] != cur[-1]["seg"] and w["t"] - seg_end[cur[-1]["seg"]] > 0.4:
            out.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.?!…]$", w["w"]):
            out.append(cur)
            cur = []
    return out + [cur] if cur else out


def _split(sentence: list[dict], max_chars: int) -> list[list[dict]]:
    """Dynamic programming: even chunks, preferring commas and avoiding orphans."""
    n = len(sentence)
    best = [(0.0, 0)] + [(float("inf"), 0)] * n
    for j in range(1, n + 1):
        for i in range(max(0, j - 14), j):
            size = _length(sentence[i:j])
            if size > max_chars and j - i > 1:
                continue
            cost = best[i][0] + (max_chars * 0.8 - size) ** 2 * 0.02 + 30
            if j < n and not re.search(r"[,:;]$", sentence[j - 1]["w"]):
                cost += 25
            if j - i <= 2 and n > 2:
                cost += 400
            if cost < best[j][0]:
                best[j] = (cost, i)
    chunks, j = [], n
    while j:
        i = best[j][1]
        chunks.append(sentence[i:j])
        j = i
    return chunks[::-1]


def _two_lines(words: list[str], max_line: int) -> str:
    text = " ".join(words)
    if len(text) <= max_line or len(words) < 2:
        return text

    def score(k: int) -> float:
        a, b = len(" ".join(words[:k])), len(" ".join(words[k:]))
        return max(a, b) - (4 if re.search(r"[,:;]$", words[k - 1]) else 0)

    k = min(range(1, len(words)), key=score)
    return " ".join(words[:k]) + "\n" + " ".join(words[k:])


def build(timeline: dict, words: list[dict], max_line: int = 40) -> list[dict]:
    fps = timeline["fps"]
    seg_end = {s["id"]: (s["from"] + s["durFrames"]) / fps for s in timeline["segments"]}
    cues = [c for s in _sentences(words, seg_end) for c in _split(s, round(max_line * 1.6))]
    out = []
    for k, cue in enumerate(cues):
        start = cue[0]["t"]
        end = max(seg_end[cue[-1]["seg"]] + 0.35, start + 0.8)
        if k + 1 < len(cues):
            end = min(end, cues[k + 1][0]["t"] - 0.03)
        end = max(end, start + 0.05)
        text = _two_lines([w["w"] for w in cue], max_line)
        out.append({"start": round(start, 3), "end": round(end, 3), "text": text, "words": cue})
    return out


def _stamp(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def to_srt(cues: list[dict]) -> str:
    return "\n".join(f"{i}\n{_stamp(c['start'])} --> {_stamp(c['end'])}\n{c['text']}\n" for i, c in enumerate(cues, 1))
