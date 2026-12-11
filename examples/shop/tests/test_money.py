from shop.money import format_price, round_cents


def test_round_cents():
    assert round_cents(1.006) == 1.01


def test_format_price():
    assert format_price(3) == "3.00 USD"
