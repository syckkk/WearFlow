"""Temporal scheduler.

Instead of a hard-coded setTimeout per task, a single loop continuously
recomputes the remaining time from wall clock, task state, and simulation
speed. It is responsible for firing completion and proactive reminder
events.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from backend.state_manager import StateManager


logger = logging.getLogger(__name__)


class TemporalScheduler:
    def __init__(self, manager: StateManager, interval: float = 0.5) -> None:
        self.manager = manager
        self.interval = interval
        self._stop = asyncio.Event()
        self._task: Optional[asyncio.Task] = None

    async def run(self) -> None:
        logger.info("Temporal scheduler started")
        while not self._stop.is_set():
            try:
                self.manager.tick(datetime.now(timezone.utc))
            except Exception:  # keep the loop alive
                logger.exception("Temporal scheduler tick failed")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                pass

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            await self._task
