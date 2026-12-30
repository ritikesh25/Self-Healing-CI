def ordinal(n: int) -> str:
    """Return the English ordinal of a positive number, such as 1st, 2nd, 3rd or 4th."""
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
