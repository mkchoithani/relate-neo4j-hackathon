from shop.cart import Cart


def test_subtotal():
    c = Cart()
    c.add("tee", 20.0, 2)
    assert c.subtotal() == 40.0


def test_total_with_coupon():
    c = Cart(region="NY", coupon="welcome10")
    c.add("mug", 10.0)
    assert c.total() == 9.36
