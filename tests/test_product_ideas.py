from services.digital_product_assets import (
    build_short_package, can_publish_product_assets)
from services.product_idea_generator import build_product_idea
from services.product_idea_generator import as_list
from models.product import is_valid_price_text


def _need(**overrides):
    need = {
        "id": "need-1",
        "title": "A weekly budget worksheet",
        "problem_description": "People want a simpler way to plan weekly spending.",
        "target_audience": "people planning a weekly household budget",
        "desired_features": ["weekly spending categories", "printable template"],
        "intent_score": 68,
        "confidence": "medium",
        "evidence_count": 3,
        "source_urls": ["https://example.com/thread-1",
                        "https://example.com/thread-2"],
        "price_sensitivity": "under $10",
    }
    need.update(overrides)
    return need


def test_product_idea_is_supported_by_repeated_need_and_preserves_evidence():
    idea = build_product_idea(_need())

    assert idea["need_id"] == "need-1"
    assert "worksheet" in idea["proposed_format"].lower()
    assert idea["desired_features"] == [
        "weekly spending categories", "printable template"]
    assert idea["source_urls"] == [
        "https://example.com/thread-1", "https://example.com/thread-2"]
    assert idea["price_sensitivity"] == "under $10"
    assert "guaranteed" not in str(idea).lower()


def test_single_source_or_weak_need_does_not_become_product_idea():
    assert build_product_idea(_need(evidence_count=1)) is None
    assert build_product_idea(_need(intent_score=39)) is None


def test_json_list_helper_accepts_native_jsonb_and_encoded_values():
    values = ["https://example.com/evidence", "another source"]
    assert as_list(values) == values
    assert as_list('["first", "second"]') == ["first", "second"]
    assert as_list(None) == []


def test_price_requires_a_positive_amount_and_currency():
    assert is_valid_price_text("$7.00")
    assert is_valid_price_text("7.125 EUR")
    assert not is_valid_price_text("7.00")
    assert not is_valid_price_text("USD 0")
    assert not is_valid_price_text("USD 7.12345")
    assert not is_valid_price_text("not a price")


def test_short_package_requires_owner_created_product_and_verified_facts():
    idea = {
        "id": "idea-1",
        "status": "product_created",
        "campaign_id": "campaign-1",
        "problem": "Planning weekly spending feels difficult.",
        "created_product_name": "Weekly Budget Sheet",
        "created_product_price": "$7.00",
        "verified_facts": [
            "One-page printable PDF",
            "Includes 5 weekly spending categories",
        ],
    }
    package = build_short_package(
        idea, "https://lovelyn.example/campaign-campaign-1.html")

    assert package is not None
    assert package["disclosure"].startswith("Disclosure: this is our own")
    assert package["scenes"][2]["narration"] == (
        "One-page printable PDF Includes 5 weekly spending categories")
    assert "$7.00" in package["scenes"][3]["narration"]
    assert "guaranteed" not in str(package).lower()

    assert build_short_package(
        {**idea, "status": "approved"},
        "https://lovelyn.example/campaign-campaign-1.html") is None
    assert build_short_package(
        {**idea, "verified_facts": []},
        "https://lovelyn.example/campaign-campaign-1.html") is None


def test_promotion_assets_wait_for_a_published_authorized_campaign():
    idea = {
        "status": "product_created",
        "campaign_id": "campaign-1",
        "campaign_status": "published",
    }
    assert can_publish_product_assets(idea, promotion_authorized=True)
    assert not can_publish_product_assets(idea, promotion_authorized=False)
    assert not can_publish_product_assets(
        {**idea, "campaign_status": "approved"}, promotion_authorized=True)


def test_reddit_search_spreads_call_budget_across_buyer_phrases():
    from services.buyer_sources import search_reddit

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"data": {"children": []}}

    class Session:
        def __init__(self):
            self.urls = []

        def get(self, url, **kwargs):
            self.urls.append(url)
            return Response()

    session = Session()
    search_reddit(
        ["template for", "spreadsheet to track"],
        subreddits=["personalfinance", "smallbusiness"],
        session=session, max_calls=2, sleep_fn=lambda _: None)

    assert len(session.urls) == 2
    assert "q=template+for" in session.urls[0]
    assert "q=spreadsheet+to+track" in session.urls[1]
