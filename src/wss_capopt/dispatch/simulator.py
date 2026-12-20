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
