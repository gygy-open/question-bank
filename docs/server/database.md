# 数据库与迁移

QuestionBank 支持两种数据库，通过统一的数据模型与 Alembic 迁移保持兼容：

- **SQLite**:桌面版默认，零配置，单文件。
- **MySQL 8.0**:服务器版默认，面向团队与生产。

## 迁移（Alembic）

数据库结构变更通过 [Alembic](https://alembic.sqlalchemy.org/) 管理。迁移脚本位于 `backend/alembic/versions/`。

服务器版由专门的 `migrate` 服务在每次 `docker compose up` 时自动应用迁移，`backend` / `worker` 会等它成功退出后才启动。手动执行：

```bash
# 应用到最新版本
docker compose run --rm migrate

# 查看当前版本
docker compose run --rm migrate alembic current
```

开发环境（非容器）下：

```bash
cd backend
uv run alembic upgrade head
```

新增迁移（改了模型后）：

```bash
uv run alembic revision --autogenerate -m "描述本次变更"
uv run alembic upgrade head
```

::: tip 双库基线
仓库当前采用「双库基线」迁移（SQLite / MySQL 通用）。历史 MySQL 专用迁移归档在 `backend/alembic/versions_archive_mysql/`，一般无需关注。
:::

## 备份与恢复（服务器版 / MySQL）

### 升级前自动备份

通过 Docker Compose 升级时，`migrate` 服务在应用新迁移前会自动调用 `mysqldump`，把压缩后的备份写入 `app_data` 卷的 `/data/backups/` 目录（保留最近 5 份，也可在「设置 → 备份与恢复」中查看和下载）。如需关闭自动备份，可在 `.env` 中设置 `AUTO_BACKUP_BEFORE_MIGRATE=0`。

### 手动全量备份与恢复

**备份：**

`storage` 目录里有学生答卷照片和作业原件，数据库里有名册和成绩，备份文件请妥善保管。

```bash
# 导出 MySQL 数据
docker compose exec mysql mysqldump --single-transaction -u root -p question_bank | gzip > backup.sql.gz

# 同时备份媒体与上传数据卷（含 storage/objects、static/media、uploads）
docker compose run --rm --no-deps -v "$(pwd):/backup" backend \
  tar czf /backup/app-data-backup.tgz -C /data storage static uploads
```

**恢复：**

```bash
# 恢复 MySQL（如使用升级前自动备份，直接指向对应的 .sql.gz 即可）
gunzip -c backup.sql.gz | docker compose exec -T mysql mysql -u root -p question_bank

# 恢复媒体与上传文件
docker compose run --rm --no-deps -v "$(pwd):/backup" backend \
  tar xzf /backup/app-data-backup.tgz -C /data
```

## 备份（桌面版 / SQLite）

桌面版升级时会自动备份数据库并支持失败回滚；换电脑或离线留档可在 **「设置 → 备份与恢复」** 中一键导出完整 `.zip` 备份包，详见 [个人使用 · 备份与恢复](/desktop/personal#备份与恢复)。

## 从桌面版迁移到服务器版

桌面版与服务器版共用同一套模型，但底层数据库不同（SQLite → MySQL），迁移思路：

1. **数据量小 / 结构一致**：在服务器版中重新 [智能导入](/features/import) 原始文件，或手动补录。这种方式只迁移题目，班级、成绩、错题本和答卷照片不会带过去。
2. **需要完整迁移**：导出 SQLite 数据并转换写入 MySQL（结构由 Alembic 保证一致），同时复制数据目录里的 `storage`、`static`、`uploads`。

::: warning 迁移前务必备份
任何迁移操作前，请先分别备份桌面版数据目录与服务器版数据库。
:::
