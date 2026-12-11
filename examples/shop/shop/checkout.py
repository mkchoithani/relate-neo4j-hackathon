"""Checkout and refunds: the code that touches real money."""
from .cart import Cart
from .money import format_price, round_cents
from .payments import charge_card, refund_card


def checkout(cart: Cart, card_token: str) -> dict:
    """Charge the customer for their cart and return a receipt."""
    amount = cart.total()
    charge_id = charge_card(card_token, amount)
    return receipt(charge_id, amount)


def receipt(charge_id: str, amount: float) -> dict:
    """Receipt shown to the customer."""
    return {"charge": charge_id, "total": format_price(amount)}


def partial_refund(charge_id: str, amount: float, fraction: float) -> str:
    """Refund part of a charge, e.g. one returned item."""
    return refund_card(charge_id, round_cents(amount * fraction))
