"""clases esporádicas de Flow y precio fijo en clases particulares

Revision ID: a1b2c3d4e5f6
Revises: 9e3f4a5b6c7d
Create Date: 2026-12-02 18:15:00

- `flow_classes.extra`: clase de Flow creada a mano con «+ Nueva clase». Puede haber más de una
  clase de Flow el mismo día (a distinta hora): la fecha deja de ser única y lo único es
  (fecha, hora).
- `class_sessions.price_fixed`: precio puesto a mano en una clase esporádica, que manda sobre
  la tarifa de cada alumno.
No toca datos existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "9e3f4a5b6c7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UNIQUE = "uq_flow_classes_date_start_time"


def upgrade() -> None:
    op.drop_index("ix_flow_classes_date", table_name="flow_classes")
    with op.batch_alter_table("flow_classes") as batch:
        batch.add_column(sa.Column("extra", sa.Boolean(), server_default="0", nullable=False))
        batch.create_unique_constraint(UNIQUE, ["date", "start_time"])
    op.create_index("ix_flow_classes_date", "flow_classes", ["date"], unique=False)
    with op.batch_alter_table("class_sessions") as batch:
        batch.add_column(
            sa.Column("price_fixed", sa.Boolean(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("class_sessions") as batch:
        batch.drop_column("price_fixed")
    op.drop_index("ix_flow_classes_date", table_name="flow_classes")
    with op.batch_alter_table("flow_classes") as batch:
        batch.drop_constraint(UNIQUE, type_="unique")
        batch.drop_column("extra")
    op.create_index("ix_flow_classes_date", "flow_classes", ["date"], unique=True)
