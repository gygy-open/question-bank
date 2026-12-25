"""add homework attachments

Revision ID: 64fb8b6ff250
Revises: f1ef4ce87528
Create Date: 2026-12-25 16:10:51.030105

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '64fb8b6ff250'
down_revision: Union[str, Sequence[str], None] = 'f1ef4ce87528'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('assessment_attachments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('assessment_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('mime', sa.String(length=100), nullable=False),
    sa.Column('byte_size', sa.Integer(), nullable=False),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('uploaded_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['assessment_id'], ['assessments.id'], name=op.f('fk_assessment_attachments_assessment_id_assessments'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['user.id'], name=op.f('fk_assessment_attachments_uploaded_by_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assessment_attachments'))
    )
    with op.batch_alter_table('assessment_attachments', schema=None) as batch_op:
        batch_op.create_index('ix_assessment_attachments_assessment_pos', ['assessment_id', 'position'], unique=False)
        batch_op.create_index(batch_op.f('ix_assessment_attachments_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_assessment_attachments_sha256'), ['sha256'], unique=False)



def downgrade() -> None:
    """Downgrade schema."""
    # 直接删表,索引随表删除;MySQL 不允许先删外键正在使用的索引。
    op.drop_table('assessment_attachments')
