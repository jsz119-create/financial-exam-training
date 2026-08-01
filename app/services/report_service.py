# -*- coding: utf-8 -*-
"""日报生成（PRD 5.2 / 6.2）：一键生成日报文字和日报 Excel。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app.common.enums import READINESS_LABELS, RISK_LABELS, TASK_STATUS_LABELS
from app.services import summary_service

HEADER_FILL = PatternFill("solid", fgColor="4472C4")
HEADER_FONT = Font(bold=True, color="FFFFFF")
WARN_FILL = PatternFill("solid", fgColor="FFC7CE")


def daily_report_data(db, task_date: str | None = None) -> dict:
    dash = summary_service.dashboard(db, task_date)
    people = summary_service.people_table(db, dash["task_date"])
    anomalies = summary_service.version_anomalies(db)
    return {"dashboard": dash, "people": people, "version_anomalies": anomalies}


def render_report_text(data: dict) -> str:
    d = data["dashboard"]
    lines = [
        f"财务条线考试训练日报（{d['task_date'] or '暂无数据'}）",
        "=" * 40,
        f"应收 {d['expected']} 人，实收 {d['received']} 人，"
        f"未提交 {d['not_submitted_count']} 人，未达标 {d['unqualified_count']} 人，"
        f"连续满分 {d['full_score_count']} 人。",
        "",
    ]
    if d["not_submitted"]:
        lines.append("【未提交人员】")
        for r in d["not_submitted"]:
            lines.append(f"  {r['employee_code']} {r['employee_name']}（{r['company_name']}）")
        lines.append("")
    if d["unqualified"]:
        lines.append("【未达标人员】")
        for s in d["unqualified"]:
            lines.append(
                f"  {s['employee_code']} 状态：{TASK_STATUS_LABELS.get(s['task_status'], s['task_status'])}，"
                f"逾期 {s['overdue_count'] or 0} 题，当前错题 {s['current_wrong_count'] or 0} 题，"
                f"最近模拟 {s['recent_simulation_score'] if s['recent_simulation_score'] is not None else '无'}")
        lines.append("")
    risks = [p for p in data["people"] if p["risk_flag"] != "none"]
    if risks:
        lines.append("【风险人员】")
        for p in risks:
            lines.append(f"  {p['employee_code']} {p['employee_name']}"
                         f"（{RISK_LABELS.get(p['risk_flag'], p['risk_flag'])}）：{p['risk_reasons']}")
        lines.append("")
    if data["version_anomalies"]:
        lines.append("【题库版本异常】")
        for a in data["version_anomalies"]:
            lines.append(f"  {a['employee_code']} {a.get('employee_name') or ''}"
                         f" 使用版本 {a['bank_version']}（{a['task_date']}）")
        lines.append("")
    ready = [p for p in data["people"] if p["readiness_level"] == "ready"]
    lines.append(f"【考试就绪】{len(ready)} 人：" +
                 ("、".join(p["employee_name"] for p in ready) if ready else "暂无"))
    return "\n".join(lines)


def generate_report(db, out_dir: str | Path, task_date: str | None = None) -> dict:
    """生成日报文字 + 日报 Excel，返回文件路径。"""
    data = daily_report_data(db, task_date)
    text = render_report_text(data)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    date_label = data["dashboard"]["task_date"] or "无数据"

    txt_path = out / f"训练日报_{date_label}.txt"
    txt_path.write_text(text, encoding="utf-8")

    xlsx_path = out / f"训练日报_{date_label}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "日报总览"
    d = data["dashboard"]
    ws.append(["财务条线考试训练日报", date_label])
    ws["A1"].font = Font(bold=True, size=14)
    for label, value in (("应收人数", d["expected"]), ("实收人数", d["received"]),
                         ("未提交人数", d["not_submitted_count"]),
                         ("未达标人数", d["unqualified_count"]),
                         ("连续满分人数", d["full_score_count"])):
        ws.append([label, value])

    ws2 = wb.create_sheet("人员明细")
    headers = ["员工编号", "姓名", "单位", "是否提交", "今日状态", "逾期题数",
               "当前错题", "最近模拟成绩", "连续满分次数", "自由训练题量",
               "自由训练正确率", "就绪等级", "风险等级", "风险原因"]
    ws2.append(headers)
    for c in range(1, len(headers) + 1):
        cell = ws2.cell(row=1, column=c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
    snap_by_code = {s["employee_code"]: s for s in d["snapshots"]}
    for p in data["people"]:
        snap = snap_by_code.get(p["employee_code"], {})
        ws2.append([
            p["employee_code"], p["employee_name"], p["company_name"],
            "是" if p["submitted"] else "否",
            TASK_STATUS_LABELS.get(p["task_status"], p["task_status"]),
            p["overdue_count"], p["current_wrong_count"], p["recent_simulation_score"],
            p["consecutive_full_score"], p["free_count"],
            snap.get("free_training_accuracy"),
            READINESS_LABELS.get(p["readiness_level"], p["readiness_level"]),
            RISK_LABELS.get(p["risk_flag"], p["risk_flag"]), p["risk_reasons"],
        ])
        if p["risk_flag"] != "none" or p["task_status"] in ("not_submitted", "not_completed"):
            for c in range(1, len(headers) + 1):
                ws2.cell(row=ws2.max_row, column=c).fill = WARN_FILL

    ws3 = wb.create_sheet("未提交与异常")
    ws3.append(["类型", "员工编号", "姓名", "说明"])
    for c in range(1, 5):
        ws3.cell(row=1, column=c).font = Font(bold=True)
    for r in d["not_submitted"]:
        ws3.append(["未提交", r["employee_code"], r["employee_name"], r["company_name"]])
    for a in data["version_anomalies"]:
        ws3.append(["版本异常", a["employee_code"], a.get("employee_name") or "",
                    f"题库版本 {a['bank_version']}（{a['task_date']}）"])
    wb.save(xlsx_path)
    return {"text": text, "txt_path": txt_path, "xlsx_path": xlsx_path}
