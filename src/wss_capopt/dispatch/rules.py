"""规则策略调度：逐时能量平衡 + 储能削峰填谷.

本模块提供一个**纯 numpy 的逐时仿真引擎**，作为"规则策略"基线，
其余策略（MPC / 两阶段随机）在 strategies 子包中以相同输入输出契约实现，
以便统一比较。

规则（rule-based）逻辑：
    1. 风光出力先满足负荷（自发自用）
    2. 盈余时：储能吸收 → 仍有盈余则上网（超过并网限额即弃电）
    3. 缺额时：储能放电 → 仍缺则购电
    4. 储能按 SOC 上下限、功率上限运行
"""
from __future__ import annotations

import numpy as np

from ..config import BatterySpec
from ..models.storage import BatterySimulator
from .simulator import DispatchResult


def simulate_rule_dispatch(
    *,
    wind_mw: np.ndarray,
    pv_mw: np.ndarray,
    load_mw: np.ndarray,
    battery_capacity_mwh: float = 0.0,
    battery_power_mw: float = 0.0,
    battery_spec: BatterySpec | None = None,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
    price_import: np.ndarray | float = 0.65,
    price_export: np.ndarray | float = 0.35,
    year: int = 1,
) -> DispatchResult:
    """执行规则策略逐时仿真，返回 DispatchResult（含逐时曲线与经济量）。"""
    wind = np.asarray(wind_mw, dtype=float)
    pv = np.asarray(pv_mw, dtype=float)
    load = np.asarray(load_mw, dtype=float)
    n = len(load)
    if not (len(wind) == len(pv) == n):
        raise ValueError("wind/pv/load 长度必须一致")
    if battery_spec is None:
        battery_spec = BatterySpec()

    gen = wind + pv

    charge = np.zeros(n)
    discharge = np.zeros(n)
    soc = np.zeros(n)
    curtail = np.zeros(n)
    export = np.zeros(n)
    imp = np.zeros(n)
    to_load = np.zeros(n)
    unserved = np.zeros(n)

    if export_limit_mw is None:
        export_limit_mw = np.inf
    if import_limit_mw is None:
        import_limit_mw = np.inf

    battery = None
    if battery_capacity_mwh > 0 and battery_power_mw > 0:
        battery = BatterySimulator(battery_spec, battery_capacity_mwh, battery_power_mw, year=year)

    for t in range(n):
        # 先满足直供
        direct = min(gen[t], load[t])
        to_load[t] = direct
        surplus = gen[t] - direct
        deficit = load[t] - direct

        # 储能：盈余则充，缺额则放
        if battery is not None:
            if surplus > 0:
                state = battery.step(requested_charge_mw=surplus, requested_discharge_mw=0.0)
                charge[t] = state.charge_mw
                surplus -= state.charge_mw
            elif deficit > 0:
                state = battery.step(requested_charge_mw=0.0, requested_discharge_mw=deficit)
                discharge[t] = state.discharge_mw
                deficit -= state.discharge_mw
                to_load[t] += state.discharge_mw
            soc[t] = state.soc
        else:
            soc[t] = 0.0

        # 盈余上网 / 弃电
        if surplus > 0:
            allowed = min(surplus, export_limit_mw)
            export[t] = allowed
            curtail[t] = surplus - allowed
        # 缺额购电（受电网受电容量 import_limit_mw 限制；超出部分记为失负荷 unserved）
        if deficit > 0:
            allowed_imp = min(deficit, import_limit_mw)
            imp[t] = allowed_imp
            unserved[t] = deficit - allowed_imp

    hours = np.arange(n)
    annual_gen = float(gen.sum())
    annual_load = float(load.sum())
    annual_curtail = float(curtail.sum())
    annual_import = float(imp.sum())

    return DispatchResult(
        hours=hours,
        wind_mw=wind,
        pv_mw=pv,
        load_mw=load,
        gen_total_mw=gen,
        battery_charge_mw=charge,
        battery_discharge_mw=discharge,
        soc=soc,
        to_load_mwh=to_load,
        curtail_mwh=curtail,
        grid_export_mwh=export,
        grid_import_mwh=imp,
        unserved_mwh=unserved,
        annual_gen_mwh=annual_gen,
        annual_load_mwh=annual_load,
        annual_curtail_mwh=annual_curtail,
        curtailment_rate=annual_curtail / annual_gen if annual_gen > 0 else 0.0,
        self_sufficiency=1.0 - annual_import / annual_load if annual_load > 0 else 0.0,
        self_consumption=direct_stat_self_consumption(to_load, discharge, annual_gen),
        renewable_fraction=(annual_gen) / annual_load if annual_load > 0 else 0.0,
    )


def direct_stat_self_consumption(to_load: np.ndarray, discharge: np.ndarray, annual_gen: float) -> float:
    """自消纳率 = (直供负荷 + 储能放电供负荷) / 发电量。"""
    if annual_gen <= 0:
        return 0.0
    return float((np.sum(to_load)) / annual_gen)


def dispatch_revenue(
    result: DispatchResult,
    price_import: np.ndarray | float,
    price_export: np.ndarray | float,
) -> float:
    """由调度结果计算年收益（元）：上网售电收入 - 购电成本。

    注：自用电量本身不产生售电收入（等价于抵消购电），已在购电成本中体现。
    """
    price_import = np.broadcast_to(np.asarray(price_import, dtype=float), result.hours.shape)
    price_export = np.broadcast_to(np.asarray(price_export, dtype=float), result.hours.shape)
    revenue = float(np.sum(result.grid_export_mwh * price_export * 1e3))
    cost = float(np.sum(result.grid_import_mwh * price_import * 1e3))
    return revenue - cost
