"""PowerPath Core —— 共享财务口径内核。

只收「纯数学、无单位假设」的财务原语：
    - npv(cashflows, rate)
    - payback(cashflows)
    - discounted_payback(cashflows, rate)
    - lcoe(capex, opex_yearly, energy_kwh_yearly, rate)
    - cumulative_cashflow(cashflows)
    - irr_bisection(cashflows)    仅在参考/新代码可用；pv-calc 仍用 numpy_financial.irr
    - units: mw_to_kw / kw_to_mw / mwh_to_kwh / kwh_to_mwh

约束：
    * 函数只接受「已统一」的现金流 / 年度数组，单位由调用方保证；
    * 不做任何单位换算、opex 增长展开、None/inf 哨兵映射——这些放各仓适配层；
    * 不含物理模型、UI、编排，也不含融资/债务/完整税盾。
"""
from __future__ import annotations

from .finance import (
    cumulative_cashflow,
    discounted_payback,
    irr_bisection,
    lcoe,
    npv,
    payback,
)
from .units import kw_to_mw, kwh_to_mwh, mw_to_kw, mwh_to_kwh

__version__ = "0.2.0"

__all__ = [
    "npv",
    "payback",
    "discounted_payback",
    "lcoe",
    "cumulative_cashflow",
    "irr_bisection",
    "mw_to_kw",
    "kw_to_mw",
    "mwh_to_kwh",
    "kwh_to_mwh",
    "__version__",
]
