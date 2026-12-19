"""add_osiris_core_tables

Revision ID: 0519a1c0de01
Revises: c7d1f0a92b3e
Create Date: 2026-12-19 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0519a1c0de01"
down_revision: Union[str, None] = "c7d1f0a92b3e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "osiris_case",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("OPEN", "CLOSED", "PURGED", name="osiris_case_status"),
            nullable=False,
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retain_until", sa.Date(), nullable=False),
        sa.Column("investigation_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_osiris_case_investigation_id",
        "osiris_case",
        ["investigation_id"],
        unique=True,
    )
    op.create_table(
        "osiris_source",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "case_id", sa.String(32), sa.ForeignKey("osiris_case.id"), nullable=False
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("publisher", sa.String(200), nullable=False),
        sa.Column("license", sa.String(200), nullable=False),
        sa.Column(
            "reliability",
            sa.Enum("A", "B", "C", "D", "E", "F", name="osiris_reliability"),
            nullable=False,
        ),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("media_type", sa.String(100), nullable=False),
    )
    op.create_table(
        "osiris_assertion",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "case_id", sa.String(32), sa.ForeignKey("osiris_case.id"), nullable=False
        ),
        sa.Column("entity_id", sa.String(200), nullable=False),
        sa.Column("schema", sa.String(100), nullable=False),
        sa.Column("prop", sa.String(100), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("FACT", "INFERENCE", "HYPOTHESIS", name="osiris_kind"),
            nullable=False,
        ),
        sa.Column(
            "source_id", sa.String(32), sa.ForeignKey("osiris_source.id"), nullable=True
        ),
        sa.Column("derived_from", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
    )
    op.create_index("ix_osiris_assertion_case_id", "osiris_assertion", ["case_id"])
    op.create_index("ix_osiris_assertion_entity_id", "osiris_assertion", ["entity_id"])
    op.create_table(
        "osiris_audit",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("case_id", sa.String(32), nullable=True),
        sa.Column("module", sa.String(100), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("target", sa.Text(), nullable=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("hash", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("osiris_audit")
    op.drop_index("ix_osiris_assertion_entity_id", table_name="osiris_assertion")
    op.drop_index("ix_osiris_assertion_case_id", table_name="osiris_assertion")
    op.drop_table("osiris_assertion")
    op.drop_table("osiris_source")
    op.drop_index("ix_osiris_case_investigation_id", table_name="osiris_case")
    op.drop_table("osiris_case")
    for name in ("osiris_kind", "osiris_reliability", "osiris_case_status"):
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
