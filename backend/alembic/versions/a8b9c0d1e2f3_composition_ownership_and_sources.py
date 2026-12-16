"""composition ownership (user/team), grants, and persistent source dependencies

Revision ID: a8b9c0d1e2f3
Revises: f3a4b5c6d7e8
Create Date: 2026-12-15 15:25:00.000000

注意:
- 本迁移为单版本一步到位迁移(删除 scope_type 与旧约束,切换为多态 owner_type/owner_id
  与可空 default_subject_id)。
- downgrade() 属于有损操作(无法还原跨题库归属与独立团队),线上回退请恢复迁移前备份。
- upgrade() 每步按当前表结构判断是否已完成:MySQL DDL 隐式提交,中途失败后可直接重跑。
- 存量来源依赖按“捕获时可读”回填 is_restricted(详见第 6 步),升级前可见的冻结内容升级后仍可见。
- 个人文件夹合并后跨题库重名的根文件夹追加题库名;迁移结果以系统身份写入行为日志。
"""
from __future__ import annotations

from datetime import datetime
import json
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.sql.elements import conv


revision: str = "a8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.migration.composition_ownership")

_ASSET_RE = re.compile(r"asset:(\d+)")
_FOLDER_NAME_MAX = 255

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
            op.drop_constraint(conv(fk["name"]), table_name, type_="foreignkey")


def _drop_mysql_check_by_name(bind, table_name: str, names: Set[str]) -> None:
    inspector = sa.inspect(bind)
    for ck in inspector.get_check_constraints(table_name):
        if ck.get("name") in names:
            # 从数据库读出的是最终名称,conv() 防止 naming_convention 再套一层 ck_<table>_ 前缀
            op.drop_constraint(conv(ck["name"]), table_name, type_="check")


# region 幂等辅助:MySQL DDL 隐式提交,中途失败后重跑需按当前表结构跳过已完成的步骤

def _column_names(bind, table_name: str) -> Set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns(table_name)}


def _index_names(bind, table_name: str) -> Set[str]:
    return {i["name"] for i in sa.inspect(bind).get_indexes(table_name)}


def _drop_index_if_exists(bind, name: str, table_name: str) -> None:
    if name in _index_names(bind, table_name):
        op.drop_index(name, table_name=table_name)


def _create_index_if_missing(bind, name: str, table_name: str, columns: List[str]) -> None:
    if name not in _index_names(bind, table_name):
        op.create_index(name, table_name, columns, unique=False)


def _add_column_if_missing(bind, table_name: str, column: sa.Column) -> None:
    if column.name not in _column_names(bind, table_name):
        op.add_column(table_name, column)


def _fk_on_column(bind, table_name: str, column: str) -> Optional[Dict[str, Any]]:
    for fk in sa.inspect(bind).get_foreign_keys(table_name):
        if fk.get("constrained_columns") == [column]:
            return fk
    return None


def _versions_subject_fk_migrated(bind) -> bool:
    """composition_versions.subject_id 是否已是可空 + ON DELETE SET NULL。"""
    col = next(
        c for c in sa.inspect(bind).get_columns("composition_versions") if c["name"] == "subject_id"
    )
    fk = _fk_on_column(bind, "composition_versions", "subject_id")
    ondelete = ((fk or {}).get("options") or {}).get("ondelete") or ""
    return bool(col["nullable"]) and ondelete.upper() == "SET NULL"

# endregion


def _backfill_owner(bind, table_name: str, subject_to_team: Dict[int, int], *, with_default_subject: bool) -> None:
    """按旧 scope_type 回填 owner_type / _new_owner_id(重复执行结果相同)。"""
    rows = bind.execute(
        sa.text(f"SELECT id, scope_type, owner_id, subject_id, created_by FROM {table_name}")
    ).all()
    for rid, scope_type, old_owner_id, subj_id, created_by in rows:
        if scope_type == "shared":
            otype = "team"
            oid = subject_to_team[int(subj_id)]
        else:
            otype = "user"
            oid = int(old_owner_id) if old_owner_id is not None else int(created_by or 0)
        params = {"ot": otype, "oid": oid, "rid": rid}
        sets = "owner_type = :ot, _new_owner_id = :oid"
        if with_default_subject:
            sets += ", default_subject_id = :dsid"
            params["dsid"] = subj_id
        bind.execute(sa.text(f"UPDATE {table_name} SET {sets} WHERE id = :rid"), params)


def _log_migration_activity(bind, *, resource_type: str, details: Dict[str, Any]) -> None:
    """以系统身份(user_id 为空)写入行为日志,管理员可在“行为日志”中查看迁移结果。"""
    bind.execute(
        sa.table(
            "activity_logs",
            sa.column("user_id", sa.Integer),
            sa.column("action", sa.String),
            sa.column("resource_type", sa.String),
            sa.column("resource_id", sa.Integer),
            sa.column("details", sa.JSON),
            sa.column("created_at", sa.DateTime),
        ).insert(),
        {
            "user_id": None,
            "action": "data_migration",
            "resource_type": resource_type,
            "resource_id": None,
            "details": {"migration": revision, **details},
            "created_at": datetime.utcnow(),
        },
    )


def _disambiguate_personal_root_folders(bind) -> None:
    """个人文件夹去掉 subject_id 后各题库的根目录会合并;同一用户跨题库重名的根文件夹追加题库名。

    已带后缀的名称不再追加,保证重跑幂等;改名明细与改名在同一事务内写入行为日志。
    """
    rows = bind.execute(
        sa.text(
            "SELECT f.id, f.name, f.subject_id, COALESCE(f.owner_id, f.created_by), s.name "
            "FROM folders f LEFT JOIN subjects s ON s.id = f.subject_id "
            "WHERE f.scope_type = 'personal' AND f.parent_id IS NULL"
        )
    ).all()
    groups: Dict[Tuple[Optional[int], str], List[Tuple[int, str, int, Optional[str]]]] = {}
    for fid, name, sid, owner, subject_name in rows:
        groups.setdefault((owner, name), []).append((int(fid), name, int(sid), subject_name))

    renamed: List[Dict[str, Any]] = []
    for items in groups.values():
        if len({sid for _, _, sid, _ in items}) < 2:
            continue
        for fid, name, sid, subject_name in items:
            suffix = f" ({(subject_name or '').strip() or f'#{sid}'})"
            if name.endswith(suffix):
                continue
            new_name = (name[: max(0, _FOLDER_NAME_MAX - len(suffix))] + suffix)[:_FOLDER_NAME_MAX]
            bind.execute(
                sa.text("UPDATE folders SET name = :name WHERE id = :fid"),
                {"name": new_name, "fid": fid},
            )
            renamed.append({"id": fid, "from": name, "to": new_name})
    if renamed:
        _log_migration_activity(
            bind, resource_type="folder", details={"renamed_root_folders": renamed}
        )


def _migrate_owner_columns_sqlite(bind, table_name: str, *, with_default_subject: bool) -> None:
    """SQLite:整表重建一次完成删旧列、改名与约束切换(仅在旧列仍存在时执行)。"""
    with op.batch_alter_table(table_name, naming_convention=_NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint(f"ck_{table_name}_scope_owner", type_="check")
        batch_op.drop_index(f"ix_{table_name}_subject_scope_owner")
        batch_op.drop_index(f"ix_{table_name}_owner_id")
        batch_op.drop_index(f"ix_{table_name}_subject_id")
        batch_op.drop_column("scope_type")
        batch_op.drop_column("owner_id")
        batch_op.drop_column("subject_id")
        batch_op.alter_column(
            "_new_owner_id",
            new_column_name="owner_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
        batch_op.alter_column("owner_type", existing_type=sa.String(length=20), nullable=False)
        if with_default_subject:
            batch_op.create_foreign_key(
                f"fk_{table_name}_default_subject_id_subjects",
                "subjects",
                ["default_subject_id"],
                ["id"],
                ondelete="SET NULL",
            )


def _migrate_owner_columns_mysql(bind, table_name: str, *, with_default_subject: bool) -> None:
    """MySQL:逐步执行且每步按当前结构判断,DDL 中途失败后可直接重跑。

    存在 _new_owner_id 时 owner_id 仍是旧列(需删除);否则 owner_id 已是改名后的新列。
    """
    cols = _column_names(bind, table_name)
    old_owner_present = "_new_owner_id" in cols

    _drop_mysql_check_by_name(bind, table_name, {f"ck_{table_name}_scope_owner", "scope_owner"})
    old_fk_cols = {"subject_id"} | ({"owner_id"} if old_owner_present else set())
    _drop_mysql_fk_on_columns(bind, table_name, old_fk_cols)
    _drop_index_if_exists(bind, f"ix_{table_name}_subject_scope_owner", table_name)
    _drop_index_if_exists(bind, f"ix_{table_name}_subject_id", table_name)
    if old_owner_present:
        _drop_index_if_exists(bind, f"ix_{table_name}_owner_id", table_name)

    for col in ("scope_type", "subject_id"):
        if col in _column_names(bind, table_name):
            op.drop_column(table_name, col)
    if old_owner_present:
        if "owner_id" in _column_names(bind, table_name):
            op.drop_column(table_name, "owner_id")
        op.alter_column(
            table_name,
            "_new_owner_id",
            new_column_name="owner_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
    op.alter_column(
        table_name, "owner_type", existing_type=sa.String(length=20), nullable=False
    )
    if with_default_subject and _fk_on_column(bind, table_name, "default_subject_id") is None:
        op.create_foreign_key(
            f"fk_{table_name}_default_subject_id_subjects",
            table_name,
            "subjects",
            ["default_subject_id"],
            ["id"],
            ondelete="SET NULL",
        )


def _migrate_owner_table(
    bind, dialect: str, table_name: str, subject_to_team: Dict[int, int], *, with_default_subject: bool
) -> None:
    """把 compositions / folders 从 scope_type 切换为 owner_type/owner_id。"""
    _add_column_if_missing(bind, table_name, sa.Column("owner_type", sa.String(length=20), nullable=True))
    if "scope_type" in _column_names(bind, table_name):
        _add_column_if_missing(bind, table_name, sa.Column("_new_owner_id", sa.Integer(), nullable=True))
        if with_default_subject:
            _add_column_if_missing(
                bind, table_name, sa.Column("default_subject_id", sa.Integer(), nullable=True)
            )
        _backfill_owner(bind, table_name, subject_to_team, with_default_subject=with_default_subject)
        if table_name == "folders":
            _disambiguate_personal_root_folders(bind)
        if dialect == "sqlite":
            _migrate_owner_columns_sqlite(bind, table_name, with_default_subject=with_default_subject)
    if dialect != "sqlite":
        _migrate_owner_columns_mysql(bind, table_name, with_default_subject=with_default_subject)

    _create_index_if_missing(bind, f"ix_{table_name}_owner_id", table_name, ["owner_id"])
    if with_default_subject:
        _create_index_if_missing(
            bind, f"ix_{table_name}_default_subject_id", table_name, ["default_subject_id"]
        )
    _create_index_if_missing(
        bind, f"ix_{table_name}_owner_type_owner_id", table_name, ["owner_type", "owner_id"]
    )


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
    counted_tables = ("compositions", "folders", "composition_nodes", "composition_versions")
    counts_before = {
        tbl: bind.execute(sa.text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one()
        for tbl in counted_tables
    }

    shared_subject_ids: Set[int] = set()
    for tbl in ("compositions", "folders"):
        # 重跑时该表可能已完成切换(旧列已删除),其共享题库对应的团队此前已创建
        if "scope_type" not in _column_names(bind, tbl):
            continue
        for row in bind.execute(
            sa.text(f"SELECT DISTINCT subject_id FROM {tbl} WHERE scope_type = 'shared'")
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
        _migrate_owner_table(bind, dialect, "compositions", subject_to_team, with_default_subject=True)

        # --- 4. folders(含跨题库重名根文件夹的消歧) ---
        _migrate_owner_table(bind, dialect, "folders", subject_to_team, with_default_subject=False)

        # --- 5. composition_versions.subject_id 改为可空 + ON DELETE SET NULL ---
        if not _versions_subject_fk_migrated(bind):
            if dialect == "sqlite":
                with op.batch_alter_table(
                    "composition_versions", naming_convention=_NAMING_CONVENTION
                ) as batch_op:
                    batch_op.drop_constraint(
                        "fk_composition_versions_subject_id_subjects", type_="foreignkey"
                    )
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

    # 迁移完整性校验:行数一致(含被引用表重建可能级联影响的子表) + SQLite 外键检查
    counts_after = {
        tbl: bind.execute(sa.text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one()
        for tbl in counted_tables
    }
    if counts_after != counts_before:
        raise RuntimeError(
            f"Row count mismatch after migration: before={counts_before}, after={counts_after}"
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
    #
    # is_restricted 语义为“捕获时”的私有状态,存量数据无法得知捕获时状态,按旧规则推断:
    # - 共享组稿:旧版禁止私有题/材料进入共享组稿,捕获时必为公开 -> 不受限;
    # - 个人组稿:所有者只能看到自己的私有内容,捕获时若为私有则作者必是所有者
    #   -> 仅“当前私有且作者为所有者”标记为受限给所有者,其余视为捕获时公开。
    # 这样升级前可见的冻结内容在升级后仍可见、可保存,同时所有者自己的私有题在
    # 将来共享/转移时仍受不变量 I 保护。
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
    comp_owner: Dict[int, Tuple[str, int]] = {
        int(r[0]): (r[1], int(r[2]))
        for r in bind.execute(sa.text("SELECT id, owner_type, owner_id FROM compositions")).all()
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
    preserved_private_comps: Set[int] = set()
    preserved_private_count = 0

    def _add_source(
        comp_id: int,
        holder_type: str,
        holder_id: str,
        source_type: str,
        source_id: int,
        source_revision: Optional[int],
        subject_id: int,
        currently_private: bool,
        author_id: Optional[int],
    ) -> None:
        nonlocal preserved_private_count
        key = (comp_id, holder_type, holder_id, source_type, source_id)
        if key in seen_keys:
            return
        seen_keys.add(key)
        owner_type, owner_id = comp_owner.get(comp_id, ("team", 0))
        is_restricted = (
            currently_private
            and owner_type == "user"
            and author_id is not None
            and author_id == owner_id
        )
        if currently_private and not is_restricted:
            preserved_private_count += 1
            preserved_private_comps.add(comp_id)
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
                "restricted_to_user_id": author_id if is_restricted else None,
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

    # 本表由本迁移新建,重跑时先清空再整体回填
    bind.execute(sa.text("DELETE FROM composition_sources"))
    if source_rows:
        bind.execute(sources_tbl.insert(), source_rows)

    # ------------------------------------------------------------------
    # 7. 迁移结果写入行为日志(管理员可在“行为日志”中查看)与迁移日志
    # ------------------------------------------------------------------
    summary = {
        "compositions": counts_after["compositions"],
        "folders": counts_after["folders"],
        "legacy_teams": len(subject_to_team),
        "source_deps": len(source_rows),
        "preserved_private_sources": preserved_private_count,
        "preserved_private_composition_ids": sorted(preserved_private_comps)[:50],
    }
    _log_migration_activity(bind, resource_type="composition", details=summary)
    logger.info("Composition ownership migration complete: %s", summary)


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
