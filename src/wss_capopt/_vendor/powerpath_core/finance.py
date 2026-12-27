"""纯财务口径内核（数学原语，无单位假设）。

口径约定（与 wss-capopt / pv-calc 现有实现对得上，见 CONTRACT.md）：
    * 现金流数组 ``cashflows`` 的第 0 位是投资年（负值 = 投资），其后为运营年净现金流；
    * ``rate`` 为小数折现率（如 0.07 表示 7%），``rate <= -1`` 无经济意义；
    * 所有金额、能量单位由调用方保证一致（本模块不做换算）。
"""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np

ArrayLike = Sequence[float] | np.ndarray


def _as_float_array(cashflows: ArrayLike) -> np.ndarray:
    return np.asarray(cashflows, dtype=float).ravel()


def _require_nonempty(cashflows: ArrayLike) -> np.ndarray:
    """把现金流转成一维 float 数组；空输入（长度 0）显式抛 ValueError。

    此前空数组会静默返回 0.0 / inf / nan，口径不可追溯；现统一为显式报错，
    由各仓适配层按需映射（适配层会先做非空检查，见 CONTRACT.md §4）。
    """
    cf = _as_float_array(cashflows)
    if cf.size == 0:
        raise ValueError("现金流数组不能为空")
    return cf


def npv(cashflows: ArrayLike, rate: float) -> float:
    """净现值 NPV：Σ cf_t / (1+rate)^t，t=0..n（t=0 的投资折现因子为 1）。

    ``rate`` 非法（<= -1）时抛 ValueError——哨兵映射（如返回 None）由适配层负责。
    """
    cf = _require_nonempty(cashflows)
    if rate <= -1.0:
        raise ValueError(f"折现率必须 > -1，收到 {rate!r}")
    t = np.arange(len(cf))
    return float(np.sum(cf / (1.0 + rate) ** t))


def payback(cashflows: ArrayLike) -> float:
    """静态回收期（年，含 year0 投资）：累计现金流首次由负转正的年数（线性插值）。

    期内未回本返回 ``inf``；适配层可按需映射为 None。
    """
    cf = _require_nonempty(cashflows)
    cumulative = np.cumsum(cf)
    if len(cumulative) == 0 or cumulative[-1] < 0:
        return float("inf")
    for i in range(1, len(cumulative)):
        if cumulative[i] >= 0 and cumulative[i - 1] < 0:
            denom = cumulative[i] - cumulative[i - 1]
            if denom == 0:
                return float(i)
            frac = -cumulative[i - 1] / denom
            return float((i - 1) + frac)
    # 首年即已回本（cumulative[0] >= 0，即 year0 投资非正）
    return 0.0


def discounted_payback(cashflows: ArrayLike, rate: float) -> float:
    """动态（折现）回收期：把各期现金流按 (1+rate)^t 折现后累计，首次转正的年数。

    ``rate`` 非法（<= -1）时抛 ValueError。未回本返回 ``inf``。
    """
    cf = _require_nonempty(cashflows)
    if rate <= -1.0:
        raise ValueError(f"折现率必须 > -1，收到 {rate!r}")
    t = np.arange(len(cf))
    discounted = cf / (1.0 + rate) ** t
    cumulative = np.cumsum(discounted)
    if len(cumulative) == 0 or cumulative[-1] < 0:
        return float("inf")
    for i in range(1, len(cumulative)):
        if cumulative[i] >= 0 and cumulative[i - 1] < 0:
            denom = cumulative[i] - cumulative[i - 1]
            if denom == 0:
                return float(i)
            frac = -cumulative[i - 1] / denom
            return float((i - 1) + frac)
    return 0.0


def lcoe(
    capex: float,
    opex_yearly: ArrayLike,
    energy_kwh_yearly: ArrayLike,
    rate: float,
) -> float:
    """平准化度电成本 LCOE（元/kWh）。

    LCOE = (capex + Σ opex_t/(1+r)^t) / (Σ energy_t/(1+r)^t)，t=1..n；
    capex 视为 year0、不折现。运维年增长、单位换算（MWh→kWh）由调用方展开/换算后传入。

    ``opex_yearly`` / ``energy_kwh_yearly`` 可以是标量或序列，序列长度即项目年限。
    折现后发电量之和 <= 0 时返回 ``inf``（适配层可映射为 None）。
    """
    if rate <= -1.0:
        raise ValueError(f"折现率必须 > -1，收到 {rate!r}")

    energy = np.atleast_1d(np.asarray(energy_kwh_yearly, dtype=float)).ravel()
    n = len(energy)
    if n == 0:
        raise ValueError("发电量序列不能为空")
    opex = np.broadcast_to(np.asarray(opex_yearly, dtype=float), (n,)).astype(float)
    t = np.arange(1, n + 1)                     # t = 1..n，与现金流口径一致（capex=year0）
    disc = (1.0 + rate) ** t

    discounted_cost = float(capex) + float(np.sum(opex / disc))
    discounted_energy = float(np.sum(energy / disc))
    if discounted_energy <= 0:
        return float("inf")
    return discounted_cost / discounted_energy


def cumulative_cashflow(cashflows: ArrayLike) -> np.ndarray:
    """逐年累计现金流（从 0 开始逐期累加）。

    空输入显式抛 ValueError（与 npv/payback 一致，见 CONTRACT.md §4）。
    """
    return np.cumsum(_require_nonempty(cashflows))


def irr_bisection(
    cashflows: ArrayLike,
    lo: float = -0.99,
    hi: float = 5.0,
    tol: float = 1e-8,
) -> float:
    """二分法求 IRR（仅参考实现 / 新代码可用）。

    现金流全为同号，或搜索区间端点无符号变化时返回 ``nan``。

    注意：pv-calc 现有实现用 ``numpy_financial.irr``（牛顿法，取首个解），
    与本函数在多解/边界项目上可能数值不同，故 pv-calc **不切换到本函数**。
    """
    cf = _require_nonempty(cashflows)
    if np.all(cf >= 0) or np.all(cf <= 0):
        return float("nan")

    def _npv_at(r: float) -> float:
        t = np.arange(len(cf))
        return float(np.sum(cf / (1.0 + r) ** t))

    f_lo, f_hi = _npv_at(lo), _npv_at(hi)
    if f_lo * f_hi > 0:
        return float("nan")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        f_mid = _npv_at(mid)
        if abs(f_mid) < tol:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return 0.5 * (lo + hi)
