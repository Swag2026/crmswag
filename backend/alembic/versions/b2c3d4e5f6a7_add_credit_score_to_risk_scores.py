"""add credit_score to risk_scores

Revision ID: b2c3d4e5f6a7
Revises: 9525ef5c9e43
Create Date: 2026-08-06 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = '9525ef5c9e43'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('risk_scores', sa.Column('credit_score', sa.Numeric(5, 1), nullable=False, server_default='50.0'))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('risk_scores', 'credit_score')
