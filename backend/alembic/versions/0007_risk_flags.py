"""risk flags (признаки мошенничества)

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-25 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    for table in ('merged_vacancy', 'vacancy'):
        op.add_column(
            table,
            sa.Column('risk_flags', postgresql.ARRAY(sa.String(length=32)), server_default='{}', nullable=False),
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in ('vacancy', 'merged_vacancy'):
        op.drop_column(table, 'risk_flags')
