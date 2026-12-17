"""Composite indexes for frequent payment and outage list queries.

Revision ID: 0036_query_hotspot_indexes
Revises: 0035_cascade_token_family_sessions
"""

from alembic import op

revision = "0036_query_hotspot_indexes"
down_revision = "0035_cascade_token_family_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_payment_transactions_status_created_at", "payment_transactions", ["status", "created_at"])
    op.create_index("ix_outages_severity_detected_at", "outages", ["severity", "detected_at"])


def downgrade() -> None:
    op.drop_index("ix_outages_severity_detected_at", table_name="outages")
    op.drop_index("ix_payment_transactions_status_created_at", table_name="payment_transactions")
