import itertools
import json
import shutil

import numpy as np
import pytest

from takecut import captions, cli, media, timeline
from takecut.transcript import PhraseNotFound, align, find_phrase, read_words

SR = media.SAMPLE_RATE


def speech(spans, length):
    """Tone where somebody 'speaks', near silence elsewhere."""
    t = np.arange(int(length * SR)) / SR
    x = np.random.default_rng(1).normal(0, 1e-4, len(t)).astype(np.float32)
    for a, b in spans:
        x[int(a * SR) : int(b * SR)] += 0.3 * np.sin(2 * np.pi * 220 * t[int(a * SR) : int(b * SR)]).astype(np.float32)
    return x


def words(*pairs):
    return [{"w": w, "t": t + 0.15} for w, t in pairs]


# One false start ("we build"), then the good take with a long pause in the middle.
SPANS = [(1.0, 1.8), (3.0, 3.9), (5.5, 6.4)]
WORDS = words(("We", 1.0), ("build", 1.4), ("We", 3.0), ("build", 3.4), ("good", 5.5), ("software.", 5.9))


def config(**segment):
    return {**cli.DEFAULTS, "segments": [{"clip": "a", "start": "we build", "end": "software", **segment}]}


def build(cfg):
    return timeline.build(cfg, {"a": speech(SPANS, 8)}, {"a": WORDS})


def test_after_selects_the_later_take_and_shortens_the_pause():
    tl, spoken, voice = build(config(after=2.5))
    pieces = tl["segments"][0]["pieces"]
    assert len(pieces) == 2
    assert 2.85 <= pieces[0]["srcInFrame"] / 30 <= 3.0
    # 0.9 s + 0.9 s of speech, a 0.24 s pause and small margins, instead of 3.4 s
    assert 1.95 <= tl["segments"][0]["durFrames"] / 30 <= 2.4
    assert len(voice) == round(tl["totalFrames"] / 30 * SR)
    assert [w["t"] for w in spoken] == sorted(w["t"] for w in spoken)


def test_speech_is_never_clipped():
    tl, _, _ = build(config(after=2.5))
    kept = [(p["srcInFrame"] / 30, (p["srcInFrame"] + p["durFrames"]) / 30) for p in tl["segments"][0]["pieces"]]
    for a, b in SPANS[1:]:
        assert any(lo <= a and b <= hi for lo, hi in kept)


def test_manual_in_and_out_win():
    tl, _, _ = build(config(**{"after": 2.5, "in": 3.2, "out": 6.0}))
    pieces = tl["segments"][0]["pieces"]
    assert pieces[0]["srcInFrame"] == 96
    assert pieces[-1]["srcInFrame"] + pieces[-1]["durFrames"] == 180


def test_gap_and_tail_are_added():
    tl, _, _ = build(config(after=2.5, gap=1))
    seg = tl["segments"][0]
    assert seg["from"] == 30
    assert tl["totalFrames"] == 30 + seg["durFrames"] + 15


def test_missing_phrase_names_the_segment():
    with pytest.raises(PhraseNotFound, match="segment hook, clip a"):
        build(config(id="hook", start="nowhere"))


def test_find_phrase_ignores_case_and_punctuation():
    assert find_phrase(words(("¿Qué", 0), ("Pasa?", 1)), "qué pasa") == 0


def test_align_times_corrected_words():
    got = align("With Harness we win", words(("With", 1.0), ("Hardness", 1.5), ("we", 2.0), ("win", 2.5)))
    assert [w for w, _ in got] == ["With", "Harness", "we", "win"]
    assert got[0][1] < got[1][1] < got[2][1]


def test_read_words_joins_tokens_and_falls_back_without_dtw(tmp_path):
    tokens = [
        {"text": "[_BEG_]", "offsets": {"from": 0}},
        {"text": " Hel", "offsets": {"from": 500}, "t_dtw": 70},
        {"text": "lo", "offsets": {"from": 700}, "t_dtw": 80},
        {"text": " world", "offsets": {"from": 1000}, "t_dtw": -1},
        {"text": ".", "offsets": {"from": 1200}, "t_dtw": -1},
    ]
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"transcription": [{"tokens": tokens}]}))
    assert read_words(f) == [{"w": "Hello", "t": 0.7}, {"w": "world.", "t": pytest.approx(1.15)}]


def test_read_words_splits_words_glued_by_an_ellipsis(tmp_path):
    texts = [" feature", "...", "...", "before", " we"]
    tokens = [{"text": t, "offsets": {"from": 0}, "t_dtw": i * 100} for i, t in enumerate(texts)]
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"transcription": [{"tokens": tokens}]}))
    assert [(w["w"], w["t"]) for w in read_words(f)] == [("feature......", 0), ("before", 3), ("we", 4)]


def test_captions_fit_and_do_not_overlap():
    text = "This sentence is long enough to need several subtitles, because it keeps going well past two short lines."
    said = [{"seg": "1", "w": w, "t": i * 0.3} for i, w in enumerate(text.split())]
    tl = {"fps": 30, "segments": [{"id": "1", "from": 0, "durFrames": 200}]}
    cues = captions.build(tl, said)
    assert " ".join(c["text"].replace("\n", " ") for c in cues) == text
    assert all(len(line) <= 40 for c in cues for line in c["text"].split("\n"))
    assert all(a["end"] <= b["start"] for a, b in itertools.pairwise(cues))


def test_srt_format():
    assert captions.to_srt([{"start": 1.5, "end": 3661.25, "text": "Hi"}]) == "1\n00:00:01,500 --> 01:01:01,250\nHi\n"


def test_config_errors_are_reported(tmp_path, capsys):
    f = tmp_path / "cut.json"
    f.write_text(json.dumps({"clips": {"a": {"media": "a", "transcript": "a"}}, "segments": [{"clip": "b", "start": "x", "end": "y"}]}))
    assert cli.main(["cut", str(f)]) == 1
    assert "unknown clip 'b'" in capsys.readouterr().err


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_render_matches_timeline_and_refuses_to_overwrite(tmp_path, capsys):
    media.write_wav(tmp_path / "a.wav", speech(SPANS, 8))
    media.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=25:d=8", "-i", str(tmp_path / "a.wav")]
        + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(tmp_path / "a.mp4")]
    )
    tokens = [{"text": " " + w["w"], "offsets": {"from": 0}, "t_dtw": round(w["t"] * 100)} for w in WORDS]
    (tmp_path / "a.json").write_text(json.dumps({"transcription": [{"tokens": tokens}]}))
    cfg = {**config(after=2.5, gap=0.5), "width": 160, "height": 90}
    cfg["clips"] = {"a": {"media": "a.mp4", "transcript": "a.json"}}
    (tmp_path / "cut.json").write_text(json.dumps(cfg))

    assert cli.main(["cut", str(tmp_path / "cut.json"), "--render"]) == 0
    out = tmp_path / "cut-output"
    tl = json.loads((out / "timeline.json").read_text())
    probe = ["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames"]
    frames = media.run([*probe, "-of", "csv=p=0", str(out / "video.mp4")])
    assert int(frames.strip().strip(b",")) == tl["totalFrames"]
    assert cli.main(["cut", str(tmp_path / "cut.json")]) == 1
    assert "already has a cut" in capsys.readouterr().err
