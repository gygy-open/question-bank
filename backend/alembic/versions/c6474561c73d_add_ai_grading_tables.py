"""add ai grading tables

Revision ID: c6474561c73d
Revises: 1e21af811339
Create Date: 2026-12-24 17:32:25.711405

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c6474561c73d'
down_revision: Union[str, Sequence[str], None] = '1e21af811339'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('recognition_tasks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('session_id', sa.Integer(), nullable=False),
    sa.Column('attempt_id', sa.Integer(), nullable=False),
    sa.Column('pages_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('paused_reason', sa.String(length=20), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('provider_id', sa.Integer(), nullable=True),
    sa.Column('model_name', sa.String(length=100), nullable=True),
    sa.Column('requested_by', sa.Integer(), nullable=True),
    sa.Column('locale', sa.String(length=16), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'processing', 'paused', 'completed', 'failed', 'cancelled')", name=op.f('ck_recognition_tasks_recognition_task_status_valid')),
    sa.ForeignKeyConstraint(['attempt_id'], ['assessment_attempts.id'], name=op.f('fk_recognition_tasks_attempt_id_assessment_attempts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by'], ['user.id'], name=op.f('fk_recognition_tasks_requested_by_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['assessment_sessions.id'], name=op.f('fk_recognition_tasks_session_id_assessment_sessions'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recognition_tasks'))
    )
    with op.batch_alter_table('recognition_tasks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recognition_tasks_attempt_id'), ['attempt_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recognition_tasks_provider_id'), ['provider_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_recognition_tasks_requested_by'), ['requested_by'], unique=False)
        batch_op.create_index(batch_op.f('ix_recognition_tasks_session_id'), ['session_id'], unique=False)
        batch_op.create_index('ix_recognition_tasks_status_created', ['status', 'created_at'], unique=False)

    op.create_table('grade_suggestions',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('attempt_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('recognized_answer', sa.Text(), nullable=True),
    sa.Column('method', sa.String(length=16), nullable=False),
    sa.Column('score', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('max_score', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('rationale', sa.Text(), nullable=True),
    sa.Column('confidence', sa.String(length=10), nullable=False),
    sa.Column('review_reason', sa.String(length=20), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('grade_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=True),
    sa.Column('resolved_by', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("method IN ('rule', 'ai')", name=op.f('ck_grade_suggestions_grade_suggestion_method_valid')),
    sa.CheckConstraint("status IN ('pending', 'accepted', 'modified', 'superseded')", name=op.f('ck_grade_suggestions_grade_suggestion_status_valid')),
    sa.CheckConstraint('score IS NULL OR (score >= 0 AND score <= max_score)', name=op.f('ck_grade_suggestions_grade_suggestion_score_in_range')),
    sa.ForeignKeyConstraint(['attempt_id'], ['assessment_attempts.id'], name=op.f('fk_grade_suggestions_attempt_id_assessment_attempts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['grade_id'], ['response_grades.id'], name=op.f('fk_grade_suggestions_grade_id_response_grades'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['item_id'], ['assessment_items.id'], name=op.f('fk_grade_suggestions_item_id_assessment_items'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['resolved_by'], ['user.id'], name=op.f('fk_grade_suggestions_resolved_by_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['task_id'], ['recognition_tasks.id'], name=op.f('fk_grade_suggestions_task_id_recognition_tasks'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_grade_suggestions')),
    sa.UniqueConstraint('task_id', 'item_id', name='suggestion_per_task_item')
    )
    with op.batch_alter_table('grade_suggestions', schema=None) as batch_op:
        batch_op.create_index('ix_grade_suggestions_attempt_status', ['attempt_id', 'status'], unique=False)
        batch_op.create_index(batch_op.f('ix_grade_suggestions_grade_id'), ['grade_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_grade_suggestions_item_id'), ['item_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_grade_suggestions_resolved_by'), ['resolved_by'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    # 索引随表一起删除;MySQL 不允许先单独删除外键正在使用的索引。
    op.drop_table('grade_suggestions')
    op.drop_table('recognition_tasks')
