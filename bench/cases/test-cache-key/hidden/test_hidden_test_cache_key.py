from rates import cached


def test_keyword_order_does_not_matter():
    calls = []

    @cached
    def add(*, a, b):
        calls.append((a, b))
        return a + b

    assert add(a=1, b=2) == add(b=2, a=1) == 3
    assert len(calls) == 1


def test_still_caches():
    calls = []

    @cached
    def double(x, *, plus=0):
        calls.append(x)
        return 2 * x + plus

    assert (double(2), double(2), double(2, plus=1)) == (4, 4, 5)
    assert len(calls) == 2
