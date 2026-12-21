"""抽取策略:AIExtractor(provider 配置 → prompt → 抽取 → KP 富化 → temp_id)。

产出"legacy 字符串形态"的 dict 列表(RawQuestion),喂给归一化漏斗;不产出 v2。
"""
from __future__ import annotations

import logging
import uuid
from typing import Awaitable, Callable, Optional, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.ai import AIQuestion, QuestionList
from app.services.ai_errors import with_ai_retry
from app.services.ai_provider import get_ai_provider
from app.services.structured_parser import parse_structured

from .enrich import KnowledgePointEnricher
from .contracts import ExtractionResult
from .image_mask import mask_images, restore_images
from .prompt import PromptBuilder
from .provider_config import resolve_active_provider

logger = logging.getLogger(__name__)

# 进度回调:收到阶段名(extracting / matching),供导入任务展示进度。
StageCallback = Callable[[str], Awaitable[None]]


# 多页 PDF 视觉识别时每批发送的页数,兼顾上下文连贯与避免输出截断。
_VISION_PAGES_PER_BATCH = 2


class ExtractionStrategy(Protocol):
    """把归一化前的"原始内容 → 题目 + 整卷结构"抽象成可插拔策略。"""

    async def extract(
        self,
        content: str,
        db: AsyncSession,
        *,
        image_data: bytes | None = None,
        page_images: list[bytes] | None = None,
        filename: str | None = None,
        mode: str = "extract",
        subject_id: Optional[int] = None,
        user_id: Optional[int] = None,
        on_stage: Optional[StageCallback] = None,
    ) -> ExtractionResult: ...


def _prefix_temp_id(prefix: str, value: Optional[str]) -> Optional[str]:
    if not value:
        return value
    return f"{prefix}_{value}"


def _namespace_question(prefix: str, q: AIQuestion) -> None:
    if q.id:
        q.id = _prefix_temp_id(prefix, q.id)
    if q.parent_id:
        q.parent_id = _prefix_temp_id(prefix, q.parent_id)
    if q.children:
        for child in q.children:
            _namespace_question(prefix, child)


def _namespace_batch_payload(
    prefix: str,
    questions: list[AIQuestion],
    stimuli: list[dict],
    question_groups: list[dict],
    paper: Optional[dict],
) -> tuple[list[AIQuestion], list[dict], list[dict], Optional[dict]]:
    """多批视觉抽取合并时为每批 id/temp_id 加前缀,避免模型在每批里重复输出 q1/q2 导致冲突。"""
    for q in questions:
        _namespace_question(prefix, q)
    for st in stimuli:
        if st.get("temp_id"):
            st["temp_id"] = _prefix_temp_id(prefix, st["temp_id"])
    for grp in question_groups:
        if grp.get("temp_id"):
            grp["temp_id"] = _prefix_temp_id(prefix, grp["temp_id"])
        if grp.get("stimulus_temp_id"):
            grp["stimulus_temp_id"] = _prefix_temp_id(prefix, grp["stimulus_temp_id"])
        if isinstance(grp.get("question_temp_ids"), list):
            grp["question_temp_ids"] = [
                _prefix_temp_id(prefix, tid) for tid in grp["question_temp_ids"]
            ]
    if isinstance(paper, dict):
        paper = dict(paper)
        if isinstance(paper.get("items"), list):
            new_items = []
            for item in paper["items"]:
                if isinstance(item, dict):
                    copied = dict(item)
                    if copied.get("question_temp_id"):
                        copied["question_temp_id"] = _prefix_temp_id(prefix, copied["question_temp_id"])
                    if copied.get("group_temp_id"):
                        copied["group_temp_id"] = _prefix_temp_id(prefix, copied["group_temp_id"])
                    new_items.append(copied)
                else:
                    new_items.append(item)
            paper["items"] = new_items
    return questions, stimuli, question_groups, paper



def _assign_temp_ids(items: list[dict], parent_temp_id: Optional[str] = None) -> list[dict]:
    """给抽取结果分配临时 id 并递归处理材料题 children 的 parent_id。"""
    processed = []
    for item in items:
        if "id" not in item or not item["id"]:
            item["id"] = str(uuid.uuid4())
        if parent_temp_id:
            item["parent_id"] = parent_temp_id
        if item.get("children"):
            item["children"] = _assign_temp_ids(item["children"], item["id"])
        processed.append(item)
    return processed


class AIExtractor:
    def __init__(
        self,
        prompt_builder: Optional[PromptBuilder] = None,
        enricher: Optional[KnowledgePointEnricher] = None,
    ) -> None:
        self.prompt_builder = prompt_builder or PromptBuilder()
        self.enricher = enricher or KnowledgePointEnricher()

    async def extract(
        self,
        content: str,
        db: AsyncSession,
        *,
        image_data: bytes | None = None,
        page_images: list[bytes] | None = None,
        filename: str | None = None,
        mode: str = "extract",
        subject_id: Optional[int] = None,
        user_id: Optional[int] = None,
        on_stage: Optional[StageCallback] = None,
    ) -> ExtractionResult:
        is_vision = bool(image_data or page_images)
        provider_name, config = await resolve_active_provider(
            db, is_vision=is_vision, user_id=user_id
        )
        if provider_name is None:
            logger.warning("No active AI provider configuration found.")
            return ExtractionResult()

        config["AI_EXTRACT_PROMPT"] = await self.prompt_builder.build(
            db, mode=mode, subject_id=subject_id
        )
        config["AI_KP_RERANK_PROMPT"] = await self.prompt_builder.build_kp_rerank(
            db, subject_id=subject_id
        )

        provider = get_ai_provider(provider_name)

        try:
            if on_stage:
                await on_stage("extracting")

            if page_images:
                questions, stimuli, question_groups, paper = await self._extract_page_batches(
                    provider, page_images, config, filename=filename
                )
            else:
                # 视觉抽取没有 markdown 文本可遮罩;文本抽取才需要把图片 token 换成占位符再喂给 AI。
                masked_content = content
                image_map: dict[str, str] = {}
                if not image_data and content:
                    masked_content, image_map = mask_images(content)

                final_content = masked_content
                if filename:
                    final_content = f"文件名: {filename}\n\n{masked_content}"

                extracted_payload = await with_ai_retry(
                    lambda: provider.extract_questions(final_content, image_data, config)
                )
                questions, stimuli, question_groups, paper = self._unpack_payload(extracted_payload)
                # 文本路径无论是否遮罩到图片都跑还原,以清掉 AI 凭空写出的裸露占位符;视觉路径不涉及。
                if not image_data:
                    questions, stimuli, paper = self._restore_images(
                        questions, stimuli, paper, image_map
                    )
            if on_stage:
                await on_stage("matching")
            await self.enricher.enrich(
                questions, subject_id=subject_id, provider=provider, config=config
            )
            extracted = [q.model_dump() for q in questions]
            return ExtractionResult(
                questions=_assign_temp_ids(extracted),
                stimuli=stimuli,
                question_groups=question_groups,
                paper=paper,
            )
        except Exception as e:
            logger.error(f"AI Provider error: {e}")
            raise

    @staticmethod
    def _unpack_payload(
        extracted_payload: object,
    ) -> tuple[list[AIQuestion], list[dict], list[dict], Optional[dict]]:
        if isinstance(extracted_payload, QuestionList):
            return (
                list(extracted_payload.questions),
                [item.model_dump() for item in extracted_payload.stimuli],
                [item.model_dump() for item in extracted_payload.question_groups],
                extracted_payload.paper,
            )
        return list(extracted_payload or []), [], [], None

    async def _extract_page_batches(
        self,
        provider: object,
        page_images: list[bytes],
        config: dict,
        *,
        filename: Optional[str] = None,
    ) -> tuple[list[AIQuestion], list[dict], list[dict], Optional[dict]]:
        total = len(page_images)
        batches = [
            (start, page_images[start : start + _VISION_PAGES_PER_BATCH])
            for start in range(0, total, _VISION_PAGES_PER_BATCH)
        ]
        all_questions: list[AIQuestion] = []
        all_stimuli: list[dict] = []
        all_groups: list[dict] = []
        merged_paper: Optional[dict] = None

        for batch_idx, (start, batch_imgs) in enumerate(batches):
            end = start + len(batch_imgs)
            header = f"文件名: {filename}\n" if filename else ""
            batch_context = f"{header}以下图片为 PDF 第 {start + 1}–{end} 页（共 {total} 页），请提取本批次图片中出现的题目。"
            payload = await with_ai_retry(
                lambda ctx=batch_context, imgs=batch_imgs: provider.extract_questions(  # type: ignore[attr-defined]
                    ctx, None, config, images=imgs
                )
            )
            q_list, s_list, g_list, p_obj = self._unpack_payload(payload)
            if len(batches) > 1:
                q_list, s_list, g_list, p_obj = _namespace_batch_payload(
                    f"b{batch_idx + 1}", q_list, s_list, g_list, p_obj
                )
            all_questions.extend(q_list)
            all_stimuli.extend(s_list)
            all_groups.extend(g_list)
            if isinstance(p_obj, dict):
                if merged_paper is None:
                    merged_paper = dict(p_obj)
                    if isinstance(merged_paper.get("items"), list):
                        merged_paper["items"] = list(merged_paper["items"])
                else:
                    if not merged_paper.get("suggested_title") and p_obj.get("suggested_title"):
                        merged_paper["suggested_title"] = p_obj["suggested_title"]
                    if isinstance(p_obj.get("items"), list):
                        merged_paper.setdefault("items", []).extend(p_obj["items"])

        return all_questions, all_stimuli, all_groups, merged_paper

    @staticmethod
    def _restore_images(
        questions: list[AIQuestion],
        stimuli: list[dict],
        paper: Optional[dict],
        image_map: dict[str, str],
    ) -> tuple[list[AIQuestion], list[dict], Optional[dict]]:
        """把 AI 返回的题目、材料、整卷结构里的 @@IMGn@@ 占位符换回真实图片 token。

        三者一起还原，编号写错时的按序补配才能看到全部引用;材料在原卷中位于小题之前，
        所以排在前面。
        """
        combined = {
            "stimuli": stimuli,
            "questions": [q.model_dump() for q in questions],
            "paper": paper,
        }
        restored, dropped, unresolved = restore_images(combined, image_map)
        if dropped:
            logger.warning(
                "AI extraction referenced %d more image placeholder(s) than exist; extras stripped",
                dropped,
            )
        if unresolved:
            logger.warning(
                "AI extraction result is missing %d/%d image placeholder(s)",
                unresolved, len(image_map),
            )
        return (
            [AIQuestion(**item) for item in restored["questions"]],
            restored["stimuli"],
            restored["paper"],
        )


class TemplateExtractor:
    """确定性、无 AI 的标签模板解析(【题目】【选项】【答案】…)。忽略图像/学科。"""

    async def extract(
        self,
        content: str,
        db: AsyncSession,
        *,
        image_data: bytes | None = None,
        page_images: list[bytes] | None = None,
        filename: str | None = None,
        mode: str = "extract",
        subject_id: Optional[int] = None,
        user_id: Optional[int] = None,
        on_stage: Optional[StageCallback] = None,
    ) -> ExtractionResult:
        return parse_structured(content)

