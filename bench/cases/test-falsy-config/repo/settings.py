DEFAULTS = {"retries": 3, "verbose": True, "prefix": "app", "timeout": 30}


def merge(overrides: dict) -> dict:
    """Overlay `overrides` on DEFAULTS. A value of None means "use the default"."""
    unknown = set(overrides) - set(DEFAULTS)
    if unknown:
        raise KeyError(", ".join(sorted(unknown)))
    return {key: overrides.get(key) or default for key, default in DEFAULTS.items()}
