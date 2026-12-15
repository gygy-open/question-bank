"""composition ownership (user/team), grants, and persistent source dependencies

Revision ID: a8b9c0d1e2f3
Revises: f3a4b5c6d7e8
Create Date: 2026-12-15 15:25:00.000000

注意:
- 本迁移为单版本一步到位迁移(删除 scope_type 与旧约束,切换为多态 owner_type/owner_id
  与可空 default_subject_id)。
- downgrade() 属于有损操作(无法还原跨题库归属与独立团队),线上回退请恢复迁移前备份。
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.migration.composition_ownership")

_ASSET_RE = re.compile(r"asset:(\d+)")

_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _extract_asset_ids(value: Any) -> Set[int]:
    """递归提取 JSON 结构或字符串中出现的所有 asset:<id> 媒体引用。"""
    found: Set[int] = set()
    if value is None:
        return found
    if isinstance(value, str):
        for m in _ASSET_RE.findall(value):
            found.add(int(m))
    elif isinstance(value, dict):
        for v in value.values():
            found.update(_extract_asset_ids(v))
    elif isinstance(value, list):
        for item in value:
            found.update(_extract_asset_ids(item))
    return found


def _parse_json(raw: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:
            return None
    return raw


def _iter_snapshot_nodes(snapshot: Any) -> Iterable[Dict[str, Any]]:
    """兼容历史各版本定稿快照结构(v1/v2/v3 nodes 树或扁平列表)。"""
    data = _parse_json(snapshot)
    if not isinstance(data, dict):
        return
    nodes = data.get("nodes") or data.get("blocks") or []
    if not isinstance(nodes, list):
        return
    stack = list(nodes)
    while stack:
        node = stack.pop(0)
        if not isinstance(node, dict):
            continue
        yield node
        children = node.get("children")
        if isinstance(children, list):
            stack.extend(children)


def _drop_mysql_fk_on_columns(bind, table_name: str, columns: Set[str]) -> None:
    """在 MySQL 上按列名查找并删除外键约束(兼容历史自动命名或 naming_convention 命名)。"""
    inspector = sa.inspect(bind)
    for fk in inspector.get_foreign_keys(table_name):
        if set(fk.get("constrained_columns") or []) & columns and fk.get("name"):
            op.drop_constraint(fk["name"], table_name, type_="foreignkey")


def _drop_mysql_check_by_name(bind, table_name: str, names: Set[str]) -> None:
    inspector = sa.inspect(bind)
    for ck in inspector.get_check_constraints(table_name):
        if ck.get("name") in names:
            op.drop_constraint(ck["name"], table_name, type_="check")


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # ------------------------------------------------------------------
    # 1. 创建 composition_grants 与 composition_sources 表
    # ------------------------------------------------------------------
    if "composition_grants" not in existing_tables:
        op.create_table(
            "composition_grants",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("composition_id", sa.Integer(), nullable=False),
            sa.Column("principal_type", sa.String(length=20), nullable=False),
            sa.Column("principal_id", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(length=20), nullable=False),
            sa.Column("created_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["composition_id"], ["compositions.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by"], ["user.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "composition_id",
                "principal_type",
                "principal_id",
                name="uq_composition_grants_comp_principal",
            ),
        )
        op.create_index("ix_composition_grants_id", "composition_grants", ["id"], unique=False)
        op.create_index(
            "ix_composition_grants_composition_id",
            "composition_grants",
            ["composition_id"],
            unique=False,
        )
        op.create_index(
            "ix_composition_grants_principal",
            "composition_grants",
            ["principal_type", "principal_id"],
            unique=False,
        )

    if "composition_sources" not in existing_tables:
        op.create_table(
            "composition_sources",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("composition_id", sa.Integer(), nullable=False),
            sa.Column("holder_type", sa.String(length=20), nullable=False),
            sa.Column("holder_id", sa.String(length=64), nullable=False),
            sa.Column("source_type", sa.String(length=20), nullable=False),
            sa.Column("source_id", sa.Integer(), nullable=False),
            sa.Column("source_revision", sa.Integer(), nullable=True),
            sa.Column("subject_id", sa.Integer(), nullable=False),
            sa.Column("is_restricted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("restricted_to_user_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["composition_id"], ["compositions.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_composition_sources_id", "composition_sources", ["id"], unique=False)
        op.create_index(
            "ix_composition_sources_composition_id",
            "composition_sources",
            ["composition_id"],
            unique=False,
        )
        op.create_index(
            "ix_composition_sources_source",
            "composition_sources",
            ["source_type", "source_id"],
            unique=False,
        )
        op.create_index(
            "ix_composition_sources_subject_id",
            "composition_sources",
            ["subject_id"],
            unique=False,
        )

    # ------------------------------------------------------------------
    # 2. 为存在 shared 组稿或文件夹的题库创建关联题库团队 (legacy_subject_id)
    # ------------------------------------------------------------------
    comp_count_before = bind.execute(sa.text("SELECT COUNT(*) FROM compositions")).scalar_one()
    folder_count_before = bind.execute(sa.text("SELECT COUNT(*) FROM folders")).scalar_one()

    shared_subject_ids: Set[int] = set()
    for row in bind.execute(
        sa.text("SELECT DISTINCT subject_id FROM compositions WHERE scope_type = 'shared'")
    ).all():
        if row[0] is not None:
            shared_subject_ids.add(int(row[0]))
    for row in bind.execute(
        sa.text("SELECT DISTINCT subject_id FROM folders WHERE scope_type = 'shared'")
    ).all():
        if row[0] is not None:
            shared_subject_ids.add(int(row[0]))

    existing_team_names: Set[str] = {
        r[0] for r in bind.execute(sa.text("SELECT name FROM teams")).all()
    }
    subject_to_team: Dict[int, int] = {
        int(r[1]): int(r[0])
        for r in bind.execute(
            sa.text("SELECT id, legacy_subject_id FROM teams WHERE legacy_subject_id IS NOT NULL")
        ).all()
    }

    now = datetime.utcnow()
    teams_tbl = sa.table(
        "teams",
        sa.column("id", sa.Integer),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("member_revision", sa.Integer),
        sa.column("legacy_subject_id", sa.Integer),
        sa.column("created_by", sa.Integer),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )

    for sid in sorted(shared_subject_ids):
        if sid in subject_to_team:
            continue
        subj = bind.execute(
            sa.text("SELECT name, created_by FROM subjects WHERE id = :sid"), {"sid": sid}
        ).first()
        base_name = (subj[0] if subj and subj[0] else f"Subject {sid}").strip()
        candidate = base_name
        if candidate in existing_team_names:
            candidate = f"{base_name} (#{sid})"
        existing_team_names.add(candidate)

        res = bind.execute(
            teams_tbl.insert().values(
                name=candidate,
                description=None,
                member_revision=1,
                legacy_subject_id=sid,
                created_by=subj[1] if subj else None,
                created_at=now,
                updated_at=now,
            )
        )
        team_id = res.inserted_primary_key[0] if res.inserted_primary_key else None
        if team_id is None:
            team_id = bind.execute(
                sa.text("SELECT id FROM teams WHERE legacy_subject_id = :sid"), {"sid": sid}
            ).scalar_one()
        subject_to_team[sid] = int(team_id)

    # ------------------------------------------------------------------
    # 3 & 4 & 5. 迁移 compositions / folders / composition_versions
    # SQLite 下需在受控连接上暂时关闭外键，避免重建被引用表时触发级联删除。
    # ------------------------------------------------------------------
    if dialect == "sqlite":
        bind.execute(sa.text("PRAGMA foreign_keys=OFF"))

    try:
        # --- 3. compositions ---
        op.add_column("compositions", sa.Column("owner_type", sa.String(length=20), nullable=True))
        op.add_column("compositions", sa.Column("_new_owner_id", sa.Integer(), nullable=True))
        op.add_column("compositions", sa.Column("default_subject_id", sa.Integer(), nullable=True))

        comp_rows = bind.execute(
            sa.text("SELECT id, scope_type, owner_id, subject_id, created_by FROM compositions")
        ).all()
        for cid, scope_type, old_owner_id, subj_id, created_by in comp_rows:
            if scope_type == "shared":
                otype = "team"
                oid = subject_to_team[int(subj_id)]
            else:
                otype = "user"
                oid = int(old_owner_id) if old_owner_id is not None else int(created_by or 0)
            bind.execute(
                sa.text(
                    "UPDATE compositions "
                    "SET owner_type = :ot, _new_owner_id = :oid, default_subject_id = :dsid "
                    "WHERE id = :cid"
                ),
                {"ot": otype, "oid": oid, "dsid": subj_id, "cid": cid},
            )

        if dialect == "sqlite":
            with op.batch_alter_table("compositions", naming_convention=_NAMING_CONVENTION) as batch_op:
                batch_op.drop_constraint("ck_compositions_scope_owner", type_="check")
                batch_op.drop_index("ix_compositions_subject_scope_owner")
                batch_op.drop_index("ix_compositions_owner_id")
                batch_op.drop_index("ix_compositions_subject_id")
                batch_op.drop_column("scope_type")
                batch_op.drop_column("owner_id")
                batch_op.drop_column("subject_id")
                batch_op.alter_column(
                    "_new_owner_id",
                    new_column_name="owner_id",
                    existing_type=sa.Integer(),
                    nullable=False,
                )
                batch_op.alter_column(
                    "owner_type",
                    existing_type=sa.String(length=20),
                    nullable=False,
                )
                batch_op.create_foreign_key(
                    "fk_compositions_default_subject_id_subjects",
                    "subjects",
                    ["default_subject_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            op.create_index("ix_compositions_owner_id", "compositions", ["owner_id"], unique=False)
            op.create_index(
                "ix_compositions_default_subject_id",
                "compositions",
                ["default_subject_id"],
                unique=False,
            )
            op.create_index(
                "ix_compositions_owner_type_owner_id",
                "compositions",
                ["owner_type", "owner_id"],
                unique=False,
            )
        else:
            _drop_mysql_check_by_name(bind, "compositions", {"ck_compositions_scope_owner", "scope_owner"})
            _drop_mysql_fk_on_columns(bind, "compositions", {"owner_id", "subject_id"})
            op.drop_index("ix_compositions_subject_scope_owner", table_name="compositions")
            op.drop_index("ix_compositions_owner_id", table_name="compositions")
            op.drop_index("ix_compositions_subject_id", table_name="compositions")
            op.drop_column("compositions", "scope_type")
            op.drop_column("compositions", "owner_id")
            op.drop_column("compositions", "subject_id")
            op.alter_column(
                "compositions",
                "_new_owner_id",
                new_column_name="owner_id",
                existing_type=sa.Integer(),
                nullable=False,
            )
            op.alter_column(
                "compositions",
                "owner_type",
                existing_type=sa.String(length=20),
                nullable=False,
            )
            op.create_foreign_key(
                "fk_compositions_default_subject_id_subjects",
                "compositions",
                "subjects",
                ["default_subject_id"],
                ["id"],
                ondelete="SET NULL",
            )
            op.create_index("ix_compositions_owner_id", "compositions", ["owner_id"], unique=False)
            op.create_index(
                "ix_compositions_default_subject_id",
                "compositions",
                ["default_subject_id"],
                unique=False,
            )
            op.create_index(
                "ix_compositions_owner_type_owner_id",
                "compositions",
                ["owner_type", "owner_id"],
                unique=False,
            )

        # --- 4. folders ---
        op.add_column("folders", sa.Column("owner_type", sa.String(length=20), nullable=True))
        op.add_column("folders", sa.Column("_new_owner_id", sa.Integer(), nullable=True))

        folder_rows = bind.execute(
            sa.text("SELECT id, scope_type, owner_id, subject_id, created_by FROM folders")
        ).all()
        for fid, scope_type, old_owner_id, subj_id, created_by in folder_rows:
            if scope_type == "shared":
                otype = "team"
                oid = subject_to_team[int(subj_id)]
            else:
                otype = "user"
                oid = int(old_owner_id) if old_owner_id is not None else int(created_by or 0)
            bind.execute(
                sa.text(
                    "UPDATE folders SET owner_type = :ot, _new_owner_id = :oid WHERE id = :fid"
                ),
                {"ot": otype, "oid": oid, "fid": fid},
            )

        if dialect == "sqlite":
            with op.batch_alter_table("folders", naming_convention=_NAMING_CONVENTION) as batch_op:
                batch_op.drop_constraint("ck_folders_scope_owner", type_="check")
                batch_op.drop_index("ix_folders_subject_scope_owner")
                batch_op.drop_index("ix_folders_owner_id")
                batch_op.drop_index("ix_folders_subject_id")
                batch_op.drop_column("scope_type")
                batch_op.drop_column("owner_id")
                batch_op.drop_column("subject_id")
                batch_op.alter_column(
                    "_new_owner_id",
                    new_column_name="owner_id",
                    existing_type=sa.Integer(),
                    nullable=False,
                )
                batch_op.alter_column(
                    "owner_type",
                    existing_type=sa.String(length=20),
                    nullable=False,
                )
            op.create_index("ix_folders_owner_id", "folders", ["owner_id"], unique=False)
            op.create_index(
                "ix_folders_owner_type_owner_id",
                "folders",
                ["owner_type", "owner_id"],
                unique=False,
            )
        else:
            _drop_mysql_check_by_name(bind, "folders", {"ck_folders_scope_owner", "scope_owner"})
            _drop_mysql_fk_on_columns(bind, "folders", {"owner_id", "subject_id"})
            op.drop_index("ix_folders_subject_scope_owner", table_name="folders")
            op.drop_index("ix_folders_owner_id", table_name="folders")
            op.drop_index("ix_folders_subject_id", table_name="folders")
            op.drop_column("folders", "scope_type")
            op.drop_column("folders", "owner_id")
            op.drop_column("folders", "subject_id")
            op.alter_column(
                "folders",
                "_new_owner_id",
                new_column_name="owner_id",
                existing_type=sa.Integer(),
                nullable=False,
            )
            op.alter_column(
                "folders",
                "owner_type",
                existing_type=sa.String(length=20),
                nullable=False,
            )
            op.create_index("ix_folders_owner_id", "folders", ["owner_id"], unique=False)
            op.create_index(
                "ix_folders_owner_type_owner_id",
                "folders",
                ["owner_type", "owner_id"],
                unique=False,
            )

        # --- 5. composition_versions.subject_id 改为可空 + ON DELETE SET NULL ---
        if dialect == "sqlite":
            with op.batch_alter_table(
                "composition_versions", naming_convention=_NAMING_CONVENTION
            ) as batch_op:
                batch_op.drop_constraint("fk_composition_versions_subject_id_subjects", type_="foreignkey")
                batch_op.alter_column("subject_id", existing_type=sa.Integer(), nullable=True)
                batch_op.create_foreign_key(
                    "fk_composition_versions_subject_id_subjects",
                    "subjects",
                    ["subject_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
        else:
            _drop_mysql_fk_on_columns(bind, "composition_versions", {"subject_id"})
            op.alter_column(
                "composition_versions", "subject_id", existing_type=sa.Integer(), nullable=True
            )
            op.create_foreign_key(
                "fk_composition_versions_subject_id_subjects",
                "composition_versions",
                "subjects",
                ["subject_id"],
                ["id"],
                ondelete="SET NULL",
            )
    finally:
        if dialect == "sqlite":
            bind.execute(sa.text("PRAGMA foreign_keys=ON"))

    # SQLite 迁移完整性校验:外键检查 + 行数一致
    comp_count_after = bind.execute(sa.text("SELECT COUNT(*) FROM compositions")).scalar_one()
    folder_count_after = bind.execute(sa.text("SELECT COUNT(*) FROM folders")).scalar_one()
    if comp_count_after != comp_count_before or folder_count_after != folder_count_before:
        raise RuntimeError(
            f"Row count mismatch after migration: compositions {comp_count_before}->{comp_count_after}, "
            f"folders {folder_count_before}->{folder_count_after}"
        )
    if dialect == "sqlite":
        for tbl in (
            "compositions",
            "folders",
            "composition_versions",
            "composition_nodes",
            "composition_sources",
            "composition_grants",
        ):
            fk_errors = bind.execute(sa.text(f"PRAGMA foreign_key_check({tbl})")).all()
            if fk_errors:
                raise RuntimeError(
                    f"SQLite foreign_key_check({tbl}) failed after migration: {fk_errors[:5]}"
                )

    # ------------------------------------------------------------------
    # 6. 回填 composition_sources (覆盖草稿节点与历史定稿版本快照)
    # ------------------------------------------------------------------
    questions_meta: Dict[int, Tuple[int, bool, Optional[int]]] = {
        int(r[0]): (int(r[1]), (r[2] == "private"), (int(r[3]) if r[3] is not None else None))
        for r in bind.execute(
            sa.text("SELECT id, subject_id, visibility, created_by FROM questions")
        ).all()
        if r[1] is not None
    }
    stimuli_meta: Dict[int, Tuple[int, bool, Optional[int]]] = {
        int(r[0]): (int(r[1]), (r[2] == "private"), (int(r[3]) if r[3] is not None else None))
        for r in bind.execute(
            sa.text("SELECT id, subject_id, visibility, created_by FROM stimuli")
        ).all()
        if r[1] is not None
    }
    media_meta: Dict[int, int] = {
        int(r[0]): int(r[1])
        for r in bind.execute(
            sa.text("SELECT id, subject_id FROM media_assets WHERE subject_id IS NOT NULL")
        ).all()
    }

    sources_tbl = sa.table(
        "composition_sources",
        sa.column("composition_id", sa.Integer),
        sa.column("holder_type", sa.String),
        sa.column("holder_id", sa.String),
        sa.column("source_type", sa.String),
        sa.column("source_id", sa.Integer),
        sa.column("source_revision", sa.Integer),
        sa.column("subject_id", sa.Integer),
        sa.column("is_restricted", sa.Boolean),
        sa.column("restricted_to_user_id", sa.Integer),
    )

    source_rows: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[int, str, str, str, int]] = set()

    def _add_source(
        comp_id: int,
        holder_type: str,
        holder_id: str,
        source_type: str,
        source_id: int,
        source_revision: Optional[int],
        subject_id: int,
        is_restricted: bool,
        restricted_to_user_id: Optional[int],
    ) -> None:
        key = (comp_id, holder_type, holder_id, source_type, source_id)
        if key in seen_keys:
            return
        seen_keys.add(key)
        source_rows.append(
            {
                "composition_id": comp_id,
                "holder_type": holder_type,
                "holder_id": holder_id,
                "source_type": source_type,
                "source_id": source_id,
                "source_revision": source_revision,
                "subject_id": subject_id,
                "is_restricted": is_restricted,
                "restricted_to_user_id": restricted_to_user_id if is_restricted else None,
            }
        )

    # 6a. 草稿节点
    for nid, comp_id, qid, qrev, sid, srev, content in bind.execute(
        sa.text(
            "SELECT id, composition_id, question_id, question_revision, "
            "stimulus_id, stimulus_revision, content FROM composition_nodes"
        )
    ).all():
        if qid is not None and int(qid) in questions_meta:
            q_subj, q_priv, q_author = questions_meta[int(qid)]
            _add_source(
                int(comp_id), "node", str(nid), "question", int(qid), qrev, q_subj, q_priv, q_author
            )
        if sid is not None and int(sid) in stimuli_meta:
            s_subj, s_priv, s_author = stimuli_meta[int(sid)]
            _add_source(
                int(comp_id), "node", str(nid), "stimulus", int(sid), srev, s_subj, s_priv, s_author
            )
        for asset_id in _extract_asset_ids(_parse_json(content)):
            if asset_id in media_meta:
                _add_source(
                    int(comp_id),
                    "node",
                    str(nid),
                    "media",
                    asset_id,
                    None,
                    media_meta[asset_id],
                    False,
                    None,
                )

    # 6b. 历史定稿版本快照 (同时覆盖 content 与 snapshot.nodes[].question)
    for vid, comp_id, snapshot in bind.execute(
        sa.text("SELECT id, composition_id, snapshot FROM composition_versions")
    ).all():
        holder_id = str(vid)
        for node in _iter_snapshot_nodes(snapshot):
            qid = node.get("question_id")
            if qid is not None and int(qid) in questions_meta:
                q_subj, q_priv, q_author = questions_meta[int(qid)]
                _add_source(
                    int(comp_id),
                    "version",
                    holder_id,
                    "question",
                    int(qid),
                    node.get("question_revision"),
                    q_subj,
                    q_priv,
                    q_author,
                )
            sid = node.get("stimulus_id")
            if sid is not None and int(sid) in stimuli_meta:
                s_subj, s_priv, s_author = stimuli_meta[int(sid)]
                _add_source(
                    int(comp_id),
                    "version",
                    holder_id,
                    "stimulus",
                    int(sid),
                    node.get("stimulus_revision"),
                    s_subj,
                    s_priv,
                    s_author,
                )
            for asset_id in _extract_asset_ids(node.get("content")) | _extract_asset_ids(
                node.get("question")
            ):
                if asset_id in media_meta:
                    _add_source(
                        int(comp_id),
                        "version",
                        holder_id,
                        "media",
                        asset_id,
                        None,
                        media_meta[asset_id],
                        False,
                        None,
                    )

    if source_rows:
        bind.execute(sources_tbl.insert(), source_rows)

    # ------------------------------------------------------------------
    # 7. 迁移审计日志:统计违反不变量 I 的存量团队组稿(私有来源混入共享组稿等)
    # ------------------------------------------------------------------
    team_comp_ids = {
        int(r[0])
        for r in bind.execute(
            sa.text("SELECT id FROM compositions WHERE owner_type = 'team'")
        ).all()
    }
    violated_comps: Set[int] = set()
    reason_counts: Counter = Counter()
    for row in source_rows:
        if row["is_restricted"] and row["composition_id"] in team_comp_ids:
            violated_comps.add(row["composition_id"])
            reason_counts["private_in_team"] += 1
        elif row["is_restricted"] and row["restricted_to_user_id"] is None:
            violated_comps.add(row["composition_id"])
            reason_counts["private_unknown_author"] += 1

    logger.info(
        "Composition ownership migration complete: compositions=%d, folders=%d, "
        "legacy_teams=%d, source_deps=%d, invariant_violations=%d, reasons=%s",
        comp_count_after,
        folder_count_after,
        len(subject_to_team),
        len(source_rows),
        len(violated_comps),
        dict(reason_counts),
    )


def downgrade() -> None:
    """有损降级:无法还原跨题库归属与独立团队,仅用于开发/测试环境回滚。"""
    bind = op.get_bind()
    dialect = bind.dialect.name

    affected = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM compositions "
            "WHERE default_subject_id IS NULL OR owner_type = 'team'"
        )
    ).scalar_one()
    logger.warning(
        "Lossy downgrade of composition ownership migration: %d compositions may lose "
        "team/cross-bank ownership semantics. Prefer restoring from pre-migration backup.",
        affected,
    )

    fallback_subject_id = bind.execute(
        sa.text("SELECT id FROM subjects ORDER BY id ASC LIMIT 1")
    ).scalar_one_or_none()

    if dialect == "sqlite":
        bind.execute(sa.text("PRAGMA foreign_keys=OFF"))

    try:
        # 还原 composition_versions.subject_id
        if fallback_subject_id is not None:
            bind.execute(
                sa.text(
                    "UPDATE composition_versions SET subject_id = :sid WHERE subject_id IS NULL"
                ),
                {"sid": fallback_subject_id},
            )
        if dialect == "sqlite":
            with op.batch_alter_table(
                "composition_versions", naming_convention=_NAMING_CONVENTION
            ) as batch_op:
                batch_op.drop_constraint(
                    "fk_composition_versions_subject_id_subjects", type_="foreignkey"
                )
                batch_op.alter_column("subject_id", existing_type=sa.Integer(), nullable=False)
                batch_op.create_foreign_key(
                    "fk_composition_versions_subject_id_subjects",
                    "subjects",
                    ["subject_id"],
                    ["id"],
                )
        else:
            _drop_mysql_fk_on_columns(bind, "composition_versions", {"subject_id"})
            op.alter_column(
                "composition_versions", "subject_id", existing_type=sa.Integer(), nullable=False
            )
            op.create_foreign_key(
                "fk_composition_versions_subject_id_subjects",
                "composition_versions",
                "subjects",
                ["subject_id"],
                ["id"],
            )

        # 还原 folders
        op.add_column("folders", sa.Column("scope_type", sa.String(length=8), nullable=True))
        op.add_column("folders", sa.Column("_old_owner_id", sa.Integer(), nullable=True))
        op.add_column("folders", sa.Column("subject_id", sa.Integer(), nullable=True))
        bind.execute(
            sa.text(
                "UPDATE folders SET "
                "scope_type = CASE WHEN owner_type = 'team' THEN 'shared' ELSE 'personal' END, "
                "_old_owner_id = CASE WHEN owner_type = 'team' THEN NULL ELSE owner_id END, "
                "subject_id = :sid"
            ),
            {"sid": fallback_subject_id or 1},
        )
        if dialect == "sqlite":
            with op.batch_alter_table("folders", naming_convention=_NAMING_CONVENTION) as batch_op:
                batch_op.drop_index("ix_folders_owner_type_owner_id")
                batch_op.drop_index("ix_folders_owner_id")
                batch_op.drop_column("owner_type")
                batch_op.drop_column("owner_id")
                batch_op.alter_column(
                    "_old_owner_id",
                    new_column_name="owner_id",
                    existing_type=sa.Integer(),
                    nullable=True,
                )
                batch_op.alter_column("scope_type", existing_type=sa.String(length=8), nullable=False)
                batch_op.alter_column("subject_id", existing_type=sa.Integer(), nullable=False)
                batch_op.create_foreign_key("fk_folders_owner_id_user", "user", ["owner_id"], ["id"])
                batch_op.create_foreign_key(
                    "fk_folders_subject_id_subjects", "subjects", ["subject_id"], ["id"]
                )
                batch_op.create_check_constraint(
                    "scope_owner",
                    "(scope_type = 'shared' AND owner_id IS NULL) OR "
                    "(scope_type = 'personal' AND owner_id IS NOT NULL)",
                )
            op.create_index("ix_folders_owner_id", "folders", ["owner_id"], unique=False)
            op.create_index("ix_folders_subject_id", "folders", ["subject_id"], unique=False)
            op.create_index(
                "ix_folders_subject_scope_owner",
                "folders",
                ["subject_id", "scope_type", "owner_id"],
                unique=False,
            )

        # 还原 compositions
        op.add_column("compositions", sa.Column("scope_type", sa.String(length=8), nullable=True))
        op.add_column("compositions", sa.Column("_old_owner_id", sa.Integer(), nullable=True))
        op.add_column("compositions", sa.Column("subject_id", sa.Integer(), nullable=True))
        bind.execute(
            sa.text(
                "UPDATE compositions SET "
                "scope_type = CASE WHEN owner_type = 'team' THEN 'shared' ELSE 'personal' END, "
                "_old_owner_id = CASE WHEN owner_type = 'team' THEN NULL ELSE owner_id END, "
                "subject_id = COALESCE(default_subject_id, :sid)"
            ),
            {"sid": fallback_subject_id or 1},
        )
        if dialect == "sqlite":
            with op.batch_alter_table("compositions", naming_convention=_NAMING_CONVENTION) as batch_op:
                batch_op.drop_constraint(
                    "fk_compositions_default_subject_id_subjects", type_="foreignkey"
                )
                batch_op.drop_index("ix_compositions_owner_type_owner_id")
                batch_op.drop_index("ix_compositions_default_subject_id")
                batch_op.drop_index("ix_compositions_owner_id")
                batch_op.drop_column("owner_type")
                batch_op.drop_column("owner_id")
                batch_op.drop_column("default_subject_id")
                batch_op.alter_column(
                    "_old_owner_id",
                    new_column_name="owner_id",
                    existing_type=sa.Integer(),
                    nullable=True,
                )
                batch_op.alter_column("scope_type", existing_type=sa.String(length=8), nullable=False)
                batch_op.alter_column("subject_id", existing_type=sa.Integer(), nullable=False)
                batch_op.create_foreign_key(
                    "fk_compositions_owner_id_user", "user", ["owner_id"], ["id"]
                )
                batch_op.create_foreign_key(
                    "fk_compositions_subject_id_subjects", "subjects", ["subject_id"], ["id"]
                )
                batch_op.create_check_constraint(
                    "scope_owner",
                    "(scope_type = 'shared' AND owner_id IS NULL) OR "
                    "(scope_type = 'personal' AND owner_id IS NOT NULL)",
                )
            op.create_index("ix_compositions_owner_id", "compositions", ["owner_id"], unique=False)
            op.create_index("ix_compositions_subject_id", "compositions", ["subject_id"], unique=False)
            op.create_index(
                "ix_compositions_subject_scope_owner",
                "compositions",
                ["subject_id", "scope_type", "owner_id"],
                unique=False,
            )

        op.drop_table("composition_sources")
        op.drop_table("composition_grants")
    finally:
        if dialect == "sqlite":
            bind.execute(sa.text("PRAGMA foreign_keys=ON"))
