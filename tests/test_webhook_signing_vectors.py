"""Fixed vector a webhook consumer can reproduce in any language."""

import hashlib
import hmac

from app.services.webhook_signing import sign_payload_v1, sign_payload_v2, verify_signature_v2

SECRET = "whsec_example"
PAYLOAD = '{"event":"outage.created"}'
TIMESTAMP = "2026-01-01T00:00:00+00:00"


def _hmac(message: str) -> str:
    return hmac.new(SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()


def test_v1_signs_the_payload_only():
    assert sign_payload_v1(SECRET, PAYLOAD) == _hmac(PAYLOAD)


def test_v2_signs_timestamp_dot_payload():
    signature = sign_payload_v2(SECRET, PAYLOAD, TIMESTAMP)
    assert signature == _hmac(f"{TIMESTAMP}.{PAYLOAD}")
    assert not verify_signature_v2(SECRET, PAYLOAD, signature, "2026-01-01T00:00:01+00:00")
