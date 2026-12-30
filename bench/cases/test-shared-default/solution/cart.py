class Cart:
    """A shopping cart. It starts with a copy of `items`, so the caller's list never changes."""

    def __init__(self, items=None):
        self.items = list(items or [])

    def add(self, name, price):
        self.items.append((name, price))

    def total(self):
        return sum(price for _, price in self.items)
