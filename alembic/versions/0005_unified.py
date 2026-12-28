"""Version 2: one priority score (0-10), Report separate from Incident, one ownership table.

Revision ID: 0005_unified
Revises: 0004_account_security

Replaces 20 overlapping tables with 15. Existing data is read, converted and written into the new
tables inside one transaction, so a failure leaves the old database untouched. Tracking references,
encrypted identity fields, accounts and history are kept. There is no automatic downgrade:
take a backup (or a Neon branch) first. See docs/deployment.md.
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "0005_unified"
down_revision = "0004_account_security"
branch_labels = None
depends_on = None

CATEGORIES = [  # code, Arabic name, handled by municipalities
    ("WaterShortage", "نقص المياه", True), ("WaterContamination", "تلوث المياه", True), ("Sewage", "طفح الصرف الصحي", True),
    ("Flooding", "الفيضانات وتجمع الأمطار", True), ("Waste", "تراكم النفايات", True), ("Shelter", "تضرر المأوى والخيام", False),
    ("FireHazard", "مخاطر الحريق", False), ("Power", "الكهرباء والطاقة", False), ("FoodShortage", "نقص الغذاء", False),
    ("HealthEnvironment", "مشكلات الصحة البيئية", True), ("MedicalSupplies", "نقص المستلزمات الطبية", False),
    ("Hygiene", "النظافة والمرافق الصحية", False), ("BlockedPath", "إغلاق الممرات والطرق", True),
    ("Infrastructure", "تضرر البنية التحتية", True), ("Other", "مشكلات مجتمعية أخرى", False)]
OLD_CATEGORIES = {"Flood": "Flooding", "Water": "WaterShortage"}
GOVERNORATES = {"JAB": "شمال غزة", "BCH": "غزة", "NUS": "الوسطى", "KNY": "خان يونس", "RAF": "رفح"}
STATUS = {"Submitted": "Submitted", "Verified": "Open", "Assigned": "In Progress", "In Progress": "In Progress",
          "Resolved": "Resolved", "Closed": "Closed", "Rejected": "Rejected"}
LEVEL = {"Low": "Low", "Medium": "Medium", "High": "High", "Critical": "High"}
BASE = {"Low": 3.0, "Medium": 6.0, "High": 8.5}
OLD_TABLES = ["account_security_audit", "notifications", "risk_score_history", "incident_cluster_members", "incident_clusters",
              "idempotency_requests", "organization_tasks", "incident_claims", "coordination_incident_links", "duplicate_decisions",
              "duplicate_group_members", "duplicate_groups", "organization_specialties", "organization_camp_authorizations",
              "organization_users", "humanitarian_orgs", "incident_history", "incidents", "users", "camps"]


def upgrade():
    bind = op.get_bind()
    old = {name: [dict(row._mapping) for row in bind.execute(sa.text(f"SELECT * FROM {name} ORDER BY 1"))] for name in OLD_TABLES}
    for name in OLD_TABLES:
        op.execute(f"DROP TABLE {name} CASCADE")
    create_tables()
    new = convert(old)
    tables = sa.MetaData()
    tables.reflect(bind)
    for name, rows in new.items():          # ordered so that referenced rows are written first
        if rows:
            bind.execute(tables.tables[name].insert(), rows)
        if "id" in tables.tables[name].c:   # continue numbering after the copied ids
            op.execute(f"SELECT setval(pg_get_serial_sequence('{name}', 'id'), (SELECT COALESCE(MAX(id), 0) + 1 FROM {name}), false)")


def downgrade():
    raise RuntimeError("0005 has no automatic downgrade. Restore the backup or the Neon branch taken before the upgrade.")


def convert(old):
    new = {"camps": [], "categories": [dict(code=c, name=n, municipal=m, active=True) for c, n, m in CATEGORIES],
           "institutions": [], "institution_camps": [], "institution_categories": [], "users": [], "incidents": [], "reports": [],
           "claims": [], "status_history": [], "score_history": [], "notifications": []}
    known = {code for code, _, _ in CATEGORIES}
    category = lambda value: OLD_CATEGORIES.get(value, value) if OLD_CATEGORIES.get(value, value) in known else "Other"

    for camp in old["camps"]:
        found = re.search(r"\b([A-Z]{3}-\d{2})\b", camp["name"])
        code = found.group(1) if found else f"CAMP-{camp['id']:02d}"
        name = re.sub(r"\s*[—-]*\s*\b[A-Z]{3}-\d{2}\b", "", camp["name"]).strip() or camp["name"]
        new["camps"].append(dict(id=camp["id"], code=code, name=name, active=True,
                                 governorate=GOVERNORATES.get(code[:3], camp["location"][:60])))

    # Institutions. Each old "response team" group becomes an institution, so all owners use one system.
    pairs = set()
    for org in old["humanitarian_orgs"]:
        new["institutions"].append(dict(id=org["id"], name=org["name"], code=org["code"], kind="organization", active=org["active"]))
    for row in old["organization_camp_authorizations"]:
        new["institution_camps"].append(dict(institution_id=row["organization_id"], camp_id=row["camp_id"]))
    for row in old["organization_specialties"]:
        pairs.add((row["organization_id"], category(row["category"])))
    next_id, teams = max([o["id"] for o in old["humanitarian_orgs"]], default=0) + 1, {}
    for camp in new["camps"]:
        if any(u["role"] == "team" and u["camp_id"] == camp["id"] for u in old["users"]):
            teams[camp["id"]] = next_id
            new["institutions"].append(dict(id=next_id, name=f"فريق الاستجابة - {camp['name']}"[:150], code=f"TEAM-{camp['code']}",
                                            kind="response_team", active=True))
            new["institution_camps"].append(dict(institution_id=next_id, camp_id=camp["id"]))
            pairs |= {(next_id, code) for code in known}
            next_id += 1
    new["institution_categories"] = [dict(institution_id=i, category=c) for i, c in sorted(pairs)]

    membership = {m["user_id"]: m["organization_id"] for m in old["organization_users"] if m["active"]}
    for user in old["users"]:
        role, camp_id, institution_id = "coordinator", user["camp_id"], None
        if user["role"] != "coordinator":
            role, camp_id = "organization", None
            institution_id = teams.get(user["camp_id"]) if user["role"] == "team" else membership.get(user["id"])
        if not camp_id and not institution_id:      # an account without any scope could do nothing before either, so it is not copied
            continue
        new["users"].append(dict(id=user["id"], username=user["username"], full_name=user["full_name"], role=role,
                                 password_hash=user["password_hash"], auth_version=user["auth_version"] + 1,
                                 camp_id=camp_id, institution_id=institution_id, active=True))
    users = {u["id"]: u for u in new["users"]}
    keep = lambda user_id: user_id if user_id in users else None

    # Group old incidents: one new incident per cluster, or one each when they had no cluster.
    cluster_of = {m["incident_id"]: m["cluster_id"] for m in old["incident_cluster_members"]}
    clusters = {c["id"]: c for c in old["incident_clusters"]}
    groups = {}
    for item in old["incidents"]:
        groups.setdefault(("cluster", cluster_of[item["id"]]) if item["id"] in cluster_of else ("single", item["id"]), []).append(item)
    claims_of = {}
    for claim in old["incident_claims"]:
        claims_of.setdefault(claim["incident_id"], []).append(claim)

    incident_of, claim_id = {}, 1
    for incident_id, (key, items) in enumerate(groups.items(), start=1):
        cluster, first = clusters.get(key[1]) if key[0] == "cluster" else None, items[0]
        valid = [i for i in items if i["status"] != "Rejected"] or items
        levels = {i["id"]: "High" if i["immediate_danger"] else LEVEL[i["approved_priority"] or i["suggested_priority"]] for i in items}
        level = max((levels[i["id"]] for i in valid), key=["Low", "Medium", "High"].index)
        danger = any(i["immediate_danger"] for i in valid)
        reporters = len({i["reporter_key"] for i in valid if i["reporter_key"]})
        base, bonus = 10.0 if danger else BASE[level], round(0.2 * (reporters // 5), 1)
        statuses = {STATUS[i["status"]] for i in valid}
        status = next(s for s in ("In Progress", "Open", "Submitted", "Resolved", "Closed", "Rejected") if s in statuses)
        if cluster and cluster["status"] == "Resolved":
            status = "Resolved"

        # Owner: an organization claim first, otherwise the response team that was assigned.
        owners = [(c["organization_id"], keep(c["claimed_by"]), c["status"], c["claimed_at"], c["released_at"], c["release_reason"])
                  for i in items for c in claims_of.get(i["id"], [])]
        if not any(o[2] != "Released" for o in owners):
            assigned = next((i for i in valid if i["assigned_to"] in users), None)
            if assigned and status in ("In Progress", "Resolved", "Closed"):
                owners.append((users[assigned["assigned_to"]]["institution_id"], assigned["assigned_to"],
                               "Active" if status == "In Progress" else "Resolved", assigned["updated_at"], None, None))
        active = [o for o in owners if o[2] in ("Active", "ReleaseRequested")]
        if active:
            status = "In Progress"
        elif status == "In Progress":
            status = "Open"
        times = [i["created_at"] for i in items]
        changed = max(i["updated_at"] or i["created_at"] for i in items)
        done = changed if status in ("Resolved", "Closed") else None
        for institution_id, user_id, state, claimed_at, released_at, reason in owners:
            if state in ("Active", "ReleaseRequested") and (institution_id, user_id, state, claimed_at, released_at, reason) != active[0]:
                state = "Released"                  # the old system could give one incident two owners
            if not institution_id:
                continue
            new["claims"].append(dict(id=claim_id, incident_id=incident_id, institution_id=institution_id, claimed_by=user_id, status=state,
                                      claimed_at=claimed_at or first["created_at"], started_at=None, release_reason=reason,
                                      ended_at=released_at or (changed if state in ("Resolved", "Released") else None)))
            claim_id += 1
        score = round(min(10.0, base + bonus), 1)
        new["incidents"].append(dict(
            id=incident_id, camp_id=first["camp_id"], category=category(first["category"]), title=first["title"],
            neighborhood=first["area"] or "غير محدد", landmark=(first["problem_location"] or "غير محدد")[:150], status=status,
            base_level=level, immediate_danger=danger, base_score=base, report_count=len(valid) if status != "Rejected" else 0,
            distinct_reporters=reporters, repetition_bonus=bonus, priority_score=score,
            risk_explanation="درجة محوّلة من نظام الأولوية السابق.", scored_at=changed, needs_review=False, related_incident_id=None,
            first_report_at=min(times), last_report_at=max(times), resolved_at=done, created_at=min(times), updated_at=changed))
        new["score_history"].append(dict(incident_id=incident_id, base_level=level, base_score=base, distinct_reporters=reporters,
                                         repetition_bonus=bonus, priority_score=score, reason="التحويل إلى الدرجة الموحدة من 10", changed_at=changed))
        for item in items:
            incident_of[item["id"]] = incident_id
            new["reports"].append(dict(
                id=item["id"], tracking_ref=item["tracking_id"], incident_id=incident_id, camp_id=item["camp_id"],
                category=category(first["category"]), title=item["title"], description=item["description"],
                neighborhood=item["area"] or "غير محدد", location=item["problem_location"] or "غير محدد",
                landmark=(item["problem_location"] or "غير محدد")[:150], occurred_at=item["occurred_at"] or item["created_at"],
                name_enc=item["reporter_name_enc"], citizen_id_enc=item["reporter_demo_id_enc"], phone_enc=item["reporter_phone_enc"],
                reporter_key=item["reporter_key"], predicted_level=levels[item["id"]], predicted_danger=item["immediate_danger"],
                confidence=None, assessment={}, corrected_level=None, corrected_danger=None, linked_by="migration",
                similarity=None, rejected=item["status"] == "Rejected", request_key=None, request_fingerprint=None,
                created_at=item["created_at"]))

    for row in old["incident_history"]:
        new["status_history"].append(dict(incident_id=incident_of[row["incident_id"]], old_status=STATUS.get(row["old_status"]),
                                          new_status=STATUS.get(row["new_status"], "Submitted"), user_id=keep(row["changed_by"]),
                                          note=row["notes"] or "", changed_at=row["changed_at"]))
    for row in old["notifications"]:
        if row["user_id"] in users:
            new["notifications"].append(dict(user_id=row["user_id"], incident_id=incident_of.get(row["incident_id"]),
                                             message=f"{row['title']} {row['body']}"[:300], created_at=row["created_at"], read_at=row["read_at"]))
    audit = [dict(user_id=keep(r["user_id"]), action=r["event_type"], entity="", details=r["details"], created_at=r["created_at"])
             for r in old["account_security_audit"]]
    audit += [dict(user_id=keep(r["decided_by"]), action="old_duplicate_decision", entity=f"report:{r['incident_low_id']}",
                   details=f"{r['decision']} with report:{r['incident_high_id']} | {r['reason']}"[:500], created_at=r["decided_at"])
              for r in old["duplicate_decisions"]]
    new["audit_log"] = audit
    return new


def create_tables():
    op.create_table('camps',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('governorate', sa.String(length=60), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('categories',
    sa.Column('code', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('municipal', sa.Boolean(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('code')
    )
    op.create_table('institutions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('code', sa.String(length=50), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.CheckConstraint("kind IN ('organization', 'municipality', 'response_team')", name='ck_institution_kind'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('incidents',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('camp_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('neighborhood', sa.String(length=120), nullable=False),
    sa.Column('landmark', sa.String(length=150), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('base_level', sa.String(length=10), nullable=False),
    sa.Column('immediate_danger', sa.Boolean(), nullable=False),
    sa.Column('base_score', sa.Float(), nullable=False),
    sa.Column('report_count', sa.Integer(), nullable=False),
    sa.Column('distinct_reporters', sa.Integer(), nullable=False),
    sa.Column('repetition_bonus', sa.Float(), nullable=False),
    sa.Column('priority_score', sa.Float(), nullable=False),
    sa.Column('risk_explanation', sa.Text(), nullable=False),
    sa.Column('scored_at', sa.DateTime(), nullable=True),
    sa.Column('needs_review', sa.Boolean(), nullable=False),
    sa.Column('related_incident_id', sa.Integer(), nullable=True),
    sa.Column('first_report_at', sa.DateTime(), nullable=False),
    sa.Column('last_report_at', sa.DateTime(), nullable=False),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("base_level IN ('Low', 'Medium', 'High')", name='ck_incident_level'),
    sa.CheckConstraint("status IN ('Submitted', 'Under Review', 'Open', 'In Progress', 'Resolved', 'Closed', 'Rejected')", name='ck_incident_status'),
    sa.CheckConstraint('priority_score BETWEEN 0 AND 10', name='ck_incident_score'),
    sa.ForeignKeyConstraint(['camp_id'], ['camps.id'], ),
    sa.ForeignKeyConstraint(['category'], ['categories.code'], ),
    sa.ForeignKeyConstraint(['related_incident_id'], ['incidents.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_incident_matching', 'incidents', ['camp_id', 'category', 'status'], unique=False)
    op.create_index('ix_incident_priority', 'incidents', ['priority_score'], unique=False)
    op.create_table('institution_camps',
    sa.Column('institution_id', sa.Integer(), nullable=False),
    sa.Column('camp_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['camp_id'], ['camps.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['institution_id'], ['institutions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('institution_id', 'camp_id')
    )
    op.create_table('institution_categories',
    sa.Column('institution_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.ForeignKeyConstraint(['category'], ['categories.code'], ),
    sa.ForeignKeyConstraint(['institution_id'], ['institutions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('institution_id', 'category')
    )
    op.create_table('landmarks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('camp_id', sa.Integer(), nullable=False),
    sa.Column('neighborhood', sa.String(length=120), nullable=False),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.ForeignKeyConstraint(['camp_id'], ['camps.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('camp_id', 'neighborhood', 'name', name='uq_landmark')
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=100), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=True),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('auth_version', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=30), nullable=False),
    sa.Column('camp_id', sa.Integer(), nullable=True),
    sa.Column('institution_id', sa.Integer(), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.CheckConstraint("(role IN ('organization', 'municipality') AND institution_id IS NOT NULL AND camp_id IS NULL) OR (role = 'coordinator' AND camp_id IS NOT NULL AND institution_id IS NULL) OR (role = 'admin' AND camp_id IS NULL AND institution_id IS NULL)", name='ck_user_scope'),
    sa.CheckConstraint("role IN ('organization', 'municipality', 'coordinator', 'admin')", name='ck_user_role'),
    sa.ForeignKeyConstraint(['camp_id'], ['camps.id'], ),
    sa.ForeignKeyConstraint(['institution_id'], ['institutions.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('username')
    )
    op.create_index(op.f('ix_users_institution_id'), 'users', ['institution_id'], unique=False)
    op.create_table('audit_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('action', sa.String(length=50), nullable=False),
    sa.Column('entity', sa.String(length=80), nullable=False),
    sa.Column('details', sa.String(length=500), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_log_created_at'), 'audit_log', ['created_at'], unique=False)
    op.create_index(op.f('ix_audit_log_user_id'), 'audit_log', ['user_id'], unique=False)
    op.create_table('claims',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('incident_id', sa.Integer(), nullable=False),
    sa.Column('institution_id', sa.Integer(), nullable=False),
    sa.Column('claimed_by', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('claimed_at', sa.DateTime(), nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=True),
    sa.Column('ended_at', sa.DateTime(), nullable=True),
    sa.Column('release_reason', sa.Text(), nullable=True),
    sa.CheckConstraint("status IN ('Active', 'ReleaseRequested', 'Released', 'Resolved')", name='ck_claim_status'),
    sa.ForeignKeyConstraint(['claimed_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ),
    sa.ForeignKeyConstraint(['institution_id'], ['institutions.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_claims_incident_id'), 'claims', ['incident_id'], unique=False)
    op.create_index(op.f('ix_claims_institution_id'), 'claims', ['institution_id'], unique=False)
    op.create_index('uq_one_owner_per_incident', 'claims', ['incident_id'], unique=True, postgresql_where=sa.text("status IN ('Active', 'ReleaseRequested')"))
    op.create_table('notifications',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('incident_id', sa.Integer(), nullable=True),
    sa.Column('message', sa.String(length=300), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('read_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_notifications_incident_id'), 'notifications', ['incident_id'], unique=False)
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False)
    op.create_table('reports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tracking_ref', sa.String(length=64), nullable=False),
    sa.Column('incident_id', sa.Integer(), nullable=False),
    sa.Column('camp_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.String(length=40), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('neighborhood', sa.String(length=120), nullable=False),
    sa.Column('location', sa.String(length=200), nullable=False),
    sa.Column('landmark', sa.String(length=150), nullable=False),
    sa.Column('occurred_at', sa.DateTime(), nullable=False),
    sa.Column('name_enc', sa.Text(), nullable=True),
    sa.Column('citizen_id_enc', sa.Text(), nullable=True),
    sa.Column('phone_enc', sa.Text(), nullable=True),
    sa.Column('reporter_key', sa.String(length=64), nullable=True),
    sa.Column('predicted_level', sa.String(length=10), nullable=False),
    sa.Column('predicted_danger', sa.Boolean(), nullable=False),
    sa.Column('confidence', sa.Float(), nullable=True),
    sa.Column('assessment', sa.JSON(), nullable=False),
    sa.Column('corrected_level', sa.String(length=10), nullable=True),
    sa.Column('corrected_danger', sa.Boolean(), nullable=True),
    sa.Column('linked_by', sa.String(length=20), nullable=False),
    sa.Column('similarity', sa.Float(), nullable=True),
    sa.Column('rejected', sa.Boolean(), nullable=False),
    sa.Column('request_key', sa.String(length=64), nullable=True),
    sa.Column('request_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("corrected_level IS NULL OR corrected_level IN ('Low', 'Medium', 'High')", name='ck_report_corrected'),
    sa.CheckConstraint("predicted_level IN ('Low', 'Medium', 'High')", name='ck_report_predicted'),
    sa.ForeignKeyConstraint(['camp_id'], ['camps.id'], ),
    sa.ForeignKeyConstraint(['category'], ['categories.code'], ),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('request_key'),
    sa.UniqueConstraint('tracking_ref')
    )
    op.create_index(op.f('ix_reports_created_at'), 'reports', ['created_at'], unique=False)
    op.create_index(op.f('ix_reports_incident_id'), 'reports', ['incident_id'], unique=False)
    op.create_index(op.f('ix_reports_reporter_key'), 'reports', ['reporter_key'], unique=False)
    op.create_table('score_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('incident_id', sa.Integer(), nullable=False),
    sa.Column('base_level', sa.String(length=10), nullable=False),
    sa.Column('base_score', sa.Float(), nullable=False),
    sa.Column('distinct_reporters', sa.Integer(), nullable=False),
    sa.Column('repetition_bonus', sa.Float(), nullable=False),
    sa.Column('priority_score', sa.Float(), nullable=False),
    sa.Column('reason', sa.String(length=200), nullable=False),
    sa.Column('changed_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_score_history_incident_id'), 'score_history', ['incident_id'], unique=False)
    op.create_table('status_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('incident_id', sa.Integer(), nullable=False),
    sa.Column('old_status', sa.String(length=20), nullable=True),
    sa.Column('new_status', sa.String(length=20), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('changed_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_status_history_incident_id'), 'status_history', ['incident_id'], unique=False)
