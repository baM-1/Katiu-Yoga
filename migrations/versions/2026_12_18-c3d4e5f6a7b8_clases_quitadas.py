"""clases de Flow quitadas

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-18 13:30:00

- `flow_classes.removed`: Kat quitó la clase (no sale en listas ni cuenta en el corte). Se marca
  en vez de borrar para que el contrato no la vuelva a crear sola (ADR-0011).
Las particulares ya tenían `class_sessions.cancelled`. No toca datos existentes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("flow_classes") as batch:
        batch.add_column(sa.Column("removed", sa.Boolean(), server_default="0", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("flow_classes") as batch:
        batch.drop_column("removed")
