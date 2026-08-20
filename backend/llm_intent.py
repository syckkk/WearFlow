"""Optional LLM-backed intent parser.

The LLM only converts natural language into a structured Intent. Workflow
state transitions remain fully deterministic in StateManager.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Optional

from backend.intent_parser import Intent


_SYSTEM_PROMPT = """You are the natural language parser for WearFlow, a hands-free AI workflow agent.
Return only a JSON object. Do not return markdown or prose.

Intent names:
CREATE_WORKFLOW, APPEND_TASKS, START_WORKFLOW, PAUSE_WORKFLOW, RESUME_WORKFLOW,
COMPLETE_CURRENT_TASK, SKIP_CURRENT_TASK, EXTEND_CURRENT_TASK, SHORTEN_CURRENT_TASK,
MODIFY_TASK, NEXT_TASK, QUERY_CURRENT_STATE, QUERY_NEXT_TASK, CANCEL_WORKFLOW, UNKNOWN.

JSON shape:
{"intent": "INTENT_NAME", "params": {...}, "confidence": 0.0-1.0}

Params by intent:
- CREATE_WORKFLOW / APPEND_TASKS: {"domain": "fitness"|"cooking", "names": ["Jogging", "Upper Body"], "durations_minutes": [30, 10], "auto_start": true}
- EXTEND_CURRENT_TASK / SHORTEN_CURRENT_TASK: {"seconds": 300}
- MODIFY_TASK: {"target": "拉伸", "seconds": 900}
- Other intents: {}

Rules:
- Durations are in minutes in names/durations_minutes.
- "跑半小时" means Jogging for 30 minutes.
- "上肢训练10分钟" means Upper Body for 10 minutes.
- "先慢跑30分钟，再上肢10分钟，最后拉伸10分钟" is one CREATE_WORKFLOW with three tasks.
- "再加入20分钟慢跑" is APPEND_TASKS, not a new workflow.
- "然后" alone is QUERY_NEXT_TASK.
- "正在做什么" is QUERY_CURRENT_STATE.
- "再给我5分钟" is EXTEND_CURRENT_TASK with seconds 300.
- If context is provided, "它" or "这个" in MODIFY_TASK refers to the current task.
- If the request cannot be mapped, return UNKNOWN with empty params.
"""


class LLMIntentParser:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        base = (base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.endpoint = f"{base}/chat/completions"
        self.model = model or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"

    def parse(
        self,
        text: str,
        context: Optional[dict[str, Any]] = None,
    ) -> Intent:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ]
        if context:
            messages.append(
                {
                    "role": "user",
                    "content": f"Current workflow context:\n{json.dumps(context, ensure_ascii=False)}",
                }
            )

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))

        content = body["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        parsed = json.loads(content)

        name = str(parsed.get("intent") or parsed.get("name") or "UNKNOWN").upper()
        params = parsed.get("params") or parsed.get("parameters") or {}
        if not isinstance(params, dict):
            params = {}
        confidence = float(parsed.get("confidence", 0.9))
        return Intent(name=name, params=params, confidence=confidence, raw_text=text)
