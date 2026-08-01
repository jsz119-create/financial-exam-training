# -*- coding: utf-8 -*-
"""30 天训练日历模板（PRD 8.2）。

每日主任务按天数决定；逾期、到期复习始终按优先级自动附加（PRD 8.1）。
训练超过 30 天后进入冲刺循环：每天正式模拟 + 四节点复习 + 模拟错题订正。
不写死任何题量与时长，全部由题库规模和训练配置动态决定。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.common.enums import SimulationPhase


@dataclass(frozen=True)
class DayPlan:
    day_no: int
    main_task: str          # full_bank / review_mixed / half_timed / simulation_pre / simulation_formal / sim_correct
    description: str


# day_no -> DayPlan。主任务语义：
#   full_bank        全题库训练（全部激活题各 1 次）
#   review_mixed     逾期 + 到期复习 + 弱项补强（不足 40% 补弱项题）
#   half_timed       半计时全题库训练（仍即时反馈）
#   simulation_pre   预模拟考试（计时，允许赛后解析）
#   simulation_formal 正式模拟考试（不即时判题，统一交卷）
#   sim_correct      模拟错题订正 + 四节点复习
_CALENDAR = {
    1: ("full_bank", "全题库基线训练，建立第一张错题地图"),
    2: ("review_mixed", "逾期 + D+1 复习 + 弱项补强"),
    3: ("full_bank", "全题库训练 2，当天错题必须清零"),
    4: ("review_mixed", "逾期 + D+1 + D+3 复习，防止短时熟悉感幻觉"),
    5: ("full_bank", "全题库训练 3，保持全库暴露"),
    6: ("review_mixed", "逾期 + D+1 + D+3 复习 + 弱项抽检"),
    7: ("full_bank", "全题库训练 4，第一个周节点"),
    8: ("review_mixed", "逾期 + D+1 + D+3 + D+7 复习，首次跨周复习"),
    9: ("full_bank", "全题库训练 5，新错题应比 Day 1 更少"),
    10: ("review_mixed", "逾期 + D+1 + D+3 + D+7 复习，优先清债务任务"),
    11: ("full_bank", "全题库训练 6，准备进入混合卷阶段"),
    12: ("review_mixed", "逾期 + D+1 + D+3 + D+7 复习"),
    13: ("full_bank", "全题库训练 7，基础阶段最后一次全题库训练"),
    14: ("review_mixed", "逾期 + D+1 + D+3 + D+7 + D+14 复习，四节点首次到位"),
    15: ("half_timed", "半计时全题库训练，训练做题节奏"),
    16: ("review_mixed", "逾期 + 四节点复习 + 弱项混合卷"),
    17: ("half_timed", "半计时全题库训练，错题仍要当天 3 连对"),
    18: ("review_mixed", "逾期 + 四节点复习 + 弱项混合卷 + 已掌握题抽检"),
    19: ("half_timed", "半计时全题库训练，为正式模拟过渡"),
    20: ("review_mixed", "逾期 + 四节点复习 + 弱项混合卷，压缩错题池"),
    21: ("simulation_pre", "预模拟考试，计时但允许赛后解析"),
    22: ("simulation_formal", "正式模拟考试 1，不即时判题，统一交卷"),
    23: ("sim_correct", "模拟错题订正 + 四节点复习"),
    24: ("simulation_formal", "正式模拟考试 2，题目顺序随机"),
    25: ("sim_correct", "模拟错题订正 + 四节点复习"),
    26: ("simulation_formal", "正式模拟考试 3，未满分次日优先清模拟错题"),
    27: ("sim_correct", "模拟错题订正 + 四节点复习"),
    28: ("simulation_formal", "正式模拟考试 4，开始冲刺连续满分"),
    29: ("simulation_formal", "正式模拟考试 5，未满分则不满足考试就绪"),
    30: ("simulation_formal", "正式模拟考试 6 + 最终清零，展示是否考试就绪"),
}


def plan_for_day(day_no: int) -> DayPlan:
    if day_no in _CALENDAR:
        main, desc = _CALENDAR[day_no]
        return DayPlan(day_no, main, desc)
    if day_no > 30:
        # 冲刺循环：正式模拟与订正交替
        if day_no % 2 == 1:
            return DayPlan(day_no, "simulation_formal", f"冲刺阶段第 {day_no} 天：正式模拟考试")
        return DayPlan(day_no, "sim_correct", f"冲刺阶段第 {day_no} 天：模拟错题订正 + 四节点复习")
    return DayPlan(day_no, "review_mixed", "训练开始前：逾期与复习整理")


def simulation_phase_for_day(day_no: int) -> SimulationPhase | None:
    plan = plan_for_day(day_no)
    if plan.main_task == "simulation_pre":
        return SimulationPhase.PRE
    if plan.main_task == "simulation_formal":
        return SimulationPhase.SPRINT if day_no >= 28 else SimulationPhase.FORMAL
    return None


def is_simulation_day(day_no: int) -> bool:
    return plan_for_day(day_no).main_task in ("simulation_pre", "simulation_formal")
