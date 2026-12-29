"""Produce approved Shorts with a lip-synced Blender presenter and WAN B-roll.

The first and final beats use Rhubarb mouth cues against the exact narration
audio rendered by Blender. The middle beat uses WAN-generated B-roll with
that beat's voiceover. Missing providers are errors, never visual fallbacks.
"""
import csv
import json
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from services import wan_shorts_pipeline as wan_pipeline
from services.wan_video_provider import (
    WanJob,
    WanProviderError,
    WanQuotaExhausted,
    generate_scene_clip,
)
from services.shorts_renderer import _narration_wav

FPS = 30
PRESENTER_SCENES = {0, 2}
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _executable(env_name: str, command: str) -> str | None:
    configured = os.getenv(env_name)
    if configured:
        return configured if os.path.isfile(configured) else None
    return shutil.which(command)


def _require_tools() -> tuple[str, str]:
    blender = _executable("BLENDER_BIN", "blender")
    rhubarb = _executable("RHUBARB_BIN", "rhubarb")
    if not blender:
        raise RuntimeError(
            "Blender is unavailable; install Blender 4.2 and set BLENDER_BIN.")
    if not rhubarb:
        raise RuntimeError(
            "Rhubarb is unavailable; install Rhubarb Lip Sync and set RHUBARB_BIN.")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is unavailable; install ffmpeg.")
    return blender, rhubarb


def _wav_duration(path: str) -> float:
    with wave.open(path, "rb") as audio:
        return audio.getnframes() / float(audio.getframerate())


def _generate_rhubarb_cues(audio_path: str, csv_path: str,
                           executable: str) -> None:
    """Run Rhubarb's phonetic recognizer and write the Blender cue format."""
    json_path = csv_path + ".json"
    subprocess.run(
        [executable, "-f", "json", "-o", json_path, audio_path],
        check=True, capture_output=True, text=True, timeout=180)
    with open(json_path, encoding="utf-8") as cue_file:
        payload = json.load(cue_file)

    cues = payload.get("mouthCues")
    if not isinstance(cues, list) or not cues:
        raise RuntimeError("Rhubarb returned no mouth cues for narration.")

    rows = []
    for cue in cues:
        shape = cue.get("value")
        start = cue.get("start")
        if shape not in {"A", "B", "C", "D", "E", "F", "X"}:
            raise RuntimeError(f"Rhubarb returned an unsupported mouth shape: {shape!r}")
        if not isinstance(start, (int, float)):
            raise RuntimeError("Rhubarb returned a cue without a valid start time.")
        rows.append((float(start), shape))

    last_end = cues[-1].get("end")
    if isinstance(last_end, (int, float)):
        rows.append((float(last_end), "X"))
    rows.sort(key=lambda row: row[0])
    with open(csv_path, "w", newline="", encoding="utf-8") as cue_file:
        writer = csv.writer(cue_file)
        writer.writerow(["Start", "Mouth"])
        writer.writerows((f"{start:.3f}", shape) for start, shape in rows)


def _render_presenter(narration_path: str, cues_path: str, out_path: str,
                     duration: float, executable: str) -> str:
    script = PROJECT_ROOT / "build_scene.py"
    if not script.is_file():
        raise RuntimeError(f"Blender scene script is missing: {script}")
    result = subprocess.run(
        [executable, "--background", "--python", str(script), "--",
         narration_path, cues_path, out_path, f"{duration:.3f}"],
        check=False, capture_output=True, text=True, timeout=1800)
    if result.returncode:
        details = (result.stderr or result.stdout or "").strip()[-1200:]
        raise RuntimeError(
            f"Blender render failed with exit code {result.returncode}: {details}")
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError("Blender completed without producing a presenter video.")
    return out_path


def _assemble_hybrid(segments: list[str], out_path: str) -> str:
    if len(segments) != 3:
        raise RuntimeError(f"Expected 3 completed video beats, got {len(segments)}.")
    for segment in segments:
        if not os.path.isfile(segment) or os.path.getsize(segment) == 0:
            raise RuntimeError(f"Video beat is missing or empty: {segment}")

    filters = []
    concat_inputs = []
    command = ["ffmpeg", "-y", "-loglevel", "error"]
    for index, segment in enumerate(segments):
        command.extend(["-i", segment])
        filters.extend([
            f"[{index}:v]scale=1080:1920,fps={FPS},setsar=1,"
            f"setpts=PTS-STARTPTS,format=yuv420p[v{index}]",
            f"[{index}:a]aresample=48000,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:"
            f"channel_layouts=stereo,asetpts=PTS-STARTPTS[a{index}]",
        ])
        concat_inputs.extend([f"[v{index}]", f"[a{index}]"])
    filters.append(
        f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=1[v][a]")

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", out_path,
    ])
    subprocess.run(command, check=True, timeout=900)
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError("FFmpeg completed without producing the final video.")
    return out_path


def produce_hybrid_short(campaign_repo, campaign_id: str, campaign_url: str,
                         queue_item_id: str, out_path: str) -> dict:
    """Render an authorized short; never uploads or changes queue state."""
    status = {"campaign_id": campaign_id, "video": None, "shots": [],
              "error": None, "provider": "wan+blender", "retryable": False}
    if not campaign_repo.is_promotion_approved(campaign_id):
        status["error"] = "campaign_not_authorized"
        return status

    storyboard = wan_pipeline.build_storyboard(campaign_id, campaign_url)
    if not storyboard:
        status["error"] = "no_verified_facts"
        return status
    if not os.getenv("HF_TOKEN"):
        status["error"] = (
            "configuration_missing: HF_TOKEN is not configured; add it as a "
            "GitHub Actions secret.")
        status["retryable"] = True
        return status

    try:
        blender, rhubarb = _require_tools()
    except RuntimeError as exc:
        status["error"] = f"renderer_unavailable: {exc}"
        status["retryable"] = True
        return status

    work = tempfile.mkdtemp(prefix="lovelyn-hybrid-")
    segments = []
    try:
        for index, shot in enumerate(storyboard["shots"]):
            narration_path = os.path.join(work, f"narration-{index}.wav")
            _narration_wav(shot["narration"], narration_path)
            duration = _wav_duration(narration_path)
            if duration <= 0:
                raise RuntimeError(f"Narration beat {index + 1} has no audio.")

            segment_path = os.path.join(work, f"beat-{index}.mp4")
            if index in PRESENTER_SCENES:
                cues_path = os.path.join(work, f"cues-{index}.csv")
                _generate_rhubarb_cues(narration_path, cues_path, rhubarb)
                _render_presenter(
                    narration_path, cues_path, segment_path, duration, blender)
                kind = "blender_lipsync"
            else:
                reference_path = os.path.join(work, f"reference-{index}.png")
                try:
                    wan_pipeline._reference_image(shot["prompt"], reference_path)
                    job = WanJob(
                        prompt=shot["prompt"], image_path=reference_path,
                        duration_seconds=3.5, steps=6,
                        dedupe_key=f"{queue_item_id}-wan-broll-{index}",
                        frame_multiplier="16")
                    generate_scene_clip(job)
                except WanQuotaExhausted as exc:
                    status["error"] = f"quota_exhausted: {exc}"
                    status["retryable"] = True
                    return status
                except WanProviderError as exc:
                    status["error"] = f"wan_provider_error: {exc}"
                    return status
                if not job.result_video_path:
                    status["error"] = (
                        f"wan_scene_{index}_failed: {job.error or 'no video returned'}")
                    return status
                wan_pipeline.assemble_final(
                    [job.result_video_path], [narration_path], segment_path)
                kind = "wan_broll"

            segments.append(segment_path)
            status["shots"].append({"scene": index + 1, "provider": kind})

        status["video"] = _assemble_hybrid(segments, out_path)
        return status
    finally:
        shutil.rmtree(work, ignore_errors=True)
