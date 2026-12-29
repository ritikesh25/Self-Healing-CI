def build(names: list[str]) -> dict:
    """Return one greeting function per name."""
    handlers = {}
    for name in names:
        def greet():
            return f"hello {name}"

        handlers[name] = greet
    return handlers
