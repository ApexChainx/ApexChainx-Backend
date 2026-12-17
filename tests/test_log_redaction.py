from app.middleware.redaction import redact_text


def test_redacts_credentials():
    text = redact_text("Authorization: Bearer abc.def password=hunter2 postgresql://app:pw@db/x")
    assert "abc.def" not in text
    assert "hunter2" not in text
    assert ":pw@" not in text


def test_leaves_ordinary_text_alone():
    assert redact_text("outage-001 not found") == "outage-001 not found"
