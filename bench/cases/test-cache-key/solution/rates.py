import functools

_cache = {}


def cached(func):
    """Cache results per distinct call, positional and keyword arguments included."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        key = (func.__name__, args, frozenset(kwargs.items()))
        if key not in _cache:
            _cache[key] = func(*args, **kwargs)
        return _cache[key]

    return wrapper


@cached
def convert(cents, *, rate=1):
    return cents * rate
