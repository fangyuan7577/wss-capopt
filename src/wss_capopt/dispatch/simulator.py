"""运行仿真与规则调度.

    rules       规则策略（自用优先 / 储能削峰填谷 / 弃电统计）
    simulator  逐时能量平衡引擎：风光储 → 负荷 / 上网，统计弃电、自给率、收益

约定：所有功率单位 MW，能量单位 MWh，时间步长 1h。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import BatterySpec  # noqa: F401


@dataclass
class DispatchResult:
    """一次运行仿真的逐时结果与汇总指标。"""

    hours: np.ndarray
    wind_mw: np.ndarray
    pv_mw: np.ndarray
    load_mw: np.ndarray
    gen_total_mw: np.ndarray
    battery_charge_mw: np.ndarray
    battery_discharge_mw: np.ndarray
    soc: np.ndarray
    to_load_mwh: np.ndarray              # 上网/自用拆分
    curtail_mwh: np.ndarray             # 弃风弃光
    grid_export_mwh: np.ndarray
    grid_import_mwh: np.ndarray
    # 电网受电受限时无法被满足的负荷（失负荷，MW）；无 import_limit 时恒为 0
    unserved_mwh: np.ndarray = field(default_factory=lambda: np.zeros(0))
    # 汇总
    annual_gen_mwh: float = 0.0
    annual_load_mwh: float = 0.0
    annual_curtail_mwh: float = 0.0
    curtailment_rate: float = 0.0
    self_sufficiency: float = 0.0       # 自给率 = 1 - 购电/负荷
    self_consumption: float = 0.0        # 自消纳率 = 自用/发电
    renewable_fraction: float = 0.0      # 可再生电量占比

    def to_dict(self) -> dict:
        return {
            "annual_gen_mwh": self.annual_gen_mwh,
            "annual_load_mwh": self.annual_load_mwh,
            "annual_curtail_mwh": self.annual_curtail_mwh,
            "curtailment_rate": self.curtailment_rate,
            "self_sufficiency": self.self_sufficiency,
            "self_consumption": self.self_consumption,
            "renewable_fraction": self.renewable_fraction,
        }


def build_dispatch_result(
    wind, pv, load, charge, discharge, soc, to_load, cur, exp, imp,
    *, unserved=None, hours=None,
) -> DispatchResult:
    """由逐时数组组装 ``DispatchResult``，统一计算年电量与比率指标（口径只此一处）。

    规则策略 / MPC / 两阶段随机（及场景加权合并）共用；自消纳率默认 = 自用/发电，
    规则策略需要在调用后覆盖成它历史上的 to_load 口径（见 rules.simulate_rule_dispatch）。
    """
    load = np.asarray(load, dtype=float)
    n = len(load)
    gen = wind + pv                       # 风光总出力
    ag = float(gen.sum())                 # 年发电量（MWh，逐时 MW×1h）
    al = float(load.sum())                # 年负荷电量（MWh）
    if unserved is None:
        unserved = np.zeros(n)            # 无受电限制时失负荷为 0
    return DispatchResult(
        hours=np.arange(n) if hours is None else hours,
        wind_mw=wind, pv_mw=pv, load_mw=load, gen_total_mw=gen,
        battery_charge_mw=charge, battery_discharge_mw=discharge, soc=soc,
        to_load_mwh=to_load, curtail_mwh=cur, grid_export_mwh=exp, grid_import_mwh=imp,
        unserved_mwh=unserved,
        annual_gen_mwh=ag, annual_load_mwh=al, annual_curtail_mwh=float(cur.sum()),
        # 弃电率 = 弃电量 / 发电量
        curtailment_rate=float(cur.sum()) / ag if ag > 0 else 0.0,
        # 自给率 = 1 - 购电量 / 负荷电量
        self_sufficiency=1.0 - float(imp.sum()) / al if al > 0 else 0.0,
        # 自消纳率（默认口径）= 自用电量 / 发电量
        self_consumption=float(to_load.sum()) / ag if ag > 0 else 0.0,
        # 可再生电量占比 = 发电量 / 负荷电量
        renewable_fraction=ag / al if al > 0 else 0.0,
    )
