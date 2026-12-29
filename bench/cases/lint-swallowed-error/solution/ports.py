import os


def parse_port(text: str | None, default: int = 8080) -> int:
    """Return the port in `text`, or `default` if it is None or not a number.

    A number outside 1-65535 raises ValueError.
    """
    try:
        port = int(text)
    except (TypeError, ValueError):
        return default
    if not 1 <= port <= 65535:
        raise ValueError(f"port out of range: {port}")
    return port


def from_env() -> int:
    return parse_port(os.environ.get("APP_PORT"))
