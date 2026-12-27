"""经济性指标：LCOE / NPV / IRR / 回收期 / 现金流.

口径说明（与 pv-calc 保持一致、便于跨项目对标）：
    * 全部为税前、全自有资金口径（不含融资、税盾、折旧）
    * 年净现金流 = 收益 - 运维成本（不含初始投资年）
    * IRR 用二分法求 NPV=0 的折现率（不依赖 scipy/numpy_financial）
    * 折现率统一用 EconomicParams.discount_rate
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

try:  # 优先用共享内核（本地 editable 安装的 powerpath-core）
    from powerpath_core import discounted_payback as _core_discounted_payback
    from powerpath_core import lcoe as _core_lcoe
    from powerpath_core import npv as _core_npv
    from powerpath_core import payback as _core_payback
except ImportError:  # CI / 未安装本地 editable → 回退随包 vendor 副本（同一份 0.1.0 内核）
    from .._vendor.powerpath_core import discounted_payback as _core_discounted_payback
    from .._vendor.powerpath_core import lcoe as _core_lcoe
    from .._vendor.powerpath_core import npv as _core_npv
    from .._vendor.powerpath_core import payback as _core_payback


@dataclass
class CashFlowResult:
    yearly_revenue: np.ndarray        # 各年收益（元）
    yearly_opex: np.ndarray           # 各年运维
    yearly_net: np.ndarray            # 各年净现金流（含初始投资在 year0）
    capex: float
    discount_rate: float
    npv: float
    irr: float
    payback_years: float              # 静态回收期
    discounted_payback: float         # 动态回收期
    lcoe: float                       # 元/kWh


def _npv(cashflows: np.ndarray, rate: float) -> float:
    """NPV，cashflows[0] 为 year0（负=投资）。委托 powerpath-core 内核。"""
    return _core_npv(np.asarray(cashflows, dtype=float).tolist(), rate)


def irr(cashflows: np.ndarray, lo: float = -0.99, hi: float = 5.0, tol: float = 1e-8) -> float:
    """二分法求 IRR。若全为同号（无解）返回 nan。"""
    cashflows = np.asarray(cashflows, dtype=float)
    # 现金流全为同号时 IRR 无经济意义，直接返回 nan
    if np.all(cashflows >= 0) or np.all(cashflows <= 0):
        return float("nan")
    f_lo, f_hi = _npv(cashflows, lo), _npv(cashflows, hi)   # 搜索区间两端的 NPV
    if f_lo * f_hi > 0:
        # 端点无符号变化，退化搜索
        return float("nan")
    # 二分迭代，直到 NPV 足够接近 0
    for _ in range(200):
        mid = 0.5 * (lo + hi)                          # 区间中点
        f_mid = _npv(cashflows, mid)                   # 中点处 NPV
        if abs(f_mid) < tol:
            return mid                                 # 已足够接近零
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid                      # 根在左半区间
        else:
            lo, f_lo = mid, f_mid                      # 根在右半区间
    return 0.5 * (lo + hi)


def payback_period(cashflows: np.ndarray) -> float:
    """静态回收期（年，含首年投资）。委托 powerpath-core 内核（未回本返回 inf）。"""
    return _core_payback(np.asarray(cashflows, dtype=float).tolist())


def discounted_payback_period(cashflows: np.ndarray, rate: float) -> float:
    """动态（折现）回收期。委托 powerpath-core 内核（未回本返回 inf）。"""
    return _core_discounted_payback(np.asarray(cashflows, dtype=float).tolist(), rate)


def lcoe(
    capex: float,
    annual_opex: np.ndarray | float,
    annual_energy_mwh: np.ndarray | float,
    discount_rate: float,
    life_years: int,
) -> float:
    """平准化度电成本（元/kWh）。

    LCOE = Σ (Capex_t + Opex_t)/(1+r)^t / Σ Energy_t/(1+r)^t

    折现期与 ``compute_cashflow`` / ``_npv`` **保持一致**：t=0 是投资年
    （仅 capex、无运维无发电），运营年为 t=1..n。因此运维与发电量按
    (1+r)^1..(1+r)^n 折现，而 capex 不折现。

    这样当电价恰好等于 LCOE 时，NPV 必然为 0、IRR 等于折现率，
    三个指标口径自洽（见 validation/self_check.py）。
    """
    opex = np.broadcast_to(np.asarray(annual_opex, dtype=float), (life_years,)).copy()
    energy_mwh = np.broadcast_to(np.asarray(annual_energy_mwh, dtype=float), (life_years,)).copy()
    energy_kwh = energy_mwh * 1e3                   # MWh -> kWh（单位换算在适配层做）
    return _core_lcoe(capex, opex.tolist(), energy_kwh.tolist(), discount_rate)


def compute_cashflow(
    *,
    capex: float,
    yearly_revenue: np.ndarray,
    yearly_opex: np.ndarray,
    annual_energy_mwh: np.ndarray | float,
    discount_rate: float,
    life_years: int,
) -> CashFlowResult:
    """组装现金流并计算 NPV / IRR / 回收期 / LCOE。"""
    yearly_revenue = np.asarray(yearly_revenue, dtype=float)
    yearly_opex = np.asarray(yearly_opex, dtype=float)
    net_years = yearly_revenue - yearly_opex        # 运营年净现金流
    # 第 0 年为负投资，其后为运营净现金流
    cashflows = np.concatenate(([-capex], net_years))

    return CashFlowResult(
        yearly_revenue=yearly_revenue,
        yearly_opex=yearly_opex,
        yearly_net=cashflows,
        capex=float(capex),
        discount_rate=discount_rate,
        npv=_npv(cashflows, discount_rate),
        irr=irr(cashflows),
        payback_years=payback_period(cashflows),
        discounted_payback=discounted_payback_period(cashflows, discount_rate),
        lcoe=lcoe(capex, yearly_opex, annual_energy_mwh, discount_rate, life_years),
    )
