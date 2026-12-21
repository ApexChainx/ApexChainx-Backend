from app.tasks.celery_app import celery_app

__all__ = ["celery_app"]  # Re-exports the Celery instance as this module's public API.