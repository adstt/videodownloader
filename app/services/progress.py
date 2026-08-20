import asyncio
import contextlib
import logging
import math
import time

from aiogram import Bot

logger = logging.getLogger(__name__)


def format_elapsed(seconds: float) -> str:
    total_seconds = max(0, int(seconds))
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class TelegramProgressReporter:
    def __init__(
        self,
        bot: Bot,
        chat_id: int,
        message_id: int | None,
        *,
        update_interval_seconds: float = 1,
    ) -> None:
        self.bot = bot
        self.chat_id = chat_id
        self.message_id = message_id
        self.update_interval_seconds = update_interval_seconds
        self.started_at = time.monotonic()
        self.phase = "⏳ Queued for processing…"
        self.deadline: float | None = None
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._finished = False
        self._last_text: str | None = None

    def _text(self) -> str:
        if self.deadline is None:
            return f"{self.phase}\nEstimating time remaining…"
        remaining = math.ceil(self.deadline - time.monotonic())
        if remaining <= 0:
            return f"{self.phase}\nFinishing up…"
        return f"{self.phase}\nEstimated time remaining: ≈{format_elapsed(remaining)}"

    async def _update_message(self, text: str) -> None:
        if text == self._last_text:
            return
        try:
            async with self._lock:
                if self.message_id is None:
                    message = await self.bot.send_message(self.chat_id, text)
                    self.message_id = message.message_id
                else:
                    await self.bot.edit_message_text(text, chat_id=self.chat_id, message_id=self.message_id)
                self._last_text = text
        except Exception:
            logger.warning(
                "progress_message_update_failed",
                exc_info=True,
                extra={"chat_id": self.chat_id, "message_id": self.message_id},
            )

    async def start(self, phase: str, estimated_seconds: float | None = None) -> None:
        self.phase = phase
        self.deadline = time.monotonic() + estimated_seconds if estimated_seconds is not None else None
        await self._update_message(self._text())
        self._task = asyncio.create_task(self._run())

    async def set_phase(self, phase: str, estimated_seconds: float | None = None) -> None:
        if self._finished:
            return
        phase_changed = phase != self.phase
        self.phase = phase
        self.deadline = time.monotonic() + estimated_seconds if estimated_seconds is not None else None
        if phase_changed:
            await self._update_message(self._text())

    async def finish(self, text: str) -> None:
        if self._finished:
            return
        self._finished = True
        await self.close()
        elapsed = format_elapsed(time.monotonic() - self.started_at)
        await self._update_message(f"{text}\nTotal time: {elapsed}")

    async def close(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self.update_interval_seconds)
            await self._update_message(self._text())
