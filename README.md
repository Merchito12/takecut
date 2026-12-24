# takecut

Cut raw talking-head footage **by phrase**. You say which sentences to keep; takecut finds them in a
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) transcript, cuts in the silence around them, tightens
long pauses, and exports the video, the voice track and synced subtitles.

Everything runs locally. Your originals are only read, never changed.

[Leer en español](README.es.md)

> Early release (0.1). The cut list format may still change.

## Why

Silence removers can't tell a good take from a false start, and editing by timestamp is slow. With takecut the
cut list is readable text, so you (or a coding agent) can choose the right take, review it and change it.

## Install

You need Python 3.10+, [FFmpeg](https://ffmpeg.org), and whisper.cpp (`whisper-cli`) with a
[ggml model](https://huggingface.co/ggerganov/whisper.cpp).

```bash
git clone https://github.com/Merchito12/takecut.git
cd takecut
uv tool install .   # or: pipx install .
```

## Use

**1. Transcribe.** `--dtw` gives more precise word times; use the preset that matches your model.

```bash
takecut transcribe intro.mov -m ~/models/ggml-large-v3-turbo.bin --dtw large.v3.turbo -l en
```

**2. Read the transcript** with times, and spot the repeated takes.

```bash
takecut words intro.json
```

**3. Write `cut.json`.** Paths are relative to this file.

```json
{
  "clips": { "intro": { "media": "intro.mov", "transcript": "intro.json" } },
  "segments": [
    { "id": "hook", "clip": "intro", "start": "Most demos", "end": "on Monday" },
    { "id": "fix", "clip": "intro", "start": "Here is", "end": "the fix", "after": 21.5,
      "text": "Here is how we fix it." }
  ]
}
```

**4. Cut.** Add `--render` to export the MP4 too.

```bash
takecut cut cut.json --render
```

The result goes to `cut-output/`: `video.mp4`, `voice.wav`, `captions.srt`, `captions.json` (word timings) and
`timeline.json` (frame-accurate, ready for Remotion or your own renderer).

## Cut list

Each segment runs from the first word of `start` to the last word of `end`. Within a clip, the search continues
from the previous segment.

| Segment field | Meaning |
|---|---|
| `clip`, `start`, `end` | Required. Clip name, opening phrase and closing phrase, as transcribed |
| `after` | Search from this second of the clip. Use it to pick a later take or go back |
| `text` | Corrected subtitle text. Fixes misheard words; it does not change the audio |
| `gap` | Seconds to wait before the segment (default 0). The previous frame is held |
| `in`, `out` | Exact cut points in seconds, when the automatic one leaves a stray syllable |
| `id` | Name used in the output (default: its position) |

| Top-level field | Default | Meaning |
|---|---|---|
| `fps` | 30 | Output frame rate, a whole number |
| `width`, `height` | 1920, 1080 | Output size. Footage is scaled and centre-cropped to fill it |
| `max_pause` | 0.4 | Pauses longer than this are shortened |
| `keep_pause` | 0.24 | How much of a shortened pause to keep |
| `tail` | 0.5 | Seconds to hold after the last segment |

## Use it with Claude Code

`skills/takecut/` is a skill that teaches the agent this workflow, including how to check the result:

```bash
cp -R skills/takecut ~/.claude/skills/
```

## Limits

- Cuts are found by loudness. Loud background music or noise makes them less accurate.
- Subtitles are exported as a file, not burned into the video.
- One speaker track at a time; there is no multicam sync.

## Contributing

Bug reports and pull requests are welcome. Run the checks with:

```bash
uv run ruff check . && uv run pytest
```

Please don't attach footage of other people without their permission.

## License

[MIT](LICENSE)
