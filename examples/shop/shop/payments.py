"""Fake payment gateway."""
import uuid


def charge_card(token: str, amount: float) -> str:
    """Charge a card token; returns a charge id."""
    if amount <= 0:
        raise ValueError("amount must be positive")
    return f"ch_{uuid.uuid4().hex[:8]}"


def refund_card(charge_id: str, amount: float) -> str:
    """Refund an existing charge."""
    return f"re_{charge_id[3:]}_{int(amount * 100)}"
