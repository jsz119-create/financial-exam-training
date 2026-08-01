# -*- coding: utf-8 -*-
"""SQLite 访问层：自动建表（PRD 7），员工端库与汇总端库分离。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

EMPLOYEE_SCHEMA = """
CREATE TABLE IF NOT EXISTS employee_profile (
    id TEXT PRIMARY KEY,
    employee_code TEXT,
    employee_name TEXT,
    company_name TEXT,
    device_id TEXT,
    training_start_date TEXT,
    exam_date TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS question_bank_version (
    bank_version TEXT PRIMARY KEY,
    bank_name TEXT,
    bank_source TEXT,
    total_questions INTEGER,
    single_count INTEGER,
    multi_count INTEGER,
    judge_count INTEGER,
    checksum TEXT,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS simulation_config (
    config_id TEXT PRIMARY KEY,
    config_version TEXT,
    simulation_phase TEXT,            -- pre / formal / sprint
    question_scope TEXT,              -- full_bank / custom_count
    custom_question_count INTEGER,
    time_limit_minutes INTEGER,
    auto_submit_when_timeout INTEGER DEFAULT 1,
    created_by TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS question (
    question_id TEXT PRIMARY KEY,
    bank_version TEXT,
    source_row_no INTEGER,
    question_type TEXT,               -- single / multi / judge
    prompt_mode TEXT,                 -- keyword / full_stem
    keyword TEXT,
    stem TEXT,
    option_a TEXT, option_b TEXT, option_c TEXT,
    option_d TEXT, option_e TEXT, option_f TEXT,
    correct_answer_raw TEXT,
    correct_answer_norm TEXT,
    option_count_expected INTEGER,
    note_text TEXT,
    mnemonic TEXT,
    category TEXT,
    knowledge_point TEXT,
    difficulty TEXT,
    tags TEXT,
    source_sheet TEXT,
    is_active INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_question_bank ON question(bank_version, is_active);

CREATE TABLE IF NOT EXISTS question_state (
    id TEXT PRIMARY KEY,
    employee_code TEXT,
    question_id TEXT,
    total_attempts INTEGER DEFAULT 0,
    total_correct INTEGER DEFAULT 0,
    total_wrong INTEGER DEFAULT 0,
    current_streak INTEGER DEFAULT 0,
    same_day_reinforce_streak INTEGER DEFAULT 0,
    mastery_level INTEGER DEFAULT 0,
    last_result TEXT,
    last_answer_raw TEXT,
    last_attempt_at TEXT,
    next_review_date TEXT,
    next_review_stage TEXT DEFAULT 'none',
    is_in_wrong_pool INTEGER DEFAULT 0,
    last_simulation_wrong_at TEXT,
    reinforce_base_date TEXT,          -- 当天强化完成日，跨日周期基准
    dirty_since_export INTEGER DEFAULT 0,  -- 导出增量标记
    UNIQUE(employee_code, question_id)
);
CREATE INDEX IF NOT EXISTS idx_qs_review ON question_state(employee_code, next_review_date);
CREATE INDEX IF NOT EXISTS idx_qs_wrong ON question_state(employee_code, is_in_wrong_pool);

CREATE TABLE IF NOT EXISTS daily_task (
    task_id TEXT PRIMARY KEY,
    employee_code TEXT,
    task_date TEXT,
    training_day_no INTEGER,
    main_task TEXT,
    status TEXT,
    completion_rate REAL DEFAULT 0,
    overdue_count INTEGER DEFAULT 0,
    due_review_count INTEGER DEFAULT 0,
    plan_question_count INTEGER DEFAULT 0,
    new_wrong_count INTEGER DEFAULT 0,
    cleared_wrong_count INTEGER DEFAULT 0,
    simulation_score REAL,
    started_at TEXT,
    finished_at TEXT,
    UNIQUE(employee_code, task_date)
);
CREATE INDEX IF NOT EXISTS idx_task_date ON daily_task(employee_code, task_date);

CREATE TABLE IF NOT EXISTS task_item (
    item_id TEXT PRIMARY KEY,
    task_id TEXT,
    item_type TEXT,                   -- overdue / review / full_bank / mixed / simulation / reinforce
    question_id TEXT,
    stage_label TEXT,                 -- overdue / D1 / D3 / D7 / D14 / same_day_reinforce / plan
    queue_order INTEGER,
    status TEXT DEFAULT 'pending',    -- pending / in_progress / completed / failed_pending_reinforce
    attempt_count_in_item INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_item_task ON task_item(task_id, queue_order);

CREATE TABLE IF NOT EXISTS study_session (
    session_id TEXT PRIMARY KEY,
    employee_code TEXT,
    session_type TEXT,                -- full_bank / review / reinforce / simulation / free
    simulation_phase TEXT,            -- pre / formal / sprint / null
    task_id TEXT,
    status TEXT,                      -- in_progress / paused / submitted / scored
    question_count INTEGER DEFAULT 0,
    correct_count INTEGER DEFAULT 0,
    wrong_count INTEGER DEFAULT 0,
    score REAL,
    time_limit_seconds INTEGER,
    elapsed_seconds INTEGER DEFAULT 0,
    auto_submitted INTEGER DEFAULT 0,
    task_date TEXT,
    started_at TEXT,
    submitted_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_session_emp ON study_session(employee_code, session_type, started_at);

CREATE TABLE IF NOT EXISTS answer_attempt (
    attempt_id TEXT PRIMARY KEY,
    session_id TEXT,
    employee_code TEXT,
    question_id TEXT,
    mode TEXT,                        -- daily / review / reinforce / simulation / free
    review_stage TEXT DEFAULT 'none',
    answer_raw TEXT,
    is_correct INTEGER,
    used_seconds INTEGER,
    answered_at TEXT,
    exported INTEGER DEFAULT 0        -- 导出增量标记
);
CREATE INDEX IF NOT EXISTS idx_attempt_session ON answer_attempt(session_id);
CREATE INDEX IF NOT EXISTS idx_attempt_export ON answer_attempt(employee_code, exported);

CREATE TABLE IF NOT EXISTS simulation_answer (
    session_id TEXT,
    question_id TEXT,
    answer_raw TEXT,
    updated_at TEXT,
    PRIMARY KEY(session_id, question_id)
);

CREATE TABLE IF NOT EXISTS achievement_progress (
    id TEXT PRIMARY KEY,
    employee_code TEXT,
    achievement_code TEXT,
    unlocked INTEGER DEFAULT 0,
    unlocked_at TEXT,
    progress_value REAL DEFAULT 0,
    UNIQUE(employee_code, achievement_code)
);

CREATE TABLE IF NOT EXISTS export_package (
    export_id TEXT PRIMARY KEY,
    employee_code TEXT,
    task_date TEXT,
    task_status TEXT,
    bank_version TEXT,
    app_version TEXT,
    config_version TEXT,
    package_checksum TEXT,
    exported_at TEXT,
    file_name TEXT
);

CREATE TABLE IF NOT EXISTS runtime_flag (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

ADMIN_SCHEMA = """
CREATE TABLE IF NOT EXISTS roster_employee (
    employee_code TEXT PRIMARY KEY,
    employee_name TEXT,
    company_name TEXT,
    is_required INTEGER DEFAULT 1,
    remarks TEXT
);

CREATE TABLE IF NOT EXISTS question_bank_version (
    bank_version TEXT PRIMARY KEY,
    bank_name TEXT,
    bank_source TEXT,
    total_questions INTEGER,
    single_count INTEGER,
    multi_count INTEGER,
    judge_count INTEGER,
    checksum TEXT,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS question (
    question_id TEXT PRIMARY KEY,
    bank_version TEXT,
    source_row_no INTEGER,
    question_type TEXT,
    prompt_mode TEXT,
    keyword TEXT,
    stem TEXT,
    option_a TEXT, option_b TEXT, option_c TEXT,
    option_d TEXT, option_e TEXT, option_f TEXT,
    correct_answer_raw TEXT,
    correct_answer_norm TEXT,
    option_count_expected INTEGER,
    note_text TEXT,
    mnemonic TEXT,
    category TEXT,
    knowledge_point TEXT,
    difficulty TEXT,
    tags TEXT,
    source_sheet TEXT,
    is_active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS simulation_config (
    config_id TEXT PRIMARY KEY,
    config_version TEXT,
    simulation_phase TEXT,
    question_scope TEXT,
    custom_question_count INTEGER,
    time_limit_minutes INTEGER,
    auto_submit_when_timeout INTEGER DEFAULT 1,
    created_by TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS import_log (
    import_id TEXT PRIMARY KEY,
    import_date TEXT,
    folder_path TEXT,
    total_files INTEGER,
    success_files INTEGER,
    duplicate_files INTEGER,
    broken_files INTEGER,
    version_mismatch_files INTEGER,
    outside_roster_files INTEGER DEFAULT 0,
    imported_at TEXT
);

CREATE TABLE IF NOT EXISTS imported_package (
    export_id TEXT PRIMARY KEY,
    import_id TEXT,
    employee_code TEXT,
    task_date TEXT,
    exported_at TEXT,
    package_checksum TEXT,
    file_name TEXT,
    UNIQUE(employee_code, task_date, exported_at, package_checksum)
);

CREATE TABLE IF NOT EXISTS employee_daily_snapshot (
    snapshot_id TEXT PRIMARY KEY,
    import_id TEXT,
    employee_code TEXT,
    task_date TEXT,
    submitted INTEGER,
    task_status TEXT,                 -- not_submitted / not_completed / completed / qualified
    overdue_count INTEGER,
    current_wrong_count INTEGER,
    recent_simulation_score REAL,
    consecutive_full_score_count INTEGER,
    free_training_question_count INTEGER,
    free_training_accuracy REAL,
    bank_version TEXT,
    exported_at TEXT,
    simulation_scores TEXT,           -- JSON：最近模拟成绩列表
    raw_payload TEXT,                 -- JSON：完整导出包内容，供人员明细追溯
    UNIQUE(employee_code, task_date, exported_at)
);
CREATE INDEX IF NOT EXISTS idx_snapshot_date ON employee_daily_snapshot(task_date);
CREATE INDEX IF NOT EXISTS idx_snapshot_emp ON employee_daily_snapshot(employee_code, task_date);

CREATE TABLE IF NOT EXISTS employee_summary (
    employee_code TEXT PRIMARY KEY,
    last_submit_date TEXT,
    last_task_status TEXT,
    current_wrong_count INTEGER DEFAULT 0,
    last_simulation_score REAL,
    consecutive_full_score_count INTEGER DEFAULT 0,
    full_bank_coverage_rate REAL DEFAULT 0,
    recent_free_training_count INTEGER DEFAULT 0,
    readiness_level TEXT DEFAULT 'not_ready',
    risk_flag TEXT DEFAULT 'none',
    risk_reasons TEXT
);

CREATE TABLE IF NOT EXISTS runtime_flag (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Database:
    """轻量 SQLite 封装：每线程一个连接，row_factory 返回 dict。"""

    def __init__(self, path: Path | str, schema: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(schema)
        self.conn.commit()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def executemany(self, sql: str, seq) -> None:
        self.conn.executemany(sql, seq)
        self.conn.commit()

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict | None:
        row = self.conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def scalar(self, sql: str, params: tuple = ()):
        row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else None

    def transaction(self):
        return self.conn

    def close(self):
        self.conn.close()


def open_employee_db(path) -> Database:
    return Database(path, EMPLOYEE_SCHEMA)


def open_admin_db(path) -> Database:
    return Database(path, ADMIN_SCHEMA)
