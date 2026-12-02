"""flow (clases por contrato y pagos del recinto) y «Confirmo» en las clases

Revision ID: 9e3f4a5b6c7d
Revises: 8d2e3f4a5b6c
Create Date: 2026-12-02 17:00:00

Dos tablas nuevas para Flow (ver ADR-0010) y dos columnas en las clases: `confirmed` (botón
«Confirmo» de Hoy) y `price_fixed` (precio puesto a mano en una clase esporádica, que manda
sobre la tarifa del alumno). No toca datos existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "9e3f4a5b6c7d"
down_revision: Union[str, Sequence[str], None] = "8d2e3f4a5b6c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "flow_classes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column(
            "status", sa.Enum("PENDING", "GIVEN", "SKIPPED", name="flowstatus"), nullable=False
        ),
        sa.Column("extra", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("date", "start_time"),
    )
    op.create_index(op.f("ix_flow_classes_date"), "flow_classes", ["date"], unique=False)
    op.create_table(
        "flow_payments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_flow_payments_period"), "flow_payments", ["period"], unique=False)
    with op.batch_alter_table("class_sessions") as batch:
        batch.add_column(sa.Column("confirmed", sa.Boolean(), server_default="0", nullable=False))
        batch.add_column(
            sa.Column("price_fixed", sa.Boolean(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("class_sessions") as batch:
        batch.drop_column("price_fixed")
        batch.drop_column("confirmed")
    op.drop_index(op.f("ix_flow_payments_period"), table_name="flow_payments")
    op.drop_table("flow_payments")
    op.drop_index(op.f("ix_flow_classes_date"), table_name="flow_classes")
    op.drop_table("flow_classes")
