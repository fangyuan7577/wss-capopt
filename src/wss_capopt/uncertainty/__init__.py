"""不确定性分析：蒙特卡洛 / 敏感性 / 场景生成.

    monte_carlo         抽样的风速 / 辐照 / 负荷 / 电价，得到 NPV/IRR 分布与 P10/P50/P90
    sensitivity         单因素扰动 + 龙卷风图（tornado）数据
    scenarios(子模块)   场景生成 + KMeans 场景缩减，供两阶段随机规划使用
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .scenarios import (
    ScenarioSet,
    build_scenario_set,
    generate_scenarios,
    perturb_scenario,
    reduce_scenarios,
)


@dataclass
class MonteCarloResult:
    npv_samples: np.ndarray
    irr_samples: np.ndarray
    probability_positive_npv: float
    npv_p10: float
    npv_p50: float
    npv_p90: float
    irr_p10: float
    irr_p50: float
    irr_p90: float


def monte_carlo(
    evaluate_fn,
    n_samples: int = 500,
    *,
    seed: int = 42,
    wind_cv: float = 0.08,
    pv_cv: float = 0.06,
    load_cv: float = 0.05,
    price_cv: float = 0.10,
    base_wind: np.ndarray | None = None,
    base_pv: np.ndarray | None = None,
    base_load: np.ndarray | None = None,
    base_price: float = 0.35,
) -> MonteCarloResult:
    """运行蒙特卡洛：对输入做幅度扰动后调用 ``evaluate_fn`` 得到 NPV/IRR 样本。

    ``evaluate_fn`` 签名：f(wind_mw, pv_mw, load_mw, price_export) -> (npv, irr)
    """
    rng = np.random.default_rng(seed)
    npvs = np.empty(n_samples)
    irrs = np.empty(n_samples)

    for i in range(n_samples):
        # 以 1 为均值的正态乘子，模拟相对波动；下限 0.1 防止出现过小值
        wmul = max(rng.normal(1.0, wind_cv), 0.1)     # 风速乘子
        pmul = max(rng.normal(1.0, pv_cv), 0.1)       # 辐照乘子
        lmul = max(rng.normal(1.0, load_cv), 0.1)     # 负荷乘子
        prmul = max(rng.normal(1.0, price_cv), 0.1)   # 电价乘子

        # 按乘子扰动基准序列（未提供基准的项传 None）
        wind = None if base_wind is None else base_wind * wmul
        pv = None if base_pv is None else base_pv * pmul
        load = None if base_load is None else base_load * lmul
        price = base_price * prmul

        # 调用评估函数得到该样本的 NPV/IRR
        npv, irr = evaluate_fn(wind, pv, load, price)
        npvs[i] = npv
        irrs[i] = irr

    def pct(arr, q):
        # 忽略 NaN 的分位数
        return float(np.nanpercentile(arr, q))

    return MonteCarloResult(
        npv_samples=npvs,
        irr_samples=irrs,
        # NPV > 0 的样本占比即"盈利概率"
        probability_positive_npv=float(np.mean(np.nan_to_num(npvs) > 0)),
        npv_p10=pct(npvs, 10),
        npv_p50=pct(npvs, 50),
        npv_p90=pct(npvs, 90),
        irr_p10=pct(irrs, 10),
        irr_p50=pct(irrs, 50),
        irr_p90=pct(irrs, 90),
    )


@dataclass
class TornadoEntry:
    parameter: str
    low_value: float
    high_value: float
    base_value: float
    npv_low: float
    npv_high: float


def sensitivity_tornado(
    evaluate_fn,
    base_kwargs: dict,
    parameter_ranges: dict[str, tuple[float, float]],
) -> list[TornadoEntry]:
    """单因素敏感性：对每个参数取其低/高值，计算 NPV 变化，形成龙卷风图数据。

    ``evaluate_fn`` 签名：f(**kwargs) -> npv
    """
    evaluate_fn(**base_kwargs)  # 触发一次基线求值，保持既有副作用行为
    entries: list[TornadoEntry] = []
    for name, (lo, hi) in parameter_ranges.items():
        # 仅把当前参数替换为低值/高值，其余保持基准
        kw_lo = dict(base_kwargs, **{name: lo})
        kw_hi = dict(base_kwargs, **{name: hi})
        entries.append(
            TornadoEntry(
                parameter=name,
                low_value=lo,
                high_value=hi,
                base_value=base_kwargs.get(name, float("nan")),
                npv_low=evaluate_fn(**kw_lo),
                npv_high=evaluate_fn(**kw_hi),
            )
        )
    # 按对 NPV 的影响幅度从大到小排序（龙卷风图自上而下）
    entries.sort(key=lambda e: abs(e.npv_high - e.npv_low), reverse=True)
    return entries


__all__ = [
    "MonteCarloResult",
    "TornadoEntry",
    "monte_carlo",
    "sensitivity_tornado",
    "ScenarioSet",
    "build_scenario_set",
    "generate_scenarios",
    "perturb_scenario",
    "reduce_scenarios",
]
