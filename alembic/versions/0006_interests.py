"""Coordinator verification mark, clearer category names, and two new kinds of problems.

Revision ID: 0006_interests
Revises: 0005_unified
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_interests"
down_revision = "0005_unified"
branch_labels = None
depends_on = None

NEW = [("Orphans", "الأيتام والأطفال بلا أهل"), ("SkinDisease", "الأمراض الجلدية والمعدية")]
NAMES = {"Flooding": ("غرق الخيام وتجمع الأمطار", "الفيضانات وتجمع الأمطار"), "Shelter": ("تلف الخيام والمآوي", "تضرر المأوى والخيام"),
         "HealthEnvironment": ("القوارض والحشرات والصحة البيئية", "مشكلات الصحة البيئية"), "FoodShortage": ("الجوع ونقص الغذاء", "نقص الغذاء")}


def upgrade():
    op.add_column("incidents", sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("incidents", "verified", server_default=None)
    op.execute("UPDATE incidents SET verified = true WHERE status IN ('Open', 'In Progress', 'Resolved', 'Closed')")
    categories = sa.table("categories", sa.column("code"), sa.column("name"), sa.column("municipal"), sa.column("active"))
    op.bulk_insert(categories, [dict(code=code, name=name, municipal=False, active=True) for code, name in NEW])
    for code, (new, _) in NAMES.items():
        op.execute(categories.update().where(categories.c.code == code).values(name=new))


def downgrade():
    categories = sa.table("categories", sa.column("code"), sa.column("name"))
    for code, (_, old) in NAMES.items():
        op.execute(categories.update().where(categories.c.code == code).values(name=old))
    op.execute("UPDATE reports SET category = 'Other' WHERE category IN ('Orphans', 'SkinDisease')")
    op.execute("UPDATE incidents SET category = 'Other' WHERE category IN ('Orphans', 'SkinDisease')")
    op.execute("DELETE FROM institution_categories WHERE category IN ('Orphans', 'SkinDisease')")
    op.execute("DELETE FROM categories WHERE code IN ('Orphans', 'SkinDisease')")
    op.drop_column("incidents", "verified")
