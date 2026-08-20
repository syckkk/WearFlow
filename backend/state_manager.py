"""Deterministic workflow state machine.

Every status transition and time computation lives here. The LLM or rule
parser can suggest an intent, but it cannot mutate workflow state directly.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from backend.database import Database
from backend.i18n import localize_duration, localize_task_name, t
from backend.models import (
    TASK_STATUS_COMPLETED,
    TASK_STATUS_PAUSED,
    TASK_STATUS_PENDING,
    TASK_STATUS_RUNNING,
    TASK_STATUS_SKIPPED,
    WORKFLOW_STATUS_CANCELLED,
    WORKFLOW_STATUS_COMPLETED,
    WORKFLOW_STATUS_DRAFT,
    WORKFLOW_STATUS_PAUSED,
    WORKFLOW_STATUS_RUNNING,
    Task,
    Workflow,
    now_iso,
    parse_iso,
)


logger = logging.getLogger(__name__)


class StateManager:
    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db = Database(db_path or os.getenv("WEARFLOW_DB_PATH", "data/wearflow.db"))
        self.workflow: Optional[Workflow] = None
        self._load_current()

    def _load_current(self) -> None:
        workflow_id = self.db.get_current_workflow_id()
        if workflow_id:
            data = self.db.get_workflow(workflow_id)
            if data:
                workflow = Workflow.from_dict(data)
                if workflow.status not in (WORKFLOW_STATUS_COMPLETED, WORKFLOW_STATUS_CANCELLED):
                    self.workflow = workflow
                    return
                self.db.set_current_workflow(None)

        for data in self.db.get_active_workflows(20):
            workflow = Workflow.from_dict(data)
            if workflow.status not in (WORKFLOW_STATUS_COMPLETED, WORKFLOW_STATUS_CANCELLED):
                self.workflow = workflow
                self.db.set_current_workflow(workflow.id)
                return

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _save_workflow(self) -> None:
        if not self.workflow:
            return
        data = self.workflow.to_dict()
        data["updated_at"] = now_iso()
        self.db.upsert_workflow(data)

    def _emit(self, event_type: str, message: str = "") -> None:
        self.db.add_event(self.workflow.id if self.workflow else None, event_type, message)

    def add_user_message(self, text: str) -> None:
        self.db.add_message(self.workflow.id if self.workflow else None, "user", text, "chat")
        self._emit("user_message", text)

    def add_agent_message(self, text: str, kind: str = "chat") -> None:
        self.db.add_message(self.workflow.id if self.workflow else None, "agent", text, kind)
        self._emit("agent_message", text)

    # ------------------------------------------------------------------
    # Workflow lifecycle
    # ------------------------------------------------------------------

    def create_workflow(self, workflow: Workflow) -> Workflow:
        if self.workflow and self.workflow.status not in (WORKFLOW_STATUS_COMPLETED, WORKFLOW_STATUS_CANCELLED):
            self.workflow.status = WORKFLOW_STATUS_CANCELLED
            self._save_workflow()
            self._emit("workflow_cancelled", "Replaced by a new workflow")
        self.workflow = workflow
        self.db.set_current_workflow(workflow.id)
        self._save_workflow()
        self._emit("workflow_created", f"{workflow.title} created with {len(workflow.tasks)} tasks")
        return workflow

    def start_workflow(self) -> bool:
        if not self.workflow:
            return False
        if self.workflow.status == WORKFLOW_STATUS_PAUSED:
            return self.resume_workflow()
        if self.workflow.status == WORKFLOW_STATUS_RUNNING:
            return False
        self.workflow.status = WORKFLOW_STATUS_RUNNING
        self.workflow.started_at = now_iso()
        task = self.workflow.current_task()
        if task and task.status == TASK_STATUS_PENDING:
            self._start_task(task)
        self._save_workflow()
        self._emit("workflow_started", self.workflow.title)
        return True

    def pause_workflow(self) -> bool:
        if not self.workflow or self.workflow.status != WORKFLOW_STATUS_RUNNING:
            return False
        task = self.workflow.current_task()
        if task and task.status == TASK_STATUS_RUNNING:
            task.remaining_seconds = max(0.0, self._task_remaining(task))
            task.status = TASK_STATUS_PAUSED
            self._emit("task_paused", task.name)
        self.workflow.status = WORKFLOW_STATUS_PAUSED
        self._save_workflow()
        self._emit("workflow_paused", self.workflow.title)
        return True

    def resume_workflow(self) -> bool:
        if not self.workflow or self.workflow.status != WORKFLOW_STATUS_PAUSED:
            return False
        self.workflow.status = WORKFLOW_STATUS_RUNNING
        task = self.workflow.current_task()
        if task and task.status == TASK_STATUS_PAUSED:
            task.status = TASK_STATUS_RUNNING
            task.started_at = now_iso()
            self._emit("task_resumed", task.name)
        self._save_workflow()
        self._emit("workflow_resumed", self.workflow.title)
        return True

    def cancel_workflow(self) -> bool:
        if not self.workflow:
            return False
        self.workflow.status = WORKFLOW_STATUS_CANCELLED
        self._save_workflow()
        self._emit("workflow_cancelled", self.workflow.title)
        return True

    def append_tasks(self, task_dicts: list[dict[str, Any]]) -> bool:
        if not self.workflow or not task_dicts:
            return False
        start_index = len(self.workflow.tasks) + 1
        for offset, item in enumerate(task_dicts, start=start_index):
            task = Task(
                id=f"task_{offset:03d}",
                name=str(item["name"]),
                duration_seconds=float(item["duration_seconds"]),
                status=TASK_STATUS_PENDING,
                remaining_seconds=float(item["duration_seconds"]),
            )
            self.workflow.tasks.append(task)
        self._save_workflow()
        self._emit("tasks_added", f"Added {len(task_dicts)} task(s) to {self.workflow.title}")
        return True

    def insert_tasks(
        self,
        task_dicts: list[dict[str, Any]],
        index: Optional[int] = None,
        mode: str = "after",
    ) -> bool:
        if index is None:
            return self.append_tasks(task_dicts)
        if not self.workflow or not task_dicts:
            return False
        task_count = len(self.workflow.tasks)
        bounded_index = max(0, min(index, task_count))
        at_index = bounded_index if mode == "before" else min(bounded_index + 1, task_count)
        start_index = task_count + 1
        new_tasks: list[Task] = []
        for offset, item in enumerate(task_dicts, start=start_index):
            task = Task(
                id=f"task_{offset:03d}",
                name=str(item["name"]),
                duration_seconds=float(item["duration_seconds"]),
                status=TASK_STATUS_PENDING,
                remaining_seconds=float(item["duration_seconds"]),
            )
            new_tasks.append(task)
        self.workflow.tasks[at_index:at_index] = new_tasks
        self._save_workflow()
        self._emit("tasks_inserted", f"Inserted {len(task_dicts)} task(s) at index {at_index}")
        return True

    # ------------------------------------------------------------------
    # Task transitions
    # ------------------------------------------------------------------

    def complete_current_task(self, auto: bool = False, now: Optional[datetime] = None) -> bool:
        if not self.workflow:
            return False
        task = self.workflow.current_task()
        if not task or task.status == TASK_STATUS_COMPLETED:
            return False
        current_time = now or datetime.now(timezone.utc)
        task.status = TASK_STATUS_COMPLETED
        task.remaining_seconds = 0.0
        task.completed_at = current_time.isoformat(timespec="milliseconds")
        if auto:
            self._emit("timer_triggered", f"{task.name} timer expired")
        self._emit("task_completed", task.name)
        next_task = self._first_pending_task()
        if next_task:
            self._start_task(next_task, now=current_time)
            self._emit("task_started", next_task.name)
            if auto:
                self._emit("reminder_sent", f"Now starting {next_task.name}")
                language = self.workflow.language
                task_label = localize_task_name(task.name, language)
                next_label = localize_task_name(next_task.name, language)
                next_duration = localize_duration(next_task.remaining_seconds, language)
                self.add_agent_message(
                    t(
                        language,
                        f"{task_label} 已完成，接下来进行{next_label}，预计 {next_duration}。",
                        f"{task_label} completed. Next: {next_label}, about {next_duration}.",
                    ),
                    kind="reminder",
                )
        else:
            self.workflow.status = WORKFLOW_STATUS_COMPLETED
            self.workflow.completed_at = current_time.isoformat(timespec="milliseconds")
            self._emit("workflow_completed", self.workflow.title)
            if auto:
                self._emit("reminder_sent", "Workflow completed")
                self.add_agent_message(
                    t(self.workflow.language, "今天的计划完成了。", "Today's workflow is complete."),
                    kind="reminder",
                )
        self._save_workflow()
        return True

    def skip_current_task(self) -> bool:
        if not self.workflow:
            return False
        task = self.workflow.current_task()
        if not task or task.status in (TASK_STATUS_COMPLETED, TASK_STATUS_SKIPPED):
            return False
        task.status = TASK_STATUS_SKIPPED
        task.remaining_seconds = 0.0
        self._emit("task_skipped", task.name)
        next_task = self._first_pending_task()
        if next_task:
            self._start_task(next_task)
            self._emit("task_started", next_task.name)
        else:
            self.workflow.status = WORKFLOW_STATUS_COMPLETED
            self.workflow.completed_at = now_iso()
            self._emit("workflow_completed", self.workflow.title)
        self._save_workflow()
        return True

    def start_next_task(self) -> bool:
        if not self.workflow:
            return False
        if self.workflow.status == WORKFLOW_STATUS_DRAFT:
            self.start_workflow()
            return True
        current = self.workflow.current_task()
        if current and current.status in (TASK_STATUS_RUNNING, TASK_STATUS_PAUSED):
            return self.complete_current_task()
        next_task = self._first_pending_task()
        if next_task:
            self._start_task(next_task)
            self._save_workflow()
            self._emit("task_started", next_task.name)
            return True
        return False

    def extend_current_task(self, seconds: float) -> bool:
        return self._adjust_current_remaining(seconds)

    def shorten_current_task(self, seconds: float) -> bool:
        return self._adjust_current_remaining(-seconds)

    def modify_task(self, target: str, new_duration_seconds: float) -> bool:
        if not self.workflow or not target:
            return False
        task = self._find_task(target)
        if not task:
            return False
        delta = new_duration_seconds - task.duration_seconds
        if task.status == TASK_STATUS_RUNNING:
            task.remaining_seconds = max(1.0, self._task_remaining(task) + delta)
        elif task.status == TASK_STATUS_PAUSED:
            task.remaining_seconds = max(1.0, task.remaining_seconds + delta)
        elif task.status == TASK_STATUS_PENDING:
            task.remaining_seconds = max(0.5, new_duration_seconds)
        task.duration_seconds = max(0.5, new_duration_seconds)
        self._save_workflow()
        self._emit("task_modified", f"{task.name} -> {new_duration_seconds / 60:.1f} min")
        return True

    def set_speed(self, speed: float) -> bool:
        if not self.workflow:
            return False
        self.workflow.speed = min(120.0, max(0.1, float(speed)))
        self._save_workflow()
        self._emit("speed_changed", f"Simulation speed {self.workflow.speed}x")
        return True

    def tick(self, now: Optional[datetime] = None) -> None:
        """Called by the temporal scheduler; checks whether the current task is due."""
        if not self.workflow or self.workflow.status != WORKFLOW_STATUS_RUNNING:
            return
        current_time = now or datetime.now(timezone.utc)
        task = self.workflow.current_task()
        if task and task.status == TASK_STATUS_RUNNING:
            if self._task_remaining(task, current_time) <= 0:
                self.complete_current_task(auto=True, now=current_time)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def current_remaining_seconds(self, now: Optional[datetime] = None) -> float:
        if not self.workflow:
            return 0.0
        task = self.workflow.current_task()
        if not task:
            return 0.0
        return max(0.0, self._task_remaining(task, now))

    def next_task(self) -> Optional[Task]:
        if not self.workflow:
            return None
        current = self.workflow.current_task()
        if current and current.status == TASK_STATUS_PENDING:
            index = self.workflow.tasks.index(current)
            for task in self.workflow.tasks[index + 1 :]:
                if task.status == TASK_STATUS_PENDING:
                    return task
            return None
        return self._first_pending_task()

    def snapshot(self) -> dict[str, Any]:
        current = self.workflow.current_task() if self.workflow else None
        next_task = self.next_task()
        return {
            "current_workflow": self.workflow.to_dict() if self.workflow else None,
            "current_task": current.to_dict() if current else None,
            "remaining_seconds": round(self.current_remaining_seconds(), 3),
            "next_task": next_task.to_dict() if next_task else None,
            "events": self.db.get_events(120),
            "messages": self.db.get_messages(80),
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _start_task(self, task: Task, now: Optional[datetime] = None) -> None:
        task.status = TASK_STATUS_RUNNING
        task.started_at = (now or datetime.now(timezone.utc)).isoformat(timespec="milliseconds")
        task.remaining_seconds = max(0.5, task.duration_seconds)

    def _task_remaining(self, task: Task, now: Optional[datetime] = None) -> float:
        if task.status != TASK_STATUS_RUNNING:
            return max(0.0, task.remaining_seconds)
        started = parse_iso(task.started_at) or datetime.now(timezone.utc)
        current_time = now or datetime.now(timezone.utc)
        elapsed = (current_time - started).total_seconds() * self.workflow.speed
        return max(0.0, task.remaining_seconds - elapsed)

    def _adjust_current_remaining(self, delta_seconds: float) -> bool:
        if not self.workflow:
            return False
        task = self.workflow.current_task()
        if not task:
            return False
        if task.status == TASK_STATUS_PENDING:
            task.duration_seconds = max(0.5, task.duration_seconds + delta_seconds)
        if task.status in (TASK_STATUS_RUNNING, TASK_STATUS_PAUSED, TASK_STATUS_PENDING):
            task.remaining_seconds = max(1.0, self._task_remaining(task) + delta_seconds)
        self._save_workflow()
        self._emit("task_modified", f"{task.name} remaining {task.remaining_seconds:.0f}s")
        return True

    def _first_pending_task(self) -> Optional[Task]:
        if not self.workflow:
            return None
        for task in self.workflow.tasks:
            if task.status == TASK_STATUS_PENDING:
                return task
        return None

    def _find_task(self, target: str) -> Optional[Task]:
        if not self.workflow:
            return None
        lowered = target.lower().strip()
        if "最后" in target or "last" in lowered:
            return self.workflow.tasks[-1] if self.workflow.tasks else None
        ordinal = re_search_ordinal(target)
        if ordinal is not None:
            tasks = self.workflow.tasks
            if 0 <= ordinal - 1 < len(tasks):
                return tasks[ordinal - 1]
        for task in self.workflow.tasks:
            if lowered and lowered in task.name.lower():
                return task
        return None

    def _format_seconds(self, seconds: float) -> str:
        total = int(round(seconds))
        minutes, secs = divmod(total, 60)
        return f"{minutes}分{secs}秒" if minutes else f"{secs}秒"


_ORDINAL_MAP = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


def re_search_ordinal(target: str) -> Optional[int]:
    import re

    match = re.search(r"第([一二两三四五六七八九十\d]+)", target)
    if not match:
        return None
    value = match.group(1)
    if value.isdigit():
        return int(value)
    if value in _ORDINAL_MAP:
        return _ORDINAL_MAP[value]
    return None
