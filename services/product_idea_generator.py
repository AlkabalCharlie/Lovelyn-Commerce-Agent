"""Turn recurring buyer needs into low-cost digital-product hypotheses.

These are research briefs, not claims that a product will sell. The brief
reuses observed demand evidence and leaves pricing and product facts to the
owner.
"""


def as_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        import json
        try:
            parsed = json.loads(value)
        except ValueError:
            return [value.strip()] if value.strip() else []
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    return []


def build_product_idea(need: dict) -> dict | None:
    """Build one evidence-backed, editable idea for a repeated buyer need."""
    evidence_count = int(need.get("evidence_count") or 0)
    intent_score = int(need.get("intent_score") or 0)
    if evidence_count < 2 or intent_score < 40:
        return None

    need_title = (need.get("title") or "").strip()
    problem = (need.get("problem_description") or need_title).strip()
    if not need_title or not problem:
        return None

    features = as_list(need.get("desired_features"))
    feature_text = " ".join(features).lower()
    if any(word in feature_text for word in (
            "spreadsheet", "calculator", "formula", "tracker", "tracking",
            "template", "track")):
        product_format = "Editable worksheet or spreadsheet template"
    elif any(word in feature_text for word in (
            "checklist", "plan", "planner", "step-by-step", "routine")):
        product_format = "Printable checklist and short implementation guide"
    else:
        product_format = "Short practical guide with a fill-in worksheet"

    outline = [
        f"Explain the recurring problem: {problem[:300]}",
    ]
    if features:
        outline.append("Address the requested features: " +
                       "; ".join(features[:5]))
    else:
        outline.append("Ask target buyers which concrete steps or fields they need "
                       "before building the full product.")
    outline.append("Include a one-page quick-start and an example only after "
                   "the owner verifies its accuracy.")

    audience = (need.get("target_audience") or "").strip()
    source_urls = as_list(need.get("source_urls"))
    return {
        "need_id": str(need["id"]),
        "title": f"{need_title[:100]} — starter product hypothesis",
        "problem": problem[:1000],
        "target_audience": audience[:300],
        "proposed_format": product_format,
        "desired_features": features[:8],
        "outline": outline,
        "intent_score": intent_score,
        "confidence": need.get("confidence") or "low",
        "evidence_count": evidence_count,
        "source_urls": source_urls[:12],
        "price_sensitivity": (need.get("price_sensitivity") or "").strip(),
        "latest_evidence_at": need.get("latest_evidence_at"),
    }
