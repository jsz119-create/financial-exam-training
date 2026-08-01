# -*- coding: utf-8 -*-
"""汇总端名单导入（PRD 5.2）：导入应参加人员名单，形成应收名册。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from app.common.errors import ValidationError

ROSTER_FIELDS = ["employee_code", "employee_name", "company_name", "is_required", "remarks"]
_ALIASES = {
    "员工编号": "employee_code", "编号": "employee_code", "employee_code": "employee_code",
    "姓名": "employee_name", "employee_name": "employee_name",
    "单位": "company_name", "所属单位": "company_name", "company_name": "company_name",
    "是否应参加": "is_required", "is_required": "is_required",
    "备注": "remarks", "remarks": "remarks",
}


def import_roster(db, xlsx_path: str | Path) -> dict:
    path = Path(xlsx_path)
    if not path.exists():
        raise ValidationError(f"名单文件不存在：{path}")
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        raise ValidationError("名单文件为空。")
    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    col_map = {i: _ALIASES[h] for i, h in enumerate(header) if h in _ALIASES}
    if not any(v == "employee_code" for v in col_map.values()) or \
       not any(v == "employee_name" for v in col_map.values()):
        raise ValidationError("名单缺少“员工编号”或“姓名”列。请使用《人员名单模板.xlsx》。")

    count = 0
    for row in rows[1:]:
        if row is None or all(c is None or str(c).strip() == "" for c in row):
            continue
        rec = {"employee_code": "", "employee_name": "", "company_name": "",
               "is_required": 1, "remarks": ""}
        for i, field in col_map.items():
            if i < len(row) and row[i] is not None:
                rec[field] = str(row[i]).strip()
        if not rec["employee_code"] or not rec["employee_name"]:
            continue
        rec["is_required"] = 1 if str(rec["is_required"]) in ("1", "是", "true", "True") else 0
        db.execute(
            """INSERT OR REPLACE INTO roster_employee
               (employee_code, employee_name, company_name, is_required, remarks)
               VALUES (?,?,?,?,?)""",
            (rec["employee_code"], rec["employee_name"], rec["company_name"],
             rec["is_required"], rec["remarks"]))
        count += 1
    if count == 0:
        raise ValidationError("名单中没有有效行。")
    return {"imported": count}


def roster(db, only_required: bool = False) -> list[dict]:
    sql = "SELECT * FROM roster_employee"
    if only_required:
        sql += " WHERE is_required=1"
    return db.query(sql + " ORDER BY company_name, employee_code")
