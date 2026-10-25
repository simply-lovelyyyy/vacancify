"""vacancy translation

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-25 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'vacancy_translation',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('merged_id', sa.BigInteger(), nullable=False),
        sa.Column('text_hash', sa.String(length=64), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=False),
        sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['merged_id'], ['merged_vacancy.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('merged_id', 'text_hash', name='uq_translation_text'),
    )
    op.create_index('ix_vacancy_translation_merged_id', 'vacancy_translation', ['merged_id'])
    op.create_index('ix_vacancy_translation_created_at', 'vacancy_translation', ['created_at'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('vacancy_translation')
