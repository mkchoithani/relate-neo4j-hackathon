"""Money helpers. Everything with a price ends up here."""


def round_cents(amount: float) -> float:
    """Round to whole cents, half up."""
    return int(amount * 100 + 0.5) / 100


def apply_rate(amount: float, rate: float) -> float:
    """Multiply by a rate and round to cents."""
    return round_cents(amount * rate)


def format_price(amount: float, currency: str = "USD") -> str:
    """Human-readable price string."""
    return f"{round_cents(amount):.2f} {currency}"
