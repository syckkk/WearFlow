# WearFlow

**WearFlow: A General-Purpose Hands-Free AI Workflow Agent for Wearable Devices**

**WearFlow：面向可穿戴设备的通用免手操作 AI Workflow Agent。**

一句话：把用户的一句话目标转化为可执行的时间感知 Workflow，并通过可穿戴设备持续陪伴用户完成任务。

WearFlow 不是健身助手，也不是做饭助手。Fitness 和 Cooking 只是两个验证场景；Agent Core 是通用的：

```text
Goal Understanding -> Workflow Planning -> Temporal Awareness
        -> Workflow State -> Proactive Reminder -> Dynamic Adjustment
```

## 核心能力

- Natural Language -> Intent -> Workflow
- 一句话多任务：`先慢跑30分钟，再做上肢训练10分钟，最后拉伸10分钟`
- 中英文自动跟随：中文输入回复中文任务名，英文输入回复英文任务名
- 确定性 Workflow State Machine（PENDING / RUNNING / PAUSED / COMPLETED / SKIPPED）
- Temporal Task Scheduler：基于当前时间、任务剩余时间、速度因子动态计算下一次事件
- Proactive Reminder：计时到期后 Agent 主动提醒下一步
- Dynamic Modification：延长 / 缩短 / 跳过 / 修改 / 暂停 / 继续
- Append：在现有计划中“加入 / 追加”新任务，原 Workflow 保持不变
- 统一 Agent Core + 场景模板，新增第三个生活场景只需补充模板
- SQLite 持久化 + Agent Event Log
- Browser 语音输入 / TTS 播报，文本输入作为稳定 fallback
- 连续语音对话模式：开启后可直接说“我要慢跑30分钟”，Agent 识别、创建并开始执行

## 快速启动

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m backend.main
```

打开浏览器访问：

```text
http://127.0.0.1:8000
```

默认端口是 `8000`，可通过 `.env` 中的 `WEARFLOW_PORT` 修改。

## 可选：启用 LLM 增强理解

默认使用零依赖规则解析器，不需要 API Key。若要处理更复杂的中文口语，可以启用 LLM fallback：

```env
WEARFLOW_USE_LLM=true
OPENAI_API_KEY=your_key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4.1-mini
```

启用后，常见指令仍走规则快路径；规则识别不了的表达会交给 LLM 解析成结构化 Intent，Workflow 状态机仍由确定性代码控制。LLM 调用失败时会自动回退到规则解析。

## 2 分钟 Demo

完整脚本见 [docs/DEMO_SCRIPTS.md](docs/DEMO_SCRIPTS.md)。

### Demo 1：Fitness

1. 选择 `Fitness`，把速度调到 `60x`。
2. 发送：`帮我安排30分钟上肢、20分钟下肢、10分钟拉伸`
3. 点击 `开始`。
4. 约 30 秒后，Agent 主动提醒：`上肢训练完成，接下来进行20分钟下肢训练。`
5. 发送：`再给我5分钟`，观察当前任务剩余时间增加。

### Demo 2：Cooking

1. 选择 `Cooking`，发送：`开始做番茄炒蛋`
2. 点击 `开始`。
3. 发送：`我已经切好番茄了`
4. 发送：`下一步是什么`
5. 在 `60x` 下观察 2 分钟炒鸡蛋任务秒级倒计时，计时结束后 Agent 主动提醒下一步。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 项目结构

```text
backend/
  main.py             FastAPI 入口
  agent.py            Agent Facade，Intent -> State Manager
  intent_parser.py    NL -> Intent（规则解析，可替换为 LLM）
  planner.py          场景模板（Fitness / Cooking）
  state_manager.py    确定性 Workflow State Machine
  scheduler.py        Temporal Scheduler
  models.py           统一 Workflow / Task 数据结构
  database.py         SQLite 持久化
frontend/
  index.html          单页 UI
  styles.css
  app.js              Polling / Voice / TTS / Event Log
tests/
  test_workflow_agent.py
```

架构说明见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 设计原则

- LLM 负责理解和决策，确定性 State Manager 负责状态与时间可靠性。
- Scheduler 不是 `setTimeout` 堆计时器，而是统一循环持续计算 `remaining = remaining_seconds - elapsed * speed`。
- 场景知识只存在于模板层，Workflow 状态、调度、提醒全部是领域无关的。
- MVP 不引入 Multi-Agent、MCP、RAG、Vector DB、硬件 SDK 或用户系统。
