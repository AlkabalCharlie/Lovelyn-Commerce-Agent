"""Fact-bounded launch assets for owner-created digital products."""


OWNED_PRODUCT_DISCLOSURE = (
    "Disclosure: this is our own product; we receive the proceeds if you buy."
)


def can_publish_product_assets(idea: dict, promotion_authorized: bool) -> bool:
    """Require a live campaign page as well as explicit promotion approval."""
    return bool(
        idea.get("status") == "product_created"
        and idea.get("campaign_id")
        and idea.get("campaign_status") == "published"
        and promotion_authorized
    )


def build_short_package(idea: dict, campaign_url: str) -> dict | None:
    """Create a Shorts script only from owner-verified product facts."""
    facts = idea.get("verified_facts") or []
    if isinstance(facts, str):
        import json
        try:
            facts = json.loads(facts)
        except ValueError:
            return None
    facts = [str(fact).strip() for fact in facts
             if str(fact).strip()] if isinstance(facts, list) else []
    name = (idea.get("created_product_name") or "").strip()
    problem = (idea.get("problem") or "").strip()
    price = (idea.get("created_product_price") or "").strip()
    if (idea.get("status") != "product_created" or not idea.get("campaign_id")
            or not name or not problem or len(facts) < 2 or not price
            or not campaign_url.startswith(("http://", "https://"))):
        return None

    fact_lines = facts[:4]
    package = {
        "format_type": "youtube_shorts_script",
        "origin": "owner_created_product",
        "product_idea_id": str(idea["id"]),
        "title": f"{name}: what is actually included",
        "hook": f"Need help with {problem[:120]}? Here is a practical option.",
        "scenes": [
            {
                "scene": 1, "duration_s": 7,
                "on_screen": problem[:140],
                "narration": f"Working on this problem: {problem[:220]}",
            },
            {
                "scene": 2, "duration_s": 10,
                "on_screen": name[:100],
                "narration": f"This is {name}. Here is what the product includes.",
            },
            {
                "scene": 3, "duration_s": 15,
                "on_screen": "\n".join(fact_lines[:3]),
                "narration": " ".join(fact_lines[:3]),
            },
            {
                "scene": 4, "duration_s": 10,
                "on_screen": f"{price} | Details in the description",
                "narration": (f"The listed price is {price}. See the details "
                              f"at the link. {OWNED_PRODUCT_DISCLOSURE}"),
            },
        ],
        "captions": "\n".join(fact_lines),
        "description": (f"{name}\n\nWhat is included:\n"
                        + "\n".join(f"- {fact}" for fact in fact_lines)
                        + f"\n\nPrice: {price}\n{OWNED_PRODUCT_DISCLOSURE}\n"
                        + campaign_url),
        "tags": ["digital product"],
        "campaign_url": campaign_url,
        "disclosure": OWNED_PRODUCT_DISCLOSURE,
    }
    return package
