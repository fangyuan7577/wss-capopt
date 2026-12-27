"""容量优化：MILP 经济调度 + 容量扫描.

    milp       基于 Pyomo 的线性规划容量/调度模型（储能充放电、上网/购电、弃电）
    capacity_scan   给定候选容量网格，扫描后按 NPV/LCOE/自给率 选优

设计意图：
    * 用"代表日/代表场景"降低 MILP 规模（8760 直接进 MILP 很慢）
    * 目标函数：max NPV（可切换 min LCOE / max 自给率）
    * 若未安装 Pyomo 求解器，则退回"规则调度 + 网格扫描"作为对比基线
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

import numpy as np

from ..config import BatterySpec, EconomicParams
from ..dispatch.rules import dispatch_revenue, simulate_rule_dispatch
from ..economics.metrics import compute_cashflow


@dataclass
class CapacityPoint:
    """一个候选容量方案及其评估结果。"""

    wind_mw: float
    pv_mw: float
    battery_mwh: float
    battery_power_mw: float
    npv: float
    irr: float
    lcoe: float
    curtailment_rate: float
    self_sufficiency: float
    annual_gen_mwh: float


@dataclass
class ScanResult:
    points: list[CapacityPoint] = field(default_factory=list)

    def best_by(self, key: str = "npv") -> CapacityPoint:
        if not self.points:
            raise ValueError("扫描结果为空")
        # 按给定字段取最大值的方案（默认按 NPV）
        return max(self.points, key=lambda p: getattr(p, key))

    def to_matrix(self, x_key: str = "wind_mw", y_key: str = "pv_mw", value: str = "npv"):
        """把扫描结果整理成热力图矩阵（x × y 的 value）。"""
        xs = sorted({getattr(p, x_key) for p in self.points})   # 横轴取值（去重排序）
        ys = sorted({getattr(p, y_key) for p in self.points})   # 纵轴取值（去重排序）
        m = np.full((len(ys), len(xs)), np.nan)                 # 初始化为 NaN 的矩阵
        xi = {v: i for i, v in enumerate(xs)}                   # 值 -> 列索引
        yi = {v: i for i, v in enumerate(ys)}                   # 值 -> 行索引
        for p in self.points:
            # 把每个方案的结果填到对应单元格
            m[yi[getattr(p, y_key)], xi[getattr(p, x_key)]] = getattr(p, value)
        return xs, ys, m


def evaluate_capacity_point(
    *,
    wind_mw: float,
    pv_mw: float,
    battery_mwh: float,
    battery_power_mw: float,
    wind_unit_mw_series: np.ndarray,
    pv_unit_mw_series: np.ndarray,
    load_mw: np.ndarray,
    econ: EconomicParams | None = None,
    battery_spec: BatterySpec | None = None,
    price_import: np.ndarray | float | None = None,
    price_export: np.ndarray | float | None = None,
    include_environmental: bool = False,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
) -> CapacityPoint:
    """评估单个容量方案（用规则调度做运行仿真，再算经济指标）。"""
    if econ is None:
        econ = EconomicParams()
    if battery_spec is None:
        battery_spec = BatterySpec()
    # 单位容量出力曲线 × 装机容量 = 实际逐时出力
    wind = wind_unit_mw_series * wind_mw
    pv = pv_unit_mw_series * pv_mw

    # 电价：显式值优先，否则用经济参数中的默认值
    pi = econ.price_import if price_import is None else price_import
    pe = econ.price_export if price_export is None else price_export

    # 规则调度仿真（得到逐时运行与经济量）
    res = simulate_rule_dispatch(
        wind_mw=wind,
        pv_mw=pv,
        load_mw=load_mw,
        battery_capacity_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        battery_spec=battery_spec,
        price_import=pi,
        price_export=pe,
        export_limit_mw=export_limit_mw,
        import_limit_mw=import_limit_mw,
    )

    # 初始投资：风电/光伏按 MW 计，储能按能量 + 功率两部分计
    capex = (
        wind_mw * econ.capex_wind_per_mw
        + pv_mw * econ.capex_pv_per_mw
        + battery_mwh * econ.capex_storage_per_mwh
        + battery_power_mw * econ.capex_storage_per_mw
    )
    yearly_net = dispatch_revenue(res, pi, pe)   # 年净收益（上网售电 - 购电）
    # 环境收益（默认不算；include_environmental=True 时按上网电量追加）
    if include_environmental:
        export_mwh = float(res.grid_export_mwh.sum())
        # 单位上网电量的碳收益 + 绿证收益（元/MWh）
        env_per_mwh = (
            econ.carbon_factor_kg_per_kwh * econ.carbon_price_per_ton
            + econ.green_cert_price_per_mwh
        )
        yearly_net += env_per_mwh * export_mwh
    opex = capex * econ.opex_fraction            # 年运维（按初始投资比例）
    # 第 4 轮：需量电费 + 储能容量衰减成本（默认参数=0 时对既有数值无影响）
    from ..models.storage import battery_life_degradation, peak_demand_charge

    _peak, demand_charge = peak_demand_charge(res.load_mw, econ.demand_charge_per_mw_year)
    opex += demand_charge
    _bat = max(float(battery_mwh), 0.0)
    if _bat > 0:
        _cycles = float(np.sum(res.battery_discharge_mw)) / _bat
        _degr = battery_life_degradation(battery_spec, _cycles)
        opex += _degr * _bat * econ.storage_degradation_cost_per_mwh
    life = econ.project_life_years
    # 构造逐年收益/运维数组（这里假设每年相同）
    yearly_revenue = np.full(life, yearly_net)
    yearly_opex = np.full(life, opex)
    # 发电量逐年衰减（风/光 0.5%，储能 2%）——简化用整体衰减
    annual_energy = np.array(
        [res.annual_gen_mwh * (1.0 - 0.005) ** (y - 1) for y in range(1, life + 1)]
    )

    cf = compute_cashflow(
        capex=capex,
        yearly_revenue=yearly_revenue,
        yearly_opex=yearly_opex,
        annual_energy_mwh=annual_energy,
        discount_rate=econ.discount_rate,
        life_years=life,
    )
    return CapacityPoint(
        wind_mw=wind_mw,
        pv_mw=pv_mw,
        battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        npv=cf.npv,
        irr=cf.irr,
        lcoe=cf.lcoe,
        curtailment_rate=res.curtailment_rate,
        self_sufficiency=res.self_sufficiency,
        annual_gen_mwh=res.annual_gen_mwh,
    )


def capacity_scan(
    *,
    wind_grid: list[float],
    pv_grid: list[float],
    battery_grid: list[float],
    wind_unit_mw_series: np.ndarray,
    pv_unit_mw_series: np.ndarray,
    load_mw: np.ndarray,
    econ: EconomicParams | None = None,
    battery_power_ratio: float = 0.5,  # 储能功率 = 容量 × 该比例（h 的倒数）
    battery_spec: BatterySpec | None = None,
    price_import: np.ndarray | float | None = None,
    price_export: np.ndarray | float | None = None,
    progress: bool = False,
    progress_callback=None,
    include_environmental: bool = False,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
) -> ScanResult:
    """在 wind × pv × battery 三维网格上扫描容量方案。"""
    if econ is None:
        econ = EconomicParams()
    result = ScanResult()
    combos = list(product(wind_grid, pv_grid, battery_grid))   # 三维网格的全部组合
    for i, (w, s, b) in enumerate(combos):
        pt = evaluate_capacity_point(
            wind_mw=w,
            pv_mw=s,
            battery_mwh=b,
            battery_power_mw=b * battery_power_ratio,   # 储能功率按容量比例换算
            wind_unit_mw_series=wind_unit_mw_series,
            pv_unit_mw_series=pv_unit_mw_series,
            load_mw=load_mw,
            econ=econ,
            battery_spec=battery_spec,
            price_import=price_import,
            price_export=price_export,
            include_environmental=include_environmental,
            export_limit_mw=export_limit_mw,
            import_limit_mw=import_limit_mw,
        )
        result.points.append(pt)
        # 打印式进度（每 10 个点一次）
        if progress and (i + 1) % 10 == 0:
            print(f"  scanned {i + 1}/{len(combos)}")
        # 回调式进度（供 CLI/看板进度条）
        if progress_callback is not None:
            progress_callback(i + 1, len(combos), pt)
    return result
