-- YouTube Shorts pipeline: create or extend publishing_queue with
-- render/upload states and persisted media fields.
-- Run after the campaigns table exists. Safe to run more than once.

-- The application also creates this table at runtime. Creating it here means
-- this migration can be run directly in Supabase before the first agent run.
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
);

-- Existing queued/published/skipped rows remain valid; only the permitted
-- lifecycle states are expanded.

ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS video_path TEXT;
ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS youtube_video_id TEXT;
ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS error_detail TEXT;
ALTER TABLE publishing_queue ADD COLUMN IF NOT EXISTS generated_at TIMESTAMPTZ;

-- Status lifecycle for shorts:
-- queued -> generating -> rendered -> awaiting_upload -> uploading -> published
-- plus failed / skipped. Keep legacy values valid.
ALTER TABLE publishing_queue DROP CONSTRAINT IF EXISTS publishing_queue_status_check;
ALTER TABLE publishing_queue ADD CONSTRAINT publishing_queue_status_check
    CHECK (status IN ('queued', 'generating', 'rendered', 'awaiting_upload',
                      'uploading', 'published', 'failed', 'skipped'));

-- Idempotency: a YouTube video id must never be assigned to two queue rows.
CREATE UNIQUE INDEX IF NOT EXISTS publishing_queue_yt_video_id_uidx
    ON publishing_queue (youtube_video_id) WHERE youtube_video_id IS NOT NULL;
