"""add_hypothesis_review

Revision ID: 0519b2c0de02
Revises: 0519a1c0de01
Create Date: 2026-12-19 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0519b2c0de02"
down_revision: Union[str, None] = "0519a1c0de01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("osiris_assertion", sa.Column("review", sa.String(16), nullable=True))
    op.add_column(
        "osiris_assertion",
        sa.Column("review_note", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "osiris_assertion",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("osiris_assertion", "reviewed_at")
    op.drop_column("osiris_assertion", "review_note")
    op.drop_column("osiris_assertion", "review")
