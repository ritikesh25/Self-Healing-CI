def ranking(scores: dict[str, int]) -> list[str]:
    """Return the names ordered by score."""
    return sorted(scores, key=scores.get, reverse=True)
