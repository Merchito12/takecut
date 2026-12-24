---
name: takecut
description: Edit raw talking-head recordings into a clean video with takecut - choose the good takes, drop false starts and repetitions, tighten pauses and export synced subtitles. Use when the user has raw footage of someone speaking (with or without a script) and asks to edit, trim, clean up or assemble it.
---

# Edit raw footage with takecut

Needs `takecut`, `ffmpeg` and `whisper-cli` on PATH, plus a ggml model. If one is missing, tell the user which.

## Rules

- Never modify, move or delete the original recordings.
- Never join words from different sentences to change what the person meant. Never alter figures.
- `text` only fixes transcription errors. It must match what is actually said.
- Don't replace an earlier result without asking: use another `--output` instead of `--force`.

## Steps

1. **Inspect** each file with `ffprobe` (duration, size, rotation). Read the script and the user's notes if there
   are any; notes from the user win over your own judgement.
2. **Transcribe** each clip: `takecut transcribe clip.mov -m <model> --dtw <preset> -l <language>`.
3. **Map the takes** with `takecut words clip.json`. Look for repeated sentences, false starts, filler words and
   script lines nobody recorded. By default keep the last complete, fluent take.
4. **Ask only if needed**: when a script line has no recording, or two takes are equally good.
5. **Write `cut.json`** (format below). Copy `start` and `end` from the transcript, mistakes included.
6. **Cut**: `takecut cut cut.json --render`.
7. **Verify**, then fix and repeat:
   - Transcribe `cut-output/video.mp4` and compare it with the intended text. Look for stray syllables, clipped
     words and missing sentences. Fix them with `in` / `out`.
   - Extract some frames with ffmpeg and look at them, especially the framing if the source is vertical.
   - Check that `captions.srt` says what is heard.
8. **Report** the output path, the final duration, what was left out and anything you could not verify.

## cut.json

```json
{
  "fps": 30, "width": 1920, "height": 1080,
  "clips": { "intro": { "media": "intro.mov", "transcript": "intro.json" } },
  "segments": [
    { "id": "hook", "clip": "intro", "start": "first words", "end": "last words" },
    { "id": "fix", "clip": "intro", "start": "first words", "end": "last words",
      "after": 21.5, "gap": 0.3, "text": "Corrected subtitle.", "in": 22.1, "out": 25.4 }
  ]
}
```

- Paths are relative to `cut.json`. Within a clip, the search continues from the previous segment.
- `after`: search from that second (later take, or going back). `gap`: seconds held before the segment.
- `in` / `out`: exact cut points in seconds. Only use them to correct a bad automatic cut.
- Optional top-level fields: `max_pause` (0.4), `keep_pause` (0.24), `tail` (0.5).
