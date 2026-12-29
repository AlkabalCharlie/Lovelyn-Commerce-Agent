# Lovelyn — Your Manual Steps (updated 2026-11-19)

The code is done and passing 175 tests. Everything below is **your** side.
Each item directly gates revenue — skip them and the agent runs flawlessly for $0.

Do them in this exact order.

---

## Supabase setup: product ideas and Shorts

Follow these steps once in the Supabase project connected to Lovelyn. The SQL
migrations are additive; do not drop or recreate the existing `products` or
`campaigns` tables.

### 1. Select and check the right Supabase project

1. Sign in to Supabase and open the project Lovelyn uses.
2. Confirm it is the same project referenced by `SUPABASE_HOST` and the
   database credentials in your local `.env`, Streamlit secrets, and GitHub
   Actions repository secrets. Do not paste or commit database passwords.
3. In **SQL Editor**, create a new query. SQL Editor runs with database-owner
   permissions, which are needed to create tables and policies.
4. Check that Lovelyn's base tables exist:

   ```sql
   SELECT to_regclass('public.products') AS products,
          to_regclass('public.campaigns') AS campaigns,
          to_regclass('public.buyer_needs') AS buyer_needs;
   ```

   `products` and `campaigns` must already exist. `buyer_needs` is created by
   the buyer-intelligence migration below. If a base table is missing, stop:
   this repository does not include the initial application-schema migration.

### 2. Apply prerequisites in order

Run each file as a separate SQL Editor query: open the file, copy its entire
contents, paste, click **Run**, and confirm there is no error before moving on.

1. `database/migrations/add_monetization.sql` — adds
   `products.affiliate_url`.
2. `database/migrations/add_needs_facts.sql` — adds `products.needs_facts`.
3. Check whether the campaign authorization column is already there. In the
   table list, `campaigns` is the table; `promotion_approved` is a column
   inside it, not a separate table. You can click `campaigns` in Table Editor
   and inspect its columns, or use the SQL Editor check below:

   ```sql
   SELECT column_name
   FROM information_schema.columns
   WHERE table_schema = 'public'
     AND table_name = 'campaigns'
     AND column_name = 'promotion_approved';
   ```

   In Supabase, click **Run** and look at the results below the editor:

   - If the results show `promotion_approved`, it already exists; continue to
     step 4.
   - If the results say **Success. No rows returned**, it is missing. Replace
     the query with the following SQL and click **Run**:

     ```sql
     ALTER TABLE public.campaigns
         ADD COLUMN IF NOT EXISTS promotion_approved boolean NOT NULL DEFAULT FALSE;
     ```

     This adds the column with promotion switched off by default; it does not
     authorize any campaign. After it succeeds, continue to step 4.

   Do not rerun `add_promotion_approved.sql` without reviewing it first: that
   file also changes authorization on several existing campaign IDs.
4. `database/migrations/buyer_intelligence.sql` — creates `buyer_needs` and
   the research tables.
5. `database/migrations/product_ideas.sql` — creates the idea table, index,
   and row-level security policy. It references `buyer_needs`, `products`,
   and `campaigns`, so run it only after those tables exist.

The first two migrations use `ADD COLUMN IF NOT EXISTS`; the buyer and idea
migrations use additive table creation. Still, review the SQL and confirm the
project before running it. Do not run `DROP`, truncate, or reset commands.
`CREATE TABLE IF NOT EXISTS` will not repair a table left partially created
with an incompatible schema; stop and inspect if an earlier run errored.

### 3. Verify the schema and access policy

After the migrations finish, paste this single check into **SQL Editor** and
click **Run**:

```sql
SELECT
    to_regclass('public.buyer_needs') IS NOT NULL AS buyer_needs_exists,
    to_regclass('public.product_ideas') IS NOT NULL AS product_ideas_exists,
    EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'products'
          AND column_name = 'affiliate_url'
    ) AS affiliate_url_exists,
    EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'products'
          AND column_name = 'needs_facts'
    ) AS needs_facts_exists,
    EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'campaigns'
          AND column_name = 'promotion_approved'
    ) AS promotion_approved_exists,
    COALESCE((
        SELECT relrowsecurity FROM pg_class
        WHERE oid = to_regclass('public.product_ideas')
    ), FALSE) AS product_ideas_rls_enabled,
    EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'product_ideas'
          AND policyname = 'owner_all_product_ideas'
    ) AS product_ideas_policy_exists;
```

The result is one row of `true`/`false` values. **All values should be
`true`**. If any value is `false`, that table, column, or policy is missing;
check that the corresponding migration above ran successfully before
continuing. You do not need to check how many ideas are in the table:
the migration creates an empty table, and later buyer-intelligence runs may
add ideas if they find qualifying evidence.

### 4. Set up video rendering and upload

To let Lovelyn render and upload Shorts, open
`database/migrations/add_shorts_pipeline.sql`, copy the entire file into a new
Supabase **SQL Editor** query, and click **Run**. Run it after the earlier
steps. It creates the video queue if it is not there yet, then adds the fields
and statuses needed to track video rendering and upload. You do not need to
wait for Lovelyn to run first. It is safe to run more than once, and it keeps
existing queued items.

This step is only for video rendering/upload; product ideas can still be
reviewed without it. Automatic YouTube uploads also require the YouTube OAuth
secrets described below. The scheduled renderer uses WAN-generated B-roll and
a Blender/Rhubarb presenter whose mouth cues are timed to the generated
narration. Add a Hugging Face read token with ZeroGPU access as the
`HF_TOKEN` repository secret under **Settings → Secrets and variables →
Actions**. The workflow installs Blender and Rhubarb; if the token or either
provider is unavailable, the queue item fails with a logged reason instead of
using the low-quality illustration fallback.

### 5. Use the workflow

After a successful buyer-intelligence run, review any proposals in **Digital
Product Ideas**. The run only proposes ideas when a need has at least two
independent discussions and an intent score of 40 or higher; no proposal is a
sales guarantee. The owner creates the actual product on a free/existing
checkout, enters its real URLs, currency price, and at least two verified
facts, then reviews the draft campaign. In **Campaigns**, approve the content,
grant promotion authorization, and use **Download & Publish** to publish the
campaign page. Only a live, authorized campaign can receive a queued Short
with a working destination link.

Configure YouTube OAuth secrets in GitHub Actions for automatic upload.
Without them, successfully rendered videos are preserved as workflow artifacts
for manual download. Keep the SQL Editor result and migration name in your
setup notes, but never record database credentials there.

The workflow changes must be committed and pushed to GitHub's `main` branch
before Actions can use them. After that, open **GitHub → Actions → Daily
Autonomous Grind → Run workflow** for a test run. The workflow runs the full
test suite first; if tests fail, the agent and uploader do not run. If the run
succeeds, check its logs for `Published Short` and **Leads & Publishing Queue**
for the YouTube URL. Upload visibility follows `YOUTUBE_VISIBILITY` (default:
`public`), so set it to `unlisted` in Actions secrets first if you want to
check the upload privately.

## 1. Run one SQL migration (2 min, once)

Open the **Supabase SQL editor** and run `database/migrations/add_publication_urls.sql`.
This lets the agent record *where* each article was published so attribution
(Publication → Click → Conversion) can close and the optimizer learns which
channel pays.

---

## 2. Affiliate links — THE money switch (~30 min/merchant)

Without a tracked link, every CTA on the site pays you $0.

1. If you have not yet run `database/migrations/add_monetization.sql` (the
   `affiliate_url` column), run it in the Supabase SQL editor.
2. Join affiliate programs (fastest approvals first):
   - **Payhip** — instant, built-in affiliate links
   - **ShareASale / Impact / CJ**
   - **Amazon Associates** — apply anyway; needs 3 sales in 180 days
3. Dashboard → **Products** → open each product's **"💰 Affiliate link"**
   expander → paste your tracked URL → Save.
4. Next daily run rebuilds the CTAs with your links.

---

## 3. Create ONE owned product — the only stream that pays in 30 days (~2–4 h, once)

1. Make one small digital product ($7–$15): budget-planner template,
   trading-journal checklist, or declutter guide.
2. List it on **Payhip** (free, instant) or Gumroad.
3. Put the checkout URL in `.env` AND GitHub repo Secrets:
   ```
   OWNED_PRODUCT_URL=https://payhip.com/b/YOURID
   ```
4. Every campaign page now shows a second "Buy" button.

---

## 4. Set the niche keyword (2 min, once)

In `.env` AND GitHub Secrets:
```
SITE_NICHE_KEYWORD=budget planner
```
Turns generic headlines into long-tail phrases people actually search for.
Missing keyword = generic pages = no search traffic.

---

## 5. Re-enable Dev.to distribution (5 min, once)

`DEVTO_API_KEY` is commented out in `.env`. Create a free dev.to account,
get the API key (Settings → Extensions → DEV Community API Keys), then
uncomment and set it in `.env` AND GitHub Secrets. Dev.to posts get real
search traffic; Bluesky alone does not.

---

## 6. Index the site with Google (10 min, once)

The agent now pings Bing/Yandex (IndexNow) automatically. **Google** you do once:

1. Verify `lovelyn.matchqip.com` in Google Search Console
   (the `docs/google2a56ad89c8bb6030.html` file is already there for verification).
2. Submit `https://lovelyn.matchqip.com/sitemap.xml`.
3. Request indexing for `index.html` to speed up the first crawl.

---

## 7. Reddit leads: discovery is automatic; replies are not

The scheduled agent searches Reddit and saves qualified leads to Dashboard →
**Leads**. It deliberately does not log in, post, or comment. If a lead is
relevant, you may open its source and reply yourself, following that
subreddit’s rules and disclosing any affiliate relationship. You do not need
to check Reddit every day, and do not post a canned or irrelevant promotion.

The Leads page is for reviewing opportunities; it does not currently provide
a “Mark contacted” action or a ready-to-post reply. The previous instructions
about those controls were incorrect.

---

## 8. Content distribution: automated when enabled

You do not need a weekly routine to copy every queued package. On its daily
run, Lovelyn can distribute published, owner-authorized campaigns on the
channels that have valid credentials configured in GitHub Secrets:

- **Dev.to, Bluesky, Medium:** posted automatically when that channel’s
  credentials are configured.
- **Blogger:** queued articles can be sent as drafts. By default, you still
  review and publish the draft in Blogger; live auto-publishing is an
  additional setting.
- **Pinterest:** pins can publish automatically when a complete pin, image,
  board ID, and OAuth credentials are available.
- **YouTube Shorts:** rendering/upload can run automatically when the Shorts
  migration, `HF_TOKEN`, Blender/Rhubarb, FFmpeg, and YouTube OAuth credentials
  are ready. The hybrid video uses Blender/Rhubarb for lip-synced presenter
  beats and WAN for a cinematic B-roll beat. If a provider is unavailable,
  Lovelyn logs a render failure and does not upload a substitute. Otherwise,
  check **Leads & Publishing Queue** or download the workflow artifact for
  manual publishing.

Not every product or channel gets a package on every run. Check Dashboard →
**Agent Logs** or **Leads & Publishing Queue** for skipped channels and the
reason. You only need to act when a credential, owner approval, draft review,
or manual fallback is requested.

For YouTube automation, add these repository secrets under GitHub →
**Settings → Secrets and variables → Actions → New repository secret**:
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `YOUTUBE_REFRESH_TOKEN`.
Add `HF_TOKEN` for WAN/FLUX video generation.
Optionally set `YOUTUBE_VISIBILITY` to `public`, `unlisted`, or `private`
(the code defaults to `public`). Use the same OAuth app/channel that owns the
YouTube channel. Never paste the secret values into issues or chat.

---

## 9. Check tracking safely — do not buy through your own affiliate link

Do **not** use your own affiliate link to make a purchase. Affiliate programs
may prohibit self-referrals and may withhold commissions or close an account.
Do not create a fake sale in Lovelyn’s Finance dashboard.

Instead:

1. Confirm your campaign page is published and its destination points to the
   intended checkout. Do not complete checkout through your own affiliate tag.
2. Check Dashboard → **Integrations** for the Payhip/Gumroad connection.
   “Connected” confirms configuration or webhook health; it does not prove a
   sale occurred.
3. If you need to test attribution, use the merchant’s documented sandbox or
   test-webhook procedure, or ask the merchant how to verify tracking without
   a real self-purchase.
4. Record revenue only after a real customer purchase is confirmed by the
   merchant. Test events must remain marked as tests, not earned revenue.

---

## 30-day sequence

| Days | Do |
|------|----|
| 1–5  | Finish setup, list one real product, and publish/authorize its campaign |
| 3–30 | The scheduled agent researches and distributes on configured channels |
| Weekly | Review Agent Logs and the publishing queue; handle only items that need you |
| Any day | Reply personally to a relevant Reddit lead if you choose; it is optional |

## If you only do three things

1. Keep one useful product available at a working checkout.
2. Review, approve, authorize, and publish its campaign page.
3. Let the scheduled agent distribute it; check logs weekly and respond only
   when an approval, credential, or manual review is needed.

Automation can create and distribute opportunities; it cannot guarantee
traffic, conversions, or sales.
