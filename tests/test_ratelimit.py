from relay.ratelimit import PRUNE_THRESHOLD, RateLimiter


def test_window():
    limiter = RateLimiter(2, 10)
    assert limiter.allow("a", now=0)
    assert limiter.allow("a", now=1)
    assert not limiter.allow("a", now=2)
    assert limiter.retry_after("a", now=2) == 8
    assert limiter.allow("b", now=2)
    assert limiter.allow("a", now=10)


def test_idle_keys_are_dropped_when_there_are_many():
    limiter = RateLimiter(1, 10)
    for number in range(PRUNE_THRESHOLD + 1):
        limiter.allow(str(number), now=0)

    limiter.allow("new", now=100)

    assert list(limiter._hits) == ["new"]
