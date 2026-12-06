"""composition node local edit flag

Revision ID: e2b4d6f8a0c1
Revises: a7c9e1f3b5d2
Create Date: 2026-12-06 15:00:00.000000

Question nodes may carry a composition-local copy of the question content that differs from
the question bank; ``content_locally_modified`` marks such nodes.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e2b4d6f8a0c1'
down_revision: Union[str, Sequence[str], None] = 'a7c9e1f3b5d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('composition_nodes', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'content_locally_modified', sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )


def downgrade() -> None:
    with op.batch_alter_table('composition_nodes', schema=None) as batch_op:
        batch_op.drop_column('content_locally_modified')
