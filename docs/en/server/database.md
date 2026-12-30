# Database & Migrations

QuestionBank supports two databases, kept compatible through a shared data model and Alembic migrations:

- **SQLite**: default for the desktop edition; zero configuration, single file.
- **MySQL 8.0**: default for the server edition; for teams and production.

## Migrations (Alembic)

Schema changes are managed with [Alembic](https://alembic.sqlalchemy.org/). Migration scripts live in `backend/alembic/versions/`.

In the server edition, a dedicated `migrate` service applies migrations automatically on every `docker compose up`, and `backend` / `worker` start only after it exits successfully. To run manually:

```bash
# Upgrade to the latest version
docker compose run --rm migrate

# Show the current version
docker compose run --rm migrate alembic current
```

In a development environment (outside containers):

```bash
cd backend
uv run alembic upgrade head
```

Adding a migration (after changing models):

```bash
uv run alembic revision --autogenerate -m "describe this change"
uv run alembic upgrade head
```

::: tip Dual-Database Baseline
The repository currently uses a "dual-database baseline" migration (shared by SQLite / MySQL). Legacy MySQL-only migrations are archived in `backend/alembic/versions_archive_mysql/` and can generally be ignored.
:::

## Backup and Restore (Server / MySQL) {#backup-and-restore-mysql}

### Automatic pre-upgrade backup

When upgrading with Docker Compose, the `migrate` service automatically runs `mysqldump` before applying new migrations and saves a gzipped backup to `/data/backups/` on the `app_data` volume (keeping the latest 5 snapshots, also visible and downloadable under **Settings → Backup & Restore**). Set `AUTO_BACKUP_BEFORE_MIGRATE=0` in `.env` to disable this behavior.

### Manual full backup and restore

**Backup:**

The `storage` directory holds students' answer sheet photos and homework originals, and the database holds rosters and scores, so keep backup files safe.

```bash
# Export MySQL data
docker compose exec mysql mysqldump --single-transaction -u root -p question_bank | gzip > backup.sql.gz

# Also back up the media & uploads volume (storage/objects, static/media, uploads)
docker compose run --rm --no-deps -v "$(pwd):/backup" backend \
  tar czf /backup/app-data-backup.tgz -C /data storage static uploads
```

**Restore:**

```bash
# Restore MySQL (for an automatic pre-upgrade backup, point directly to its .sql.gz file)
gunzip -c backup.sql.gz | docker compose exec -T mysql mysql -u root -p question_bank

# Restore media and uploaded files
docker compose run --rm --no-deps -v "$(pwd):/backup" backend \
  tar xzf /backup/app-data-backup.tgz -C /data
```

## Backup (Desktop / SQLite)

The desktop edition automatically backs up the database on upgrade with automatic rollback on failure. For moving to a new computer or keeping an offline copy, export a full `.zip` archive in **Settings → Backup & Restore**; see [Personal Use · Backup and Restore](/en/desktop/personal#backup-and-restore).

## Migrating from Desktop to Server

The desktop and server editions share the same models but use different databases (SQLite → MySQL). Approaches:

1. **Small data set / same structure**: re-import the original files in the server edition with [Smart Import](/en/features/import), or re-enter them manually. This moves questions only; classes, scores, mistake books and answer sheet photos are not carried over.
2. **Full migration required**: export the SQLite data, convert it, and write it into MySQL (Alembic guarantees the schemas match), and copy `storage`, `static` and `uploads` from the data directory.

::: warning Back Up Before Migrating
Before any migration, back up both the desktop data directory and the server database.
:::
