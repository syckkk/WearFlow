"""Unified workflow data model shared by every domain.

The same model powers fitness, cooking, and future scenarios. Scenario code
only contributes templates and domain knowledge; the workflow engine is
domain-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from backend.i18n import EN, localize_task_name


TASK_STATUS_PENDING = "pending"
TASK_STATUS_RUNNING = "running"
TASK_STATUS_PAUSED = "paused"
TASK_STATUS_COMPLETED = "completed"
TASK_STATUS_SKIPPED = "skipped"

WORKFLOW_STATUS_DRAFT = "draft"
WORKFLOW_STATUS_RUNNING = "running"
WORKFLOW_STATUS_PAUSED = "paused"
WORKFLOW_STATUS_COMPLETED = "completed"
WORKFLOW_STATUS_CANCELLED = "cancelled"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass
class Task:
    id: str
    name: str
    duration_seconds: float
    status: str = TASK_STATUS_PENDING
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    remaining_seconds: float = 0.0

    def to_dict(self, language: str = EN) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "display_name": localize_task_name(self.name, language),
            "duration_seconds": self.duration_seconds,
            "status": self.status,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "remaining_seconds": round(self.remaining_seconds, 3),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            duration_seconds=float(data["duration_seconds"]),
            status=str(data.get("status", TASK_STATUS_PENDING)),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            remaining_seconds=float(data.get("remaining_seconds", 0.0)),
        )


@dataclass
class Workflow:
    id: str
    title: str
    domain: str
    status: str = WORKFLOW_STATUS_DRAFT
    created_at: str = field(default_factory=now_iso)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    speed: float = 1.0
    language: str = EN
    tasks: list[Task] = field(default_factory=list)

    def current_task(self) -> Optional[Task]:
        for task in self.tasks:
            if task.status in (TASK_STATUS_RUNNING, TASK_STATUS_PAUSED):
                return task
        for task in self.tasks:
            if task.status == TASK_STATUS_PENDING:
                return task
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "domain": self.domain,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "speed": self.speed,
            "language": self.language,
            "tasks": [task.to_dict(language=self.language) for task in self.tasks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Workflow":
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            domain=str(data["domain"]),
            status=str(data.get("status", WORKFLOW_STATUS_DRAFT)),
            created_at=str(data.get("created_at", now_iso())),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            speed=float(data.get("speed", 1.0)),
            language=str(data.get("language", EN)),
            tasks=[Task.from_dict(item) for item in data.get("tasks", [])],
        )
