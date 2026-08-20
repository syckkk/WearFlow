# WearFlow 架构说明

## 分层设计

```text
Frontend (Browser)
   |
FastAPI
   |
   +-- Workflow Agent (Facade)
   |       |
   |       +-- Intent Parser      NL -> Intent
   |       +-- Workflow Planner   场景模板
   |       +-- State Manager      确定性状态机
   |       +-- Temporal Scheduler 时间事件循环
   |
   +-- SQLite (Workflows / Events / Messages)
```

## Agent Core

`WorkflowAgent` 是唯一面向交互的入口。它负责：

1. 接收自然语言
2. 调用 `IntentParser` 得到结构化 Intent
3. 调用 `StateManager` 执行状态变更
4. 生成回复并写入 Message / Event Log

Intent 只表达“用户想要什么”，不会直接修改 Workflow。

## Workflow State Machine

Workflow 状态：

```text
DRAFT -> RUNNING <-> PAUSED -> COMPLETED
                 \-> CANCELLED
```

Task 状态：

```text
PENDING -> RUNNING <-> PAUSED -> COMPLETED
                 \-> SKIPPED
```

所有状态迁移都定义在 `StateManager` 中，可测试、可审计。

## Temporal Scheduler

每个 Task 保存：

- `duration_seconds`
- `started_at`
- `remaining_seconds`
- `speed`

运行中的任务每次 tick 计算：

```text
remaining = remaining_seconds - (now - started_at) * speed
```

当 `remaining <= 0`：

```text
timer_triggered
task_completed
task_started (下一任务)
reminder_sent
agent_message (主动提醒)
```

暂停时先把剩余时间快照到 `remaining_seconds`，恢复时重新设置 `started_at`，所以暂停不会丢失时间。

## Intent 支持

- CREATE_WORKFLOW
- START_WORKFLOW
- PAUSE_WORKFLOW
- RESUME_WORKFLOW
- COMPLETE_CURRENT_TASK
- SKIP_CURRENT_TASK
- EXTEND_CURRENT_TASK
- SHORTEN_CURRENT_TASK
- MODIFY_TASK
- NEXT_TASK
- QUERY_CURRENT_STATE
- QUERY_NEXT_TASK
- CANCEL_WORKFLOW

默认规则解析器支持中英文。启用 `WEARFLOW_USE_LLM=true` 后，规则识别不了的表达会交给 LLM 解析为结构化 Intent；LLM 失败时自动回退到规则解析，核心状态机无需改动。

## 扩展第三个场景

只需在 `backend/planner.py` 中增加一个 `build_xxx_workflow()` 方法并返回统一 `Workflow` 结构。Agent Core、Scheduler、State Manager、Event Log 都不需要改。

## 数据模型

```json
{
  "workflow_id": "wf_001",
  "title": "Today's Workout",
  "domain": "fitness",
  "status": "running",
  "tasks": [
    {
      "id": "task_001",
      "name": "Upper Body",
      "duration_seconds": 1800,
      "status": "running"
    }
  ]
}
```

## 面试叙事

传统 Todo 等用户查看，普通 Chatbot 等用户提问；WearFlow 把目标转化为 Workflow，自主维护状态、感知时间、主动提醒，并在用户反馈下动态调整，直到任务完成。
