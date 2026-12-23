"""Phase 6B humanitarian coordination schema

Revision ID: 0001_phase6b
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_phase6b"
down_revision = "0000_core"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("users", recreate="always") as batch_op:
            batch_op.alter_column("camp_id", existing_type=sa.Integer(), nullable=True)
    else:
        op.alter_column("users", "camp_id", existing_type=sa.Integer(), nullable=True)

    op.create_table(
        "humanitarian_orgs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("code"),
    )
    op.create_table("organization_users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=False),
        sa.Column("membership_role", sa.String(30), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("user_id", "organization_id", name="uq_org_user"))
    op.create_table("organization_camp_authorizations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=False),
        sa.Column("camp_id", sa.Integer(), sa.ForeignKey("camps.id"), nullable=False),
        sa.UniqueConstraint("organization_id", "camp_id", name="uq_org_camp"))
    op.create_table("organization_specialties",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.UniqueConstraint("organization_id", "category", name="uq_org_specialty"))
    op.create_table("duplicate_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("coordination_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("coordination_id"))
    op.create_table("duplicate_group_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("duplicate_groups.id"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.UniqueConstraint("group_id", "incident_id", name="uq_duplicate_member"),
        sa.UniqueConstraint("incident_id", name="uq_duplicate_incident_group"))
    op.create_table("duplicate_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("incident_low_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("incident_high_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("incident_low_id", "incident_high_id", name="uq_duplicate_pair"))
    op.create_table("coordination_incident_links",
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id"), primary_key=True),
        sa.Column("coordination_id", sa.String(64), nullable=False))
    op.create_table("incident_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("coordination_id", sa.String(64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=False),
        sa.Column("claimed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("release_reason", sa.Text(), nullable=True))
    op.create_table("organization_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("incident_claims.id"), nullable=False),
        sa.Column("incident_id", sa.Integer(), sa.ForeignKey("incidents.id"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("humanitarian_orgs.id"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("assigned_to", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("coordinator_note", sa.Text(), nullable=True))

    op.create_index("ix_coordination_incident_links_coordination_id", "coordination_incident_links", ["coordination_id"])
    op.execute("CREATE UNIQUE INDEX uq_active_claim_incident ON incident_claims (incident_id) "
               "WHERE status IN ('Active', 'ReleaseRequested')")
    op.execute("CREATE UNIQUE INDEX uq_active_claim_coordination ON incident_claims (coordination_id) "
               "WHERE status IN ('Active', 'ReleaseRequested')")

    # Singleton coordination identifiers for incidents that were not in confirmed groups.
    incidents = sa.Table("incidents", sa.MetaData(), sa.Column("id", sa.Integer))
    rows = list(bind.execute(sa.text("SELECT id FROM incidents")).all())
    for row in rows:
        op.execute(sa.text(
            "INSERT INTO coordination_incident_links (incident_id, coordination_id) "
            "VALUES (:incident_id, :coordination_id)"
        ).bindparams(incident_id=row[0], coordination_id=f"incident-{row[0]}"))

    # Convert confirmed Phase 6A IncidentHistory notes into structured decisions/group edges.
    history_rows = list(bind.execute(sa.text(
        "SELECT incident_id, changed_by, notes FROM incident_history "
        "WHERE notes LIKE 'Duplicate review:%'"))
    )
    confirmed = []
    rejected = []
    for incident_id, changed_by, notes in history_rows:
        try:
            head, reason = (notes or "").split("|", 1)
            decision = head.split(":", 1)[1].strip().split()[0]
            candidate = int(head.rsplit("candidate=", 1)[1].strip())
        except (ValueError, IndexError):
            continue
        pair = tuple(sorted((int(incident_id), candidate)))
        if decision == "confirmed":
            confirmed.append((pair, changed_by, reason.strip()))
        elif decision == "rejected":
            rejected.append((pair, changed_by, reason.strip()))

    parent = {}
    def find(value):
        parent.setdefault(value, value)
        if parent[value] != value:
            parent[value] = find(parent[value])
        return parent[value]
    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    for pair, _, _ in confirmed:
        union(pair[0], pair[1])

    groups = {}
    for pair, _, _ in confirmed:
        groups.setdefault(find(pair[0]), set()).update(pair)

    for index, (root, members) in enumerate(groups.items(), start=1):
        coordination_id = f"duplicate-{index}"
        op.execute(sa.text(
            "INSERT INTO duplicate_groups (coordination_id, status, created_at) "
            "VALUES (:coordination_id, 'Active', CURRENT_TIMESTAMP)"
        ).bindparams(coordination_id=coordination_id))
        group_id_row = bind.execute(sa.text(
            "SELECT id FROM duplicate_groups WHERE coordination_id = :coordination_id"
        ).bindparams(coordination_id=coordination_id).first())
        group_id = group_id_row[0]
        for incident_id in members:
            op.execute(sa.text(
                "INSERT INTO duplicate_group_members (group_id, incident_id) "
                "VALUES (:group_id, :incident_id)"
            ).bindparams(group_id=group_id, incident_id=incident_id))
            op.execute(sa.text(
                "UPDATE coordination_incident_links SET coordination_id = :coordination_id "
                "WHERE incident_id = :incident_id"
            ).bindparams(coordination_id=coordination_id, incident_id=incident_id))

    for pair, changed_by, reason in confirmed + rejected:
        op.execute(sa.text(
            "INSERT INTO duplicate_decisions "
            "(incident_low_id, incident_high_id, decision, decided_by, reason, decided_at) "
            "VALUES (:low, :high, :decision, :decided_by, :reason, CURRENT_TIMESTAMP)"
        ).bindparams(low=pair[0], high=pair[1],
                     decision="Confirmed" if (pair, changed_by, reason) in confirmed else "Rejected",
                     decided_by=changed_by or 1, reason=reason))


def downgrade():
    op.drop_index("ix_coordination_incident_links_coordination_id", "coordination_incident_links")
    op.drop_table("organization_tasks")
    op.drop_table("incident_claims")
    op.drop_table("coordination_incident_links")
    op.drop_table("duplicate_decisions")
    op.drop_table("duplicate_group_members")
    op.drop_table("duplicate_groups")
    op.drop_table("organization_specialties")
    op.drop_table("organization_camp_authorizations")
    op.drop_table("organization_users")
    op.drop_table("humanitarian_orgs")
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("users", recreate="always") as batch_op:
            batch_op.alter_column("camp_id", existing_type=sa.Integer(), nullable=False)
    else:
        op.alter_column("users", "camp_id", existing_type=sa.Integer(), nullable=False)
