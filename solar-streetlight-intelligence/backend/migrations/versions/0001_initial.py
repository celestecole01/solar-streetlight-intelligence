"""Initial schema: sixteen core tables.

Revision ID: 0001
Revises:
NOTE: This baseline creates tables from the model metadata at the time of Stage 0.
Every later schema change MUST be a new explicit revision (alembic revision --autogenerate).
"""
from alembic import op
from app import models  # noqa: F401
from app.database.base import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
