"""Tests for PDF question import: ingestion, quality heuristics, multi-page vision batching, and retry API."""
from __future__ import annotations

import io
import re
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pymupdf
import pytest
from PIL import Image

from app.core.security import create_access_token, get_password_hash
from app.models.import_task import ImportMethod, ImportTask, ImportTaskStatus
from app.models.subject import Subject
from app.models.user import User
from app.schemas.ai import AIQuestion, QuestionList
from app.services.importing.extract import AIExtractor
from app.services.importing.pdf_ingest import PDF_VISION_MAX_PAGES, ingest_pdf


def _make_png_bytes(width: int = 64, height: int = 64, color=(20, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _create_text_pdf(path: Path, pages: list[str], *, embed_image: bool = False) -> Path:
    doc = pymupdf.open()
    for idx, text in enumerate(pages):
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=12)
        if embed_image and idx == 0:
            img_bytes = _make_png_bytes(80, 60)
            page.insert_image(pymupdf.Rect(72, 160, 152, 220), stream=img_bytes)
    doc.save(str(path))
    doc.close()
    return path


def _create_scanned_pdf(path: Path, num_pages: int = 2) -> Path:
    doc = pymupdf.open()
    img_bytes = _make_png_bytes(200, 200, color=(240, 240, 240))
    for _ in range(num_pages):
        page = doc.new_page()
        page.insert_image(pymupdf.Rect(50, 50, 400, 400), stream=img_bytes)
    doc.save(str(path))
    doc.close()
    return path


def _create_encrypted_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Protected exam paper content for testing.", fontsize=12)
    doc.save(
        str(path),
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner-secret",
        user_pw="user-secret",
    )
    doc.close()
    return path


@pytest.mark.asyncio
async def test_ingest_pdf_electronic_text_and_embedded_image(tmp_path: Path):
    pdf_path = _create_text_pdf(
        tmp_path / "electronic.pdf",
        [
            "Question 1: What is the capital of France? A. Paris B. London C. Berlin D. Rome. Answer: A.",
            "Question 2: Solve 2x + 3 = 11 and explain your steps clearly in detail. Answer: x = 4.",
        ],
        embed_image=True,
    )
    stored: list[tuple[str, int]] = []

    async def fake_store(data: bytes, name: str) -> str:
        stored.append((name, len(data)))
        return f"/api/v1/media/{len(stored)}"

    result = await ingest_pdf(pdf_path, store=fake_store, method="auto", force_vision=False)
    assert result.pdf_mode == "text"
    assert result.page_images == []
    assert "What is the capital of France?" in result.markdown
    assert "Solve 2x + 3 = 11" in result.markdown
    assert "![](/api/v1/media/1)" in result.markdown
    assert len(stored) == 1


@pytest.mark.asyncio
async def test_ingest_pdf_restores_code_indentation_and_blank_lines(tmp_path: Path):
    pdf_path = tmp_path / "code.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    # 缩进只体现在横坐标上;填空是画在序号下面的细矩形。
    for row, (x, text) in enumerate(
        [(72, "for i in range(3):"), (88, "if i > 0:"), (110, "s += i"), (72, "print(s)")]
    ):
        page.insert_text((x, 80 + row * 18), text, fontsize=11)
    page.insert_text((72, 152), "if t >", fontsize=11)
    page.insert_text((135, 152), "(1)", fontsize=11)
    page.draw_rect(pymupdf.Rect(108, 154, 180, 154.7), color=None, fill=(0, 0, 0))
    doc.save(str(pdf_path))
    doc.close()

    result = await ingest_pdf(pdf_path)

    assert result.markdown.startswith(
        "```python\nfor i in range(3):\n    if i > 0:\n        s += i\nprint(s)\nif t >"
    )
    assert re.search(r"if t >\s*_{4,}\(1\)_{4,}\n```$", result.markdown)


@pytest.mark.asyncio
async def test_ingest_pdf_scanned_auto_falls_back_to_vision(tmp_path: Path):
    pdf_path = _create_scanned_pdf(tmp_path / "scanned.pdf", num_pages=2)
    result = await ingest_pdf(pdf_path, method="auto", force_vision=False)
    assert result.pdf_mode == "vision"
    assert result.markdown == ""
    assert len(result.page_images) == 2
    assert all(img.startswith(b"\xff\xd8") for img in result.page_images)
    assert any("图像逐页识别" in w for w in result.warnings)


@pytest.mark.asyncio
async def test_ingest_pdf_scanned_structured_raises(tmp_path: Path):
    pdf_path = _create_scanned_pdf(tmp_path / "scanned_structured.pdf", num_pages=1)
    with pytest.raises(ValueError, match="扫描件"):
        await ingest_pdf(pdf_path, method="structured", force_vision=False)


@pytest.mark.asyncio
async def test_ingest_pdf_force_vision_renders_pages(tmp_path: Path):
    pdf_path = _create_text_pdf(
        tmp_path / "electronic_vision.pdf",
        ["Question 1: A normal electronic PDF forced into vision mode with enough characters."],
    )
    result = await ingest_pdf(pdf_path, method="ai", force_vision=True)
    assert result.pdf_mode == "vision"
    assert result.markdown == ""
    assert len(result.page_images) == 1
    assert result.page_images[0].startswith(b"\xff\xd8")


@pytest.mark.asyncio
async def test_ingest_pdf_encrypted_raises(tmp_path: Path):
    pdf_path = _create_encrypted_pdf(tmp_path / "encrypted.pdf")
    with pytest.raises(ValueError, match="加密"):
        await ingest_pdf(pdf_path, method="auto")


@pytest.mark.asyncio
async def test_ingest_pdf_custom_font_mojibake_falls_back_to_vision(tmp_path: Path):
    """Custom-encoded PDFs (e.g. FzBookMaker) yield Latin-1/symbol mojibake instead of U+FFFD."""
    mojibake = (
        "#$#%!#$#& !\"#$\"%&'()*+ VqÄ&' E±Ä'±ç4E¥åì&&é3{|'Ér'± "
        "!'kzJ{m|}`~( ÇUhü!éâ(eäà %) h& ?yüUÜ8AB!ef¼a±ÖE# "
        "0¥å'12'()*+ !%$ +# ,-./ !%$ +0# ,-5ijd&üéZ\"3'45/Fåç' ÆKöå6æ&vD'ö1234$"
    )
    pdf_path = _create_text_pdf(tmp_path / "mojibake.pdf", [mojibake])
    result = await ingest_pdf(pdf_path, method="auto", force_vision=False)
    assert result.pdf_mode == "vision"
    assert result.markdown == ""
    assert len(result.page_images) == 1
    assert any("乱码" in w for w in result.warnings)


@pytest.mark.asyncio
async def test_ingest_pdf_vision_page_limit_enforced(tmp_path: Path):
    pdf_path = _create_scanned_pdf(tmp_path / "too_many.pdf", num_pages=3)
    with pytest.raises(ValueError, match="超过视觉识别上限"):
        await ingest_pdf(pdf_path, method="ai", force_vision=True, max_vision_pages=2)
    assert PDF_VISION_MAX_PAGES == 30


@pytest.mark.asyncio
async def test_ai_extractor_multipage_batches_and_namespaces_temp_ids():
    class FakeVisionProvider:
        def __init__(self) -> None:
            self.calls: list[tuple[str, int]] = []

        async def extract_questions(self, content, image_data=None, config=None, images=None):
            self.calls.append((content, len(images or [])))
            idx = len(self.calls)
            return QuestionList(
                questions=[
                    AIQuestion(
                        id="q1",
                        content=f"Batch {idx} question",
                        q_type="free_response",
                        answer=f"Ans {idx}",
                    )
                ],
                paper={"suggested_title": "Sample Exam" if idx == 1 else "", "items": [{"question_temp_id": "q1"}]},
            )

    fake_provider = FakeVisionProvider()
    extractor = AIExtractor()
    extractor.prompt_builder.build = AsyncMock(return_value="Extract:\n{content}")
    extractor.enricher.enrich = AsyncMock()

    pages = [_make_png_bytes(40, 40) for _ in range(3)]
    with (
        patch("app.services.importing.extract.resolve_active_provider", AsyncMock(return_value=("openai", {"API_KEY": "k"}))),
        patch("app.services.importing.extract.get_ai_provider", return_value=fake_provider),
    ):
        res = await extractor.extract(
            "",
            db=None,  # type: ignore[arg-type]
            page_images=pages,
            filename="exam.pdf",
        )

    assert len(fake_provider.calls) == 2
    assert fake_provider.calls[0][1] == 2
    assert fake_provider.calls[1][1] == 1
    assert len(res.questions) == 2
    q_ids = [q["id"] for q in res.questions]
    assert q_ids == ["b1_q1", "b2_q1"]
    assert res.paper["suggested_title"] == "Sample Exam"
    assert [it["question_temp_id"] for it in res.paper["items"]] == ["b1_q1", "b2_q1"]


@pytest.mark.asyncio
async def test_api_upload_pdf_and_retry_review_ready_with_vision(
    client, db_session, tmp_path: Path
):
    admin = User(
        username="pdf_admin",
        hashed_password=get_password_hash("password"),
        is_active=True,
        is_superuser=True,
    )
    subject = Subject(name="PDF Test Subject", slug="pdf-test-subject")
    db_session.add_all([admin, subject])
    await db_session.commit()
    await db_session.refresh(admin)
    await db_session.refresh(subject)
    auth_headers = {"Authorization": f"Bearer {create_access_token(admin.id)}"}

    pdf_path = _create_text_pdf(
        tmp_path / "sample.pdf",
        ["Question 1: Simple electronic PDF uploaded via import API for testing."],
    )
    pdf_bytes = pdf_path.read_bytes()

    resp = await client.post(
        "/api/v1/imports",
        params={"subject_id": subject.id, "method": "auto", "force_vision": "false"},
        files={"files": ("sample.pdf", pdf_bytes, "application/pdf")},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["skipped"] == []
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["file_type"] == "pdf"
    assert item["force_vision"] is False
    task_id = item["id"]

    # Simulate task reaching review_ready, then retry with force_vision=True
    task = await db_session.get(ImportTask, task_id)
    assert task is not None
    task.status = ImportTaskStatus.REVIEW_READY
    task.result_sha256 = "0" * 64
    await db_session.commit()

    retry_resp = await client.post(
        f"/api/v1/imports/{task_id}/retry",
        json={"force_vision": True, "method": "ai"},
        headers=auth_headers,
    )
    assert retry_resp.status_code == 200, retry_resp.text

    await db_session.refresh(task)
    assert task.status == ImportTaskStatus.PENDING
    assert task.force_vision is True
    assert task.method == ImportMethod.AI.value
    assert task.result_sha256 is None
