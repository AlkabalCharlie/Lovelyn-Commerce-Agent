-- Evidence-backed digital-product hypotheses and owner-controlled launch links.
--
-- SUPABASE SETUP
-- 1. In the Supabase dashboard, select the same project Lovelyn uses.
-- 2. Ensure public.products, public.campaigns, and public.buyer_needs exist.
--    Apply buyer_intelligence.sql before this migration to create buyer_needs.
-- 3. For the application launch form, public.products must also have
--    affiliate_url and needs_facts, and public.campaigns must have
--    promotion_approved. See HUMAN_TASKS.md for the safe prerequisite order.
-- 4. Paste and run this entire file once in Supabase SQL Editor.
--
-- Additive migration: creates product_ideas, its index, and its RLS policy.
-- It does not insert product ideas, change existing products/campaigns, or
-- authorize promotion. Existing tables and their data are not dropped.
-- CREATE IF NOT EXISTS makes a successful re-run safe; it does not repair a
-- partially-created table with a different schema.
--
-- Verify after running:
--   SELECT to_regclass('public.product_ideas') AS product_ideas_table;
--   SELECT count(*) AS product_idea_rows FROM public.product_ideas;
--   SELECT relrowsecurity
--     FROM pg_class WHERE oid = 'public.product_ideas'::regclass;
--   SELECT policyname, roles, cmd FROM pg_policies
--     WHERE schemaname = 'public' AND tablename = 'product_ideas';

CREATE TABLE IF NOT EXISTS product_ideas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    need_id uuid NOT NULL UNIQUE REFERENCES buyer_needs(id) ON DELETE CASCADE,
    title text NOT NULL,
    problem text NOT NULL,
    target_audience text NOT NULL DEFAULT '',
    proposed_format text NOT NULL,
    desired_features jsonb NOT NULL DEFAULT '[]',
    outline jsonb NOT NULL DEFAULT '[]',
    intent_score integer NOT NULL CHECK (intent_score BETWEEN 0 AND 100),
    confidence text NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    evidence_count integer NOT NULL CHECK (evidence_count >= 0),
    source_urls jsonb NOT NULL DEFAULT '[]',
    price_sensitivity text NOT NULL DEFAULT '',
    latest_evidence_at timestamptz,
    status text NOT NULL DEFAULT 'proposed'
        CHECK (status IN ('proposed', 'approved', 'rejected', 'product_created')),
    verified_facts jsonb NOT NULL DEFAULT '[]',
    product_id uuid REFERENCES products(id),
    campaign_id uuid REFERENCES campaigns(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_product_ideas_status_score
    ON product_ideas (status, intent_score DESC, evidence_count DESC);

ALTER TABLE product_ideas ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'product_ideas'
          AND policyname = 'owner_all_product_ideas'
    ) THEN
        CREATE POLICY owner_all_product_ideas ON product_ideas
            FOR ALL TO authenticated USING (true) WITH CHECK (true);
    END IF;
END $$;
