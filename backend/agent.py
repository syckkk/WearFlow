"""Workflow agent facade.

The agent receives natural language, resolves it to an intent, and calls the
deterministic state manager. Scenario-specific behavior is limited to
template selection.
"""

from __future__ import annotations

from typing import Any

from backend.i18n import EN, ZH, detect_language, localize_duration, localize_task_name, localize_workflow_title, t
from backend.intent_parser import Intent, IntentParser
from backend.planner import WorkflowPlanner
from backend.state_manager import StateManager


class WorkflowAgent:
    def __init__(self, manager: StateManager) -> None:
        self.manager = manager
        self.parser = IntentParser()
        self.planner = WorkflowPlanner()

    def handle_text(self, text: str) -> str:
        clean = text.strip()
        self.manager.add_user_message(clean)
        context = {
            "current_workflow": self.manager.workflow.to_dict() if self.manager.workflow else None,
        }
        intent = self.parser.parse(clean, context=context)
        intent.params["language"] = detect_language(clean)
        reply = self._dispatch(intent)
        self.manager.add_agent_message(reply)
        return reply

    def create_scenario(self, domain: str) -> str:
        if domain == "cooking":
            workflow = self.planner.build_cooking_workflow()
        else:
            workflow = self.planner.build_fitness_workflow([])
        workflow.language = ZH
        workflow.title = localize_workflow_title(workflow.title, ZH)
        self.manager.create_workflow(workflow)
        reply = self._plan_reply(workflow)
        self.manager.add_agent_message(reply)
        return reply

    def snapshot(self) -> dict[str, Any]:
        return self.manager.snapshot()

    def _dispatch(self, intent: Intent) -> str:
        handlers = {
            "CREATE_WORKFLOW": self._handle_create,
            "APPEND_TASKS": self._handle_append,
            "START_WORKFLOW": self._handle_start,
            "PAUSE_WORKFLOW": self._handle_pause,
            "RESUME_WORKFLOW": self._handle_resume,
            "COMPLETE_CURRENT_TASK": self._handle_complete,
            "SKIP_CURRENT_TASK": self._handle_skip,
            "EXTEND_CURRENT_TASK": self._handle_extend,
            "SHORTEN_CURRENT_TASK": self._handle_shorten,
            "MODIFY_TASK": self._handle_modify,
            "NEXT_TASK": self._handle_next,
            "QUERY_CURRENT_STATE": self._handle_query_current,
            "QUERY_NEXT_TASK": self._handle_query_next,
            "CANCEL_WORKFLOW": self._handle_cancel,
        }
        handler = handlers.get(intent.name)
        if handler:
            return handler(intent)
        language = detect_language(intent.raw_text)
        return t(
            language,
            "我还没理解这个指令。你可以试试：再给我5分钟 / 跳过这个 / 下一步是什么。",
            "I didn't understand that. Try: give me 5 more minutes / skip this / what's next?",
        )

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------

    def _handle_create(self, intent: Intent) -> str:
        domain = intent.params.get("domain", "fitness")
        language = str(intent.params.get("language", ZH))
        if domain == "cooking":
            workflow = self.planner.build_cooking_workflow(intent.params.get("dish", "番茄炒蛋"))
        else:
            durations = intent.params.get("durations", intent.params.get("durations_minutes", []))
            workflow = self.planner.build_fitness_workflow(
                durations,
                activity=intent.params.get("activity", ""),
                names=list(intent.params.get("names", [])),
            )
        workflow.language = language
        workflow.title = localize_workflow_title(workflow.title, language)
        self.manager.create_workflow(workflow)
        if intent.params.get("auto_start") and domain == "fitness":
            self.manager.start_workflow()
            task = self.manager.workflow.current_task()
            started = t(
                language,
                f"已直接开始执行。当前任务：{localize_task_name(task.name, language)}，预计 {localize_duration(task.remaining_seconds, language)}。",
                f"Started automatically. Current task: {localize_task_name(task.name, language)}, about {localize_duration(task.remaining_seconds, language)}.",
            )
            return f"{self._plan_reply(workflow)}\n{started}"
        return self._plan_reply(workflow)

    def _handle_append(self, intent: Intent) -> str:
        domain = str(intent.params.get("domain", "fitness"))
        language = str(intent.params.get("language", self._lang()))
        durations = [float(value) for value in intent.params.get(
            "durations",
            intent.params.get("durations_minutes", []),
        )]
        names = [str(value) for value in intent.params.get("names", [])]
        if not durations or not names:
            return t(
                language,
                "好的，当前计划保持不变。请告诉我新计划的具体内容，比如“再加入20分钟下肢”或“加一个10分钟拉伸”。",
                "OK, the current plan stays unchanged. Tell me what to add, e.g. 'add 20 minutes lower body' or 'add 10 minutes stretching'.",
            )

        task_dicts = self.planner.build_tasks_from_names(domain, names, durations)
        workflow = self.manager.workflow
        if workflow and workflow.status not in ("completed", "cancelled"):
            insert_index = intent.params.get("insert_index")
            insert_mode = str(intent.params.get("insert_mode", "after"))
            if insert_index is not None:
                self.manager.insert_tasks(task_dicts, int(insert_index), insert_mode)
            else:
                self.manager.append_tasks(task_dicts)
            separator = "，" if language == ZH else ", "
            summary = separator.join(
                f"{localize_task_name(item['name'], language)} {localize_duration(item['duration_seconds'], language)}"
                for item in task_dicts
            )
            if insert_index is not None:
                position = int(insert_index) + 1
                if insert_mode == "before":
                    zh_position = f"已插入到第{position}项任务之前：{summary}。原有任务保持不变。"
                    en_position = f"Inserted before task {position}: {summary}. Existing tasks are unchanged."
                else:
                    zh_position = f"已插入到第{position}项任务之后：{summary}。原有任务保持不变。"
                    en_position = f"Inserted after task {position}: {summary}. Existing tasks are unchanged."
                return t(language, zh_position, en_position)
            return t(
                language,
                f"已加入当前计划：{summary}。原有任务保持不变。",
                f"Added to the current plan: {summary}. Existing tasks are unchanged.",
            )

        new_workflow = self.planner.build_workflow(
            domain=domain,
            title="New Workflow",
            tasks=task_dicts,
        )
        new_workflow.language = language
        new_workflow.title = localize_workflow_title(new_workflow.title, language)
        self.manager.create_workflow(new_workflow)
        return self._plan_reply(new_workflow)

    def _handle_start(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.workflow:
            return t(
                language,
                "当前还没有计划。请先告诉我你的目标，例如“先慢跑30分钟，再做10分钟拉伸”。",
                "No workflow yet. Tell me a goal, e.g. 'jog 30 minutes, then stretch 10 minutes'.",
            )
        if self.manager.start_workflow():
            task = self.manager.workflow.current_task()
            return t(
                language,
                f"开始执行。当前任务：{self._display_name(task)}，预计 {self._fmt(task.remaining_seconds)}。",
                f"Started. Current task: {self._display_name(task)}, about {self._fmt(task.remaining_seconds)}.",
            )
        return t(language, "计划已经在执行中。", "Workflow is already running.")

    def _handle_pause(self, intent: Intent) -> str:
        language = self._lang()
        return t(language, "已暂停。", "Paused.") if self.manager.pause_workflow() else t(
            language,
            "当前没有正在运行的计划可以暂停。",
            "There is no running workflow to pause.",
        )

    def _handle_resume(self, intent: Intent) -> str:
        language = self._lang()
        return t(language, "已继续。", "Resumed.") if self.manager.resume_workflow() else t(
            language,
            "当前没有已暂停的计划。",
            "There is no paused workflow.",
        )

    def _handle_complete(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.complete_current_task():
            return t(language, "当前没有可完成的任务。", "There is no task to complete.")
        next_task = self.manager.next_task()
        if next_task:
            return t(
                language,
                f"好的，当前任务已完成。下一步：{self._display_name(next_task)}，预计 {self._fmt(next_task.remaining_seconds)}。",
                f"Task complete. Next: {self._display_name(next_task)}, about {self._fmt(next_task.remaining_seconds)}.",
            )
        return t(language, "当前任务已完成，整个计划也完成了。", "All tasks are complete.")

    def _handle_skip(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.skip_current_task():
            return t(language, "当前没有可跳过的任务。", "There is no task to skip.")
        next_task = self.manager.next_task()
        if next_task:
            return t(
                language,
                f"已跳过。接下来：{self._display_name(next_task)}，预计 {self._fmt(next_task.remaining_seconds)}。",
                f"Skipped. Next: {self._display_name(next_task)}, about {self._fmt(next_task.remaining_seconds)}.",
            )
        return t(language, "已跳过最后一个任务，计划完成。", "Skipped the last task. Workflow complete.")

    def _handle_extend(self, intent: Intent) -> str:
        language = self._lang()
        seconds = float(intent.params.get("seconds", 300))
        if not self.manager.extend_current_task(seconds):
            return t(language, "当前没有可延长的任务。", "There is no task to extend.")
        task = self.manager.workflow.current_task()
        return t(
            language,
            f"好的，已把当前任务 {self._display_name(task)} 延长 {seconds / 60:.0f} 分钟，剩余 {self._fmt(self.manager.current_remaining_seconds())}。",
            f"OK, extended {self._display_name(task)} by {seconds / 60:.0f} minutes. Remaining: {self._fmt(self.manager.current_remaining_seconds())}.",
        )

    def _handle_shorten(self, intent: Intent) -> str:
        language = self._lang()
        seconds = float(intent.params.get("seconds", 120))
        if not self.manager.shorten_current_task(seconds):
            return t(language, "当前没有可缩短的任务。", "There is no task to shorten.")
        task = self.manager.workflow.current_task()
        return t(
            language,
            f"好的，已把当前任务 {self._display_name(task)} 缩短 {seconds / 60:.1f} 分钟，剩余 {self._fmt(self.manager.current_remaining_seconds())}。",
            f"OK, shortened {self._display_name(task)} by {seconds / 60:.1f} minutes. Remaining: {self._fmt(self.manager.current_remaining_seconds())}.",
        )

    def _handle_modify(self, intent: Intent) -> str:
        language = self._lang()
        target = str(intent.params.get("target", ""))
        seconds = float(intent.params.get("seconds", 600))
        if not self.manager.modify_task(target, seconds):
            return t(
                language,
                "没有找到要修改的任务，请再说得具体一些，比如“把最后拉伸改成15分钟”。",
                "Task not found. Try something like: change the last stretching task to 15 minutes.",
            )
        task = self.manager.workflow.current_task()
        name = self._display_name(task) if task else ("无" if language == ZH else "none")
        return t(
            language,
            f"已更新任务。当前任务：{name}，剩余 {self._fmt(self.manager.current_remaining_seconds())}。",
            f"Task updated. Current: {name}, remaining: {self._fmt(self.manager.current_remaining_seconds())}.",
        )

    def _handle_next(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.start_next_task():
            return t(language, "当前没有可进入的下一个任务。", "There is no next task.")
        task = self.manager.workflow.current_task()
        return t(
            language,
            f"进入下一步：{self._display_name(task)}，预计 {self._fmt(task.remaining_seconds)}。",
            f"Moving to next task: {self._display_name(task)}, about {self._fmt(task.remaining_seconds)}.",
        )

    def _handle_query_current(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.workflow:
            return t(language, "当前没有计划。", "There is no active workflow.")
        task = self.manager.workflow.current_task()
        if not task:
            return t(language, "当前没有执行中的任务。", "There is no running task.")
        next_task = self.manager.next_task()
        if next_task:
            suffix = t(
                language,
                f"之后是{self._display_name(next_task)}。",
                f"Next: {self._display_name(next_task)}.",
            )
        else:
            suffix = t(language, "这是最后一个任务。", "This is the last task.")
        return t(
            language,
            f"当前是{self._display_name(task)}，剩余 {self._fmt(self.manager.current_remaining_seconds())}。{suffix}",
            f"Current: {self._display_name(task)}, remaining: {self._fmt(self.manager.current_remaining_seconds())}. {suffix}",
        )

    def _handle_query_next(self, intent: Intent) -> str:
        language = self._lang()
        if not self.manager.workflow:
            return t(language, "当前没有计划。请先创建计划。", "No workflow yet. Create one first.")
        task = self.manager.next_task()
        if task:
            return t(
                language,
                f"下一步是{self._display_name(task)}，预计 {self._fmt(task.remaining_seconds)}。",
                f"Next: {self._display_name(task)}, about {self._fmt(task.remaining_seconds)}.",
            )
        current = self.manager.workflow.current_task()
        if current:
            return t(
                language,
                f"当前是{self._display_name(current)}，这已经是最后一个任务了。",
                f"Current: {self._display_name(current)}. This is the last task.",
            )
        return t(language, "这个计划已经完成了。", "This workflow is complete.")

    def _handle_cancel(self, intent: Intent) -> str:
        language = self._lang()
        return t(language, "已取消当前计划。", "Workflow cancelled.") if self.manager.cancel_workflow() else t(
            language,
            "当前没有可取消的计划。",
            "There is no workflow to cancel.",
        )

    # ------------------------------------------------------------------
    # Formatting
    # ------------------------------------------------------------------

    def _plan_reply(self, workflow: Any) -> str:
        language = workflow.language
        lines = [t(language, f"已创建 {workflow.title}：", f"Created {workflow.title}:")]
        for index, task in enumerate(workflow.tasks, start=1):
            lines.append(
                f"{index}. {localize_task_name(task.name, language)} {localize_duration(task.duration_seconds, language)}"
            )
        lines.append(t(language, "确认后可以开始执行。", "Confirm to start."))
        return "\n".join(lines)

    def _lang(self) -> str:
        return self.manager.workflow.language if self.manager.workflow else EN

    def _display_name(self, task: Any) -> str:
        return localize_task_name(task.name, self._lang())

    def _fmt(self, seconds: float) -> str:
        return localize_duration(seconds, self._lang())
