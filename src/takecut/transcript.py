"""Read whisper.cpp JSON (`-ojf`) as words and look phrases up in it."""

from __future__ import annotations

import difflib
import itertools
import json
import re
from pathlib import Path

# whisper.cpp DTW marks land a little after the real start of the word.
DTW_LAG = 0.15


class PhraseNotFound(ValueError):
    pass


def norm(word: str) -> str:
    return re.sub(r"[^\w$]", "", word.lower())


def read_words(path: Path) -> list[dict]:
    """Return [{"w": word, "t": seconds}]. Falls back to token offsets without DTW."""
    # whisper.cpp can split a UTF-8 character across tokens, so tolerate bad bytes.
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    words: list[dict] = []
    for segment in data["transcription"]:
        if "tokens" not in segment:
            raise ValueError(f"{path}: no tokens; run whisper-cli with -ojf (--output-json-full)")
        for token in segment["tokens"]:
            text = token["text"]
            if text.startswith("[_"):
                continue
            # After a long pause whisper may write "feature...before" with no space.
            glued = words and norm(text) and words[-1]["w"].endswith(("..", "…"))
            if words and not glued and (not text.startswith(" ") or not norm(text)):
                words[-1]["w"] += text.strip()
            elif text.strip():
                dtw = token.get("t_dtw", -1)
                start = dtw / 100 if dtw >= 0 else token["offsets"]["from"] / 1000 + DTW_LAG
                words.append({"w": text.strip(), "t": start})
    return words


def find_phrase(words: list[dict], phrase: str, start: int = 0) -> int:
    target = [n for n in map(norm, phrase.split()) if n]
    if not target:
        raise ValueError(f"empty phrase: {phrase!r}")
    have = [norm(w["w"]) for w in words]
    for i in range(start, len(have) - len(target) + 1):
        if have[i : i + len(target)] == target:
            return i
    where = f" after {words[start]['t']:.2f}s" if 0 < start < len(words) else ""
    raise PhraseNotFound(f"phrase {phrase!r} not found{where}")


def align(text: str, words: list[dict]) -> list[tuple[str, float]]:
    """Give each word of the corrected `text` a time taken from the spoken `words`."""
    tokens = text.split()
    times: list[float | None] = [None] * len(tokens)
    matcher = difflib.SequenceMatcher(None, [norm(t) for t in tokens], [norm(w["w"]) for w in words], autojunk=False)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            times[block.a + k] = words[block.b + k]["t"]
    known = [(i, t) for i, t in enumerate(times) if t is not None]
    # Spread corrected words evenly between the neighbours that did match.
    anchors = [(-1, words[0]["t"]), *known, (len(tokens), words[-1]["t"] + 0.3)]
    for (i0, t0), (i1, t1) in itertools.pairwise(anchors):
        for i in range(i0 + 1, i1):
            times[i] = t0 + (max(t1, t0) - t0) * (i - i0) / (i1 - i0)
    return list(zip(tokens, times))
