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
from .simulator import DispatchResult, build_dispatch_result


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
    n = len(load)                                 # 时间步数（逐时）
    if not (len(wind) == len(pv) == n):
        raise ValueError("wind/pv/load 长度必须一致")
    if battery_spec is None:
        battery_spec = BatterySpec()

    gen = wind + pv                               # 风光总出力（MW）

    charge = np.zeros(n)                          # 储能充电功率（MW）
    discharge = np.zeros(n)                       # 储能放电功率（MW）
    soc = np.zeros(n)                             # 逐时 SOC
    curtail = np.zeros(n)                         # 弃风弃光（MW，本步）
    export = np.zeros(n)                          # 上网电量（MW）
    imp = np.zeros(n)                             # 购电功率（MW）
    to_load = np.zeros(n)                         # 新能源直供负荷（MW）
    unserved = np.zeros(n)                        # 失负荷（MW）

    if export_limit_mw is None:
        export_limit_mw = np.inf                  # 未设上网限额 => 无限制
    if import_limit_mw is None:
        import_limit_mw = np.inf                  # 未设受电限额 => 无限制

    battery = None
    if battery_capacity_mwh > 0 and battery_power_mw > 0:
        battery = BatterySimulator(battery_spec, battery_capacity_mwh, battery_power_mw, year=year)

    for t in range(n):
        # 先满足直供
        direct = min(gen[t], load[t])             # 新能源直接供负荷部分
        to_load[t] = direct
        surplus = gen[t] - direct                 # 供负荷后的盈余
        deficit = load[t] - direct                # 供负荷后的缺额

        # 储能：盈余则充，缺额则放
        if battery is not None:
            if surplus > 0:
                state = battery.step(requested_charge_mw=surplus, requested_discharge_mw=0.0)
                charge[t] = state.charge_mw
                surplus -= state.charge_mw        # 扣除实际充入电量
            elif deficit > 0:
                state = battery.step(requested_charge_mw=0.0, requested_discharge_mw=deficit)
                discharge[t] = state.discharge_mw
                deficit -= state.discharge_mw     # 扣除实际放电量
                to_load[t] += state.discharge_mw  # 放电也算供负荷
            soc[t] = state.soc
        else:
            soc[t] = 0.0

        # 盈余上网 / 弃电
        if surplus > 0:
            allowed = min(surplus, export_limit_mw)   # 受上网限额约束
            export[t] = allowed
            curtail[t] = surplus - allowed            # 超限部分弃掉
        # 缺额购电（受电网受电容量 import_limit_mw 限制；超出部分记为失负荷 unserved）
        if deficit > 0:
            allowed_imp = min(deficit, import_limit_mw)   # 受受电容量约束
            imp[t] = allowed_imp
            unserved[t] = deficit - allowed_imp           # 无法满足的负荷

    hours = np.arange(n)
    # 统一口径构造结果（年电量、比率指标只在一处计算）
    res = build_dispatch_result(
        wind, pv, load, charge, discharge, soc, to_load, curtail, export, imp,
        unserved=unserved, hours=hours,
    )
    # 注意：规则策略的自消纳率历史上用 to_load 自身口径（不含储能放电），
    # 与默认口径不同，故在此显式覆盖，保持既有数值不变。
    res.self_consumption = direct_stat_self_consumption(to_load, discharge, res.annual_gen_mwh)
    return res


def direct_stat_self_consumption(to_load: np.ndarray, discharge: np.ndarray, annual_gen: float) -> float:
    """自消纳率 = (直供负荷 + 储能放电供负荷) / 发电量。"""
    if annual_gen <= 0:
        return 0.0                              # 无发电量时自消纳率取 0
    # 直供 + 储能放电 的供负荷量占总发电量比例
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
    # 上网电量 × 上网电价（MWh→kWh 乘 1e3，元/kWh×kWh=元）
    revenue = float(np.sum(result.grid_export_mwh * price_export * 1e3))
    # 购电量 × 购电价
    cost = float(np.sum(result.grid_import_mwh * price_import * 1e3))
    return revenue - cost
