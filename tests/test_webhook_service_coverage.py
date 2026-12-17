"""Additional coverage for webhook_service helpers, retry scheduling and dead-letter handling."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.webhook import WebhookDeliveryStatus
from app.services import webhook_service as ws


def test_scrub_redacts_and_truncates():
    out = ws._scrub_response_body("password=hunter2 ok")
    assert "hunter2" not in out
    assert "[REDACTED]" in out
    assert len(ws._scrub_response_body("a" * 2000)) == ws.RESPONSE_BODY_STORAGE_LIMIT


def test_scrub_redacts_stellar_secret():
    secret = "S" + "A" * 55
    assert secret not in ws._scrub_response_body(f"key {secret} end")


def test_scrub_leaves_plain_text():
    assert ws._scrub_response_body("hello") == "hello"


def test_get_retry_delays_parses_and_skips_blanks(monkeypatch):
    monkeypatch.setattr(ws, "settings", SimpleNamespace(WEBHOOK_RETRY_BASE_DELAYS="1, 5,,30"))
    assert ws._get_retry_delays() == [1, 5, 30]


def test_apply_jitter_none_returns_delay(monkeypatch):
    monkeypatch.setattr(ws, "settings", SimpleNamespace(WEBHOOK_RETRY_JITTER="none"))
    assert ws._apply_jitter(12.0) == 12.0


def test_apply_jitter_equal_and_full_bounds(monkeypatch):
    monkeypatch.setattr(ws, "settings", SimpleNamespace(WEBHOOK_RETRY_JITTER="equal"))
    for _ in range(20):
        assert 5.0 <= ws._apply_jitter(10.0) <= 15.0
    monkeypatch.setattr(ws, "settings", SimpleNamespace(WEBHOOK_RETRY_JITTER="full"))
    for _ in range(20):
        assert 1.0 <= ws._apply_jitter(10.0) <= 20.0


def test_dispatch_limiter_acquire_and_release():
    limiter = ws.WebhookDispatchLimiter(global_limit=1, per_webhook_limit=1)
    with limiter.acquire("w1"):
        pass
    # Released correctly, so it can be acquired again without blocking.
    with limiter.acquire("w1"):
        pass


def test_dispatch_limiter_clamps_limits_to_one():
    limiter = ws.WebhookDispatchLimiter(global_limit=0, per_webhook_limit=0)
    with limiter.acquire("w"):
        pass


def _db_returning(delivery):
    db = MagicMock()
    chain = db.query.return_value.filter.return_value
    chain.first.return_value = delivery
    chain.update.return_value = 1
    return db


def _delivery(status, attempts, webhook):
    return SimpleNamespace(
        id=uuid4(),
        status=status,
        attempt_count=attempts,
        webhook=webhook,
        next_retry_at=None,
        dead_lettered_at=None,
        delivered_at=None,
        updated_at=None,
    )


@pytest.fixture
def fixed_settings(monkeypatch):
    monkeypatch.setattr(
        ws,
        "settings",
        SimpleNamespace(WEBHOOK_RETRY_MAX_DELAY_SECONDS=100, WEBHOOK_RETRY_JITTER="none"),
    )
    monkeypatch.setattr(ws, "_get_retry_delays", lambda: [10, 20, 30])


def test_dispatch_missing_delivery_is_noop():
    db = _db_returning(None)
    ws.dispatch_delivery(db, uuid4())
    db.commit.assert_not_called()


@pytest.mark.parametrize("status", [WebhookDeliveryStatus.SUCCESS, WebhookDeliveryStatus.DEAD_LETTER])
def test_dispatch_skips_terminal_states(status):
    delivery = _delivery(status, 1, SimpleNamespace(id=uuid4(), max_retries=3, is_active=True))
    db = _db_returning(delivery)
    ws.dispatch_delivery(db, delivery.id)
    db.commit.assert_not_called()


def test_dispatch_skips_inactive_webhook():
    delivery = _delivery(
        WebhookDeliveryStatus.PENDING, 0, SimpleNamespace(id=uuid4(), max_retries=3, is_active=False)
    )
    db = _db_returning(delivery)
    ws.dispatch_delivery(db, delivery.id)
    db.commit.assert_not_called()


def test_dispatch_success_marks_delivered(monkeypatch, fixed_settings):
    webhook = SimpleNamespace(id=uuid4(), max_retries=3, is_active=True)
    delivery = _delivery(WebhookDeliveryStatus.PENDING, 1, webhook)
    monkeypatch.setattr(ws, "_attempt_delivery", lambda d, w: True)
    ws.dispatch_delivery(_db_returning(delivery), delivery.id)
    assert delivery.status == WebhookDeliveryStatus.SUCCESS
    assert delivery.delivered_at is not None
    assert delivery.next_retry_at is None


def test_dispatch_failure_schedules_retry(monkeypatch, fixed_settings):
    webhook = SimpleNamespace(id=uuid4(), max_retries=3, is_active=True)
    delivery = _delivery(WebhookDeliveryStatus.PENDING, 1, webhook)
    monkeypatch.setattr(ws, "_attempt_delivery", lambda d, w: False)
    ws.dispatch_delivery(_db_returning(delivery), delivery.id)
    assert delivery.status == WebhookDeliveryStatus.RETRYING
    assert delivery.next_retry_at > datetime.now(UTC)


def test_dispatch_retry_delay_capped_at_max(monkeypatch):
    monkeypatch.setattr(
        ws,
        "settings",
        SimpleNamespace(WEBHOOK_RETRY_MAX_DELAY_SECONDS=15, WEBHOOK_RETRY_JITTER="none"),
    )
    monkeypatch.setattr(ws, "_get_retry_delays", lambda: [10, 20, 30])
    webhook = SimpleNamespace(id=uuid4(), max_retries=3, is_active=True)
    delivery = _delivery(WebhookDeliveryStatus.PENDING, 3, webhook)
    monkeypatch.setattr(ws, "_attempt_delivery", lambda d, w: False)
    before = datetime.now(UTC)
    ws.dispatch_delivery(_db_returning(delivery), delivery.id)
    assert delivery.status == WebhookDeliveryStatus.RETRYING
    assert (delivery.next_retry_at - before).total_seconds() <= 16


def test_dispatch_exhausted_retries_dead_letters(monkeypatch, fixed_settings):
    webhook = SimpleNamespace(id=uuid4(), max_retries=3, is_active=True)
    delivery = _delivery(WebhookDeliveryStatus.PENDING, 4, webhook)
    monkeypatch.setattr(ws, "_attempt_delivery", lambda d, w: False)
    ws.dispatch_delivery(_db_returning(delivery), delivery.id)
    assert delivery.status == WebhookDeliveryStatus.DEAD_LETTER
    assert delivery.dead_lettered_at is not None
    assert delivery.next_retry_at is None


def test_dispatch_breaker_open_leaves_status(monkeypatch, fixed_settings):
    webhook = SimpleNamespace(id=uuid4(), max_retries=3, is_active=True)
    delivery = _delivery(WebhookDeliveryStatus.PENDING, 1, webhook)

    def _attempt(d, w):
        d.status = WebhookDeliveryStatus.BREAKER_OPEN
        return False

    monkeypatch.setattr(ws, "_attempt_delivery", _attempt)
    ws.dispatch_delivery(_db_returning(delivery), delivery.id)
    assert delivery.status == WebhookDeliveryStatus.BREAKER_OPEN


def test_replay_missing_delivery_returns_false():
    assert ws.replay_dead_letter_delivery(_db_returning(None), uuid4()) is False


def test_replay_rejects_non_dead_letter():
    delivery = _delivery(WebhookDeliveryStatus.SUCCESS, 1, None)
    db = _db_returning(delivery)
    assert ws.replay_dead_letter_delivery(db, delivery.id) is False
    db.commit.assert_not_called()


def test_replay_dead_letter_resets_state_and_dispatches(monkeypatch):
    delivery = _delivery(WebhookDeliveryStatus.DEAD_LETTER, 4, None)
    delivery.error_message = "boom"
    delivery.response_status_code = 500
    delivery.response_body = "x"
    delivery.dead_lettered_at = datetime.now(UTC)
    dispatched = []
    monkeypatch.setattr(ws, "dispatch_delivery", lambda db, did: dispatched.append(did))
    assert ws.replay_dead_letter_delivery(_db_returning(delivery), delivery.id) is True
    assert delivery.status == WebhookDeliveryStatus.PENDING
    assert delivery.attempt_count == 0
    assert delivery.error_message is None
    assert delivery.dead_lettered_at is None
    assert dispatched == [delivery.id]
