"""组稿域的 AI 工具 —— 只覆盖「生成一份新稿件」这条 server 路径。

刻意不暴露细粒度编辑(移动/删除某个节点):那类操作的对象是用户正在编辑、尚未保存的
会话内文档,有 undo 栈和光标,只能由编辑器自己执行。这里的 `write_composition_nodes`
是**整份写入**,只对刚新建的空稿件才安全 —— 稿件本来就是空的,不存在「模型没复现的
部分被静默丢弃」。工具描述里必须把这点讲清楚。

DomainError 在这里就地翻译成给模型看的中文提示:registry.dispatch 的兜底会把异常压成
`Error executing tool: ...`,那对模型没有可操作性。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from app import capabilities
from app.ai.contracts import ToolResult, ToolSpec
from app.capabilities import compositions as composition_caps
from app.capabilities.context import ExecutionContext
from app.capabilities.errors import (
    Conflict,
    DomainError,
    Forbidden,
    Invalid,
    NotFound,
    Unprocessable,
)
from app.core.api_errors import ApiError
from app.ai.tools.registry import register
from app.models.composition import OwnerType
from app.services.composition_authoring import (
    AUTHORABLE_NODE_TYPES,
    AuthoringError,
    build_nodes,
)


def _resolve_subject(ctx: ExecutionContext) -> Optional[int]:
    """解析默认题库(仅用于选题与上下文,不做跨题库约束)。"""
    return ctx.subject_id or getattr(ctx.actor, "last_active_subject_id", None)


def _resolve_owner(ctx: ExecutionContext, raw: Optional[str]) -> tuple[OwnerType, int]:
    """解析归属:默认本人('me'),也支持 'team:<id>'。"""
    if not raw or raw == "me":
        return OwnerType.USER, ctx.actor.id
    if raw.startswith("team:"):
        return OwnerType.TEAM, int(raw.split(":", 1)[1])
    raise ValueError("owner must be 'me' or 'team:<id>'")


def _explain(exc: DomainError | ApiError) -> str:
    if isinstance(exc, ApiError):
        if exc.status_code == 403:
            return f"当前用户没有该组稿或目标团队的编辑权限({exc.detail})。"
        if exc.status_code == 404:
            return f"找不到目标({exc.detail})。请确认 composition_id 是否正确。"
        if exc.status_code == 409:
            return (
                f"稿件已被改动,expected_revision 不是最新的({exc.detail})。"
                "请重新确认当前 revision 后再写入,不要直接重试。"
            )
        if exc.status_code == 422:
            return f"引用的题目无法写入({exc.detail})。"
        return str(exc.detail)
    if isinstance(exc, Conflict):
        return (
            f"稿件已被改动,expected_revision 不是最新的({exc.detail})。"
            "请重新确认当前 revision 后再写入,不要直接重试。"
        )
    if isinstance(exc, Unprocessable):
        return (
            f"引用的题目无法写入({exc.detail})。"
            "常见原因:题目不存在、有受众成员无权访问来源题库、或私有题无法放入多人可见稿件。"
        )
    if isinstance(exc, Invalid):
        return f"节点结构不合法({exc.detail})。请调整 nodes 后重试。"
    if isinstance(exc, NotFound):
        return f"找不到目标({exc.detail})。请确认 composition_id 是否正确。"
    if isinstance(exc, Forbidden):
        return f"当前用户没有该组稿或目标团队的编辑权限({exc.detail})。"
    return exc.detail


CREATE_COMPOSITION_PARAMS = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "稿件标题。"},
        "description": {"type": "string", "description": "稿件简介,可选。"},
        "owner": {
            "type": "string",
            "description": "归属:'me'(默认,个人)或 'team:<团队ID>'。",
        },
        "folder_id": {"type": "integer", "description": "放入的目录 id,可选。"},
    },
    "required": ["title"],
}

# 判别式扁平对象:Gemini 的 FunctionDeclaration 不吃 oneOf/anyOf/$ref,只能靠描述约束。
WRITE_COMPOSITION_NODES_PARAMS = {
    "type": "object",
    "properties": {
        "composition_id": {"type": "integer", "description": "目标稿件 id。"},
        "expected_revision": {
            "type": "integer",
            "description": "稿件当前的 revision(乐观锁)。新建的稿件是 1。",
        },
        "nodes": {
            "type": "array",
            "description": "按版面从上到下的顺序排列的节点列表。",
            "items": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": list(AUTHORABLE_NODE_TYPES),
                        "description": (
                            "heading=小标题;rich_text=正文段落;question=引用题库中的题;"
                            "question_details=参考答案模块;page_break=分页;answer_space=作答区。"
                        ),
                    },
                    "text": {"type": "string", "description": "仅 heading:标题文字(纯文本)。"},
                    "level": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 4,
                        "description": "仅 heading:标题层级,默认 2。",
                    },
                    "markdown": {
                        "type": "string",
                        "description": (
                            "仅 rich_text:正文,用 Markdown 书写。支持 $行内公式$、$$块级公式$$、"
                            "列表与表格。多个段落会自动拆成多个段落节点。"
                        ),
                    },
                    "question_id": {
                        "type": "integer",
                        "description": "仅 question:题库中的题目 id,先用 search_questions 找到。",
                    },
                    "score": {"type": "number", "description": "仅 question:本题分值。选项匹配题不要填(按空位由用户在画布上设置)。"},
                    "number": {"type": "string", "description": "仅 question:自定义题号。选项匹配题不要填。"},
                    "show": {
                        "type": "object",
                        "description": (
                            "仅 question:是否在题目下方显示这些字段。"
                            "例题可设 {\"analysis\": true} 显示解析,检测题留空即可隐藏。"
                        ),
                        "properties": {
                            "answer": {"type": "boolean"},
                            "thinking": {"type": "boolean"},
                            "analysis": {"type": "boolean"},
                            "summary": {"type": "boolean"},
                        },
                    },
                    "lines": {
                        "type": "integer",
                        "description": "仅 answer_space:作答区行数,默认 4。",
                    },
                    "style": {
                        "type": "string",
                        "enum": ["blank", "lined"],
                        "description": "仅 answer_space:空白或横线,默认 lined。",
                    },
                    "details_scope": {
                        "type": "string",
                        "enum": ["all", "before"],
                        "description": "仅 question_details:收录全部题目还是模块之前的题目,默认 all。",
                    },
                    "details_fields": {
                        "type": "object",
                        "description": "仅 question_details:统一收录哪些字段,默认只收 answer。",
                        "properties": {
                            "answer": {"type": "boolean"},
                            "thinking": {"type": "boolean"},
                            "analysis": {"type": "boolean"},
                            "summary": {"type": "boolean"},
                        },
                    },
                },
                "required": ["type"],
            },
        },
    },
    "required": ["composition_id", "expected_revision", "nodes"],
}


async def create_composition(ctx: ExecutionContext, args: Dict[str, Any]) -> ToolResult:
    default_subject_id = _resolve_subject(ctx)

    title = (args.get("title") or "").strip()
    if not title:
        return ToolResult.text("请提供稿件标题。")

    try:
        owner_type, owner_id = _resolve_owner(ctx, args.get("owner"))
    except ValueError:
        return ToolResult.text("owner 只能是 'me' 或 'team:<团队ID>'。")

    try:
        comp = await capabilities.run(
            "composition.create",
            ctx,
            composition_caps.CompositionCreateInput(
                owner_type=owner_type,
                owner_id=owner_id,
                default_subject_id=default_subject_id,
                title=title,
                description=args.get("description"),
                folder_id=args.get("folder_id"),
            ),
        )
    except (DomainError, ApiError) as exc:
        return ToolResult.text(_explain(exc))

    return ToolResult(
        content=(
            f"已新建稿件「{comp.title}」。composition_id={comp.id},"
            f"owner={owner_type.value}:{owner_id},revision={comp.revision}。"
            "接下来用 write_composition_nodes 写入内容。"
        ),
        data={
            "composition_id": comp.id,
            "owner_type": owner_type.value,
            "owner_id": owner_id,
            "revision": comp.revision,
        },
    )


async def write_composition_nodes(ctx: ExecutionContext, args: Dict[str, Any]) -> ToolResult:
    composition_id = args.get("composition_id")
    expected_revision = args.get("expected_revision")
    if not isinstance(composition_id, int) or not isinstance(expected_revision, int):
        return ToolResult.text("composition_id 与 expected_revision 都必须是整数。")

    try:
        items = build_nodes(args.get("nodes") or [])
    except AuthoringError as exc:
        return ToolResult.text(f"节点描述有误:{exc}")

    if not items:
        return ToolResult.text("nodes 为空。整份写入会清空稿件,如果确实要清空请明确告知用户。")

    try:
        result = await capabilities.run(
            "composition.replace_nodes",
            ctx,
            composition_caps.CompositionReplaceNodesInput(
                composition_id=composition_id,
                expected_revision=expected_revision,
                nodes=items,
            ),
        )
    except (DomainError, ApiError) as exc:
        return ToolResult.text(_explain(exc))

    return ToolResult(
        content=(
            f"已写入 {len(items)} 个节点,稿件当前 revision={result.revision}。"
            "如需继续修改,请使用这个新的 revision。"
        ),
        data={"composition_id": composition_id, "revision": result.revision,
              "node_count": len(items)},
    )


register(ToolSpec(
    name="create_composition",
    description=(
        "在当前学科下新建一份空白稿件(试卷/讲义)。新建后用 write_composition_nodes 写入内容。"
        "仅当用户明确要求生成/制作稿件时使用，不要自作主张新建。"
    ),
    parameters=CREATE_COMPOSITION_PARAMS,
    handler=create_composition,
    capability="composition.create",
    mutating=True,
))

register(ToolSpec(
    name="write_composition_nodes",
    description=(
        "写入稿件的全部内容。"
        "**这是整份替换:调用后稿件里原有的内容会被 nodes 完全取代**,"
        "因此只应在刚新建的空白稿件上使用。"
        "不要用它做局部修改(插入/删除/移动某一题),那些操作请让用户在组稿编辑器里完成。"
        "仅当用户明确要求生成/写入稿件内容时使用。"
    ),
    parameters=WRITE_COMPOSITION_NODES_PARAMS,
    handler=write_composition_nodes,
    capability="composition.replace_nodes",
    mutating=True,
))
