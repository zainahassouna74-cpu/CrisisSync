"""Additive Phase 9 report privacy, clusters, risk history, and notifications.

Revision ID: 0003_phase9_intelligence
Revises: 0002_phase7_idempotency
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_phase9_intelligence"
down_revision = "0002_phase7_idempotency"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("incidents", sa.Column("reference_code", sa.String(24), nullable=True))
    op.create_index("ix_incidents_reference_code", "incidents", ["reference_code"], unique=True)
    op.add_column("incidents", sa.Column("area", sa.String(120), nullable=True))
    op.add_column("incidents", sa.Column("problem_location", sa.String(200), nullable=True))
    op.add_column("incidents", sa.Column("occurred_at", sa.DateTime(), nullable=True))
    op.add_column("incidents", sa.Column("reporter_name_enc", sa.Text(), nullable=True))
    op.add_column("incidents", sa.Column("reporter_phone_enc", sa.Text(), nullable=True))
    op.add_column("incidents", sa.Column("reporter_demo_id_enc", sa.Text(), nullable=True))
    op.add_column("incidents", sa.Column("reporter_residence_area_enc", sa.Text(), nullable=True))
    op.add_column("incidents", sa.Column("reporter_key", sa.String(64), nullable=True))
    op.create_index("ix_incidents_reporter_key", "incidents", ["reporter_key"])
    op.add_column("incidents", sa.Column("risk_score", sa.Integer(), nullable=True))
    op.add_column("incidents", sa.Column("risk_level", sa.String(20), nullable=True))
    op.add_column("incidents", sa.Column("risk_explanation", sa.Text(), nullable=True))
    op.create_table(
        "incident_clusters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("camp_id", sa.Integer(), sa.ForeignKey("camps.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("area", sa.String(120), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="Open"),
        sa.Column("first_report_at", sa.DateTime(), nullable=False),
        sa.Column("last_report_at", sa.DateTime(), nullable=False),
        sa.Column("report_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("distinct_reporters", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("risk_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("risk_level", sa.String(20), nullable=False, server_default="Low"),
        sa.Column("immediate_danger", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("risk_explanation", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_incident_clusters_camp_id", "incident_clusters", ["camp_id"])
    op.create_table(
        "incident_cluster_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cluster_id", sa.Integer(), sa.ForeignKey("incident_clusters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("linked_by", sa.String(20), nullable=False, server_default="system"),
        sa.Column("similarity", sa.Float(), nullable=False, server_default="1"),
        sa.Column("linked_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("cluster_id", "incident_id", name="uq_cluster_member"),
        sa.UniqueConstraint("incident_id", name="uq_cluster_incident"),
    )
    op.create_index("ix_incident_cluster_members_cluster_id", "incident_cluster_members", ["cluster_id"])
    op.create_table(
        "risk_score_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cluster_id", sa.Integer(), sa.ForeignKey("incident_clusters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_risk_score_history_cluster_id", "risk_score_history", ["cluster_id"])
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=True),
        sa.Column("cluster_id", sa.Integer(), sa.ForeignKey("incident_clusters.id", ondelete="CASCADE"), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.String(500), nullable=False),
        sa.Column("dedupe_key", sa.String(128), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])


def downgrade():
    op.drop_table("notifications")
    op.drop_table("risk_score_history")
    op.drop_table("incident_cluster_members")
    op.drop_table("incident_clusters")
    op.drop_index("ix_incidents_reporter_key", table_name="incidents")
    op.drop_index("ix_incidents_reference_code", table_name="incidents")
    op.drop_column("incidents", "reference_code")
    for column in ("risk_explanation", "risk_level", "risk_score", "reporter_key",
                   "reporter_residence_area_enc", "reporter_demo_id_enc", "reporter_phone_enc",
                   "reporter_name_enc", "occurred_at", "problem_location", "area"):
        op.drop_column("incidents", column)
