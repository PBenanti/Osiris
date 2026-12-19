"""add_osiris_watch

Revision ID: 0519d4c0de04
Revises: 0519c3c0de03
Create Date: 2026-12-19 20:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0519d4c0de04"
down_revision: Union[str, None] = "0519c3c0de03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "osiris_watch",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "case_id", sa.String(32), sa.ForeignKey("osiris_case.id"), nullable=False
        ),
        sa.Column("sketch_id", sa.String(36), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("module", sa.String(100), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_changes", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=False),
    )
    op.create_index("ix_osiris_watch_case_id", "osiris_watch", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_osiris_watch_case_id", table_name="osiris_watch")
    op.drop_table("osiris_watch")
