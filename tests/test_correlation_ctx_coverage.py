import asyncio
import uuid

from app.utils.correlation_ctx import (
    correlation_id_var,
    generate_correlation_id,
    get_correlation_id,
    get_or_generate_correlation_id,
    set_correlation_id,
)


def _isolated(coro_fn):
    return asyncio.run(coro_fn())


def test_default_is_none():
    async def body():
        return get_correlation_id()

    assert _isolated(body) is None


def test_set_then_get():
    async def body():
        set_correlation_id("abc")
        return get_correlation_id()

    assert _isolated(body) == "abc"


def test_generate_is_valid_unique_uuid():
    a, b = generate_correlation_id(), generate_correlation_id()
    assert a != b
    assert str(uuid.UUID(a)) == a


def test_get_or_generate_creates_and_persists():
    async def body():
        first = get_or_generate_correlation_id()
        return first, get_or_generate_correlation_id(), get_correlation_id()

    first, second, current = _isolated(body)
    assert first == second == current
    uuid.UUID(first)


def test_get_or_generate_keeps_existing():
    async def body():
        set_correlation_id("existing")
        return get_or_generate_correlation_id()

    assert _isolated(body) == "existing"


def test_reset_token_restores_previous():
    async def body():
        token = correlation_id_var.set("temp")
        correlation_id_var.reset(token)
        return get_correlation_id()

    assert _isolated(body) is None


def test_tasks_are_isolated():
    async def child(value):
        set_correlation_id(value)
        await asyncio.sleep(0)
        return get_correlation_id()

    async def body():
        return await asyncio.gather(child("a"), child("b"))

    assert _isolated(body) == ["a", "b"]
