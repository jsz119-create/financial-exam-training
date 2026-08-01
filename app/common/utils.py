# -*- coding: utf-8 -*-
"""通用工具：时间、ID、校验摘要、设备标识、答案规范化。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, datetime, timedelta


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return date.today().isoformat()


def parse_date(s: str) -> date:
    return datetime.strptime(s.strip()[:10], "%Y-%m-%d").date()


def add_days(date_str: str, days: int) -> str:
    return (parse_date(date_str) + timedelta(days=days)).isoformat()


def days_between(start: str, end: str) -> int:
    """end - start 的天数差。"""
    return (parse_date(end) - parse_date(start)).days


def new_id() -> str:
    return uuid.uuid4().hex


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def payload_checksum(payload: dict) -> str:
    """对导出包核心 JSON 内容计算稳定摘要。"""
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return sha256_text(raw)


def device_id() -> str:
    """本机设备标识（node + MAC），用于一机一人标记。"""
    return f"{uuid.getnode():012x}"


_JUDGE_TRUE = {"对", "正确", "true", "t", "√", "是", "1", "a"}
_JUDGE_FALSE = {"错", "错误", "false", "f", "×", "x", "否", "0", "b"}


def normalize_answer(question_type: str, raw: str) -> str:
    """规范化答案：单选单字母；多选字母升序去重；判断统一为 True/False。"""
    if raw is None:
        return ""
    text = str(raw).strip()
    if question_type == "judge":
        low = text.lower()
        if low in _JUDGE_TRUE:
            return "True"
        if low in _JUDGE_FALSE:
            return "False"
        return ""
    letters = re.findall(r"[A-Fa-f]", text)
    letters = sorted({c.upper() for c in letters})
    return "".join(letters)


def answers_equal(question_type: str, raw_user: str, correct_norm: str) -> bool:
    return normalize_answer(question_type, raw_user) == (correct_norm or "")


def fmt_seconds(seconds: int | None) -> str:
    if seconds is None:
        return "-"
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
