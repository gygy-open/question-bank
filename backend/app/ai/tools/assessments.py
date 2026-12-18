"""AI tools for teaching-loop analytics and remedial composition generation (B3)."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict

from app import capabilities
from app.ai.contracts import ToolResult, ToolSpec
from app.ai.tools.registry import register
from app.capabilities import assessments as assessment_caps
from app.capabilities.context import ExecutionContext
from app.capabilities.errors import DomainError
from app.core.api_errors import ApiError

GENERATE_REMEDIAL_PARAMS: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "session_id": {
            "type": "integer",
            "description": "Assessment session ID to generate a class remedial composition from weak items. Provide either session_id or student_id.",
        },
        "student_id": {
            "type": "integer",
            "description": "Student ID to generate a personalized remedial composition from active mistakes and weak knowledge points. Provide either session_id or student_id.",
        },
        "group_label": {
            "type": "string",
            "description": "Optional class name (group label) within a multi-class session; only that class's weak items are used. Requires session_id.",
        },
        "title": {
            "type": "string",
            "description": "Optional title for the generated composition draft.",
        },
        "max_questions": {
            "type": "integer",
            "description": "Maximum number of questions to include (1-50, default 10).",
            "default": 10,
        },
        "score_rate_threshold": {
            "type": "number",
            "description": "Score rate threshold (0-1, default 0.8) used when selecting weak items from a session.",
            "default": 0.8,
        },
        "knowledge_point_ids": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Optional knowledge point IDs to focus the remedial practice on.",
        },
        "include_variants": {
            "type": "boolean",
            "description": "Whether to prioritize related variant questions and same-knowledge-point supplements (default true).",
            "default": True,
        },
        "include_originals": {
            "type": "boolean",
            "description": "Whether to include the original missed/weak questions.",
        },
    },
}


async def generate_remedial_composition_tool(
    ctx: ExecutionContext, args: Dict[str, Any]
) -> ToolResult:
    session_id = args.get("session_id")
    student_id = args.get("student_id")
    if (session_id is None) == (student_id is None):
        return ToolResult.text("Error: provide exactly one of session_id or student_id.")

    try:
        result = await capabilities.run(
            "assessment.generate_remedial_composition",
            ctx,
            assessment_caps.RemedialCompositionInput(
                session_id=session_id,
                student_id=student_id,
                group_label=args.get("group_label") if session_id is not None else None,
                title=args.get("title"),
                max_questions=int(args.get("max_questions", 10)),
                score_rate_threshold=Decimal(str(args.get("score_rate_threshold", 0.8))),
                knowledge_point_ids=args.get("knowledge_point_ids"),
                include_variants=bool(args.get("include_variants", True)),
                include_originals=args.get("include_originals"),
            ),
        )
    except (DomainError, ApiError) as exc:
        return ToolResult.text(f"Failed to generate remedial composition: {exc.detail}")

    return ToolResult(
        content=(
            f"Generated remedial composition '{result['title']}' "
            f"(composition_id={result['composition_id']}, total={result['question_count']}, "
            f"variants={result['variant_count']}, kp_supplements={result['kp_supplement_count']}, "
            f"originals={result['original_count']}). Edit path: {result['edit_path']}"
        ),
        data=result,
    )


register(
    ToolSpec(
        name="generate_remedial_composition",
        description=(
            "Generate a new remedial/variant composition draft from either an assessment session's "
            "weak items (optionally for one class) or a student's mistake book and weak knowledge "
            "points. The draft is placed in the task's team space when the teacher can write there, "
            "otherwise in the teacher's personal space."
        ),
        parameters=GENERATE_REMEDIAL_PARAMS,
        handler=generate_remedial_composition_tool,
    )
)
