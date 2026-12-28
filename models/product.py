"""Product domain model and input validation rules."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Optional
from urllib.parse import urlparse

VALID_REVENUE_MODELS = ("affiliate", "owned", "both")
VALID_STATUSES = ("new", "researching", "approved", "rejected", "archived")


class ProductValidationError(ValueError):
    """Raised when product input fails validation."""


def is_valid_price_text(value: str) -> bool:
    """Validate a positive display price with a currency symbol or code."""
    currency = r"(?:[A-Za-z]{3}|[$£€¥])"
    match = re.fullmatch(
        rf"\s*(?:({currency})\s*)?(\d+(?:\.\d{{1,4}})?)(?:\s*({currency}))?\s*",
        value or "", flags=re.IGNORECASE)
    if not match or not (match.group(1) or match.group(3)):
        return False
    try:
        amount = Decimal(match.group(2))
    except InvalidOperation:
        return False
    return amount.is_finite() and amount > 0


def validate_product_url(url: str) -> str:
    if not isinstance(url, str):
        raise ProductValidationError("URL must be text.")
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ProductValidationError("Only http and https URLs are allowed.")
    if not parsed.netloc:
        raise ProductValidationError("URL must include a domain name.")
    return cleaned


def validate_affiliate_url(url: Optional[str]) -> Optional[str]:
    """Affiliate/tracking link must be http(s) and not bare (a tag or query is expected)."""
    if url is None or not str(url).strip():
        return None
    cleaned = str(url).strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ProductValidationError("Affiliate URL must be http(s).")
    if not parsed.netloc:
        raise ProductValidationError("Affiliate URL must include a domain.")
    return cleaned


def validate_revenue_model(model: str) -> str:
    if model not in VALID_REVENUE_MODELS:
        raise ProductValidationError(
            f"Revenue model must be one of {VALID_REVENUE_MODELS}."
        )
    return model


def validate_status(status: str) -> str:
    if status not in VALID_STATUSES:
        raise ProductValidationError(f"Status must be one of {VALID_STATUSES}.")
    return status


@dataclass
class Product:
    url: str
    name: str
    revenue_model: str
    status: str = "new"
    merchant: str = "Unknown"
    image_url: Optional[str] = None
    description: Optional[str] = None
    price: Optional[str] = None
    affiliate_url: Optional[str] = None
    enrich_attempted: bool = False
    opportunity_score: Optional[int] = None
    score_reasoning: Optional[str] = None
    id: Optional[str] = None
    created_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        self.url = validate_product_url(self.url)
        self.name = (self.name or "").strip() or "Unnamed product"
        self.affiliate_url = validate_affiliate_url(self.affiliate_url)
        self.revenue_model = validate_revenue_model(self.revenue_model)
        self.status = validate_status(self.status)