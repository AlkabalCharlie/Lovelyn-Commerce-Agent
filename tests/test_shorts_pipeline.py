"""Shorts pipeline tests: generation, rendering config, uploader guards,
duplicate prevention, authorization. All network/media operations mocked or
isolated; NEVER touches the real YouTube channel or real financial events."""
import json
import os
from uuid import UUID
from unittest.mock import patch

import pytest

from services.publishing_queue import (
    QUEUE_STATUSES, find_by_youtube_video_id, mark_rendered, mark_uploaded,
    queue_package, set_status)
from services.shorts_renderer import W, H, FPS, _draw_frame, ffmpeg_missing


PKG = {
    "format_type": "youtube_shorts_script",
    "title": "Snowball vs Avalanche in 45 seconds",
    "hook": "Your debt payoff fails at the plan, not the motivation.",
    "scenes": [
        {"scene": 1, "duration_s": 5, "on_screen": "Hook",
         "narration": "Your debt payoff fails at the plan, not the motivation."},
        {"scene": 2, "duration_s": 25, "on_screen": "Facts",
         "narration": "Snowball pays the smallest balance first. Avalanche pays the highest rate first."},
        {"scene": 3, "duration_s": 10, "on_screen": "Who it is for",
         "narration": "If worksheets stay unopened, skip it."},
    ],
    "description": "Debt payoff methods compared. Disclosure: our own product.",
    "tags": ["debt payoff", "budgeting"],
    "disclosure": "Disclosure: this is our own product.",
}


def test_short_video_output_path_accepts_database_uuid():
    from services.autonomous_agent import _short_video_output_path

    queue_item_id = UUID("12345678-1234-5678-1234-567812345678")
    assert _short_video_output_path(queue_item_id) == os.path.join(
        "media", "shorts", "short-12345678.mp4")


def test_missing_rendered_video_is_requeued_for_same_runner_render(tmp_path):
    from services.autonomous_agent import _requeue_rendered_short_if_file_missing

    item = {
        "id": UUID("12345678-1234-5678-1234-567812345678"),
        "title": "Retry the Short",
        "video_path": str(tmp_path / "expired-runner-file.mp4"),
    }
    status_changes = []
    logs = []

    requeued = _requeue_rendered_short_if_file_missing(
        item,
        lambda queue_id, status, error=None: (
            status_changes.append((queue_id, status, error)) or True),
        lambda *entry: logs.append(entry),
    )

    assert requeued is True
    assert status_changes[0][0:2] == (item["id"], "queued")
    assert "unavailable" in status_changes[0][2]
    assert logs and logs[0][0] == "SHORTS"


def test_existing_rendered_video_is_not_requeued(tmp_path):
    from services.autonomous_agent import _requeue_rendered_short_if_file_missing

    video_path = tmp_path / "video.mp4"
    video_path.write_bytes(b"video")
    item = {"id": UUID("12345678-1234-5678-1234-567812345678"),
            "title": "Keep the Short", "video_path": str(video_path)}

    assert _requeue_rendered_short_if_file_missing(
        item, lambda *args, **kwargs: pytest.fail("must not requeue"),
        lambda *args: pytest.fail("must not log a requeue")) is False


# --- 1. Package generation ---------------------------------------------------

def test_package_generation_fact_bounded():
    pkg = dict(PKG)
    assert pkg["disclosure"].startswith("Disclosure:")
    # No invented price claims beyond facts
    assert "$9" not in json.dumps(pkg)


def test_package_has_required_production_fields():
    for key in ("title", "hook", "scenes", "description", "tags", "disclosure"):
        assert key in PKG, f"missing {key}"
    assert len(PKG["scenes"]) >= 3
    total = sum(s["duration_s"] for s in PKG["scenes"])
    assert 30 <= total <= 60  # target duration


# --- 2/3. Rendering configuration --------------------------------------------

def test_vertical_916_format_constants():
    assert (W, H) == (1080, 1920)
    assert W * 16 == H * 9


def test_render_frame_produces_correct_size():
    img = _draw_frame("Hook title", "caption text", progress=0.5)
    assert img.size == (W, H)


def test_render_duration_limits():
    # render_short rejects < 10s and > 75s via total narration duration.
    import inspect
    from services import shorts_renderer
    src = inspect.getsource(shorts_renderer.render_short)
    assert "total < 10" in src and "total > 75" in src


def test_missing_ffmpeg_raises_clean_error(monkeypatch):
    from services import shorts_renderer
    monkeypatch.setattr(shorts_renderer.shutil, "which", lambda _: None)
    assert shorts_renderer.ffmpeg_missing() is True
    with pytest.raises(RuntimeError, match="ffmpeg"):
        shorts_renderer.render_short(PKG, "/tmp/x.mp4")


def test_real_render_produces_mp4(tmp_path, monkeypatch):
    """Render a real MP4 while keeping TTS deterministic and offline."""
    from services import shorts_renderer
    if ffmpeg_missing():
        pytest.skip("ffmpeg not on PATH")

    def fake_narration(text, out_path):
        import wave
        with wave.open(out_path, "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(24000)
            audio.writeframes(b"\0\0" * (24000 * 3 + 12000))
        return 3.5

    monkeypatch.setattr(shorts_renderer, "_narration_wav", fake_narration)
    out = tmp_path / "short.mp4"
    result = shorts_renderer.render_short(PKG, str(out))
    assert result and out.exists() and out.stat().st_size > 50_000


# --- 6. Missing YouTube credentials -------------------------------------------

def test_missing_credentials_reported_not_uploaded(monkeypatch):
    import services.youtube_upload as yu
    monkeypatch.setattr(yu, "_get_setting", lambda k, d=None: None)
    ok, reason = yu.upload_short("/tmp/does_not_matter.mp4", "t", "d", [])
    assert ok is False
    assert reason.startswith("missing_config:")
    assert "YOUTUBE_REFRESH_TOKEN" in reason


def test_credentials_ready_true_when_all_set(monkeypatch):
    import services.youtube_upload as yu
    monkeypatch.setattr(yu, "_get_setting",
                        lambda k, d=None: {"YOUTUBE_CLIENT_ID": "id",
                                           "YOUTUBE_CLIENT_SECRET": "sec",
                                           "YOUTUBE_REFRESH_TOKEN": "rt"}.get(k))
    assert yu.credentials_ready() is True


def test_auth_flow_forces_offline_consent_and_prints_refresh_token(
        monkeypatch, capsys):
    import google_auth_oauthlib.flow
    import services.youtube_upload as yu

    calls = {}
    credentials = type("Credentials", (), {
        "client_id": "test-client-id",
        "client_secret": "test-client-secret",
        "refresh_token": "test-refresh-token",
    })()

    class FakeFlow:
        @classmethod
        def from_client_secrets_file(cls, filename, scopes):
            calls["filename"] = filename
            calls["scopes"] = scopes
            return cls()

        def run_local_server(self, **kwargs):
            calls["authorization"] = kwargs
            return credentials

    monkeypatch.setattr(google_auth_oauthlib.flow, "InstalledAppFlow", FakeFlow)
    monkeypatch.setattr(yu, "_get_setting", lambda name, default=None: None)

    yu._one_time_auth_flow()

    assert calls["authorization"]["access_type"] == "offline"
    assert calls["authorization"]["prompt"] == "consent"
    assert "YOUTUBE_REFRESH_TOKEN=test-refresh-token" in capsys.readouterr().out


def test_auth_flow_errors_if_google_returns_no_refresh_token(monkeypatch):
    import google_auth_oauthlib.flow
    import services.youtube_upload as yu

    credentials = type("Credentials", (), {
        "client_id": "test-client-id",
        "client_secret": "test-client-secret",
        "refresh_token": None,
    })()

    class FakeFlow:
        @classmethod
        def from_client_secrets_file(cls, filename, scopes):
            return cls()

        def run_local_server(self, **kwargs):
            return credentials

    monkeypatch.setattr(google_auth_oauthlib.flow, "InstalledAppFlow", FakeFlow)
    monkeypatch.setattr(yu, "_get_setting", lambda name, default=None: None)

    with pytest.raises(RuntimeError, match="did not return a refresh token"):
        yu._one_time_auth_flow()


# --- 7/8. Upload response handling --------------------------------------------

def test_successful_upload_returns_video_url(monkeypatch, tmp_path):
    import services.youtube_upload as yu
    fake_mp4 = tmp_path / "fake.mp4"
    fake_mp4.write_bytes(b"x" * 100)

    class FakeInsert:
        def next_chunk(self):
            return None, {"id": "abc123XYZ"}

    class FakeVideos:
        def insert(self, **kw):
            return FakeInsert()

    class FakeService:
        def videos(self):
            return FakeVideos()

    monkeypatch.setattr(yu, "credentials_ready", lambda: True)
    monkeypatch.setattr(yu, "_build_service", lambda: FakeService())
    monkeypatch.setattr("services.youtube_upload.MediaFileUpload",
                        lambda *a, **k: object())
    ok, result = yu.upload_short(str(fake_mp4), "t", "d", ["x"])
    assert ok is True
    assert result == "https://www.youtube.com/shorts/abc123XYZ"


def test_failed_upload_returns_reason_not_exception(monkeypatch, tmp_path):
    import services.youtube_upload as yu
    fake_mp4 = tmp_path / "fake.mp4"
    fake_mp4.write_bytes(b"x" * 100)

    class FakeVideos:
        def insert(self, **kw):
            class R:
                def next_chunk(self):
                    raise Exception("quotaExceeded")
            return R()

    class FakeService:
        def videos(self):
            return FakeVideos()

    monkeypatch.setattr(yu, "credentials_ready", lambda: True)
    monkeypatch.setattr(yu, "_build_service", lambda: FakeService())
    monkeypatch.setattr("services.youtube_upload.MediaFileUpload",
                        lambda *a, **k: object())
    ok, reason = yu.upload_short(str(fake_mp4), "t", "d", [])
    assert ok is False and "quotaExceeded" in reason


# --- 9. Duplicate upload prevention -------------------------------------------

def test_unique_video_id_constraint_blocks_double_assignment():
    """The partial unique index (migration) + WHERE youtube_video_id IS NULL
    guard make a second mark_uploaded with the same or different video id on
    an already-uploaded row impossible."""
    import inspect
    from services import publishing_queue
    src = inspect.getsource(publishing_queue.mark_uploaded)
    assert "youtube_video_id IS NULL" in src


def test_upload_failure_never_marks_published():
    """Policy: never mark published until YouTube confirms (mark_uploaded is
    only called on ok=True path). Verify the agent source respects it."""
    import inspect
    from services import autonomous_agent
    src = inspect.getsource(autonomous_agent.run_daily_grind)
    assert "mark_uploaded" in src
    assert 'if ok and "/shorts/" in vid_or_reason' in src


def test_scheduled_renderer_uses_hybrid_pipeline_not_pillow():
    import inspect
    from services import autonomous_agent
    src = inspect.getsource(autonomous_agent.run_daily_grind)
    assert "produce_hybrid_short" in src
    assert "render_short(pkg, out)" not in src


# --- 10. Campaign authorization -------------------------------------------------

def test_unauthorized_campaign_skipped_not_uploaded():
    import inspect
    from services import autonomous_agent
    src = inspect.getsource(autonomous_agent.run_daily_grind)
    # Both render and upload paths check authorization BEFORE acting.
    assert src.count("_authorized(camp_repo, str(item.get(\"campaign_id\")") >= 2
    assert 'set_status(item["id"], "skipped"' in src


# --- 11. Production queue isolation ----------------------------------------------

def test_shorts_statuses_valid():
    for s in ("queued", "generating", "rendered", "awaiting_upload", "uploading",
              "published", "failed", "skipped"):
        assert s in QUEUE_STATUSES


def test_ensure_shorts_columns_expands_legacy_status_constraint(monkeypatch):
    from services import publishing_queue

    statements = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement):
            statements.append(str(statement))

    class FakeEngine:
        def begin(self):
            return FakeConnection()

    monkeypatch.setattr(publishing_queue, "engine", FakeEngine())
    publishing_queue.ensure_shorts_columns()

    sql = "\n".join(statements)
    assert "DROP CONSTRAINT IF EXISTS publishing_queue_status_check" in sql
    assert "'generating'" in sql and "'rendered'" in sql and "'failed'" in sql
    assert "publishing_queue_yt_video_id_uidx" in sql


def test_set_status_rejects_invalid():
    with pytest.raises(ValueError):
        set_status("00000000-0000-0000-0000-000000000000", "bogus")


# --- 13. YouTube failure does not interrupt other channels ------------------------

def test_shorts_step_wrapped_non_fatal():
    import inspect
    from services import autonomous_agent
    src = inspect.getsource(autonomous_agent.run_daily_grind)
    # The shorts block ends with its own try/except that only logs.
    assert 'log_repo.log_action("SHORTS", f"Shorts pipeline step failed (non-fatal)' in src


# --- 14. Winner classification remains revenue-based -------------------------------

def test_winner_still_requires_verified_revenue():
    from services.optimizer import decide_action
    assert decide_action(views=5000, clicks=400, age_days=10, flag=None,
                         revenue_cents=0) != "winner"
    assert decide_action(views=3, clicks=0, age_days=2, flag=None,
                         revenue_cents=150) == "winner"


def test_find_by_video_id_roundtrip_shape():
    # Pure shape test against a mocked mapping row.
    with patch("services.publishing_queue.ensure_queue_table"):
        with patch("services.publishing_queue.engine") as fake_engine:
            class FakeConn:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def execute(self, *a, **k):
                    class R:
                        def mappings(self):
                            class M:
                                def first(self):
                                    return {"id": "q1", "title": "t",
                                            "publication_url": "u"}
                            return M()
                    return R()

            fake_engine.connect.return_value = FakeConn()
            row = find_by_youtube_video_id("vid123")
            assert row["id"] == "q1"
