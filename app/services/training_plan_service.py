# -*- coding: utf-8 -*-
"""训练配置服务（PRD 5.2 / 11.3）：

汇总端维护 training_plan.json：训练开始日、考试日、各阶段模拟配置。
员工端只读，员工本人不能修改模拟限时。
未设置限时时员工端必须提示，不得套用固定默认值。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.common.constants import SUGGESTED_SECONDS_PER_TYPE, TRAINING_PLAN_FILE
from app.common.errors import ConfigError
from app.common.utils import new_id, now_str

PHASES = ("pre", "formal", "sprint")

DEFAULT_PLAN = {
    "config_version": "1",
    "training_start_date": "",
    "exam_date": "",
    "phases": {
        p: {
            "question_scope": "full_bank",     # full_bank / custom_count
            "custom_question_count": None,
            "time_limit_minutes": None,         # 未设置 = None，员工端必须提示
            "auto_submit_when_timeout": 1,
        } for p in PHASES
    },
}


def load_plan(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"训练配置文件不存在：{p}")
    try:
        plan = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"训练配置文件损坏：{e}")
    merged = json.loads(json.dumps(DEFAULT_PLAN))
    merged.update({k: v for k, v in plan.items() if k != "phases"})
    for ph in PHASES:
        if ph in plan.get("phases", {}):
            merged["phases"][ph].update(plan["phases"][ph])
    return merged


def save_plan(path: str | Path, plan: dict) -> Path:
    p = Path(path)
    p.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def suggested_minutes(single_count: int, multi_count: int, judge_count: int) -> int:
    """建议时长计算器（PRD 11.3）：仅供参考，不自动覆盖管理员设置。"""
    seconds = (single_count * SUGGESTED_SECONDS_PER_TYPE["single"]
               + multi_count * SUGGESTED_SECONDS_PER_TYPE["multi"]
               + judge_count * SUGGESTED_SECONDS_PER_TYPE["judge"])
    return max(1, round(seconds / 60))


def apply_plan_to_db(db, plan: dict) -> None:
    """员工端导入 training_plan.json 后写入 simulation_config 表。"""
    for ph in PHASES:
        cfg = plan["phases"][ph]
        db.execute(
            """INSERT OR REPLACE INTO simulation_config
               (config_id, config_version, simulation_phase, question_scope,
                custom_question_count, time_limit_minutes, auto_submit_when_timeout,
                created_by, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (f"phase_{ph}", str(plan.get("config_version", "1")), ph,
             cfg["question_scope"], cfg.get("custom_question_count"),
             cfg.get("time_limit_minutes"), cfg.get("auto_submit_when_timeout", 1),
             cfg.get("created_by", ""), now_str()))
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('training_start_date', ?)",
               (plan.get("training_start_date", ""),))
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('exam_date', ?)",
               (plan.get("exam_date", ""),))
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('config_version', ?)",
               (str(plan.get("config_version", "1")),))


def plan_from_db(db) -> dict:
    """汇总端从 simulation_config 表生成 training_plan.json 内容。"""
    plan = json.loads(json.dumps(DEFAULT_PLAN))
    row = db.query_one("SELECT value FROM runtime_flag WHERE key='config_version'")
    if row:
        plan["config_version"] = row["value"]
    for key in ("training_start_date", "exam_date"):
        row = db.query_one("SELECT value FROM runtime_flag WHERE key=?", (key,))
        if row:
            plan[key] = row["value"]
    for ph in PHASES:
        cfg = db.query_one("SELECT * FROM simulation_config WHERE simulation_phase=?", (ph,))
        if cfg:
            plan["phases"][ph] = {
                "question_scope": cfg["question_scope"] or "full_bank",
                "custom_question_count": cfg["custom_question_count"],
                "time_limit_minutes": cfg["time_limit_minutes"],
                "auto_submit_when_timeout": cfg["auto_submit_when_timeout"] or 1,
            }
    return plan


def phase_config_from_db(db, phase: str) -> dict | None:
    return db.query_one("SELECT * FROM simulation_config WHERE simulation_phase=?", (phase,))


def save_phase_config(db, phase: str, scope: str, custom_count, minutes, created_by=""):
    """汇总端保存单个阶段的模拟配置。"""
    if phase not in PHASES:
        raise ConfigError(f"未知模拟阶段：{phase}")
    if minutes is not None and (not isinstance(minutes, int) or minutes <= 0):
        raise ConfigError("限时分钟数必须是正整数。")
    row = db.query_one("SELECT value FROM runtime_flag WHERE key='config_version'")
    version = str(int(row["value"]) + 1) if row and row["value"].isdigit() else "1"
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('config_version', ?)", (version,))
    db.execute(
        """INSERT OR REPLACE INTO simulation_config
           (config_id, config_version, simulation_phase, question_scope,
            custom_question_count, time_limit_minutes, auto_submit_when_timeout,
            created_by, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (f"phase_{phase}", version, phase, scope, custom_count, minutes, 1,
         created_by, now_str()))
    return version


def set_plan_dates(db, training_start_date: str, exam_date: str) -> None:
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('training_start_date', ?)",
               (training_start_date,))
    db.execute("INSERT OR REPLACE INTO runtime_flag (key, value) VALUES ('exam_date', ?)",
               (exam_date,))
