"""Stage 2 columns: work-order assignment/notes/parts/evidence, incident acknowledgement, fault clearing.

Idempotent: a fresh database already has these columns because 0001 builds from current model metadata.
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ADDS = {
    "work_orders": [("assigned_to", sa.String(80)), ("started_at", sa.DateTime(timezone=True)),
                    ("parts_used_json", sa.JSON()), ("notes_json", sa.JSON()), ("evidence_json", sa.JSON())],
    "incidents": [("acknowledged_at", sa.DateTime(timezone=True))],
    "fault_events": [("cleared_at", sa.DateTime(timezone=True))],
}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, cols in ADDS.items():
        have = {c["name"] for c in insp.get_columns(table)}
        for name, typ in cols:
            if name not in have:
                with op.batch_alter_table(table) as b:
                    b.add_column(sa.Column(name, typ, nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, cols in ADDS.items():
        have = {c["name"] for c in insp.get_columns(table)}
        for name, _ in cols:
            if name in have:
                with op.batch_alter_table(table) as b:
                    b.drop_column(name)
