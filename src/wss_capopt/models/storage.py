"""储能模型：SOC 演进、充放电效率、年衰减、需量电费估算.

提供：
    BatterySpec (见 config)     —— 参数
    BatterySimulator            —— 逐时状态机仿真（规则调度用）
    battery_life_degradation    —— 按循环次数估算年容量衰减（独立工具，未接入主流程）
    peak_demand_charge          —— 需量电费估算（独立工具，未接入主流程）

已知未实现（README「口径与假设」已注明）：充放电循环成本、需量管理的实际削减策略。
本模块当前只做 SOC / 效率 / 年衰减的物理演进，不含按吞吐量计费的循环成本。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import BatterySpec


@dataclass
class BatteryState:
    soc: float                 # 荷电状态 0~1
    charge_mw: float = 0.0     # 本步充电功率（MW，正为充）
    discharge_mw: float = 0.0  # 本步放电功率（MW，正为放）
    curtailed_mwh: float = 0.0 # 本步因 SOC 受限而未消纳的能量


class BatterySimulator:
    """逐时储能仿真器。

    约定：
        * 功率单位 MW，能量单位 MWh，时间步 1h
        * charge/discharge 请求会按可用功率、SOC 上下限、效率裁剪
        * 往返效率平分到充、放两端：每天 sqrt(eta)
    """

    def __init__(self, spec: BatterySpec, capacity_mwh: float, power_mw: float, *, year: int = 1):
        self.spec = spec
        self.power_mw = float(max(power_mw, 0.0))
        # 年衰减：有效容量 = 标称 × (1-degr)^(year-1)
        self.capacity_mwh = float(capacity_mwh) * (1.0 - spec.degradation_per_year) ** (year - 1)
        self.state = BatteryState(soc=spec.initial_soc)
        self.eta = np.sqrt(spec.round_trip_efficiency)  # 单向效率

        # 统计
        self.throughput_mwh = 0.0     # 累计吞吐（放电量，用于循环寿命）
        self.cycles = 0.0             # 等效满充满放次数

    @property
    def energy_min(self) -> float:
        # 可用能量下限（SOC 下限 × 当前有效容量）
        return self.capacity_mwh * self.spec.soc_min

    @property
    def energy_max(self) -> float:
        # 可用能量上限（SOC 上限 × 当前有效容量）
        return self.capacity_mwh * self.spec.soc_max

    def step(self, requested_charge_mw: float, requested_discharge_mw: float) -> BatteryState:
        """推进一个时间步（1h）。

        requested_charge_mw / requested_discharge_mw 均以"外部请求"为正，
        实际执行受功率上限、SOC 上下限、效率约束。同一时刻只允许一个方向。
        """
        energy = self.state.soc * self.capacity_mwh   # 当前储能量（MWh）
        charge = 0.0                                   # 实际充电功率（MW）
        discharge = 0.0                                # 实际放电功率（MW）

        if requested_charge_mw > 0 and requested_discharge_mw > 0:
            # 同时要求充放时的冲突：按净额处理，只保留一个方向
            net = requested_charge_mw - requested_discharge_mw
            requested_charge_mw, requested_discharge_mw = max(net, 0.0), max(-net, 0.0)

        if requested_charge_mw > 0:
            # 充电：受额定功率限制
            p = min(requested_charge_mw, self.power_mw)
            # 存入的化学能量受 SOC 上限限制（电网侧功率 × 效率 = 存入能量）
            max_store = (self.energy_max - energy)
            p = min(p, max_store / (self.eta * 1.0))
            charge = max(p, 0.0)
            energy += charge * self.eta * 1.0    # 按单向效率折算入池
        elif requested_discharge_mw > 0:
            # 放电：受额定功率限制
            p = min(requested_discharge_mw, self.power_mw)
            # 可放出的外部电量受 SOC 下限限制（池内可用能量 × 效率）
            max_release = (energy - self.energy_min)
            p = min(p, max_release * self.eta / 1.0)
            discharge = max(p, 0.0)
            energy -= discharge / self.eta * 1.0    # 按单向效率折算出池

        # 数值兜底：能量严格钳在 [min, max] 内
        energy = min(max(energy, self.energy_min), self.energy_max)
        # 回写 SOC（有效容量为 0 时置 0，避免除零）
        self.state.soc = energy / self.capacity_mwh if self.capacity_mwh > 0 else 0.0
        self.state.charge_mw = charge
        self.state.discharge_mw = discharge
        # 统计累计吞吐量与等效循环次数（供寿命/衰减估算）
        self.throughput_mwh += discharge
        self.cycles = self.throughput_mwh / (self.capacity_mwh + 1e-9)
        return self.state


def battery_life_degradation(spec: BatterySpec, cycles_per_year: float) -> float:
    """按年循环次数估算年容量衰减比例（相对循环寿命）。"""
    # 年衰减 = 年循环次数 / 循环寿命，封顶 5%
    return min(cycles_per_year / max(spec.cycle_life, 1), 0.05)


def peak_demand_charge(load_mw: np.ndarray, demand_charge_per_mw: float) -> tuple[float, float]:
    """需量管理：返回 (最大需量 MW, 需量电费 元)。

    仅做计算，实际削减由策略层（削峰/储能）完成。
    """
    # 最大需量取负荷序列峰值；需量电费 = 峰值 × 单位需量电价
    peak = float(np.max(load_mw)) if len(load_mw) else 0.0
    return peak, peak * demand_charge_per_mw
