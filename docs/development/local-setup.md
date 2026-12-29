# 本地开发

面向贡献者的本地开发环境搭建。

## 前置要求

- Python 3.13+（通过 [uv](https://github.com/astral-sh/uv) 管理）
- Node.js 20+ 与 [pnpm](https://pnpm.io/)
- MySQL 8.0（或用 Docker 启动）
- Docker & Docker Compose（可选，一键起依赖）

## 后端

```bash
cd backend

# 安装依赖
uv sync

# 一键准备开发数据库：清空 → 迁移 → 写入示例数据(见下文「开发数据」)
uv run python -m scripts.reset_dev_db

# 启动开发服务器(热重载)
uv run fastapi dev app/main.py
```

后端默认监听 `http://localhost:8000`，API 文档在 `/docs`。用 `admin` / `password` 登录即可。

只想要空库时，可以用 `uv run alembic upgrade head` 迁移，首次打开前端时在 `/setup` 向导中创建管理员，再在引导页创建第一个题库。

### 开发数据

`backend/scripts/seed/` 提供可重复执行的开发数据，已存在的数据会被跳过：

| 命令 | 作用 |
|------|------|
| `uv run python -m scripts.seed` | 补齐示例数据，不删除任何东西 |
| `uv run python -m scripts.seed --only questions` | 只写入某一段及其依赖。可选段：`admin`、`subjects`、`users`、`ai`、`taxonomy`、`questions`、`compositions`、`assessments` |
| `uv run python -m scripts.reset_dev_db` | **仅限开发**：清空数据库、向量库、媒体与上传文件，迁移后执行 seed。加 `--yes` 跳过确认，`--no-seed` 只建空库，`--keep-files` 保留文件 |

示例数据包括：

- 超管 `admin`，以及 `teacher`、`editor`、`viewer`、`outsider` 四个测试账号（分别是题库负责人、编辑、只读、未加入题库），密码都是 `password`
- 数学、语文、英语三个题库，每个题库配知识点树、标签和覆盖各题型的示例题（含公式和材料题组）
- 每个题库一份示例组卷
- 数学团队下的两个班级和 12 名学生，以及用示例数学卷布置的考试（已完成批改）、班级作业（录分中）和个别辅导作业（未录分）；另有一份练习册作业，用来试“记错题”。错题本与学情由示例成绩生成
- 一份开启了 AI 阅卷的作业，不需要配置 AI 服务。九年级(1)班 6 名学生依次是：识别完待确认、已确认、老师更正过作答、只改了分没改作答（提示核对）、需要单独处理、识别失败。答卷照片是生成的示意图

AI 服务商默认跳过。在 `backend/.env` 中设置 `SEED_OPENAI_API_KEY`（OpenAI 兼容接口，可配 `SEED_OPENAI_BASE_URL`、`SEED_OPENAI_MODELS`）或 `SEED_GEMINI_API_KEY` 后，seed 会创建全局服务商和模型，并在尚未配置时设置默认的文本、识图和向量模型，变量说明见 `.env.example`。

`reset-db` 只接受 SQLite 或本机 / Docker `mysql` 服务上的 MySQL。没有配置数据库时会自动使用数据目录下的 SQLite。执行后请重启正在运行的后端。

## 前端

```bash
cd frontend

# 安装依赖
pnpm install

# 启动开发服务器(将 /api 代理到后端)
pnpm dev
```

前端开发服务器会把 `/api` 代理到后端，无需额外跨域配置。

## 文档站（本仓库）

```bash
cd docs
pnpm install
pnpm docs:dev
```

## 常用命令

| 场景 | 命令 |
|------|------|
| 新增后端依赖 | `uv add <package>` |
| 生成迁移 | `uv run alembic revision --autogenerate -m "msg"` |
| 应用迁移 | `uv run alembic upgrade head` |
| 运行脚本 | `uv run python scripts/<script>.py` |
| 写入 / 补齐开发数据 | `uv run python -m scripts.seed` |
| 重置开发数据库 | `uv run python -m scripts.reset_dev_db` |
| 构建前端（桌面打包用） | `pnpm generate` |

更多约定见 [后端约定](/development/backend) 与 [前端约定](/development/frontend)。
