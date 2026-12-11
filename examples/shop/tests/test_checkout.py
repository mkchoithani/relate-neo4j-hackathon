from shop.cart import Cart
from shop.checkout import checkout


def test_checkout_receipt():
    c = Cart(region="TX")
    c.add("hat", 15.0)
    r = checkout(c, "tok_test")
    assert r["total"] == "15.94 USD"
