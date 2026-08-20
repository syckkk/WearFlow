const $ = (id) => document.getElementById(id);

const appState = {
  lastMessageId: 0,
  messagesInitialized: false,
  lastSpokenId: 0,
  ttsEnabled: true,
  recognition: null,
  listening: false,
  voiceMode: false,
  ttsSpeaking: false,
  currentSpeed: 1,
};

function formatTime(seconds) {
  const total = Math.max(0, Math.round(seconds || 0));
  const m = String(Math.floor(total / 60)).padStart(2, "0");
  const s = String(total % 60).padStart(2, "0");
  return `${m}:${s}`;
}

function formatEventTime(iso) {
  const date = new Date(iso);
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}

function taskStatusIcon(status) {
  return {
    completed: "✓",
    running: "▶",
    paused: "⏸",
    skipped: "⊘",
    pending: "○",
  }[status] || "○";
}

function renderTasks(workflow, currentTask, nextTask, remaining) {
  const list = $("taskList");
  if (!workflow) {
    list.innerHTML = '<div class="task-row"><span class="task-icon">○</span><span>先选择场景，或直接告诉我你的目标</span></div>';
    return;
  }
  list.innerHTML = workflow.tasks.map((task) => {
    const isCurrent = currentTask && task.id === currentTask.id;
    const seconds = task.status === "running" || task.status === "paused" ? remaining : task.duration_seconds;
    const time = isCurrent ? formatTime(remaining) : formatTime(task.duration_seconds);
    const cls = isCurrent ? "active" : task.status;
    return `
      <div class="task-row ${cls}">
        <span class="task-icon">${taskStatusIcon(task.status)}</span>
        <span class="task-name">${task.display_name || task.name}</span>
        <span class="task-time">${time}</span>
      </div>`;
  }).join("");
}

function renderState(data) {
  const workflow = data.current_workflow;
  const currentTask = data.current_task;
  const remaining = data.remaining_seconds || 0;

  $("workflowTitle").textContent = workflow ? workflow.title : "没有活跃 Workflow";
  $("workflowStatus").textContent = workflow ? workflow.status : "idle";
  $("workflowStatus").className = `status-badge ${workflow ? workflow.status : "idle"}`;
  $("speedLabel").textContent = workflow ? `${workflow.speed}x` : `${appState.currentSpeed}x`;
  $("currentName").textContent = currentTask ? (currentTask.display_name || currentTask.name) : "--";
  $("remaining").textContent = formatTime(remaining);
  $("nextTask").textContent = data.next_task ? `Next: ${data.next_task.display_name || data.next_task.name}` : "";

  renderTasks(workflow, currentTask, data.next_task, remaining);
  renderMessages(data.messages || []);
  renderEvents(data.events || []);
  updateControls(workflow);
  setBackendStatus(true);
}

function setBackendStatus(online) {
  const el = $("backendStatus");
  if (!el) return;
  el.textContent = online ? "online" : "offline";
  el.className = `backend-status ${online ? "online" : "offline"}`;
}

function renderMessages(messages) {
  const container = $("messages");
  const last = messages.length ? messages[messages.length - 1] : null;
  if (!appState.messagesInitialized && last) {
    appState.lastMessageId = last.id;
    appState.messagesInitialized = true;
  } else if (last && last.id > appState.lastMessageId) {
    const previousId = appState.lastMessageId;
    container.innerHTML = messages.map((msg) => `
      <div class="message ${msg.role} ${msg.kind === "reminder" ? "reminder" : ""}">${escapeHtml(msg.text)}</div>
    `).join("");
    appState.lastMessageId = last.id;
    const newAgent = messages.filter((msg) => msg.id > previousId && msg.role === "agent");
    const latestAgent = newAgent.length ? newAgent[newAgent.length - 1] : null;
    if (latestAgent) speakAgentMessage(latestAgent);
  }
  container.innerHTML = messages.map((msg) => `
    <div class="message ${msg.role} ${msg.kind === "reminder" ? "reminder" : ""}">${escapeHtml(msg.text)}</div>
  `).join("");
  container.scrollTop = container.scrollHeight;
}

function renderEvents(events) {
  const container = $("eventLog");
  const sorted = [...events].reverse();
  container.innerHTML = sorted.map((event) => `
    <div class="event-row">
      <span class="event-time">${formatEventTime(event.created_at)}</span>
      <span class="event-type ${event.type}">${event.type}</span>
      <span class="event-message">${escapeHtml(event.message || "")}</span>
    </div>
  `).join("");
  $("eventCount").textContent = `${events.length} events`;
}

function updateControls(workflow) {
  const status = workflow ? workflow.status : "idle";
  $("startBtn").disabled = !workflow || status === "running";
  $("pauseResumeBtn").textContent = status === "paused" ? "继续" : "暂停";
  $("pauseResumeBtn").disabled = !workflow || !["running", "paused"].includes(status);
  $("skipBtn").disabled = !workflow || !["running", "paused", "draft"].includes(status);
  $("completeBtn").disabled = !workflow || !["running", "paused", "draft"].includes(status);
  $("cancelBtn").disabled = !workflow;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[ch]);
}

async function fetchState() {
  try {
    const res = await fetch("/api/state");
    const data = await res.json();
    renderState(data);
  } catch (err) {
    setBackendStatus(false);
    console.error("Failed to fetch state", err);
  }
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return res.json();
}

async function sendChat(text) {
  if (!text) return;
  try {
    const data = await postJson("/api/chat", { text });
    renderState(data);
    $("chatInput").value = "";
  } catch (err) {
    setBackendStatus(false);
    const hint = $("voiceHint");
    hint.textContent = "连接失败，请确认后端服务正在运行";
    hint.classList.remove("hidden");
    console.error("Chat request failed", err);
  }
}

async function scenario(domain) {
  const data = await postJson(`/api/scenario/${domain}`);
  renderState(data);
}

async function control(action) {
  const data = await postJson(`/api/control/${action}`);
  renderState(data);
}

async function setSpeed(speed) {
  appState.currentSpeed = speed;
  const data = await postJson("/api/speed", { speed });
  renderState(data);
  document.querySelectorAll(".speed-btn").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.speed) === speed);
  });
}

function speak(text) {
  if (!appState.ttsEnabled || !("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "zh-CN";
  utterance.rate = 1;
  appState.ttsSpeaking = true;
  if (appState.voiceMode && appState.recognition) {
    try {
      appState.recognition.stop();
    } catch (err) {
      console.error("Recognition stop during TTS failed", err);
    }
  }
  utterance.onend = () => {
    appState.ttsSpeaking = false;
    if (appState.voiceMode && appState.recognition) {
      try {
        appState.recognition.start();
      } catch (err) {
        console.error("Recognition restart after TTS failed", err);
      }
    }
  };
  speechSynthesis.cancel();
  speechSynthesis.speak(utterance);
}

function speakAgentMessage(message) {
  if (!message || message.id === appState.lastSpokenId) return;
  try {
    if (localStorage.getItem(`wearflow_spoken_${message.id}`)) return;
    localStorage.setItem(`wearflow_spoken_${message.id}`, "1");
  } catch (err) {
    // localStorage can be unavailable in embedded browsers; fall back to in-page dedupe.
  }
  appState.lastSpokenId = message.id;
  speak(message.text);
}

function setupVoice() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    $("micBtn").disabled = true;
    $("micBtn").title = "当前浏览器不支持语音识别";
    const hint = $("voiceHint");
    hint.textContent = "当前浏览器不支持语音识别，请使用 Chrome/Edge，或使用文字输入";
    hint.classList.remove("hidden");
    return;
  }
  appState.recognition = new SR();
  appState.recognition.lang = "zh-CN";
  appState.recognition.interimResults = false;
  appState.recognition.continuous = true;
  appState.recognition.onresult = (event) => {
    const result = event.results[event.results.length - 1];
    if (!result.isFinal) return;
    const text = result[0].transcript;
    if (text && text.trim()) {
      sendChat(text);
    }
  };
  appState.recognition.onend = () => {
    appState.listening = false;
    if (appState.voiceMode && !appState.ttsSpeaking) {
      setTimeout(() => {
        if (appState.voiceMode && !appState.ttsSpeaking && appState.recognition) {
          try {
            appState.recognition.start();
          } catch (err) {
            console.error("Recognition restart failed", err);
          }
        }
      }, 250);
    } else {
      $("micBtn").classList.remove("active");
      $("voiceHint").classList.add("hidden");
    }
  };
  appState.recognition.onerror = (event) => {
    const hint = $("voiceHint");
    if (event.error === "not-allowed" || event.error === "service-not-allowed") {
      appState.voiceMode = false;
      appState.listening = false;
      $("micBtn").classList.remove("active");
      hint.textContent = "麦克风权限被拒绝，请在浏览器设置中允许麦克风";
      hint.classList.remove("hidden");
    } else {
      hint.textContent = `语音识别错误：${event.error}`;
      hint.classList.remove("hidden");
    }
  };
}

function bindEvents() {
  $("chatForm").addEventListener("submit", (event) => {
    event.preventDefault();
    sendChat($("chatInput").value);
  });
  document.querySelectorAll(".quick-btn").forEach((btn) => {
    btn.addEventListener("click", () => sendChat(btn.dataset.prompt));
  });
  $("fitnessBtn").addEventListener("click", () => {
    document.querySelectorAll(".scenario-btn").forEach((b) => b.classList.toggle("active", b === $("fitnessBtn")));
    scenario("fitness");
  });
  $("cookingBtn").addEventListener("click", () => {
    document.querySelectorAll(".scenario-btn").forEach((b) => b.classList.toggle("active", b === $("cookingBtn")));
    scenario("cooking");
  });
  $("startBtn").addEventListener("click", () => control("start"));
  $("pauseResumeBtn").addEventListener("click", () => {
    const paused = $("workflowStatus").textContent === "paused";
    control(paused ? "resume" : "pause");
  });
  $("skipBtn").addEventListener("click", () => control("skip"));
  $("completeBtn").addEventListener("click", () => control("complete"));
  $("cancelBtn").addEventListener("click", () => control("cancel"));
  $("extendBtn").addEventListener("click", () => sendChat("再给我5分钟"));
  $("shortenBtn").addEventListener("click", () => sendChat("缩短2分钟"));
  document.querySelectorAll(".speed-btn").forEach((btn) => {
    btn.addEventListener("click", () => setSpeed(Number(btn.dataset.speed)));
  });
  $("ttsBtn").addEventListener("click", () => {
    appState.ttsEnabled = !appState.ttsEnabled;
    $("ttsBtn").classList.toggle("active", appState.ttsEnabled);
  });
  $("micBtn").addEventListener("click", () => {
    if (!appState.recognition) return;
    if (appState.voiceMode) {
      appState.voiceMode = false;
      appState.listening = false;
      appState.recognition.stop();
      $("micBtn").classList.remove("active");
      $("voiceHint").classList.add("hidden");
    } else {
      appState.voiceMode = true;
      appState.ttsEnabled = true;
      $("ttsBtn").classList.add("active");
      try {
        appState.recognition.start();
      } catch (err) {
        appState.voiceMode = false;
        $("micBtn").classList.remove("active");
        $("voiceHint").textContent = "语音识别启动失败，请检查麦克风权限";
        $("voiceHint").classList.remove("hidden");
        console.error("Recognition start failed", err);
      }
      appState.listening = true;
      $("micBtn").classList.add("active");
      $("voiceHint").textContent = "🎧 语音对话已开启，请直接说出目标";
      $("voiceHint").classList.remove("hidden");
    }
  });
}

setupVoice();
bindEvents();
fetchState();
setInterval(fetchState, 600);
