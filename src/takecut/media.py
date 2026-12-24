"""Everything that shells out: FFmpeg, ffprobe and whisper.cpp."""

from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000


class ToolError(RuntimeError):
    pass


def run(cmd: list[str]) -> bytes:
    try:
        done = subprocess.run(cmd, check=False, capture_output=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise ToolError(f"'{cmd[0]}' is not installed or not on PATH") from None
    if done.returncode:
        tail = done.stderr.decode(errors="replace").strip()[-800:]
        raise ToolError(f"{cmd[0]} failed:\n{tail}")
    return done.stdout


def load_audio(path: Path) -> np.ndarray:
    """Decode any media file to mono float32 at SAMPLE_RATE."""
    raw = run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype=np.float32)


def write_wav(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def transcribe(media: Path, out: Path, model: Path, language: str, dtw: str | None) -> None:
    """Run whisper.cpp and write the full JSON transcript to `out`."""
    with tempfile.TemporaryDirectory() as tmp:
        wav, base = Path(tmp) / "audio.wav", Path(tmp) / "out"
        run(["ffmpeg", "-v", "error", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
        cmd = ["whisper-cli", "-m", str(model), "-l", language, "-ojf", "-f", str(wav), "-of", str(base)]
        if dtw:
            cmd += ["-nfa", "-dtw", dtw]  # DTW timestamps need flash attention off
        run(cmd)
        out.write_bytes(base.with_suffix(".json").read_bytes())


def render(timeline: dict, media: dict[str, Path], voice: Path, out: Path, width: int, height: int) -> None:
    """Assemble the final MP4. Gaps between segments hold the neighbouring frame."""
    fps = timeline["fps"]
    pieces = [(s["clip"], p) for s in timeline["segments"] for p in s["pieces"]]
    inputs: list[str] = []
    graph: list[str] = []
    for i, (clip, piece) in enumerate(pieces):
        end = pieces[i + 1][1]["from"] if i + 1 < len(pieces) else timeline["totalFrames"]
        lead = piece["from"] if i == 0 else 0
        hold = end - piece["from"] - piece["durFrames"]
        # Seek per piece so long sources are not decoded from the start every time.
        inputs += ["-ss", f"{piece['srcInFrame'] / fps:.6f}", "-i", str(media[clip])]
        graph.append(
            f"[{i}:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,trim=end_frame={piece['durFrames']},setpts=PTS-STARTPTS,"
            f"tpad=start={lead}:start_mode=clone:stop={hold}:stop_mode=clone[v{i}]"
        )
    joined = "".join(f"[v{i}]" for i in range(len(pieces)))
    graph.append(f"{joined}concat=n={len(pieces)}:v=1:a=0[v]")
    run(
        ["ffmpeg", "-y", "-v", "error", *inputs, "-i", str(voice), "-filter_complex", ";".join(graph)]
        + ["-map", "[v]", "-map", f"{len(pieces)}:a", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p"]
        + ["-c:a", "aac", "-b:a", "192k", "-t", f"{timeline['totalFrames'] / fps:.6f}"]
        + ["-movflags", "+faststart", str(out)]
    )
