# Lovelyn — Commerce and Revenue Intelligence Platform

A cloud-based personal commerce intelligence platform that identifies,
evaluates, promotes, and monetizes legitimate product opportunities.
Two revenue streams are tracked separately: affiliate commissions and
owned-product profit. **Estimates are never reported as earned money.**

## Local setup (Windows)

1. Install Python 3.10+ and VS Code.
2. Open this folder in VS Code and open the terminal.
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in real values.
5. Run tests: `python -m pytest tests -q`
6. Run the app: `python -m streamlit run app.py`

## Environment variables

See `.env.example`. Locally they live in `.env` (never committed).
In Streamlit Community Cloud they live in app Secrets; in GitHub Actions
they live in repository Secrets (same names).

## Deployment

- Repository: public GitHub repository (required for free Streamlit Cloud and GitHub Pages).
- Dashboard: Streamlit Community Cloud (free tier), main file `app.py`, password-gated.
- Public campaign site: GitHub Pages from the `docs/` folder, rebuilt daily by the agent.
- Database: Supabase PostgreSQL (free tier); Row-Level Security enabled on all tables.
- Autonomous agent: GitHub Actions cron, daily at 08:00 UTC.

## Implementation checklist

- [x] Phase 1 — Cloud-ready foundation
- [x] Phase 2 — Persistent storage + password gate
- [x] Phase 3 — Product intelligence (safe intake, merchant ID, extraction, provenance)
- [x] Phase 4 — Explainable opportunity scoring
- [x] Phase 5 — Campaign generation and approval
- [x] Phase 6 — Authorized publishing and export
- [x] Phase 7 — Autonomous heartbeat (daily agent, GitHub Actions)
- [x] Phase 8.1 — Traffic engine (live pages, view/click tracking)
- [x] Phase 8.2 — Finance tracking (received money only) + kill/scale rules
- [ ] Phase 9 — Controlled optimization and scaling

## Financial integrity rules

- Only received money is logged, with a proof note.
- Affiliate and owned streams are never mixed.
- All money math uses integer cents.
- Targets are weekly: $50 affiliate + $50 owned = $100 combined.

## Buyer-led Amazon affiliate research

Buyer-intelligence runs now prioritize product-seeking discussions in
consumer-oriented communities, rather than app/software queries and Hacker
News. The dashboard creates category-based Amazon.com search links and
category-aware promotion-channel suggestions. These are research leads, not
verified listings: Lovelyn does not invent ASINs, prices, ratings, images,
availability, commissions, or tagged affiliate URLs, and it does not scrape
Amazon.

Buyer research runs once per day by default. Manually dispatching **Daily
Autonomous Grind** explicitly reruns buyer research for the date, updates the
daily record, and does not resend a report already sent that day. When no
demand-backed physical lead is available, the dashboard shows clearly labeled
exploratory category searches instead of implying those searches came from
buyer evidence.

The [Amazon Creators API documentation](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction)
currently requires at least 10 qualifying sales in the past 30 days. Until
the Associates account meets the current API requirements and an authorized
integration is implemented, manually inspect a search result, create its
tagged link through Associates Central/SiteStripe, and add the verified
product and affiliate URL in Lovelyn. Amazon requires
the disclosure “As an Amazon Associate I earn from qualifying purchases.”
Disclose clearly on each applicable promotion as well; see the
[Associates Operating Agreement](https://affiliate-program.amazon.com/help/operating/agreement).

Promotion suggestions distinguish content fit from account or campaign
readiness. The existing Shorts pipeline can demonstrate an approved product;
[Pinterest's Merchant Guidelines](https://policy.pinterest.com/en/merchant-guidelines)
exclude affiliate marketers from merchant features, so affiliate leads must
not be treated as catalog/Product Pins. Check current platform link policies
and community rules before publishing.

Previously saved digital-product hypotheses remain in the **Digital Product
Ideas** dashboard, but buyer-intelligence runs no longer create new digital
product proposals automatically.

## Existing product campaign workflow

After reviewing evidence, the owner may add a real product and verified facts.
Lovelyn then creates a draft campaign; promotion remains blocked until the
owner reviews, approves, authorizes, and publishes its campaign page. Live,
authorized products can receive fact-bounded Shorts scripts/videos and use the
configured campaign text-distribution channels.

Scheduled Shorts use Blender/Rhubarb to lip-sync presenter beats to narration
and WAN for cinematic B-roll. GitHub Actions requires an `HF_TOKEN` secret and
fails closed when a provider is unavailable; it does not upload an illustration
fallback.

To enable this workflow, follow the ordered setup and verification steps in
[the Supabase setup instructions](./HUMAN_TASKS.md#supabase-setup-product-ideas-and-shorts).
Any external platform fees still follow that platform's terms.

## Known limitations

- Some merchants (Etsy, Payhip, etc.) refuse automated fetching; Lovelyn
  respects refusals and uses manual fallback. Official merchant APIs are
  the planned authorized route per merchant.
- Supabase pooler TLS cannot be verified from some networks; where needed,
  `LOVELYN_SSL_VERIFY=false` keeps encryption on (sslmode=require equivalent).
- Dashboard authentication is a single-owner password gate until a full
  multi-user auth phase.