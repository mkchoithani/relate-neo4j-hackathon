"""Coupon and loyalty discounts."""
from .money import apply_rate, round_cents

COUPONS = {"WELCOME10": 0.10, "VIP25": 0.25}


def coupon_discount(subtotal: float, code: str) -> float:
    """Discount amount for a coupon code."""
    return apply_rate(subtotal, COUPONS.get(code.upper(), 0.0))


def loyalty_discount(subtotal: float, points: int) -> float:
    """Each 100 loyalty points take one dollar off, capped at 20% of the order."""
    return round_cents(min(points // 100, subtotal * 0.2))


def legacy_discount(subtotal: float) -> float:
    """Old holiday promo. Nothing uses this any more."""
    return apply_rate(subtotal, 0.05)
