"""add recognition error code

Revision ID: ae41fd7f70ef
Revises: c6474561c73d
Create Date: 2026-12-25 11:25:55.472573

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ae41fd7f70ef'
down_revision: Union[str, Sequence[str], None] = 'c6474561c73d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('recognition_tasks', schema=None) as batch_op:
        batch_op.add_column(sa.Column('error_code', sa.String(length=32), nullable=True))



def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('recognition_tasks', schema=None) as batch_op:
        batch_op.drop_column('error_code')

