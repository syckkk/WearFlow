# Demo Scripts

## Demo 1：Fitness（约 2 分钟）

准备：打开 `http://127.0.0.1:8000`，速度切到 `60x`。

### Step 1：创建 Workflow

输入：

```text
帮我安排30分钟上肢、20分钟下肢、10分钟拉伸
```

预期：

```text
已创建 Today's Workout：
1. Upper Body 30分0秒
2. Lower Body 20分0秒
3. Stretching 10分0秒
确认后可以开始执行。
```

Event Log 出现 `workflow_created`。

### Step 2：开始执行

点击 `开始`。

预期：

- `Upper Body` 变为 `running`
- 倒计时从 `30:00` 开始
- Event Log 出现 `workflow_started`、`task_started`

### Step 3：等待主动提醒

在 `60x` 下等待约 30 秒。

预期：

- 倒计时归零
- Event Log 出现 `timer_triggered`、`task_completed`、`reminder_sent`
- Agent 消息：

```text
Upper Body 已完成，接下来进行Lower Body，预计 20分0秒。
```

### Step 4：动态修改

输入：

```text
再给我5分钟
```

预期：

```text
好的，已把当前任务 Lower Body 延长 5 分钟...
```

Event Log 出现 `task_modified`。

## Demo 2：Cooking（约 2 分钟）

准备：速度切到 `60x`，点击 `Cooking` 或输入 `开始做番茄炒蛋`。

### Step 1：创建并开始

输入：

```text
开始做番茄炒蛋
```

点击 `开始`。

预期：

```text
已创建 番茄炒蛋 Workflow：
1. 切番茄 5分0秒
2. 打鸡蛋 3分0秒
3. 炒鸡蛋 2分0秒
4. 炒番茄 3分0秒
5. 混合翻炒 1分0秒
```

### Step 2：完成当前步骤

输入：

```text
我已经切好番茄了
```

预期：

```text
好的，当前任务已完成。下一步：打鸡蛋...
```

Event Log 出现 `task_completed`、`task_started`。

### Step 3：查询下一步

输入：

```text
下一步是什么
```

预期：

```text
下一步是炒鸡蛋，预计 2分0秒。
```

### Step 4：等待主动提醒

让计时器走到 `炒鸡蛋` 结束。

预期：

```text
炒鸡蛋 已完成，接下来进行炒番茄...
```

## 面试讲解点

- Fitness 和 Cooking 使用同一个 Agent Core、同一个 State Machine。
- 主动提醒来自 Temporal Scheduler，不是前端 setTimeout。
- 动态修改直接更新 Task 剩余时间，不创建新任务。
- 事件日志可以完整展示 Agent 的决策与执行轨迹。
