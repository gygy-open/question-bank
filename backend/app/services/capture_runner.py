"""整叠收卷的后台处理:PDF 拆页与 AI 认名字各自独立循环,由 worker 进程启动。"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from app.services import capture_naming, capture_split

logger = logging.getLogger(__name__)

IDLE_POLL_SECONDS = 3.0

SessionFactory = Callable[[], Any]


async def run_forever(session_factory: SessionFactory, breaker: Any, *, single_worker: bool) -> None:
    while True:
        try:
            if single_worker:
                await capture_split.recover(session_factory)
            await capture_naming.recover(session_factory, restarted=single_worker)
            break
        except Exception:  # noqa: BLE001 - 新表可能仍在另一个进程中迁移
            logger.info("Capture stacks: waiting for database schema...")
            await asyncio.sleep(5)

    async def name_once() -> bool:
        await capture_naming.recover(session_factory)
        return await capture_naming.run_once(session_factory, breaker)

    await asyncio.gather(
        _loop(lambda: capture_split.run_once(session_factory)),
        _loop(name_once),
    )


async def _loop(step: Callable[[], Awaitable[bool]]) -> None:
    while True:
        try:
            if not await step():
                await asyncio.sleep(IDLE_POLL_SECONDS)
        except Exception:  # noqa: BLE001 - 数据库短暂不可用等,稍后继续
            logger.exception("Capture stack loop error")
            await asyncio.sleep(5)
