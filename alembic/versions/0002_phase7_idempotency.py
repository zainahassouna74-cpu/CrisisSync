"""Phase 7 production idempotency requests

Revision ID: 0002_phase7_idempotency
Revises: 0001_phase6b
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_phase7_idempotency"
down_revision = "0001_phase6b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "idempotency_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("response_tracking_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("key_hash", name="uq_idempotency_key_hash"),
    )
    op.create_index("ix_idempotency_requests_incident_id", "idempotency_requests", ["incident_id"])


def downgrade():
    op.drop_index("ix_idempotency_requests_incident_id", table_name="idempotency_requests")
    op.drop_table("idempotency_requests")
