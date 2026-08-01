# 财务考试训练系统

离线单机版考试训练系统，面向 2026 年度财务条线考试。
一个代码库、两个 EXE、离线文件交换（`.study` 数据包），无云端、无服务器、无账号体系。

## 系统组成

| 程序 | 使用人 | 作用 |
|---|---|---|
| 财务考试训练器.exe | 员工 | 每日任务、错题强化、跨日复习、模拟考试、自由训练、导出 `.study` |
| 财务考试汇总器.exe | CFO / 管理员 | 名单、题库、模拟配置、批量导入、看板、风险识别、日报 |

## 快速开始（开发模式）

```bash
# 需要 Python 3.11
pip install -r requirements.txt

# 员工端
python run_employee.py

# 汇总端
python run_admin.py

# 运行测试
python -m unittest discover -s app/tests -p "test_*.py" -v

# 重新生成三个标准模板
python -m app.reports.make_templates templates
```

## 打包 EXE（必须在 Windows 上执行）

把整个项目文件夹拷到 Windows 电脑（已安装 Python 3.11），双击：

```
build\build_all.bat        # 主交付：onedir 形式两个 EXE
build\build_onefile.bat    # 可选：单文件版本
```

产出：

- `dist\财务考试训练器\财务考试训练器.exe`
- `dist\财务考试汇总器\财务考试汇总器.exe`

首次运行不需要安装 Python，支持中文路径，Windows 10/11 64 位。

## 日常使用流程

1. 管理员在汇总端：导入人员名单 → 导入标准题库 Excel → 设置训练开始日/考试日/模拟限时 →
   生成 `question_bank.pkg` 和 `training_plan.json` 发给员工。
2. 员工首次打开训练器：录入姓名/编号/单位 → 导入题库包和训练配置。
3. 员工每天打开训练器 → 点「开始今日任务」→ 完成后「导出训练数据」→ 把 `.study` 文件交给联络员。
4. 联络员按日期收齐 `.study` 文件夹交给管理员。
5. 管理员在汇总端「数据导入」选择文件夹 → 看板查看未提交/未达标/风险人员 → 「日报生成」一键出日报。

## 核心规则（不可绕过）

- 每天自动生成「今日必做任务」，优先级：逾期 → 到期复习（D+1/D+3/D+7/D+14）→ 当天计划 → 当天错题强化。
- 当天答错的题必须**连续答对 3 次**才算清零，中间答错即归零重排。
- 强化清零后自动安排 D+1、D+3、D+7、D+14 跨日复习，任一节点答错则周期重启。
- 模拟考试与普通训练完全分离：倒计时（管理员设定）、不即时判题、统一交卷、时间到自动交卷、未答题算错。
- 自由训练计入记录与曲线，但**不抵扣**今日必做任务。
- 「考试就绪」五项条件：全题库完成一遍、无未清零错题、无逾期、连续 5 次全题库正式模拟满分、最近 7 天无新增未清零错题。

## 目录结构

```
app/
  common/        常量、枚举、异常、日志、路径、工具
  domain/        标准虚拟题库表、30 天训练日历、状态机
  repositories/  SQLite 建表与访问层（员工库 / 汇总库）
  services/      题库导入、任务生成、错题算法、模拟、导出、汇总、日报
  employee_ui/   员工端 PySide6 界面
  admin_ui/      汇总端 PySide6 界面
  reports/       模板生成器
  tests/         33 项自动化测试（覆盖 PRD 第 18 章关键用例）
build/           PyInstaller 一键打包脚本
templates/       标准题库模板.xlsx / 人员名单模板.xlsx / 日报模板.xlsx
docs/            使用说明（员工版 / 汇总版）
data/ exports/ imports/ logs/   运行时自动创建
```

## 题库标准

正式题库只认《标准题库模板.xlsx》的「题库」工作表（VirtualQuestionBank 结构）。
旧《题目整理.xlsx》可用转换工具迁移为**待人工复核**的标准表：

```bash
python -m app.services.legacy_convert_service  # 或在代码中调用 convert_legacy_bank
```

## 数据安全与审计

- 全部数据保存在程序目录下 `data/*.db`（SQLite），异常退出不丢已提交答案。
- 导出包带 SHA-256 校验摘要，损坏/篡改自动拒绝。
- 所有导入导出操作写入 `logs/` 日志。
- 检测到系统时间回拨会给出警告并记录。
