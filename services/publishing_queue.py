"""Publishing queue: production-ready packages for channels the agent cannot
publish to directly (no credentials / OAuth not granted).

Design constraints honored:
- No new external services, APIs, or paid dependencies.
- No secrets handled here; packages are content-only.
- A QUEUED item is never reported as published; only the OWNER can flip
  status to published (with URL) after manually posting it.
- Idempotent: (channel, campaign_id, title) unique - retry-safe.
- Channel failure never blocks the rest of the run.

Statuses: queued -> published | skipped
"""
from database.connection import engine
from sqlalchemy import text

QUEUE_STATUSES = ("queued", "generating", "rendered", "awaiting_upload",
                  "uploading", "published", "failed", "skipped")
QUEUE_CHANNELS = ("youtube", "blogger", "pinterest", "community", "medium")

# Shorts lifecycle statuses (all except the legacy three are shorts-only).
LEGACY_STATUSES = ("queued", "published", "skipped")


def ensure_queue_table() -> None:
    """Idempotent DDL. Cheap, additive-only, run-safe (IF NOT EXISTS)."""
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS publishing_queue (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                channel TEXT NOT NULL CHECK (channel IN
                    ('youtube', 'blogger', 'pinterest', 'community', 'medium')),
                campaign_id UUID REFERENCES campaigns(id),
                title TEXT NOT NULL,
                format TEXT NOT NULL,
                package JSONB NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'published', 'skipped')),
                publication_url TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                published_at TIMESTAMPTZ,
                UNIQUE (channel, campaign_id, title)
            )
        """))


def queue_package(channel: str, campaign_id: str, title: str, format: str,
                  package: dict) -> bool:
    """Insert a package; UNIQUE makes retries a no-op. Returns True if NEW."""
    if channel not in QUEUE_CHANNELS:
        raise ValueError(f"Invalid queue channel: {channel}")
    if format not in ("script", "article_draft", "pin_package", "reply_draft",
                      "article", "short"):
        raise ValueError(f"Invalid queue format: {format}")
    ensure_queue_table()
    import json
    with engine.begin() as connection:
        result = connection.execute(text(
            "INSERT INTO publishing_queue "
            "(channel, campaign_id, title, format, package) "
            "VALUES (:ch, :cid, :t, :f, CAST(:pkg AS jsonb)) "
            "ON CONFLICT (channel, campaign_id, title) DO NOTHING RETURNING id"),
            {"ch": channel, "cid": campaign_id, "t": title, "f": format,
             "pkg": json.dumps(package, ensure_ascii=False, default=str)})
        return result.scalar_one_or_none() is not None


def queue_count() -> int:
    ensure_queue_table()
    with engine.connect() as connection:
        return connection.execute(text(
            "SELECT count(*) FROM publishing_queue WHERE status = 'queued'")).scalar()


def mark_published(queue_id: str, publication_url: str) -> bool:
    """OWNER-only transition. A queued item is never auto-marked published."""
    ensure_queue_table()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET status = 'published', "
            "publication_url = :u, published_at = now() "
            "WHERE id = :id AND status = 'queued'"),
            {"u": publication_url, "id": queue_id})
        return result.rowcount == 1


# ---- Shorts pipeline extensions (additive; legacy rows unaffected) --------

def ensure_shorts_columns() -> None:
    """Ensure Shorts queue fields and lifecycle constraints exist.
    Safe to call every run; mirrors add_shorts_pipeline.sql."""
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS video_path TEXT"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS youtube_video_id TEXT"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS error_detail TEXT"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS generated_at TIMESTAMPTZ"))
        connection.execute(text(
            "ALTER TABLE publishing_queue DROP CONSTRAINT IF EXISTS "
            "publishing_queue_status_check"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD CONSTRAINT "
            "publishing_queue_status_check CHECK (status IN "
            "('queued', 'generating', 'rendered', 'awaiting_upload', "
            "'uploading', 'published', 'failed', 'skipped'))"))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS publishing_queue_yt_video_id_uidx "
            "ON publishing_queue (youtube_video_id) "
            "WHERE youtube_video_id IS NOT NULL"))


def set_status(queue_id: str, status: str, error: str = None) -> bool:
    """Transition a shorts row through its lifecycle. Any->any allowed here;
    the CALLER decides legal transitions (kept simple, guarded in agent)."""
    if status not in QUEUE_STATUSES:
        raise ValueError(f"Invalid queue status: {status}")
    ensure_queue_table()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET status = :s, "
            "error_detail = :e " + (", generated_at = now() " if status == "rendered"
                                    else "") +
            "WHERE id = :id"),
            {"s": status, "e": error, "id": queue_id})
        return result.rowcount == 1


def mark_rendered(queue_id: str, video_path: str) -> bool:
    ensure_queue_table()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET status = 'rendered', video_path = :p, "
            "generated_at = now(), error_detail = NULL WHERE id = :id"),
            {"p": video_path, "id": queue_id})
        return result.rowcount == 1


def mark_uploaded(queue_id: str, youtube_video_id: str, published_url: str) -> bool:
    """Called ONLY after YouTube's API returned a real video id. Idempotent:
    the unique partial index on youtube_video_id makes double-assignment
    impossible."""
    ensure_queue_table()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET status = 'published', "
            "youtube_video_id = :vid, publication_url = :u, published_at = now(), "
            "error_detail = NULL WHERE id = :id AND youtube_video_id IS NULL"),
            {"vid": youtube_video_id, "u": published_url, "id": queue_id})
        return result.rowcount == 1


def find_by_youtube_video_id(youtube_video_id: str) -> dict | None:
    ensure_queue_table()
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, title, publication_url FROM publishing_queue "
            "WHERE youtube_video_id = :vid"),
            {"vid": youtube_video_id}).mappings().first()
        return dict(row) if row else None


def claim_next_short_for_render() -> dict | None:
    """Oldest queued youtube row (package JSON included). No lock needed:
    rendering is idempotent and ON CONFLICT dedupes concurrent runs."""
    ensure_queue_table()
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, campaign_id, title, package FROM publishing_queue "
            "WHERE channel = 'youtube' AND status = 'queued' "
            "ORDER BY created_at ASC LIMIT 1")).mappings().first()
        return dict(row) if row else None


def claim_next_rendered_for_upload() -> dict | None:
    ensure_queue_table()
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, campaign_id, title, video_path, package "
            "FROM publishing_queue WHERE channel = 'youtube' "
            "AND status = 'rendered' AND video_path IS NOT NULL "
            "ORDER BY created_at ASC LIMIT 1")).mappings().first()
        return dict(row) if row else None


# ---- Blogger / Pinterest publishing extensions (additive) -----------------

def ensure_publish_columns() -> None:
    """Additive columns for direct publishing. Safe to call every run.
    `external_id` carries the platform post/pin id (blogger post id, pin id,
    youtube video id) and is uniquely indexed per channel+id so a retried
    job can never create a second post."""
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS external_id TEXT"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS published_url TEXT"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS publish_attempts INT DEFAULT 0"))
        connection.execute(text(
            "ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS last_error TEXT"))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_queue_channel_external "
            "ON publishing_queue (channel, external_id) "
            "WHERE external_id IS NOT NULL"))


def has_published(channel: str, title: str) -> dict | None:
    """Idempotency probe: has this exact package already been published?"""
    ensure_publish_columns()
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT id, external_id, publication_url, published_at "
            "FROM publishing_queue WHERE channel = :ch AND title = :t "
            "AND status = 'published' AND external_id IS NOT NULL LIMIT 1"),
            {"ch": channel, "t": title}).mappings().first()
    return dict(row) if row else None


def mark_published_external(queue_id: str, external_id: str,
                            publication_url: str) -> bool:
    """Atomically record a successful platform publication. Guarded by
    external_id IS NULL so a concurrent/retried attempt cannot overwrite an
    existing publication record or create a duplicate."""
    ensure_publish_columns()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET status = 'published', "
            "external_id = :eid, publication_url = :u, published_url = :u, "
            "published_at = now(), last_error = NULL "
            "WHERE id = :id AND external_id IS NULL"),
            {"eid": external_id, "u": publication_url, "id": queue_id})
        return result.rowcount == 1


def mark_publish_failed(queue_id: str, error: str) -> bool:
    """Record an actionable error and count the attempt; the row stays
    'queued' so a later run may retry, but never re-publishes if a prior
    attempt already recorded an external_id."""
    ensure_publish_columns()
    with engine.begin() as connection:
        result = connection.execute(text(
            "UPDATE publishing_queue SET "
            "publish_attempts = COALESCE(publish_attempts, 0) + 1, "
            "last_error = :e WHERE id = :id AND status = 'queued'"),
            {"e": (error or "")[:1000], "id": queue_id})
        return result.rowcount == 1


def claim_unpublished(channel: str, limit: int = 3) -> list:
    """Oldest queued rows for a channel that have never been published.
    Rows with an external_id are excluded (hard duplicate guard)."""
    ensure_publish_columns()
    ensure_queue_table()
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, channel, campaign_id, title, format, package, "
            "COALESCE(publish_attempts, 0) AS publish_attempts "
            "FROM publishing_queue WHERE channel = :ch AND status = 'queued' "
            "AND external_id IS NULL "
            "ORDER BY created_at ASC LIMIT :limit"),
            {"ch": channel, "limit": limit}).mappings().all()
    return [dict(r) for r in rows]


def publication_report() -> dict:
    """Coarse, honest counts PER STAGE (prepared / published / failed).
    Never conflates published with sold: revenue comes only from
    financial_events."""
    ensure_publish_columns()
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT channel, status, count(*) AS n FROM publishing_queue "
            "WHERE channel IN ('blogger', 'pinterest') "
            "GROUP BY channel, status")).mappings().all()
    out = {}
    for r in rows:
        out.setdefault(r["channel"], {})[r["status"]] = r["n"]
    return out


def list_publications(channel: str, limit: int = 50) -> list:
    ensure_publish_columns()
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, title, publication_url, external_id, published_at, "
            "last_error FROM publishing_queue "
            "WHERE channel = :ch AND status = 'published' "
            "ORDER BY published_at DESC NULLS LAST LIMIT :limit"),
            {"ch": channel, "limit": limit}).mappings().all()
    return [dict(r) for r in rows]
