def page_count(total: int, size: int) -> int:
    """Number of pages needed to show `total` items, `size` per page."""
    if size < 1:
        raise ValueError("size must be positive")
    return (total + size - 1) // size


def page(items: list, number: int, size: int) -> list:
    """Return page `number`, counted from 1. Pages past the end raise IndexError."""
    if not 1 <= number <= page_count(len(items), size):
        raise IndexError(f"no page {number}")
    return items[(number - 1) * size : number * size]
