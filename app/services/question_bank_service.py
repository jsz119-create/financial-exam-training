# -*- coding: utf-8 -*-
"""题库服务（PRD 13）：

- 读取标准虚拟题库 Excel → VirtualQuestionBank → 校验 → 题库检查报告
- 写入 SQLite question 表
- 生成统一题库包 question_bank.pkg（ZIP：bank.json + checksum.sha256）
- 员工端导入题库包（带校验）
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from app.common.errors import QuestionBankError
from app.common.utils import normalize_answer, now_str, payload_checksum
from app.domain.virtual_bank import (
    REQUIRED_FIELDS, VALID_TYPES, VIRTUAL_BANK_FIELDS,
    BankCheckIssue, BankCheckReport, VirtualQuestion,
)

PKG_BANK_JSON = "bank.json"
PKG_CHECKSUM = "checksum.sha256"


# ---------------------------------------------------------------- 读取与校验

def read_standard_bank(xlsx_path: str | Path) -> tuple[list[VirtualQuestion], BankCheckReport]:
    """读取标准题库 Excel（工作表“题库”），返回虚拟表与检查报告。"""
    path = Path(xlsx_path)
    if not path.exists():
        raise QuestionBankError(f"题库文件不存在：{path}")
    wb = load_workbook(path, read_only=True, data_only=True)
    sheet_name = "题库" if "题库" in wb.sheetnames else wb.sheetnames[0]
    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        raise QuestionBankError("题库 Excel 为空。")

    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    missing = [f for f in REQUIRED_FIELDS if f not in header]
    # 核心列缺失属于结构性错误，直接失败（PRD 14：题库列缺失 → 导入失败）
    for f in ("question_type", "stem", "correct_answer", "is_active"):
        if f not in header:
            missing.append(f)
    if missing:
        raise QuestionBankError(
            "题库列缺失：" + "、".join(sorted(set(missing))) +
            "。请使用《标准题库模板.xlsx》填写。")

    idx = {name: header.index(name) for name in header if name}
    report = BankCheckReport()
    questions: list[VirtualQuestion] = []
    seen_ids: set[str] = set()
    auto_seq = 0

    for row_no, row in enumerate(rows[1:], start=2):
        if row is None or all(c is None or str(c).strip() == "" for c in row):
            continue
        report.total_rows += 1
        q = VirtualQuestion(source_row_no=row_no, source_sheet=sheet_name)
        for field in VIRTUAL_BANK_FIELDS:
            if field in idx and idx[field] < len(row):
                val = row[idx[field]]
                if val is not None:
                    setattr(q, field, str(val).strip())
        issues = _validate_question(q, seen_ids)
        if q.question_id == "":
            auto_seq += 1
            q.question_id = f"Q{auto_seq:06d}"
            while q.question_id in seen_ids:
                auto_seq += 1
                q.question_id = f"Q{auto_seq:06d}"
        if not any(i.field_name == "question_id" for i in issues):
            if q.question_id in seen_ids:
                issues.append(BankCheckIssue(row_no, q.question_id, "question_id", "题号重复"))
            else:
                seen_ids.add(q.question_id)
        if issues:
            report.issues.extend(issues)
        else:
            _normalize_question(q)
            report.valid_rows += 1
            questions.append(q)

    # 重复题号全表二次检查（自动编号可能撞号）
    ids = [q.question_id for q in questions]
    if len(ids) != len(set(ids)):
        raise QuestionBankError("题库中存在重复题号，请修正后重新导入。")
    return questions, report


def _validate_question(q: VirtualQuestion, seen_ids: set[str]) -> list[BankCheckIssue]:
    issues: list[BankCheckIssue] = []
    add = lambda f, r: issues.append(BankCheckIssue(q.source_row_no, q.question_id, f, r))

    if q.question_type not in VALID_TYPES:
        add("question_type", f"非法题型“{q.question_type}”，只能是 single / multi / judge")
        return issues  # 题型非法时其余校验无意义
    if not q.stem:
        add("stem", "题干不能为空")
    if str(q.is_active) not in ("0", "1"):
        add("is_active", "is_active 只能是 0 或 1")

    if q.question_type == "judge":
        norm = normalize_answer("judge", q.correct_answer)
        if norm not in ("True", "False"):
            add("correct_answer", "判断题答案只能是 对/错（或 True/False）")
    else:
        for opt in ("option_a", "option_b", "option_c", "option_d"):
            if not getattr(q, opt):
                add(opt, "单选/多选题至少需要 A、B、C、D 四个选项")
                break
        norm = normalize_answer(q.question_type, q.correct_answer)
        if not norm:
            add("correct_answer", "答案必须是 A-F 字母")
        elif q.question_type == "single" and len(norm) != 1:
            add("correct_answer", "单选题答案只能是一个字母")
        elif q.question_type == "multi":
            if len(norm) < 2:
                add("correct_answer", "多选题答案必须至少两个字母")
            if q.answer_count in (None, ""):
                add("answer_count", "多选题必须填写 answer_count（答案个数）")
            else:
                try:
                    if int(q.answer_count) != len(norm):
                        add("answer_count", f"answer_count={q.answer_count} 与实际答案字母数 {len(norm)} 不一致")
                except ValueError:
                    add("answer_count", "answer_count 必须是数字")
            # 答案字母不得超出已填选项
            available = {l for l, v in q.options()}
            if norm and not set(norm) <= available:
                add("correct_answer", "答案字母超出已填写选项范围")
    if q.difficulty and str(q.difficulty) not in ("1", "2", "3"):
        add("difficulty", "难度只能是 1 / 2 / 3")
    return issues


def _normalize_question(q: VirtualQuestion) -> None:
    q.correct_answer = normalize_answer(q.question_type, q.correct_answer)
    q.is_active = 1 if str(q.is_active) == "1" else 0
    if q.answer_count not in (None, ""):
        q.answer_count = int(q.answer_count)
    else:
        q.answer_count = None


# ---------------------------------------------------------------- 写入 SQLite

def bank_checksum(questions: list[VirtualQuestion]) -> str:
    return payload_checksum([q.to_dict() for q in questions])


def import_bank_to_db(db, questions: list[VirtualQuestion], bank_name: str,
                      bank_source: str, bank_version: str) -> dict:
    """把虚拟表写入 question 表，并登记题库版本。返回版本信息。"""
    active = [q for q in questions if q.is_active == 1]
    info = {
        "bank_version": bank_version,
        "bank_name": bank_name,
        "bank_source": bank_source,
        "total_questions": len(active),
        "single_count": sum(1 for q in active if q.question_type == "single"),
        "multi_count": sum(1 for q in active if q.question_type == "multi"),
        "judge_count": sum(1 for q in active if q.question_type == "judge"),
        "checksum": bank_checksum(questions),
        "published_at": now_str(),
    }
    db.execute("DELETE FROM question")  # 一库一版本，旧题作答状态由 question_state 保留
    db.execute(
        """INSERT OR REPLACE INTO question_bank_version
           (bank_version, bank_name, bank_source, total_questions, single_count,
            multi_count, judge_count, checksum, published_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (info["bank_version"], info["bank_name"], info["bank_source"],
         info["total_questions"], info["single_count"], info["multi_count"],
         info["judge_count"], info["checksum"], info["published_at"]))
    rows = []
    for q in questions:
        prompt_mode = "keyword" if not any([q.option_a, q.option_b, q.option_c, q.option_d]) else "full_stem"
        rows.append((
            q.question_id, bank_version, q.source_row_no, q.question_type, prompt_mode,
            q.stem_keywords, q.stem,
            q.option_a, q.option_b, q.option_c, q.option_d, q.option_e, q.option_f,
            q.correct_answer, q.correct_answer,
            q.answer_count, q.explanation, q.mnemonic, q.category,
            q.knowledge_point, q.difficulty, q.tags, q.source_sheet, q.is_active,
        ))
    db.executemany(
        """INSERT OR REPLACE INTO question
           (question_id, bank_version, source_row_no, question_type, prompt_mode, keyword, stem,
            option_a, option_b, option_c, option_d, option_e, option_f,
            correct_answer_raw, correct_answer_norm, option_count_expected,
            note_text, mnemonic, category, knowledge_point, difficulty, tags,
            source_sheet, is_active)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
    return info


def current_bank_info(db) -> dict | None:
    return db.query_one(
        "SELECT * FROM question_bank_version ORDER BY published_at DESC LIMIT 1")


# ---------------------------------------------------------------- 题库包

def build_bank_pkg(db, out_path: str | Path) -> Path:
    """由数据库中的当前题库生成 question_bank.pkg（ZIP）。"""
    info = current_bank_info(db)
    if not info:
        raise QuestionBankError("尚未导入题库，无法生成题库包。")
    questions = db.query("SELECT * FROM question")
    payload = {"meta": info, "questions": questions}
    raw = json.dumps(payload, ensure_ascii=False)
    checksum = payload_checksum(payload)
    out = Path(out_path)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(PKG_BANK_JSON, raw)
        zf.writestr(PKG_CHECKSUM, checksum)
    return out


def load_bank_pkg(pkg_path: str | Path, db) -> dict:
    """员工端导入统一题库包，返回题库信息。"""
    path = Path(pkg_path)
    try:
        with zipfile.ZipFile(path) as zf:
            payload = json.loads(zf.read(PKG_BANK_JSON).decode("utf-8"))
            checksum = zf.read(PKG_CHECKSUM).decode("utf-8").strip()
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
        raise QuestionBankError(f"题库包损坏，无法导入：{e}")
    if payload_checksum(payload) != checksum:
        raise QuestionBankError("题库包校验摘要不匹配，文件可能被篡改或损坏。")
    meta = payload["meta"]
    db.execute("DELETE FROM question")
    db.execute(
        """INSERT OR REPLACE INTO question_bank_version
           (bank_version, bank_name, bank_source, total_questions, single_count,
            multi_count, judge_count, checksum, published_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (meta["bank_version"], meta["bank_name"], meta.get("bank_source", ""),
         meta["total_questions"], meta["single_count"], meta["multi_count"],
         meta["judge_count"], meta["checksum"], meta["published_at"]))
    cols = ["question_id", "bank_version", "source_row_no", "question_type", "prompt_mode",
            "keyword", "stem", "option_a", "option_b", "option_c", "option_d", "option_e",
            "option_f", "correct_answer_raw", "correct_answer_norm", "option_count_expected",
            "note_text", "mnemonic", "category", "knowledge_point", "difficulty", "tags",
            "source_sheet", "is_active"]
    rows = [tuple(q.get(c) for c in cols) for q in payload["questions"]]
    db.executemany(
        f"INSERT OR REPLACE INTO question ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        rows)
    return meta


def write_check_report(report: BankCheckReport, out_path: str | Path) -> Path:
    out = Path(out_path)
    out.write_text(report.to_text(), encoding="utf-8")
    return out


def question_by_id(db, question_id: str) -> dict | None:
    return db.query_one("SELECT * FROM question WHERE question_id=?", (question_id,))


def active_questions(db) -> list[dict]:
    return db.query("SELECT * FROM question WHERE is_active=1 ORDER BY question_id")
