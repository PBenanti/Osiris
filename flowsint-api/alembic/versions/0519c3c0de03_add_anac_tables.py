"""add_anac_tables

Revision ID: 0519c3c0de03
Revises: 0519b2c0de02
Create Date: 2026-12-19 18:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0519c3c0de03"
down_revision: Union[str, None] = "0519b2c0de02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "anac_aggiudicatari",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("cig", sa.String(20), nullable=False),
        sa.Column("codice_fiscale", sa.String(32), nullable=True),
        sa.Column("denominazione", sa.Text(), nullable=True),
        sa.Column("denominazione_norm", sa.Text(), nullable=True),
        sa.Column("ruolo", sa.String(120), nullable=True),
        sa.Column("id_aggiudicazione", sa.String(40), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=False),
    )
    op.create_index("ix_anac_aggiudicatari_cig", "anac_aggiudicatari", ["cig"])
    op.create_index(
        "ix_anac_aggiudicatari_codice_fiscale", "anac_aggiudicatari", ["codice_fiscale"]
    )
    # Su PostgreSQL la ricerca «comincia per» usa l'indice solo con questa classe.
    pattern = (
        {"denominazione_norm": "text_pattern_ops"}
        if op.get_bind().dialect.name == "postgresql"
        else {}
    )
    op.create_index(
        "ix_anac_aggiudicatari_denominazione_norm",
        "anac_aggiudicatari",
        ["denominazione_norm"],
        postgresql_ops=pattern,
    )
    op.create_table(
        "anac_aggiudicazioni",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("cig", sa.String(20), nullable=False),
        sa.Column("id_aggiudicazione", sa.String(40), nullable=True),
        sa.Column("data_aggiudicazione", sa.String(10), nullable=True),
        sa.Column("importo", sa.String(40), nullable=True),
        sa.Column("esito", sa.String(200), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=False),
    )
    op.create_index("ix_anac_aggiudicazioni_cig", "anac_aggiudicazioni", ["cig"])
    op.create_index(
        "ix_anac_aggiudicazioni_pair",
        "anac_aggiudicazioni",
        ["cig", "id_aggiudicazione"],
    )
    op.create_table(
        "anac_import",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("anac_import")
    op.drop_table("anac_aggiudicazioni")
    op.drop_table("anac_aggiudicatari")
