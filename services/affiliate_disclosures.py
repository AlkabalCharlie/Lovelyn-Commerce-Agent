"""Affiliate disclosures required by merchant program terms."""
from urllib.parse import urlparse


AMAZON_ASSOCIATE_DISCLOSURE = (
    "As an Amazon Associate I earn from qualifying purchases."
)
AMAZON_DOMAINS = (
    "amazon.com", "amazon.co.uk", "amazon.ca", "amazon.com.au",
    "amazon.de", "amazon.fr", "amazon.it", "amazon.es", "amazon.co.jp",
    "amazon.in", "amazon.com.br", "amazon.com.mx", "amazon.nl",
    "amazon.se", "amazon.pl", "amazon.sg", "amazon.ae", "amazon.sa",
    "amazon.com.tr", "amazon.eg",
)


def is_amazon_associate_link(merchant: str, destination_url: str) -> bool:
    """Identify Amazon links by known merchant name or destination host."""
    if (merchant or "").strip().lower().startswith("amazon"):
        return True
    host = (urlparse(destination_url or "").hostname or "").lower()
    return host == "amzn.to" or any(
        host == domain or host.endswith("." + domain)
        for domain in AMAZON_DOMAINS
    )


def disclosure_for_affiliate(
    merchant: str, destination_url: str, generic_disclosure: str
) -> str:
    """Keep the existing disclosure and prepend Amazon's required wording."""
    if not is_amazon_associate_link(merchant, destination_url):
        return generic_disclosure
    if AMAZON_ASSOCIATE_DISCLOSURE in (generic_disclosure or ""):
        return generic_disclosure
    return " ".join(
        part for part in (AMAZON_ASSOCIATE_DISCLOSURE,
                          (generic_disclosure or "").strip())
        if part
    )
