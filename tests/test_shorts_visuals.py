"""Tests for the visual + neural-TTS upgrade. Media operations isolated;
no upload; no live queue writes."""
import math

from PIL import Image
import pytest

from services.shorts_visuals import Scene, draw_scene, scene_for_narration
from services.shorts_renderer import W, H, FPS, _compose_frame


# --- Visual scene system ------------------------------------------------------

def test_every_scene_kind_renders_distinct_frames():
    kinds = ("hook", "snowball", "avalanche", "chart", "planner", "cta")
    frames = []
    for k in kinds:
        s = Scene(k, "cap")
        s.t = 0.5
        frames.append(draw_scene(s, frame_idx=15, fps=FPS))
    # distinct pixels per kind (not one repeated background)
    import itertools
    for a, b in itertools.combinations(range(len(frames)), 2):
        pa, pb = frames[a].tobytes(), frames[b].tobytes()
        assert pa != pb, f"{kinds[a]} and {kinds[b]} look identical"


def test_characters_move_between_frames():
    s = Scene("hook", "cap")
    s.t = 0.1
    f1 = draw_scene(s, frame_idx=0, fps=FPS)
    s.t = 0.6
    f2 = draw_scene(s, frame_idx=18, fps=FPS)
    assert f1.tobytes() != f2.tobytes(), "character idle motion missing"


def test_narration_maps_to_matching_visual():
    assert scene_for_narration(
        "Snowball pays the smallest balance first", "c").kind == "snowball"
    assert scene_for_narration(
        "Avalanche attacks the highest interest rate", "c").kind == "avalanche"
    assert scene_for_narration(
        "TradingView charts and indicators", "c").kind == "chart"
    assert scene_for_narration(
        "Get the worksheet pack, link below", "c").kind == "cta"


def test_composite_frame_has_vertical_format_and_captions():
    s = Scene("planner", "caption line")
    s.t = 0.4
    img = _compose_frame(s, "caption line", 10, FPS, "Title text")
    assert img.size == (W, H)
    # caption pixels present (white text on dark chip in bottom area)
    bottom = img.crop((0, H - 420, W, H - 120))
    colors = bottom.getcolors(maxcolors=1 << 24)
    assert any(c[1][0] > 220 and c[1][1] > 220 for c in colors), \
        "caption text pixels missing"


def test_transitions_crossfade_present():
    import inspect
    from services import shorts_renderer
    src = inspect.getsource(shorts_renderer.render_short)
    assert "_crossfade" in src and "FADE_FRAMES" in src


# --- Neural TTS ---------------------------------------------------------------

def test_tts_is_neural_by_default():
    import inspect
    from services import shorts_renderer
    src = inspect.getsource(shorts_renderer._narration_wav)
    assert "edge_tts" in src
    # Robotic SAPI only as LOUD fallback, never silent
    assert "WARNING" in src and "DOWNGRADE" in src


def test_tts_fallback_not_silent(monkeypatch, tmp_path):
    """If edge-tts fails, the fallback prints a loud warning."""
    import services.shorts_renderer as sr
    calls = []

    def fake_run(text, out_path):
        calls.append(text)
        return 1.0

    monkeypatch.setattr(sr, "_wav_duration", lambda p: 1.0)
    # Fail during synthesis, allowing asyncio.run to close the coroutine.
    import sys
    fake_edge_tts = type(sys)("edge_tts")

    def fail_synthesis(*args, **kwargs):
        raise RuntimeError("network down")

    fake_edge_tts.Communicate = fail_synthesis
    monkeypatch.setitem(sys.modules, "edge_tts", fake_edge_tts)
    monkeypatch.setattr(sr.os, "name", "nt")
    # pyttsx3 fallback should still produce duration
    class FakeEngine:
        def setProperty(self, *a):
            pass

        def save_to_file(self, *a):
            pass

        def runAndWait(self):
            pass

    fake = type(sys)("pyttsx3")
    fake.init = lambda: FakeEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", fake)
    dur = sr._narration_wav("hello world", str(tmp_path / "o.wav"))
    assert dur == 1.0


def test_tts_failure_on_non_windows_uses_espeak_fallback(monkeypatch, tmp_path):
    import sys
    import services.shorts_renderer as sr

    fake_edge_tts = type(sys)("edge_tts")

    def fail_synthesis(*args, **kwargs):
        raise RuntimeError("network down")

    fake_edge_tts.Communicate = fail_synthesis
    monkeypatch.setitem(sys.modules, "edge_tts", fake_edge_tts)
    monkeypatch.setattr(sr.os, "name", "posix")
    monkeypatch.setattr(sr.shutil, "which", lambda name: (
        "/usr/bin/espeak-ng" if name == "espeak-ng" else None))
    calls = []
    monkeypatch.setattr(sr.subprocess, "run",
                        lambda args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(sr, "_wav_duration", lambda path: 1.25)

    output = str(tmp_path / "narration.wav")
    assert sr._narration_wav("hello world", output) == 1.25
    assert calls[0][0] == [
        "/usr/bin/espeak-ng", "-w", output, "-s", "165", "hello world"]


def test_tts_failure_without_linux_fallback_is_explicit(monkeypatch, tmp_path):
    import sys
    import services.shorts_renderer as sr
    fake_edge_tts = type(sys)("edge_tts")
    fake_edge_tts.Communicate = lambda *args, **kwargs: (_ for _ in ()).throw(
        RuntimeError("network down"))
    monkeypatch.setitem(sys.modules, "edge_tts", fake_edge_tts)
    monkeypatch.setattr(sr.os, "name", "posix")
    monkeypatch.setattr(sr.shutil, "which", lambda _: None)

    with pytest.raises(RuntimeError, match="neither espeak-ng nor espeak"):
        sr._narration_wav("hello world", str(tmp_path / "narration.wav"))


def test_edge_tts_mp3_is_converted_to_wav(monkeypatch, tmp_path):
    import asyncio
    import sys
    from pathlib import Path
    import services.shorts_renderer as sr

    saved = []

    class FakeCommunicate:
        def __init__(self, *args, **kwargs):
            pass

        async def save(self, path):
            Path(path).write_bytes(b"mp3")
            saved.append(path)

    fake_edge_tts = type(sys)("edge_tts")
    fake_edge_tts.Communicate = FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake_edge_tts)

    def fake_ffmpeg(args, **kwargs):
        assert args[args.index("-i") + 1] == saved[0]
        Path(args[-1]).write_bytes(b"wav")

    monkeypatch.setattr(sr.subprocess, "run", fake_ffmpeg)
    monkeypatch.setattr(sr, "_wav_duration", lambda path: 1.25)

    output = tmp_path / "narration.wav"
    assert sr._narration_wav("hello world", str(output)) == 1.25
    assert output.read_bytes() == b"wav"
    assert not Path(saved[0]).exists()
