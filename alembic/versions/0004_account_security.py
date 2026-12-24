"""Add account profile fields, session revocation version, and security audit."""
from alembic import op
import sqlalchemy as sa

revision = "0004_account_security"
down_revision = "0003_phase9_intelligence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("full_name", sa.String(120), nullable=True))
    op.add_column("users", sa.Column("auth_version", sa.Integer(), server_default="0", nullable=False))
    op.create_table(
        "account_security_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("details", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_account_security_audit_user_id", "account_security_audit", ["user_id"])


def downgrade():
    op.drop_index("ix_account_security_audit_user_id", table_name="account_security_audit")
    op.drop_table("account_security_audit")
    op.drop_column("users", "auth_version")
    op.drop_column("users", "full_name")
