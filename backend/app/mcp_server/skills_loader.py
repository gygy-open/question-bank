"""内置 MCP Skills 加载器。

每个 skill 是 `backend/app/mcp_server/skills/<name>/SKILL.md`（遵循 Agent Skills
frontmatter 规范），共享参考文件放在 `_references/` 下。

同一份内置资产同时供给：
- `list_skills` / `get_skill` 只读工具（100% 客户端兼容）
- MCP Prompts（`prompts/list`、`prompts/get`，供斜杠命令触发）
- MCP Resources（`resources/list`、`resources/read`，URI 形如 `skill://<name>/SKILL.md`）
- 并预留 SHA-256 与字节大小元数据，便于未来直接接入 SEP-2640 (`io.modelcontextprotocol/skills`)。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

_SKILLS_DIR = Path(__file__).resolve().parent / "skills"
_REFERENCES_DIR_NAME = "_references"


@dataclass(frozen=True)
class SkillResourceEntry:
    uri: str
    name: str
    description: str
    text: str
    digest: str
    size: int
    mime_type: str = "text/markdown"


@dataclass(frozen=True)
class BuiltinSkill:
    name: str
    description: str
    uri: str
    raw_text: str
    body: str
    digest: str
    size: int


def _parse_frontmatter(raw: str, *, path: Path) -> tuple[Dict[str, str], str]:
    """解析 `---` 包裹的简单 YAML frontmatter（单行 key: value）。"""
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"Skill file missing YAML frontmatter: {path}")
    end_idx: Optional[int] = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError(f"Skill file has unterminated YAML frontmatter: {path}")

    meta: Dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise ValueError(f"Invalid frontmatter line in {path}: {line!r}")
        key, value = stripped.split(":", 1)
        val = value.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        meta[key.strip()] = val

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def _digest_and_size(text: str) -> tuple[str, int]:
    raw = text.encode("utf-8")
    return f"sha256:{hashlib.sha256(raw).hexdigest()}", len(raw)


@lru_cache(maxsize=1)
def all_skills() -> Dict[str, BuiltinSkill]:
    skills: Dict[str, BuiltinSkill] = {}
    if not _SKILLS_DIR.is_dir():
        return skills

    for entry in sorted(_SKILLS_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_"):
            continue
        skill_file = entry / "SKILL.md"
        if not skill_file.is_file():
            continue
        raw_text = skill_file.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(raw_text, path=skill_file)
        name = meta.get("name", "").strip()
        description = meta.get("description", "").strip()
        if not name or not description:
            raise ValueError(f"Skill {skill_file} must define 'name' and 'description' in frontmatter")
        if name != entry.name:
            raise ValueError(f"Skill frontmatter name {name!r} does not match directory {entry.name!r}")
        digest, size = _digest_and_size(raw_text)
        skills[name] = BuiltinSkill(
            name=name,
            description=description,
            uri=f"skill://{name}/SKILL.md",
            raw_text=raw_text,
            body=body,
            digest=digest,
            size=size,
        )
    return skills


@lru_cache(maxsize=1)
def all_references() -> Dict[str, SkillResourceEntry]:
    refs: Dict[str, SkillResourceEntry] = {}
    ref_dir = _SKILLS_DIR / _REFERENCES_DIR_NAME
    if not ref_dir.is_dir():
        return refs

    for ref_file in sorted(ref_dir.iterdir()):
        if not ref_file.is_file() or ref_file.suffix.lower() != ".md":
            continue
        text = ref_file.read_text(encoding="utf-8")
        first_heading = next(
            (line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("#")),
            ref_file.stem,
        )
        digest, size = _digest_and_size(text)
        refs[ref_file.name] = SkillResourceEntry(
            uri=f"skill://{_REFERENCES_DIR_NAME}/{ref_file.name}",
            name=ref_file.name,
            description=first_heading,
            text=text,
            digest=digest,
            size=size,
        )
    return refs


@lru_cache(maxsize=1)
def all_skill_resources() -> Dict[str, SkillResourceEntry]:
    resources: Dict[str, SkillResourceEntry] = {}
    for skill in all_skills().values():
        resources[skill.uri] = SkillResourceEntry(
            uri=skill.uri,
            name=f"{skill.name}/SKILL.md",
            description=skill.description,
            text=skill.raw_text,
            digest=skill.digest,
            size=skill.size,
        )
    for ref in all_references().values():
        resources[ref.uri] = ref
    return resources


def skill_index_lines() -> List[str]:
    return [f"- `{s.name}`: {s.description}" for s in all_skills().values()]
