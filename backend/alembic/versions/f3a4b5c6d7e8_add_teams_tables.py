"""add teams and team_members tables

Revision ID: f3a4b5c6d7e8
Revises: e2b4d6f8a0c1
Create Date: 2026-12-15 15:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e2b4d6f8a0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建 teams 与 team_members 表(自包含 DDL,兼容 SQLite 与 MySQL)。"""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "teams" not in existing_tables:
        op.create_table(
            "teams",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("description", sa.String(length=500), nullable=True),
            sa.Column("member_revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("legacy_subject_id", sa.Integer(), nullable=True),
            sa.Column("created_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
            sa.ForeignKeyConstraint(["legacy_subject_id"], ["subjects.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("legacy_subject_id", name="uq_teams_legacy_subject_id"),
        )
        op.create_index("ix_teams_id", "teams", ["id"], unique=False)
        op.create_index("ix_teams_name", "teams", ["name"], unique=False)
        op.create_index("ix_teams_deleted_at", "teams", ["deleted_at"], unique=False)

    if "team_members" not in existing_tables:
        op.create_table(
            "team_members",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("team_id", "user_id", name="uq_team_members_team_user"),
        )
        op.create_index("ix_team_members_id", "team_members", ["id"], unique=False)
        op.create_index("ix_team_members_team_id", "team_members", ["team_id"], unique=False)
        op.create_index("ix_team_members_user_id", "team_members", ["user_id"], unique=False)


def downgrade() -> None:
    """删除 team_members 与 teams 表。"""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "team_members" in existing_tables:
        op.drop_table("team_members")
    if "teams" in existing_tables:
        op.drop_table("teams")
