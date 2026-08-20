"""Scenario templates and workflow construction.

Scenario modules are intentionally thin: they only define domain templates.
All state transitions, scheduling, and interaction handling live in the
generic workflow agent.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

from backend.models import Task, Workflow, now_iso


class WorkflowPlanner:
    def build_workflow(
        self,
        domain: str,
        title: str | None = None,
        tasks: Optional[list[dict[str, Any]]] = None,
    ) -> Workflow:
        if tasks is None:
            tasks = self.build_fitness_tasks([])
        built = [
            Task(
                id=f"task_{index:03d}",
                name=str(item["name"]),
                duration_seconds=float(item["duration_seconds"]),
                remaining_seconds=float(item["duration_seconds"]),
            )
            for index, item in enumerate(tasks, start=1)
        ]
        return Workflow(
            id=f"wf_{uuid.uuid4().hex[:8]}",
            title=title or f"{domain.capitalize()} Workflow",
            domain=domain,
            created_at=now_iso(),
            tasks=built,
        )

    def build_fitness_tasks(self, durations_minutes: list[float]) -> list[dict[str, Any]]:
        names = ["Upper Body", "Lower Body", "Stretching"]
        defaults = [30.0, 20.0, 10.0]
        result: list[dict[str, Any]] = []
        count = max(1, len(durations_minutes) or len(names))
        for index in range(count):
            name = names[index] if index < len(names) else f"Task {index + 1}"
            duration = durations_minutes[index] if index < len(durations_minutes) else defaults[index % len(defaults)]
            result.append({"name": name, "duration_seconds": max(0.5, float(duration)) * 60})
        return result

    def build_cooking_tasks(self, dish: str = "番茄炒蛋") -> list[dict[str, Any]]:
        recipes = {
            "番茄炒蛋": [
                ("切番茄", 5.0),
                ("打鸡蛋", 3.0),
                ("炒鸡蛋", 2.0),
                ("炒番茄", 3.0),
                ("混合翻炒", 1.0),
            ],
            "default": [
                ("准备食材", 5.0),
                ("切配", 5.0),
                ("烹饪", 5.0),
                ("装盘", 1.0),
            ],
        }
        steps = recipes.get(dish, recipes["default"])
        return [
            {"name": name, "duration_seconds": duration * 60}
            for name, duration in steps
        ]

    def build_fitness_workflow(
        self,
        durations_minutes: list[float],
        activity: str | None = None,
        names: Optional[list[str]] = None,
    ) -> Workflow:
        if names:
            tasks = self.build_tasks_from_names("fitness", names, durations_minutes)
            title = "Jogging Workout" if names == ["Jogging"] else "Today's Workout"
            return self.build_workflow(
                domain="fitness",
                title=title,
                tasks=tasks,
            )
        if activity == "running":
            duration = durations_minutes[0] if durations_minutes else 30.0
            return self.build_workflow(
                domain="fitness",
                title="Jogging Workout",
                tasks=[{"name": "Jogging", "duration_seconds": max(0.5, float(duration)) * 60}],
            )
        return self.build_workflow(
            domain="fitness",
            title="Today's Workout",
            tasks=self.build_fitness_tasks(durations_minutes),
        )

    def build_cooking_workflow(self, dish: str = "番茄炒蛋") -> Workflow:
        return self.build_workflow(
            domain="cooking",
            title=f"{dish} Workflow",
            tasks=self.build_cooking_tasks(dish),
        )

    def build_tasks_from_names(
        self,
        domain: str,
        names: list[str],
        durations_minutes: list[float],
    ) -> list[dict[str, Any]]:
        count = max(len(names), len(durations_minutes))
        if count == 0:
            return []
        result: list[dict[str, Any]] = []
        for index in range(count):
            name = names[index] if index < len(names) else f"Additional Task {index + 1}"
            duration = durations_minutes[index] if index < len(durations_minutes) else 10.0
            result.append({"name": name, "duration_seconds": max(0.5, float(duration)) * 60})
        return result
