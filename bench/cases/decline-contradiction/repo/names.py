def initials(name: str) -> str:
    """Return the upper-case initials of a name."""
    return "".join(part[0].upper() for part in name.split())
