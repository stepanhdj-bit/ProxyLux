import pytest

from app.utils.retry import async_retry


class Boom(Exception):
    pass


async def test_retries_transient_then_succeeds():
    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 2:
            raise Boom("transient")
        return "ok"

    result = await async_retry(flaky, attempts=5, base_delay=0.001, jitter=False,
                               is_retryable=lambda e: isinstance(e, Boom))
    assert result == "ok"
    assert calls["n"] == 2


async def test_permanent_error_not_retried():
    calls = {"n": 0}

    async def failing():
        calls["n"] += 1
        raise Boom("permanent")

    with pytest.raises(Boom):
        await async_retry(failing, attempts=5, base_delay=0.001, jitter=False,
                          is_retryable=lambda e: False)
    assert calls["n"] == 1


async def test_exhaustion_raises_original_error():
    calls = {"n": 0}

    async def always_fails():
        calls["n"] += 1
        raise Boom("always")

    with pytest.raises(Boom):
        await async_retry(always_fails, attempts=3, base_delay=0.001, jitter=False,
                          is_retryable=lambda e: True)
    assert calls["n"] == 3


async def test_default_predicate_treats_provider_temporary_as_retryable():
    from app.integrations.providers.errors import ProviderTemporaryError

    calls = {"n": 0}

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ProviderTemporaryError("temp")
        return "ok"

    result = await async_retry(flaky, attempts=4, base_delay=0.001, jitter=False)
    assert result == "ok"
    assert calls["n"] == 3
