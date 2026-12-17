from app.tasks.celery_app import celery_app


def test_json_only_serialization():
    conf = celery_app.conf
    assert conf.task_serializer == "json"
    assert conf.result_serializer == "json"
    assert list(conf.accept_content) == ["json"]


def test_utc_and_reliability_settings():
    conf = celery_app.conf
    assert conf.timezone == "UTC"
    assert conf.enable_utc is True
    assert conf.task_acks_late is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.result_expires == 86400


def test_outage_tasks_included():
    assert "app.tasks.outage_tasks" in celery_app.conf.include


def test_beat_schedule_entries_well_formed():
    schedule = celery_app.conf.beat_schedule
    assert schedule
    for entry in schedule.values():
        assert entry["task"].startswith("app.tasks.")
        assert entry["schedule"] > 0


def test_cleanup_outage_events_scheduled_daily():
    entry = celery_app.conf.beat_schedule["cleanup-old-outage-events"]
    assert entry["task"] == "app.tasks.outage_tasks.cleanup_old_outage_events"
    assert entry["schedule"] == 86400.0
