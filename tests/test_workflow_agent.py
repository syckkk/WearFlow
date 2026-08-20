import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from backend.agent import WorkflowAgent
from backend.intent_parser import Intent, IntentParser
from backend.state_manager import StateManager


class WorkflowAgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.manager = StateManager(db_path=os.path.join(self.tmp_dir, "test.db"))
        self.agent = WorkflowAgent(self.manager)

    def test_fitness_create_and_start(self):
        reply = self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        self.assertIn("已创建", reply)
        workflow = self.manager.workflow
        self.assertEqual(workflow.domain, "fitness")
        self.assertEqual([t.duration_seconds for t in workflow.tasks], [1800, 1200, 600])
        self.assertTrue(self.manager.start_workflow())
        self.assertEqual(self.manager.workflow.current_task().name, "Upper Body")
        self.assertGreater(self.manager.current_remaining_seconds(), 1700)

    def test_complete_advances_to_next_task(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        self.manager.start_workflow()
        self.assertTrue(self.manager.complete_current_task())
        self.assertEqual(self.manager.workflow.current_task().name, "Lower Body")

    def test_dynamic_modifications(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        self.manager.start_workflow()
        before = self.manager.current_remaining_seconds()
        self.agent.handle_text("再给我5分钟")
        self.assertGreater(self.manager.current_remaining_seconds(), before + 290)

        self.agent.handle_text("缩短2分钟")
        self.assertLess(self.manager.current_remaining_seconds(), before + 190)

        self.assertTrue(self.manager.modify_task("最后拉伸", 15 * 60))
        self.assertEqual(self.manager.workflow.tasks[-1].duration_seconds, 900)

    def test_skip_and_pause_resume(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        self.manager.start_workflow()
        self.agent.handle_text("跳过这个")
        self.assertEqual(self.manager.workflow.current_task().name, "Lower Body")
        self.assertEqual(self.manager.workflow.tasks[0].status, "skipped")

        self.agent.handle_text("暂停")
        self.assertEqual(self.manager.workflow.status, "paused")
        paused_remaining = self.manager.current_remaining_seconds()
        self.agent.handle_text("继续")
        self.assertEqual(self.manager.workflow.status, "running")
        self.assertAlmostEqual(self.manager.current_remaining_seconds(), paused_remaining, delta=1)

    def test_cooking_workflow(self):
        reply = self.agent.handle_text("开始做番茄炒蛋")
        self.assertIn("番茄炒蛋", reply)
        self.assertEqual(self.manager.workflow.domain, "cooking")
        self.manager.start_workflow()
        self.agent.handle_text("我已经切好番茄了")
        self.assertEqual(self.manager.workflow.current_task().name, "打鸡蛋")
        self.assertEqual(self.manager.workflow.tasks[0].status, "completed")

    def test_voice_running_command_auto_starts(self):
        reply = self.agent.handle_text("我要慢跑30分钟")
        self.assertIn("慢跑计划", reply)
        self.assertIn("已直接开始执行", reply)
        self.assertEqual(self.manager.workflow.status, "running")
        self.assertEqual(self.manager.workflow.current_task().name, "Jogging")
        self.assertEqual(self.manager.workflow.current_task().duration_seconds, 1800)

    def test_multi_activity_workflow_parsing(self):
        reply = self.agent.handle_text("我想要先慢跑30分钟然后做上肢训练做10分钟最后再拉伸10分钟")
        self.assertIn("已直接开始执行", reply)
        workflow = self.manager.workflow
        self.assertEqual(
            [(task.name, task.duration_seconds) for task in workflow.tasks],
            [
                ("Jogging", 1800),
                ("Upper Body", 600),
                ("Stretching", 600),
            ],
        )
        self.assertEqual(workflow.status, "running")
        self.assertEqual(workflow.current_task().name, "Jogging")

    def test_previous_workout_parsing(self):
        self.agent.handle_text("我想要先慢跑30分钟然后做上次训练10分钟")
        workflow = self.manager.workflow
        self.assertEqual(
            [(task.name, task.duration_seconds) for task in workflow.tasks],
            [("Jogging", 1800), ("Previous Workout", 600)],
        )

    def test_append_preserves_existing_workflow(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        original_tasks = list(self.manager.workflow.tasks)
        reply = self.agent.handle_text("再加入一个20分钟慢跑")
        self.assertIn("已加入当前计划", reply)
        self.assertEqual(len(self.manager.workflow.tasks), len(original_tasks) + 1)
        self.assertEqual(self.manager.workflow.tasks[-1].name, "Jogging")
        self.assertEqual(self.manager.workflow.tasks[-1].duration_seconds, 1200)
        self.assertEqual(self.manager.workflow.tasks[0].duration_seconds, 1800)

    def test_append_without_details_preserves_existing_workflow(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        reply = self.agent.handle_text("加入一个新计划")
        self.assertIn("保持不变", reply)
        self.assertEqual(len(self.manager.workflow.tasks), 3)

    def test_strength_append_creates_one_task(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        reply = self.agent.handle_text("加入10分钟的力量训练")
        self.assertIn("力量训练", reply)
        self.assertEqual(len(self.manager.workflow.tasks), 4)
        self.assertEqual(self.manager.workflow.tasks[-1].name, "Strength Training")
        self.assertEqual(self.manager.workflow.tasks[-1].duration_seconds, 600)

    def test_generic_create_does_not_invent_tasks(self):
        reply = self.agent.handle_text("安排一个10分钟的力量训练")
        self.assertIn("力量训练", reply)
        self.assertEqual(len(self.manager.workflow.tasks), 1)
        self.assertEqual(self.manager.workflow.tasks[0].name, "Strength Training")

    def test_insert_after_first_task(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        reply = self.agent.handle_text("在第一项任务中加入10分钟的力量训练")
        self.assertIn("第1项任务之后", reply)
        self.assertEqual(
            [task.name for task in self.manager.workflow.tasks],
            ["Upper Body", "Strength Training", "Lower Body", "Stretching"],
        )

    def test_insert_before_first_task(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        reply = self.agent.handle_text("在第一项任务前加入一个10分钟慢跑")
        self.assertIn("第1项任务之前", reply)
        self.assertEqual(
            [task.name for task in self.manager.workflow.tasks],
            ["Jogging", "Upper Body", "Lower Body", "Stretching"],
        )

    def test_query_synonyms(self):
        self.agent.handle_text("帮我安排30分钟上肢、20分钟下肢、10分钟拉伸")
        self.manager.start_workflow()
        current_reply = self.agent.handle_text("正在做什么")
        self.assertIn("当前是", current_reply)
        next_reply = self.agent.handle_text("接下来干什么")
        self.assertIn("下一步是", next_reply)
        then_reply = self.agent.handle_text("然后")
        self.assertIn("下一步是", then_reply)

    def test_llm_fallback_used_for_unknown_rules(self):
        class FakeLLM:
            def parse(self, text, context=None):
                return Intent(
                    "CREATE_WORKFLOW",
                    params={
                        "domain": "fitness",
                        "names": ["Jogging"],
                        "durations_minutes": [25],
                        "auto_start": True,
                    },
                )

        parser = IntentParser(use_llm=True, llm_parser=FakeLLM())
        self.agent.parser = parser
        reply = self.agent.handle_text("我今天想跑二十五分钟")
        self.assertIn("慢跑", reply)
        self.assertEqual(self.manager.workflow.current_task().duration_seconds, 1500)

    def test_english_input_creates_english_reply(self):
        reply = self.agent.handle_text("Create a 30 minute jogging workout")
        self.assertIn("Created", reply)
        self.assertIn("Jogging Workout", reply)
        self.assertEqual(self.manager.workflow.language, "en")

    def test_llm_failure_falls_back_to_rules(self):
        class BrokenLLM:
            def parse(self, text, context=None):
                raise RuntimeError("api unavailable")

        parser = IntentParser(use_llm=True, llm_parser=BrokenLLM())
        intent = parser.parse("正在做什么")
        self.assertEqual(intent.name, "QUERY_CURRENT_STATE")

    def test_temporal_scheduler_completion(self):
        from backend.planner import WorkflowPlanner

        workflow = WorkflowPlanner().build_workflow(
            domain="fitness",
            title="Fast Test",
            tasks=[
                {"name": "Quick Task", "duration_seconds": 1},
                {"name": "Next Task", "duration_seconds": 1},
            ],
        )
        workflow.language = "zh"
        self.manager.create_workflow(workflow)
        self.manager.set_speed(120)
        self.manager.start_workflow()
        future = datetime.now(timezone.utc) + timedelta(seconds=2)
        self.manager.tick(future)
        self.assertEqual(self.manager.workflow.tasks[0].status, "completed")
        self.assertEqual(self.manager.workflow.tasks[1].status, "running")
        self.assertIn("已完成", self.manager.db.get_messages(10)[-1]["text"])


if __name__ == "__main__":
    unittest.main()
