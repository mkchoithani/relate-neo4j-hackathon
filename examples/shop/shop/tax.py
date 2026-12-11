"""Sales tax by region."""
from .money import apply_rate

RATES = {"CA": 0.0725, "NY": 0.04, "TX": 0.0625}


def tax_for(subtotal: float, region: str) -> float:
    """Sales tax owed on a subtotal in a region."""
    return apply_rate(subtotal, RATES.get(region, 0.0))
