"""Back-office reporting."""
from .money import format_price
from .tax import tax_for


def tax_summary(orders: list, region: str) -> str:
    """Total tax collected across orders in a region."""
    return format_price(sum(tax_for(o, region) for o in orders))
