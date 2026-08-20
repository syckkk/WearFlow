"""Rule-based natural language intent parser.

An optional LLM parser can be plugged in later behind the same interface.
The rule parser keeps the MVP self-contained and deterministic, while the
agent still owns every workflow mutation.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Intent:
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.8
    raw_text: str = ""


_CN_NUMBERS = {
    "零": 0,
    "一": 1,
    "两": 2,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}

_WORKOUT_KEYWORDS = [
    ("慢跑", "Jogging"),
    ("跑步", "Jogging"),
    ("jog", "Jogging"),
    ("run", "Jogging"),
    ("上肢", "Upper Body"),
    ("upper", "Upper Body"),
    ("下肢", "Lower Body"),
    ("lower", "Lower Body"),
    ("拉伸", "Stretching"),
    ("stretch", "Stretching"),
    ("上次训练", "Previous Workout"),
    ("上次的", "Previous Workout"),
    ("力量", "Strength Training"),
    ("strength", "Strength Training"),
    ("有氧", "Cardio"),
    ("cardio", "Cardio"),
    ("核心", "Core Training"),
    ("core", "Core Training"),
    ("体能", "Conditioning"),
    ("conditioning", "Conditioning"),
    ("瑜伽", "Yoga"),
    ("yoga", "Yoga"),
    ("冥想", "Meditation"),
    ("meditation", "Meditation"),
    ("训练", "Training"),
    ("training", "Training"),
    ("锻炼", "Workout"),
    ("workout", "Workout"),
]

_DEFAULT_WORKOUT_MINUTES = {
    "Jogging": 30.0,
    "Upper Body": 20.0,
    "Lower Body": 20.0,
    "Stretching": 10.0,
    "Previous Workout": 10.0,
}


def _to_number(value: str) -> float:
    value = value.strip()
    if value in _CN_NUMBERS:
        return float(_CN_NUMBERS[value])
    try:
        return float(value)
    except ValueError:
        return 0.0


def _extract_time(text: str) -> Optional[float]:
    """Return the first explicit duration in seconds."""
    pattern = re.compile(
        r"(?P<num>[\d.]+|一|两|二|三|四|五|六|七|八|九|十|半)"
        r"\s*(?P<unit>小时|分钟|分|秒|min(?:ute)?s?|hour(?:s)?|h|s)",
        re.IGNORECASE,
    )
    match = pattern.search(text)
    if not match:
        return None
    number = 0.5 if match.group("num") == "半" else _to_number(match.group("num"))
    unit = match.group("unit").lower()
    if unit in ("小时", "hour", "hours", "h"):
        return number * 3600
    if unit in ("分钟", "分", "min", "mins", "minute", "minutes"):
        return number * 60
    return number


def _extract_minutes(text: str) -> list[float]:
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*(?:分钟|分|min(?:ute)?s?)", text, re.IGNORECASE)
    return [float(value) for value in matches]


def _fitness_durations(text: str) -> list[float]:
    durations = _extract_minutes(text)
    if durations:
        return durations
    phrases = ["上肢", "upper", "下肢", "lower", "拉伸", "stretch"]
    found: list[tuple[int, float]] = []
    for phrase in phrases:
        position = text.lower().find(phrase)
        if position < 0:
            continue
        window = text[max(0, position - 10) : position + 12]
        duration = _extract_time(window)
        if duration:
            found.append((position, duration / 60))
    found.sort(key=lambda item: item[0])
    return [value for _, value in found]


def _parse_fitness_sequence(text: str, lower: str) -> tuple[list[str], list[float]]:
    """Parse ordered workout phrases and their nearest durations."""
    segments = re.split(
        r"[，,、。;；]+|\s*(?:然后|接着|最后|之后|随后|接下来)\s*",
        text,
    )
    names: list[str] = []
    durations: list[float] = []
    for segment in segments:
        if not segment.strip():
            continue
        seg_lower = segment.lower()
        hits: list[tuple[int, str]] = []
        for keyword, name in _WORKOUT_KEYWORDS:
            position = seg_lower.find(keyword)
            if position >= 0:
                hits.append((position, name))
        hits.sort(key=lambda item: item[0])
        unique: list[tuple[int, str]] = []
        for position, name in hits:
            if unique and unique[-1][0] == name:
                continue
            unique.append((position, name))
        if not unique:
            continue
        position, name = unique[0]
        duration = _extract_time(segment)
        if duration is None:
            duration = _extract_time(text[max(0, position - 16) : position + 16])
        names.append(name)
        durations.append((duration / 60) if duration else _DEFAULT_WORKOUT_MINUTES[name])

    if not names:
        durations = _fitness_durations(text)
        if not durations:
            return [], []
        mentioned: list[str] = []
        for keyword, name in _WORKOUT_KEYWORDS:
            if keyword in lower and name not in mentioned:
                mentioned.append(name)
        names = mentioned or ["Training"]
    return names, durations


class IntentParser:
    def __init__(
        self,
        use_llm: Optional[bool] = None,
        llm_parser: Optional[Any] = None,
    ) -> None:
        self.llm_parser = llm_parser
        if self.llm_parser is None and use_llm is not False:
            enabled = os.getenv("WEARFLOW_USE_LLM", "false").lower() in ("1", "true", "yes", "on")
            if enabled and os.getenv("OPENAI_API_KEY"):
                try:
                    from backend.llm_intent import LLMIntentParser

                    self.llm_parser = LLMIntentParser()
                except Exception:
                    self.llm_parser = None

    def parse(
        self,
        text: str,
        context: Optional[dict[str, Any]] = None,
    ) -> Intent:
        intent = self._parse_rules(text)
        if intent.name != "UNKNOWN":
            return intent
        if self.llm_parser:
            try:
                llm_intent = self.llm_parser.parse(text, context=context)
                if llm_intent.name != "UNKNOWN":
                    return llm_intent
            except Exception:
                pass
        return intent

    def _parse_rules(self, text: str) -> Intent:
        raw = text.strip()
        lower = raw.lower()

        append = self._parse_append(raw, lower)
        if append:
            return append

        create = self._parse_create(raw, lower)
        if create:
            return create

        if any(word in lower for word in [
            "下一步",
            "下一步是什么",
            "下一步要做什么",
            "下一步干什么",
            "接下来",
            "接下来干什么",
            "接下来要做什么",
            "接下来干嘛",
            "下面做什么",
            "后面做什么",
            "之后做什么",
            "然后做什么",
            "然后",
            "然后呢",
            "下个任务",
            "what's next",
            "whats next",
            "next step",
        ]):
            return Intent("QUERY_NEXT_TASK", raw_text=raw)

        if any(word in lower for word in [
            "正在做什么",
            "现在在做什么",
            "在做什么",
            "在干嘛",
            "现在干嘛",
            "现在干什么",
            "进行到哪",
            "到哪了",
            "做到哪",
            "完成到哪",
            "还剩",
            "还有多久",
            "剩余时间",
            "当前状态",
            "完成了吗",
            "remaining",
        ]):
            return Intent("QUERY_CURRENT_STATE", raw_text=raw)

        if ("改" in raw or "调" in raw or "change" in lower or "modify" in lower) and (
            _extract_time(raw) is not None
        ):
            return Intent(
                "MODIFY_TASK",
                params={
                    "seconds": _extract_time(raw) or 60,
                    "target": self._modify_target(raw),
                },
                raw_text=raw,
            )

        if any(word in lower for word in ["延长", "再给我", "再加", "增加", "多给", "多来", "extend", "extra"]) and _extract_time(raw):
            return Intent(
                "EXTEND_CURRENT_TASK",
                params={"seconds": _extract_time(raw) or 300},
                raw_text=raw,
            )

        if any(word in lower for word in ["缩短", "减少", "少", "减", "shorten"]) and _extract_time(raw):
            return Intent(
                "SHORTEN_CURRENT_TASK",
                params={"seconds": _extract_time(raw) or 120},
                raw_text=raw,
            )

        if any(word in lower for word in ["跳过", "跳过这个", "跳过当前", "不做这个", "skip"]):
            return Intent("SKIP_CURRENT_TASK", raw_text=raw)

        if any(word in lower for word in ["切好", "打好了", "做好了", "完成了", "已经", "搞定", "done", "finished", "complete"]):
            return Intent("COMPLETE_CURRENT_TASK", raw_text=raw)

        if any(word in lower for word in ["开始下一步", "进入下一步", "下一个任务", "start next", "next task"]):
            return Intent("NEXT_TASK", raw_text=raw)

        if any(word in lower for word in ["取消", "不做了", "结束计划", "结束这个", "cancel"]):
            return Intent("CANCEL_WORKFLOW", raw_text=raw)

        if any(word in lower for word in ["暂停", "先停", "pause"]):
            return Intent("PAUSE_WORKFLOW", raw_text=raw)

        if any(word in lower for word in ["继续", "恢复", "resume", "continue"]):
            return Intent("RESUME_WORKFLOW", raw_text=raw)

        if any(word in lower for word in ["开始", "start", "go"]):
            return Intent("START_WORKFLOW", raw_text=raw)

        return Intent("UNKNOWN", confidence=0.2, raw_text=raw)

    def _parse_append(self, raw: str, lower: str) -> Optional[Intent]:
        append_markers = [
            "加入",
            "添加",
            "追加",
            "补充",
            "加上",
            "再安排",
            "加一个",
            "增加一个",
            "再加一个",
            "新增",
        ]
        if not any(marker in lower for marker in append_markers):
            return None

        is_running = any(word in lower for word in ["慢跑", "跑步", "jog", "run"])
        is_workout = any(word in lower for word in ["训练", "锻炼", "上肢", "下肢", "拉伸", "workout"]) or is_running
        is_cooking = any(word in lower for word in ["番茄炒蛋", "菜谱", "recipe", "烹饪", "做菜", "步骤"])
        names: list[str] = []
        durations: list[float] = []
        activity = ""
        domain = "fitness"

        if is_workout:
            names, durations = _parse_fitness_sequence(raw, lower)
            activity = "running" if is_running else ""
        elif is_cooking:
            domain = "cooking"
            for keyword, name in [
                ("切番茄", "切番茄"),
                ("打鸡蛋", "打鸡蛋"),
                ("炒鸡蛋", "炒鸡蛋"),
                ("炒番茄", "炒番茄"),
                ("混合翻炒", "混合翻炒"),
            ]:
                if keyword in lower and name not in names:
                    names.append(name)

        if durations or names:
            if not durations:
                durations = [10.0 if domain == "fitness" else 5.0] * len(names)
            insert_index, insert_mode = self._parse_insert_position(raw, lower)
            return Intent(
                "APPEND_TASKS",
                params={
                    "domain": domain,
                    "durations": durations,
                    "names": names,
                    "activity": activity,
                    "insert_index": insert_index,
                    "insert_mode": insert_mode,
                },
                raw_text=raw,
            )
        return Intent("APPEND_TASKS", params={"domain": "fitness", "durations": [], "names": []}, raw_text=raw)

    def _parse_insert_position(self, raw: str, lower: str) -> tuple[Optional[int], str]:
        match = re.search(r"第\s*([一二两三四五六七八九十\d]+)\s*(?:项|个|步|任务)", lower)
        if not match:
            return None, "after"
        value = match.group(1)
        index = int(value) if value.isdigit() else int(_to_number(value))
        mode = "before" if any(word in lower for word in ["之前", "前面", "前加入", "前面加入"]) else "after"
        return max(0, index - 1), mode

    def _parse_create(self, raw: str, lower: str) -> Optional[Intent]:
        dishes = ["番茄炒蛋", "番茄", "炒蛋", "菜谱", "recipe"]
        dish_present = any(dish in lower for dish in dishes)
        create_markers = ["开始做", "做", "安排", "帮我", "菜谱", "recipe", "cook"]
        completion_words = ["切好", "完成", "做好", "好了", "已经", "搞定"]
        if dish_present and not any(word in lower for word in completion_words) and (
            any(marker in lower for marker in create_markers) or raw.strip() in dishes
        ):
            return Intent(
                "CREATE_WORKFLOW",
                params={"domain": "cooking", "dish": "番茄炒蛋"},
                raw_text=raw,
            )

        is_running = any(word in lower for word in ["慢跑", "跑步", "jog", "run"])
        is_workout = any(word in lower for word in ["训练", "锻炼", "上肢", "下肢", "拉伸", "workout"]) or is_running
        explicit_create = any(word in lower for word in ["安排", "今天", "帮我", "计划", "开始", "要"])
        names, durations = _parse_fitness_sequence(raw, lower)
        if is_workout and (explicit_create or durations or names):
            activity = "running" if is_running else ""
            return Intent(
                "CREATE_WORKFLOW",
                params={
                    "domain": "fitness",
                    "durations": durations,
                    "names": names,
                    "activity": activity,
                    "auto_start": bool(is_running and durations),
                },
                raw_text=raw,
            )

        if "开始做" in lower or "做" in lower and "番茄" in lower:
            return Intent(
                "CREATE_WORKFLOW",
                params={"domain": "cooking", "dish": "番茄炒蛋"},
                raw_text=raw,
            )
        return None

    def _modify_target(self, raw: str) -> str:
        match = re.search(r"把(.{0,12}?)(?:改成|改为|改到)", raw)
        if match:
            return match.group(1).strip()
        for keyword in ["拉伸", "stretch", "上肢", "upper", "下肢", "lower", "切", "炒", "打", "混合", "最后", "第一", "第二", "第三"]:
            if keyword in raw:
                return keyword
        return ""
