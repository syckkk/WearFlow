"""Lightweight bilingual localization for user-facing agent output."""

from __future__ import annotations

import re


ZH = "zh"
EN = "en"


TASK_NAME_LOCAL = {
    "Jogging": {"zh": "慢跑", "en": "Jogging"},
    "Upper Body": {"zh": "上肢训练", "en": "Upper Body"},
    "Lower Body": {"zh": "下肢训练", "en": "Lower Body"},
    "Stretching": {"zh": "拉伸", "en": "Stretching"},
    "Previous Workout": {"zh": "上次训练", "en": "Previous Workout"},
    "Strength Training": {"zh": "力量训练", "en": "Strength Training"},
    "Cardio": {"zh": "有氧训练", "en": "Cardio"},
    "Core Training": {"zh": "核心训练", "en": "Core Training"},
    "Conditioning": {"zh": "体能训练", "en": "Conditioning"},
    "Yoga": {"zh": "瑜伽", "en": "Yoga"},
    "Meditation": {"zh": "冥想", "en": "Meditation"},
    "Training": {"zh": "训练", "en": "Training"},
    "Workout": {"zh": "锻炼", "en": "Workout"},
    "切番茄": {"zh": "切番茄", "en": "Cut tomatoes"},
    "打鸡蛋": {"zh": "打鸡蛋", "en": "Beat eggs"},
    "炒鸡蛋": {"zh": "炒鸡蛋", "en": "Stir-fry eggs"},
    "炒番茄": {"zh": "炒番茄", "en": "Stir-fry tomatoes"},
    "混合翻炒": {"zh": "混合翻炒", "en": "Mix and stir-fry"},
    "准备食材": {"zh": "准备食材", "en": "Prepare ingredients"},
    "切配": {"zh": "切配", "en": "Cut and prep"},
    "烹饪": {"zh": "烹饪", "en": "Cook"},
    "装盘": {"zh": "装盘", "en": "Plate"},
}


WORKFLOW_TITLE_LOCAL = {
    "Today's Workout": {"zh": "今日训练计划", "en": "Today's Workout"},
    "Jogging Workout": {"zh": "慢跑计划", "en": "Jogging Workout"},
    "New Workflow": {"zh": "新计划", "en": "New Workflow"},
    "番茄炒蛋 Workflow": {"zh": "番茄炒蛋计划", "en": "Tomato Scrambled Eggs Workflow"},
}


def detect_language(text: str) -> str:
    if re.search(r"[\u4e00-\u9fff]", text):
        return ZH
    return EN


def localize_task_name(name: str, language: str) -> str:
    localized = TASK_NAME_LOCAL.get(name, {}).get(language)
    if localized:
        return localized
    if language == ZH and name.startswith("Additional Task "):
        return f"附加任务 {name.rsplit(' ', 1)[-1]}"
    if language == ZH and name.startswith("Task "):
        return f"任务 {name.rsplit(' ', 1)[-1]}"
    return name


def localize_workflow_title(title: str, language: str) -> str:
    return WORKFLOW_TITLE_LOCAL.get(title, {}).get(language, title)


def localize_duration(seconds: float, language: str) -> str:
    total = int(round(seconds))
    minutes, secs = divmod(total, 60)
    if language == ZH:
        return f"{minutes}分{secs}秒" if minutes else f"{secs}秒"
    return f"{minutes}m {secs}s" if minutes else f"{secs}s"


def t(language: str, zh: str, en: str) -> str:
    return zh if language == ZH else en
