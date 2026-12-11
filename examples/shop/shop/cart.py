"""Shopping cart."""
from dataclasses import dataclass, field

from .discounts import coupon_discount, loyalty_discount
from .money import round_cents
from .tax import tax_for


@dataclass
class Item:
    sku: str
    price: float
    qty: int = 1


@dataclass
class Cart:
    """A customer's cart."""
    region: str = "CA"
    items: list = field(default_factory=list)
    coupon: str = ""
    points: int = 0

    def add(self, sku: str, price: float, qty: int = 1):
        """Add an item to the cart."""
        self.items.append(Item(sku, price, qty))

    def subtotal(self) -> float:
        """Sum of item prices before discounts and tax."""
        return round_cents(sum(i.price * i.qty for i in self.items))

    def discount(self) -> float:
        """Best of coupon and loyalty discount."""
        s = self.subtotal()
        return max(coupon_discount(s, self.coupon), loyalty_discount(s, self.points))

    def total(self) -> float:
        """What the customer pays: subtotal minus discount plus tax."""
        net = self.subtotal() - self.discount()
        return round_cents(net + tax_for(net, self.region))
