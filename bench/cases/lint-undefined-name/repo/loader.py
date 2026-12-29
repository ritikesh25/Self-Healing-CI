import json


def load(text: str) -> dict:
    """Parse a JSON object. Anything else raises a ValueError naming its type."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"expected an object, got {type(value).__name__}")
    return data
