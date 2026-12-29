"""Dashboard tab: Buyer Intelligence (AIDA engine results).

Read-only view over buyer_needs / buyer_product_matches /
buyer_intel_runs. No separate dashboard: rendered through the existing
Streamlit navigation in app.py.
"""
import json
from datetime import date

import streamlit as st

from database.buyer_repositories import (
    BuyerIntelRunRepository,
    BuyerNeedsRepository,
    BuyerProductMatchRepository,
)
from services.buyer_intent import score_band
from services.affiliate_product_research import (
    build_amazon_searches,
    build_category_searches,
    recommend_promotion_channels,
)
from services.product_idea_generator import as_list

st.title("Buyer Intelligence")
st.caption("AIDA buyer-need research, intent scoring and product matching. "
           "Research ≠ demand validation ≠ revenue.")
st.caption("Amazon leads are untagged search queries, not verified listings, "
           "prices, ratings, availability, or commission links.")

needs_repo = BuyerNeedsRepository()
matches_repo = BuyerProductMatchRepository()
runs_repo = BuyerIntelRunRepository()

needs = needs_repo.top_needs(limit=30)
physical_needs = needs_repo.physical_needs(limit=30)
today = date.today()
research_run = runs_repo.get(today)
if not needs:
    st.info("No buyer needs recorded yet. The daily grind populates this "
            "from public research sources.")
    st.stop()

bands = {"high_intent": [], "strong_opportunity": [], "developing_demand": [],
         "early_awareness": []}
for n in needs:
    bands[score_band(n["intent_score"])].append(n)

col1, col2, col3, col4 = st.columns(4)
col1.metric("High intent (80-100)", len(bands["high_intent"]))
col2.metric("Strong opportunity (60-79)", len(bands["strong_opportunity"]))
col3.metric("Developing (40-59)", len(bands["developing_demand"]))
col4.metric("Independent discussions",
            sum(n.get("evidence_count") or 0 for n in needs))

st.divider()

tab_needs, tab_unmet, tab_amazon, tab_runs = st.tabs(
    ["Top buyer needs", "Unmet opportunities", "Amazon product leads",
     "Research history"])

with tab_needs:
    for n in needs[:15]:
        with st.expander(
                f"[{n['intent_score']}/100 · {n['aida_stage']} · "
                f"{n['confidence']}] {n['title']}"):
            st.markdown(f"**Problem:** {n['problem_description']}")
            st.markdown(f"**Audience:** {n.get('target_audience') or 'n/a'}")
            st.markdown(f"**Why this score:** {n['score_reasoning']}")
            urls = as_list(n.get("source_urls"))
            if urls:
                st.markdown("**Evidence:**")
                for u in urls[:6]:
                    st.markdown(f"- {u}")
            feats = as_list(n.get("desired_features"))
            if feats:
                st.markdown(f"**Desired features:** {', '.join(feats)}")
            if n.get("price_sensitivity"):
                st.markdown(f"**Price sensitivity:** {n['price_sensitivity']}")
            objs = as_list(n.get("common_objections"))
            if objs:
                st.markdown(f"**Common objections:** {', '.join(objs)}")
            matches = matches_repo.for_need(n["id"])
            if matches:
                st.markdown("**Product matches:**")
                for m in matches:
                    price = (f"${m['price_cents']/100:.2f}"
                             if m.get("price_cents") is not None
                             else "price unverified")
                    cls = m.get("classification") or "unclassified"
                    badge = {"direct_match": "🟢 DIRECT (promotable)",
                             "partial_match": "🟡 PARTIAL (research only)",
                             "weak_match": "🟠 WEAK (rejected)",
                             "unrelated": "🔴 UNRELATED (rejected)"}.get(
                        cls, cls)
                    st.markdown(
                        f"- **{badge}** [{m['match_score']}/100] "
                        f"[{m['product_name']}]({m['product_url']}) — {price} "
                        f"({'authorized campaign' if m['is_existing_campaign'] else 'no authorized campaign (separate owner decision)'})")
                    if m.get("gate_explanation"):
                        st.caption(f"Gate: {m['gate_explanation']}")
                    st.caption(m["match_reasoning"])
                    missing = as_list(m.get("missing_info"))
                    if missing:
                        st.caption("Missing: " + "; ".join(missing))
            else:
                st.warning("No suitable product identified yet — unmet "
                           "market opportunity (feeds next product discovery).")

with tab_unmet:
    unmet = [n for n in needs
             if not matches_repo.for_need(n["id"])]
    if unmet:
        for n in unmet:
            st.markdown(
                f"- **[{n['intent_score']}/100]** {n['title']} "
                f"({n['aida_stage']}, {n['confidence']} confidence, "
                f"{n['evidence_count']} discussion(s))")
    else:
        st.success("Every tracked buyer need has at least one evaluated "
                   "product candidate.")

with tab_amazon:
    st.markdown(
        "Daily research now emphasizes physical-product conversations. "
        "These links open Amazon.com search results; inspect a real listing "
        "and create its tagged link in Associates Central before adding it "
        "to Lovelyn.")
    st.markdown(
        "The [Amazon Creators API requirements]"
        "(https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction) "
        "currently include at least 10 qualifying sales in the past 30 days. "
        "Lovelyn does not currently integrate that catalog API, so use these "
        "manual searches and verify listings yourself.")
    st.markdown(
        "Amazon requires the disclosure “As an Amazon Associate I earn from "
        "qualifying purchases.” See the "
        "[Associates Operating Agreement]"
        "(https://affiliate-program.amazon.com/help/operating/agreement). "
        "[Pinterest Merchant Guidelines]"
        "(https://policy.pinterest.com/en/merchant-guidelines) exclude "
        "affiliate marketers from merchant features.")
    if research_run:
        source_failures = as_list(research_run.get("sources_failed"))
        st.caption(
           f"Today's research: {research_run.get('evidence_collected', 0)} "
           f"new evidence records; sources OK: "
           f"{', '.join(as_list(research_run.get('sources_ok'))) or 'none'}; "
           f"source failures: {len(source_failures)}.")
        if source_failures:
           st.warning("Research source status: " + "; ".join(source_failures))
    leads = [(n, build_amazon_searches(n)) for n in physical_needs]
    leads = [(n, searches) for n, searches in leads if searches]
    if not leads:
        st.info(
           "No demand-backed physical-product leads were saved from the "
           "current buyer research.")
        st.markdown(
           "**Exploratory Amazon searches** (broad category ideas, not "
           "evidence-backed recommendations):")
        for search in build_category_searches():
           st.markdown(
               f"- [{search['category_label']}: {search['query']}]"
               f"(<{search['url']}>)")
    for need, searches in leads:
        with st.expander(
                f"[{need['intent_score']}/100 · {need['confidence']}] "
                f"{need['title']}"):
            st.markdown(f"**Buyer problem:** {need['problem_description']}")
            st.markdown("**Amazon.com search ideas**")
            for search in searches:
                st.write(f"{search['category_label']}: {search['query']}")
                st.markdown(
                    "[Open untagged Amazon search results]"
                    f"(<{search['url']}>)")
            channels = recommend_promotion_channels(need)
            if channels:
                st.markdown("**Promotion-channel fit**")
                for channel in channels:
                    st.markdown(
                        f"- **{channel['name']} — {channel['fit']}:** "
                        f"{channel['reason']}")
                    st.caption(channel["readiness"])
            st.caption(
                "Channel fit is not a promise of reach or sales. Before "
                "promotion, verify product facts, use your tracked Associates "
                "link, and disclose the affiliate relationship.")

with tab_runs:
    st.subheader("Daily research history")
    row = research_run
    if row:
        st.markdown(f"**Today ({today}):** evidence "
                    f"{row.get('evidence_collected', 0)}, needs "
                    f"{row.get('needs_upserted', 0)}, matches "
                    f"{row.get('products_matched', 0)}, unmet "
                    f"{row.get('unmet_opportunities', 0)}")
        st.markdown(f"- Sources OK: {json.dumps(row.get('sources_ok') or [])}")
        st.markdown(f"- Sources failed: "
                    f"{json.dumps(row.get('sources_failed') or [])}")
        sent = row.get("report_email_sent_at")
        if sent:
            st.success(f"Report email sent: {sent}")
        elif row.get("report_error"):
            st.error(f"Report email failed: {row['report_error']}")
        else:
            st.warning("Report email not yet sent today.")
    else:
        st.info("No research run recorded today yet.")
