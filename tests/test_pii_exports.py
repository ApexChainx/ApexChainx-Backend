from app.sla_operations.services.export_preparation import prepare_export_dataset
from app.utils import exporter

RAW_VALUES = ("jane@example.com", "08145549926", "bob@example.org", "key-value-123")


def _records():
    return [
        {
            "id": 1,
            "email": "jane@example.com",
            "phone": "08145549926",
            "password_hash": "abc",
            "description": "call 08145549926 or bob@example.org",
            "meta": {"api_key": "key-value-123"},
        }
    ]


def test_export_dataset_masks_pii_in_csv_and_json():
    dataset = prepare_export_dataset(_records())
    csv_text = dataset.to_csv()
    json_text = dataset.to_json()
    for raw in RAW_VALUES:
        assert raw not in csv_text
        assert raw not in json_text
    assert "j***@example.com" in csv_text


def test_export_dataset_keeps_non_pii_values():
    dataset = prepare_export_dataset(_records())
    assert dataset.to_records()[0]["id"] == 1


def test_export_dataset_redaction_can_be_disabled_explicitly():
    dataset = prepare_export_dataset(_records(), redact_pii=False)
    assert "jane@example.com" in dataset.to_csv()


class _OutageStub:
    def model_dump(self, mode="json"):
        return {
            "id": "o1",
            "assigned_to": "eng@example.com",
            "created_by": "user_123",
            "description": "reach me on 08145549926",
        }


def test_outage_exporter_masks_pii():
    row = exporter._serialize_outage(_OutageStub())
    assert "eng@example.com" not in str(row)
    assert "08145549926" not in str(row)
    assert row["created_by"] == "user_123"
