"""Evidence-led Amazon search ideas and promotion-channel guidance.

This module creates search queries from buyer needs, not product listings.
It never retrieves or invents ASINs, prices, ratings, availability, or links
tagged for affiliate commission.
"""
import json
import re
from urllib.parse import urlencode


AMAZON_MARKETPLACES = {
    "amazon.com": "www.amazon.com",
    "amazon.co.uk": "www.amazon.co.uk",
    "amazon.ca": "www.amazon.ca",
    "amazon.com.au": "www.amazon.com.au",
}

CATEGORY_RULES = (
    {
        "key": "pets",
        "label": "Pet supplies",
        "signals": ("dog", "dogs", "cat", "cats", "pet", "pets", "litter",
                    "leash", "crate", "grooming", "pet hair"),
        "search_terms": ("pet supplies", "grooming"),
    },
    {
        "key": "kitchen",
        "label": "Kitchen tools and storage",
        "signals": ("kitchen", "cookware", "cooking", "meal prep",
                    "food prep", "pantry", "knife", "coffee maker"),
        "search_terms": ("kitchen tools", "storage"),
    },
    {
        "key": "cleaning",
        "label": "Cleaning and laundry",
        "signals": ("cleaning supplies", "cleaning tools", "laundry",
                    "stain", "vacuum", "mop", "dust", "washing machine"),
        "search_terms": ("cleaning tools", "supplies"),
    },
    {
        "key": "garden_outdoors",
        "label": "Garden and outdoors",
        "signals": ("garden", "gardening", "plant", "plants", "camping",
                    "hiking", "outdoor gear", "yard"),
        "search_terms": ("gardening", "outdoor gear"),
    },
    {
        "key": "home_organization",
        "label": "Home storage and organization",
        "signals": ("home storage", "storage bins", "storage containers",
                    "pantry storage", "closet", "drawer", "clutter", "shelf",
                    "cable management", "entryway", "mudroom",
                    "organize my home", "organize my closet",
                    "organize my desk"),
        "search_terms": ("home storage", "organizer"),
    },
    {
        "key": "home_improvement",
        "label": "Home improvement and tools",
        "signals": ("home improvement", "repair", "drill", "hardware",
                    "plumbing", "power tools", "woodworking"),
        "search_terms": ("home repair", "tools"),
    },
    {
        "key": "fitness",
        "label": "Fitness equipment",
        "signals": ("workout equipment", "fitness gear", "gym", "exercise",
                    "running", "yoga mat", "dumbbell", "treadmill"),
        "search_terms": ("fitness equipment", "exercise"),
    },
    {
        "key": "travel",
        "label": "Travel accessories",
        "signals": ("travel", "luggage", "suitcase", "carry-on",
                    "packing cubes", "travel organizer"),
        "search_terms": ("travel accessories", "organizer"),
    },
    {
        "key": "camera_video_gear",
        "label": "Camera and video gear",
        "signals": ("camera", "tripod", "microphone", "ring light",
                    "filming equipment", "video recording"),
        "search_terms": ("camera accessories", "tripod", "lighting"),
    },
    {
        "key": "office_ergonomics",
        "label": "Office and desk accessories",
        "signals": ("office", "desk", "ergonomic", "keyboard",
                    "monitor stand", "office chair", "wrist rest"),
        "search_terms": ("desk accessories", "ergonomic"),
    },
    {
        "key": "crafts_hobbies",
        "label": "Craft and hobby supplies",
        "signals": ("sewing", "crochet", "knitting", "craft supplies",
                    "painting supplies", "woodworking tools"),
        "search_terms": ("craft supplies", "tools"),
    },
    {
        "key": "automotive",
        "label": "Automotive accessories",
        "signals": ("car accessory", "automotive", "vehicle", "tire",
                    "car detailing", "garage"),
        "search_terms": ("automotive accessories", "tools"),
    },
    {
        "key": "baby_parenting",
        "label": "Baby and parenting gear",
        "signals": ("baby", "toddler", "stroller", "diaper", "nursery"),
        "search_terms": ("baby gear", "parenting"),
    },
    {
        "key": "electronics_accessories",
        "label": "Electronics accessories",
        "signals": ("charger", "charging cable", "usb cable", "phone stand",
                    "phone mount", "headphones", "adapter"),
        "search_terms": ("electronics accessories", "charger"),
    },
    {
        "key": "beauty_personal_care",
        "label": "Beauty and personal-care tools",
        "signals": ("hair styling", "hair dryer", "makeup", "skincare",
                    "beauty", "nail care"),
        "search_terms": ("beauty tools", "personal care"),
    },
    {
        "key": "fashion_accessories",
        "label": "Fashion and accessories",
        "signals": ("clothing", "shoes", "outfit", "handbag", "jewelry",
                    "fashion"),
        "search_terms": ("fashion accessories", "clothing"),
    },
)

_QUERY_STOPWORDS = {
    "a", "about", "an", "and", "are", "as", "at", "be", "best", "buy",
    "can", "do", "does", "for", "from", "get", "help", "how", "i", "in",
    "is", "it", "looking", "me", "my", "need", "of", "on", "or", "product",
    "recommend", "should", "some", "something", "the", "to", "use", "what",
    "which", "with",
}

_VISUAL_CATEGORIES = {
    "kitchen", "cleaning", "garden_outdoors", "home_organization",
    "home_improvement", "crafts_hobbies", "beauty_personal_care",
    "fashion_accessories", "baby_parenting", "pets", "travel",
    "camera_video_gear",
}
_DEMONSTRATION_CATEGORIES = {
    "pets", "kitchen", "cleaning", "garden_outdoors", "home_improvement",
    "home_organization", "fitness", "travel", "camera_video_gear",
    "office_ergonomics", "crafts_hobbies", "automotive", "baby_parenting",
    "electronics_accessories", "beauty_personal_care", "fashion_accessories",
}


def _need_text(need: dict) -> str:
    features = need.get("desired_features") or []
    if isinstance(features, str):
        features = [features]
    return " ".join(str(value) for value in (
        need.get("title") or "",
        need.get("problem_description") or "",
        need.get("target_audience") or "",
        *features,
    )).lower()


def infer_physical_categories(need: dict) -> list[str]:
    """Return only product categories supported by words in the need."""
    text = _need_text(need)
    stored_categories = need.get("suggested_categories") or []
    if isinstance(stored_categories, str):
        try:
            stored_categories = json.loads(stored_categories)
        except ValueError:
            stored_categories = []
    if not isinstance(stored_categories, list):
        stored_categories = []
    stored_categories = set(str(key) for key in stored_categories)
    return [
        category["key"]
        for category in CATEGORY_RULES
        if category["key"] in stored_categories
        or any(re.search(rf"\b{re.escape(signal)}\b", text)
               for signal in category["signals"])
    ][:3]


def _focus_terms(need: dict) -> list[str]:
    title = (need.get("title") or "") + " " + (
        need.get("problem_description") or "")
    tokens = re.findall(r"[a-z0-9]+", title.lower())
    result = []
    for token in tokens:
        if len(token) < 3 or token in _QUERY_STOPWORDS or token in result:
            continue
        result.append(token)
        if len(result) == 4:
            break
    return result


def build_amazon_searches(
    need: dict, marketplace: str = "amazon.com"
) -> list[dict]:
    """Build untagged Amazon search URLs for evidenced physical categories."""
    host = AMAZON_MARKETPLACES.get((marketplace or "").lower())
    if not host:
        raise ValueError(f"Unsupported Amazon marketplace: {marketplace}")

    categories = infer_physical_categories(need)
    focus_terms = _focus_terms(need)
    searches = []
    for key in categories:
        category = next(row for row in CATEGORY_RULES if row["key"] == key)
        query_terms = []
        for token in focus_terms + list(category["search_terms"]):
            if token not in query_terms:
                query_terms.append(token)
            if len(query_terms) == 8:
                break
        query = " ".join(query_terms)
        searches.append({
            "category": key,
            "category_label": category["label"],
            "query": query,
            "url": f"https://{host}/s?{urlencode({'k': query})}",
        })
    return searches


def build_category_searches(marketplace: str = "amazon.com") -> list[dict]:
    """Build broad exploratory search links, explicitly not demand-backed."""
    host = AMAZON_MARKETPLACES.get((marketplace or "").lower())
    if not host:
        raise ValueError(f"Unsupported Amazon marketplace: {marketplace}")

    return [
        {
            "category": category["key"],
            "category_label": category["label"],
            "query": " ".join(category["search_terms"]),
            "url": (f"https://{host}/s?"
                    f"{urlencode({'k': ' '.join(category['search_terms'])})}"),
        }
        for category in CATEGORY_RULES
    ]


def recommend_promotion_channels(need: dict) -> list[dict]:
    """Recommend channel formats, not guaranteed reach or conversion."""
    categories = set(infer_physical_categories(need))
    if not categories:
        return []

    channels = []
    if categories & _DEMONSTRATION_CATEGORIES:
        channels.append({
            "name": "YouTube Shorts",
            "fit": "High",
            "reason": "A short, factual demonstration can show the use case "
                      "and result without relying on listing claims.",
            "readiness": "Lovelyn has a Shorts workflow; this lead still needs "
                         "a verified product, tracked link, and approved campaign.",
        })
    if categories & _VISUAL_CATEGORIES:
        channels.append({
            "name": "Pinterest organic Pins",
            "fit": "Potentially high",
            "reason": "Visual how-to and comparison content fits this category.",
            "readiness": "Use original editorial content and check current "
                         "affiliate-link rules. Pinterest's Merchant Guidelines "
                         "exclude affiliate marketers from merchant features, "
                         "so do not treat this as a Product Pin/catalog listing.",
        })
    channels.append({
        "name": "SEO buyer guide",
        "fit": "High",
        "reason": "A comparison or problem-solving guide can answer the "
                  "search intent before linking to verified options.",
        "readiness": "Publish only with owner-verified product facts and a "
                     "clear affiliate disclosure.",
    })
    channels.append({
        "name": "Reddit and other communities",
        "fit": "Caution",
        "reason": "Useful for listening and answering genuine questions, not "
                  "for dropping repeated promotional links.",
        "readiness": "Manual participation only; follow each community's rules.",
    })
    return channels
