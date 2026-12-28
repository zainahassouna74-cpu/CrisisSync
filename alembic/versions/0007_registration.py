"""Institutions can register themselves and wait for the administrator's approval.

Revision ID: 0007_registration
Revises: 0006_interests
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_registration"
down_revision = "0006_interests"
branch_labels = None
depends_on = None


def upgrade():
    # Institutions that already exist were created by an administrator, so they are approved.
    for column in (sa.Column("approval", sa.String(10), nullable=False, server_default="Approved"),
                   sa.Column("about", sa.String(500), nullable=False, server_default=""),
                   sa.Column("decision_note", sa.String(300), nullable=False, server_default=""),
                   sa.Column("registered_at", sa.DateTime(), nullable=False, server_default=sa.func.now())):
        op.add_column("institutions", column)
        op.alter_column("institutions", column.name, server_default=None)
    op.create_check_constraint("ck_institution_approval", "institutions", "approval IN ('Pending', 'Approved', 'Rejected')")


def downgrade():
    op.drop_constraint("ck_institution_approval", "institutions")
    for name in ("registered_at", "decision_note", "about", "approval"):
        op.drop_column("institutions", name)
