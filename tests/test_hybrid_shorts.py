"""Hybrid Shorts tests: Blender/Rhubarb presenter plus mocked WAN B-roll."""
import csv
import json
import os
import wave
from unittest.mock import MagicMock

import pytest

from services import hybrid_shorts_pipeline as hybrid
from services.wan_shorts_pipeline import build_storyboard

TV_CID = "b8d56c20-c801-4c97-ac8f-936bb5c36cba"
TV_URL = "https://lovelyn.matchqip.com/campaign-b8d56c20-c801-4c97-ac8f-936bb5c36cba.html"


def _write_wav(path):
    with wave.open(path, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\0\0" * (24000 * 2))


def test_unapproved_campaign_never_generates_video(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "test-token")
    repo = MagicMock()
    repo.is_promotion_approved.return_value = False
    monkeypatch.setattr(
        hybrid, "_require_tools",
        lambda: pytest.fail("tools must not be checked for an unauthorized campaign"))

    status = hybrid.produce_hybrid_short(
        repo, TV_CID, TV_URL, "queue-id", str(tmp_path / "out.mp4"))

    assert status["error"] == "campaign_not_authorized"
    assert status["video"] is None
    repo.is_promotion_approved.assert_called_once_with(TV_CID)


def test_missing_hf_token_fails_before_tts_or_generation(monkeypatch, tmp_path):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    repo = MagicMock()
    repo.is_promotion_approved.return_value = True
    monkeypatch.setattr(
        hybrid, "_narration_wav",
        lambda *args: pytest.fail("TTS must not run without WAN credentials"))

    status = hybrid.produce_hybrid_short(
        repo, TV_CID, TV_URL, "queue-id", str(tmp_path / "out.mp4"))

    assert "HF_TOKEN" in status["error"]
    assert status["retryable"] is True
    assert status["video"] is None


def test_missing_blender_or_rhubarb_fails_before_tts(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "test-token")
    repo = MagicMock()
    repo.is_promotion_approved.return_value = True

    def missing_tools():
        raise RuntimeError("Rhubarb is unavailable")

    monkeypatch.setattr(hybrid, "_require_tools", missing_tools)
    monkeypatch.setattr(
        hybrid, "_narration_wav",
        lambda *args: pytest.fail("TTS must not run without lip-sync tools"))

    status = hybrid.produce_hybrid_short(
        repo, TV_CID, TV_URL, "queue-id", str(tmp_path / "out.mp4"))

    assert status["error"].endswith("Rhubarb is unavailable")
    assert status["retryable"] is True
    assert status["video"] is None


def test_hybrid_production_uses_lipsync_presenter_and_wan_broll(
        monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "test-token")
    repo = MagicMock()
    repo.is_promotion_approved.return_value = True
    monkeypatch.setattr(hybrid, "_require_tools", lambda: ("blender", "rhubarb"))

    presenter_calls = []
    rhubarb_inputs = []
    wan_jobs = []
    assembled = []

    def narration_wav(text, path):
        _write_wav(path)
        return 2.0

    def reference_image(prompt, path):
        with open(path, "wb") as image:
            image.write(b"reference")
        return path

    def generate(job):
        wan_jobs.append(job)
        clip = tmp_path / "wan-broll.mp4"
        clip.write_bytes(b"wan")
        job.result_video_path = str(clip)
        return job

    def assemble_wan(clips, wavs, output):
        with open(output, "wb") as video:
            video.write(b"wan-broll-with-voiceover")
        return output

    def render_presenter(narration_path, cue_path, output, duration, executable):
        presenter_calls.append((narration_path, cue_path, duration, executable))
        with open(cue_path, "w", newline="", encoding="utf-8") as cues:
            writer = csv.writer(cues)
            writer.writerow(["Start", "Mouth"])
            writer.writerow(["0.000", "X"])
        with open(output, "wb") as video:
            video.write(b"blender-presenter-with-lipsync")
        return output

    def assemble_final(segments, output):
        assembled.extend(segments)
        with open(output, "wb") as video:
            video.write(b"hybrid-video")
        return output

    def generate_cues(audio_path, cue_path, executable):
        rhubarb_inputs.append(audio_path)

    monkeypatch.setattr(hybrid, "_narration_wav", narration_wav, raising=False)
    monkeypatch.setattr(hybrid.wan_pipeline, "_reference_image", reference_image)
    monkeypatch.setattr(hybrid, "generate_scene_clip", generate)
    monkeypatch.setattr(hybrid.wan_pipeline, "assemble_final", assemble_wan)
    monkeypatch.setattr(hybrid, "_generate_rhubarb_cues", generate_cues)
    monkeypatch.setattr(hybrid, "_render_presenter", render_presenter)
    monkeypatch.setattr(hybrid, "_assemble_hybrid", assemble_final)

    output = str(tmp_path / "short.mp4")
    status = hybrid.produce_hybrid_short(
        repo, TV_CID, TV_URL, "queue-id", output)

    assert status["video"] == output
    assert [shot["provider"] for shot in status["shots"]] == [
        "blender_lipsync", "wan_broll", "blender_lipsync"]
    assert len(presenter_calls) == 2
    assert rhubarb_inputs == [call[0] for call in presenter_calls]
    assert len(wan_jobs) == 1
    assert wan_jobs[0].dedupe_key == "queue-id-wan-broll-1"
    assert len(assembled) == 3
    assert os.path.isfile(output)


def test_blender_render_uses_audio_duration(monkeypatch, tmp_path):
    output = tmp_path / "presenter.mp4"
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        with open(command[-2], "wb") as video:
            video.write(b"presenter")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(hybrid.subprocess, "run", run)
    assert hybrid._render_presenter(
        "voice.wav", "cues.csv", str(output), 3.25, "blender") == str(output)
    assert commands[0][-1] == "3.250"


def test_quota_exhaustion_defers_without_uploading(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_TOKEN", "test-token")
    repo = MagicMock()
    repo.is_promotion_approved.return_value = True
    storyboard = {"shots": [
        {"prompt": "presenter", "narration": "A"},
        {"prompt": "b-roll", "narration": "B"},
        {"prompt": "presenter", "narration": "C"},
    ]}
    monkeypatch.setattr(hybrid.wan_pipeline, "build_storyboard",
                        lambda *args: storyboard)
    monkeypatch.setattr(hybrid, "_require_tools", lambda: ("blender", "rhubarb"))

    def narration_wav(text, path):
        _write_wav(path)
        return 2.0

    def quota_exhausted(job):
        raise hybrid.WanQuotaExhausted("quota exhausted")

    monkeypatch.setattr(hybrid, "_narration_wav", narration_wav)
    monkeypatch.setattr(hybrid, "_generate_rhubarb_cues", lambda *args: None)

    def render_presenter(narration, cues, output, duration, executable):
        with open(output, "wb") as video:
            video.write(b"presenter")
        return output

    monkeypatch.setattr(hybrid, "_render_presenter", render_presenter)
    monkeypatch.setattr(hybrid.wan_pipeline, "_reference_image", lambda *args: "seed")
    monkeypatch.setattr(hybrid, "generate_scene_clip", quota_exhausted)

    status = hybrid.produce_hybrid_short(
        repo, TV_CID, TV_URL, "queue-id", str(tmp_path / "out.mp4"))

    assert status["error"].startswith("quota_exhausted:")
    assert status["retryable"] is True
    assert status["video"] is None


def test_rhubarb_json_is_converted_to_blender_cue_csv(monkeypatch, tmp_path):
    output_csv = tmp_path / "cues.csv"
    json_path = str(output_csv) + ".json"

    def run(command, **kwargs):
        with open(json_path, "w", encoding="utf-8") as cue_file:
            json.dump({"mouthCues": [
                {"start": 0.0, "end": 0.12, "value": "X"},
                {"start": 0.12, "end": 0.4, "value": "A"},
            ]}, cue_file)

    monkeypatch.setattr(hybrid.subprocess, "run", run)
    hybrid._generate_rhubarb_cues("narration.wav", str(output_csv), "rhubarb")

    with open(output_csv, newline="", encoding="utf-8") as cue_file:
        rows = list(csv.DictReader(cue_file))
    assert rows == [
        {"Start": "0.000", "Mouth": "X"},
        {"Start": "0.120", "Mouth": "A"},
        {"Start": "0.400", "Mouth": "X"},
    ]


def test_storyboard_narration_fits_short_beats():
    storyboard = build_storyboard(TV_CID, TV_URL)
    assert storyboard
    assert all(len(shot["narration"].split()) <= 10
               for shot in storyboard["shots"])


def test_hybrid_assembly_normalizes_audio_and_video(monkeypatch, tmp_path):
    segments = []
    for index in range(3):
        segment = tmp_path / f"beat-{index}.mp4"
        segment.write_bytes(b"segment")
        segments.append(str(segment))

    calls = []

    def run(command, **kwargs):
        calls.append(command)
        with open(command[-1], "wb") as output:
            output.write(b"final")

    monkeypatch.setattr(hybrid.subprocess, "run", run)
    output = str(tmp_path / "final.mp4")

    assert hybrid._assemble_hybrid(segments, output) == output
    command = calls[0]
    assert command.count("-i") == 3
    assert "aresample=48000" in command[command.index("-filter_complex") + 1]
    assert "concat=n=3:v=1:a=1" in command[command.index("-filter_complex") + 1]
