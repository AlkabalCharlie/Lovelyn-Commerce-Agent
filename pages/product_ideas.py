"""Owner-reviewed digital product ideas derived from repeated buyer needs."""
from urllib.parse import urlparse

import streamlit as st

from core.security import require_login
from database.buyer_repositories import ProductIdeaRepository
from models.product import Product, is_valid_price_text
from services.campaign_generator import generate_campaign
from services.merchant_identifier import identify_merchant

if not require_login():
    st.error("Owner authentication required.")
    st.stop()

st.title("Digital Product Ideas")
st.caption(
    "Evidence-backed product hypotheses from recurring buyer needs, not "
    "guaranteed winners. Approve an idea only if you can make a useful product "
    "at no upfront cost; you create and verify the actual product."
)

repo = ProductIdeaRepository()
try:
    ideas = repo.list_ideas()
except Exception as exc:
    st.error("Could not load product ideas. Run "
             "database/migrations/product_ideas.sql after buyer_intelligence.sql.")
    print(f"Product idea list failed: {type(exc).__name__}: {exc}")
    st.stop()

if not ideas:
    st.info("No product ideas yet. The daily buyer-intelligence run creates "
            "proposals from unmet needs supported by at least two discussions.")
    st.stop()


def _as_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        import json
        try:
            parsed = json.loads(value)
        except ValueError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


for idea in ideas:
    title = idea["title"]
    with st.container(border=True):
        st.subheader(title)
        st.caption(
            f"Demand score: {idea['intent_score']}/100 | "
            f"Independent discussions: {idea['evidence_count']} | "
            f"Confidence: {idea['confidence']} | "
            f"Status: {idea['status']}"
        )
        st.markdown(f"**Problem observed:** {idea['problem']}")
        st.markdown(f"**Potential audience:** {idea['target_audience'] or 'Needs owner review'}")
        st.markdown(f"**Low-cost format hypothesis:** {idea['proposed_format']}")
        features = _as_list(idea.get("desired_features"))
        if features:
            st.markdown("**Requested features:** " + "; ".join(features))
        outline = _as_list(idea.get("outline"))
        if outline:
            st.markdown("**Possible first version:**")
            for item in outline:
                st.markdown(f"- {item}")
        if idea.get("price_sensitivity"):
            st.markdown(f"**Observed price signal:** {idea['price_sensitivity']}")
        st.caption(
            "This is a product hypothesis. Demand evidence does not prove "
            "buyers will pay or that the proposed format is right."
        )

        source_urls = _as_list(idea.get("source_urls"))
        if source_urls:
            with st.expander("Buyer evidence"):
                for index, url in enumerate(source_urls, 1):
                    parsed = urlparse(str(url))
                    if parsed.scheme in ("http", "https") and parsed.netloc:
                        st.markdown(f"{index}. [{url}]({url})")

        if idea["status"] == "proposed":
            approve_col, reject_col = st.columns(2)
            if approve_col.button("Approve idea for a small test",
                                  key=f"approve_{idea['id']}"):
                if repo.set_review_status(idea["id"], "approved"):
                    st.rerun()
                st.error("The idea was not updated; refresh and try again.")
            if reject_col.button("Reject", key=f"reject_{idea['id']}"):
                if repo.set_review_status(idea["id"], "rejected"):
                    st.rerun()
                st.error("The idea was not updated; refresh and try again.")

        elif idea["status"] == "approved":
            st.markdown("**When your product is ready on Payhip, Gumroad, or "
                        "another checkout, enter its real listing details below.**")
            with st.form(f"create_{idea['id']}"):
                product_name = st.text_input(
                    "Product name", value=title.split(" — ")[0][:120],
                    key=f"name_{idea['id']}")
                product_url = st.text_input(
                    "Public product/listing URL",
                    placeholder="https://example.com/product",
                    key=f"url_{idea['id']}")
                checkout_url = st.text_input(
                    "Checkout URL", placeholder="https://payhip.com/b/...",
                    key=f"checkout_{idea['id']}")
                price = st.text_input(
                    "Price (include currency, for example $7.00)",
                    key=f"price_{idea['id']}")
                facts_text = st.text_area(
                    "Verified product facts (one true, visible deliverable per line)",
                    placeholder="PDF workbook with 5 fill-in worksheets\n"
                                "One-time purchase; no subscription",
                    key=f"facts_{idea['id']}")
                submitted = st.form_submit_button("Create product record and draft campaign")

            if submitted:
                facts = [line.strip().lstrip("-* ").strip()
                         for line in facts_text.splitlines() if line.strip()]
                if not product_name.strip():
                    st.error("Enter the actual product name.")
                elif not is_valid_price_text(price):
                    st.error("Enter a positive price with its currency.")
                elif len(facts) < 2:
                    st.error("Enter at least two verified product facts.")
                else:
                    try:
                        product = Product(
                            url=product_url,
                            name=product_name.strip(),
                            revenue_model="owned",
                            status="approved",
                            merchant=identify_merchant(product_url),
                            description="\n".join(facts),
                            price=price.strip(),
                            affiliate_url=checkout_url,
                        )
                        campaign = generate_campaign(
                            product.name, product.merchant, "Awareness",
                            product.description, product.price)
                        product_id, campaign_id = repo.create_product_for_idea(
                            idea["id"], product, campaign, facts)
                        st.success(
                            f"Created product {product_id} and draft campaign "
                            f"{campaign_id}. Review the copy in Campaigns, then "
                            "approve and authorize promotion there.")
                        st.rerun()
                    except Exception as exc:
                        st.error("Could not create the product draft. "
                                 "Check the URLs, migration, and database logs.")
                        print(f"Product idea launch failed: {type(exc).__name__}: {exc}")

        elif idea["status"] == "product_created":
            st.success(
                f"Product: {idea.get('created_product_name') or 'created'} | "
                f"Campaign: {idea.get('campaign_status') or 'draft'}"
            )
            st.info("Promotion remains owner-gated. Review the campaign, then "
                    "approve it, grant promotion authorization, and publish its "
                    "campaign page in Campaigns. Once the page is live and "
                    "authorized, the agent can prepare a fact-bounded Short and "
                    "distribute it through configured channels.")
