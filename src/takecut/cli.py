"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, captions, media, timeline
from .transcript import read_words

DEFAULTS = {"fps": 30, "max_pause": 0.4, "keep_pause": 0.24, "tail": 0.5, "width": 1920, "height": 1080}


def load_config(path: Path) -> dict:
    config = {**DEFAULTS, **json.loads(path.read_text(encoding="utf-8"))}
    for key in ("clips", "segments"):
        if not config.get(key):
            raise ValueError(f"{path}: '{key}' is missing or empty")
    if not isinstance(config["fps"], int) or config["fps"] < 1:
        raise ValueError(f"{path}: 'fps' must be a positive whole number")
    seen = set()
    for n, item in enumerate(config["segments"], 1):
        missing = {"clip", "start", "end"} - item.keys()
        if missing:
            raise ValueError(f"{path}: segment {n} is missing {', '.join(sorted(missing))}")
        if item["clip"] not in config["clips"]:
            raise ValueError(f"{path}: segment {n} uses unknown clip '{item['clip']}'")
        name = item.get("id", str(n))
        if name in seen:
            raise ValueError(f"{path}: duplicate segment id '{name}'")
        seen.add(name)
    for name, clip in config["clips"].items():
        for key in ("media", "transcript"):
            if key not in clip:
                raise ValueError(f"{path}: clip '{name}' is missing '{key}'")
    return config


def cmd_transcribe(args: argparse.Namespace) -> None:
    out = args.output or args.media.with_suffix(".json")
    if out.exists() and not args.force:
        raise ValueError(f"{out} already exists; use --force to replace it")
    media.transcribe(args.media, out, args.model.expanduser(), args.language, args.dtw)
    print(out)


def cmd_words(args: argparse.Namespace) -> None:
    line, start, prev = [], 0.0, None
    for w in read_words(args.transcript):
        if line and (w["t"] - prev > 1.0 or line[-1][-1] in ".?!…"):
            print(f"{start:8.2f}  {' '.join(line)}")
            line = []
        if not line:
            start = w["t"]
        line.append(w["w"])
        prev = w["t"]
    if line:
        print(f"{start:8.2f}  {' '.join(line)}")


def cmd_cut(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    base = args.config.resolve().parent
    out = args.output or base / "cut-output"
    if (out / "timeline.json").exists() and not args.force:
        raise ValueError(f"{out} already has a cut; use --force or another --output")
    used = {s["clip"] for s in config["segments"]}
    paths = {c: base / Path(config["clips"][c]["media"]).expanduser() for c in used}
    audio = {c: media.load_audio(p) for c, p in paths.items()}
    words = {c: read_words(base / Path(config["clips"][c]["transcript"]).expanduser()) for c in used}

    tl, spoken, voice = timeline.build(config, audio, words)
    cues = captions.build(tl, spoken)

    out.mkdir(parents=True, exist_ok=True)
    media.write_wav(out / "voice.wav", voice)
    for name, data in (("timeline.json", tl), ("captions.json", cues)):
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "captions.srt").write_text(captions.to_srt(cues), encoding="utf-8")

    fps = tl["fps"]
    for s in tl["segments"]:
        src = " ".join(f"{p['srcInFrame'] / fps:.2f}+{p['durFrames'] / fps:.2f}" for p in s["pieces"])
        print(f"{s['id']:>6}  {s['clip']:<10} at {s['from'] / fps:7.2f}s  source {src}")
    print(f"total {tl['totalFrames'] / fps:.2f}s, {len(cues)} subtitles -> {out}")
    if args.render:
        media.render(tl, paths, out / "voice.wav", out / "video.mp4", config["width"], config["height"])
        print(out / "video.mp4")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="takecut", description="Cut raw footage by phrase.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(required=True, metavar="command")

    t = sub.add_parser("transcribe", help="transcribe a clip with whisper.cpp")
    t.add_argument("media", type=Path)
    t.add_argument("-m", "--model", type=Path, required=True, help="path to a ggml model")
    t.add_argument("-l", "--language", default="auto")
    t.add_argument("--dtw", help="alignment preset matching the model, e.g. large.v3.turbo or base")
    t.add_argument("-o", "--output", type=Path)
    t.add_argument("-f", "--force", action="store_true")
    t.set_defaults(run=cmd_transcribe)

    w = sub.add_parser("words", help="print a transcript with times, to choose phrases")
    w.add_argument("transcript", type=Path)
    w.set_defaults(run=cmd_words)

    c = sub.add_parser("cut", help="build the timeline, voice track and subtitles from a cut list")
    c.add_argument("config", type=Path)
    c.add_argument("-o", "--output", type=Path, help="default: cut-output next to the cut list")
    c.add_argument("--render", action="store_true", help="also export video.mp4")
    c.add_argument("-f", "--force", action="store_true")
    c.set_defaults(run=cmd_cut)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        args.run(args)
    except (ValueError, OSError, media.ToolError) as err:
        print(f"takecut: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
