"""add answer sheet capture tables

Revision ID: 1e21af811339
Revises: f16e68266328
Create Date: 2026-12-24 16:48:37.143017

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1e21af811339'
down_revision: Union[str, Sequence[str], None] = 'f16e68266328'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('capture_tickets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('session_id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('revoked_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['user.id'], name=op.f('fk_capture_tickets_created_by_user'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['assessment_sessions.id'], name=op.f('fk_capture_tickets_session_id_assessment_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_capture_tickets')),
    sa.UniqueConstraint('token_hash', name='capture_ticket_token_hash')
    )
    with op.batch_alter_table('capture_tickets', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_capture_tickets_created_by'), ['created_by'], unique=False)
        batch_op.create_index(batch_op.f('ix_capture_tickets_session_id'), ['session_id'], unique=False)

    op.create_table('submission_pages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('attempt_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('mime', sa.String(length=100), nullable=False),
    sa.Column('byte_size', sa.Integer(), nullable=False),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('client_upload_id', sa.String(length=64), nullable=False),
    sa.Column('capture_ticket_id', sa.Integer(), nullable=True),
    sa.Column('uploaded_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("source IN ('mobile', 'upload')", name=op.f('ck_submission_pages_submission_page_source_valid')),
    sa.CheckConstraint('position >= 0', name=op.f('ck_submission_pages_submission_page_position_non_negative')),
    sa.ForeignKeyConstraint(['attempt_id'], ['assessment_attempts.id'], name=op.f('fk_submission_pages_attempt_id_assessment_attempts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['capture_ticket_id'], ['capture_tickets.id'], name=op.f('fk_submission_pages_capture_ticket_id_capture_tickets'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['uploaded_by'], ['user.id'], name=op.f('fk_submission_pages_uploaded_by_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_submission_pages')),
    sa.UniqueConstraint('attempt_id', 'client_upload_id', name='submission_page_client_upload')
    )
    with op.batch_alter_table('submission_pages', schema=None) as batch_op:
        batch_op.create_index('ix_submission_pages_attempt_pos', ['attempt_id', 'position'], unique=False)
        batch_op.create_index(batch_op.f('ix_submission_pages_capture_ticket_id'), ['capture_ticket_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_submission_pages_sha256'), ['sha256'], unique=False)
        batch_op.create_index(batch_op.f('ix_submission_pages_uploaded_by'), ['uploaded_by'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    # 索引随表一起删除;MySQL 不允许先单独删除外键正在使用的索引。
    op.drop_table('submission_pages')
    op.drop_table('capture_tickets')
