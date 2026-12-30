def endpoint(base: str, path: str) -> str:
    """Join a base URL and a path with exactly one slash."""
    return base.rstrip("/") + "/" + path.lstrip("/")
