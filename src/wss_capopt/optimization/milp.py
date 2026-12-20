"""基于 Pyomo 的 MILP 经济调度（单位容量 / 代表场景）.

模型规模控制：默认使用"代表日"（如 4 个季节典型日 × 24h = 96 时段）做 MILP，
而非直接 8760 全景，避免求解过慢。

目标函数（默认 max 净收益）：
    max  Σ_t [ price_export·exp_t - price_import·imp_t ]
    受约束：
        gen_t + imp_t + dis_t = load_t + chg_t + exp_t + curtail_t   (功率平衡)
        soc_t = soc_{t-1} + η_c·chg_t - dis_t/η_d                     (SOC 演进)

若未装 Pyomo/highspy，``solve_dispatch_milp`` 会抛出 ImportError 并提示
改用 capacity_scan.capacity_scan。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class MILPResult:
    charge_mw: np.ndarray
    discharge_mw: np.ndarray
    soc: np.ndarray
    import_mw: np.ndarray
    export_mw: np.ndarray
    curtail_mw: np.ndarray
    objective: float
    status: str


def solve_dispatch_milp(
    *,
    wind_mw: np.ndarray,
    pv_mw: np.ndarray,
    load_mw: np.ndarray,
    battery_capacity_mwh: float,
    battery_power_mw: float,
    price_import: np.ndarray | float = 0.65,
    price_export: np.ndarray | float = 0.35,
    round_trip_efficiency: float = 0.88,
    soc_min: float = 0.10,
    soc_max: float = 0.90,
    initial_soc: float = 0.50,
    export_limit_mw: float | None = None,
) -> MILPResult:
    """给定固定容量，求最优经济调度（线性规划，无需整数变量）。

    注：本模型为 LP（连续变量），MILP 整数部分留给"机组启停/投资 0-1"扩展；
    当前先用 LP 版本对标，命名保留 milp 以便后续加 0-1 变量。
    """
    try:
        import pyomo.environ as pyo
    except ImportError as exc:  # pragma: no cover - 环境相关
        raise ImportError(
            "需要 Pyomo + highspy 求解器：pip install pyomo highspy。"
            "未安装时可退回 optimization.capacity_scan 做规则调度扫描。"
        ) from exc

    n = len(load_mw)
    pi = np.broadcast_to(np.asarray(price_import, dtype=float), (n,)).tolist()
    pe = np.broadcast_to(np.asarray(price_export, dtype=float), (n,)).tolist()
    wind = np.asarray(wind_mw, dtype=float)
    pv = np.asarray(pv_mw, dtype=float)
    load = np.asarray(load_mw, dtype=float)

    m = pyo.ConcreteModel()
    m.T = pyo.RangeSet(0, n - 1)

    m.chg = pyo.Var(m.T, bounds=(0, battery_power_mw))
    m.dis = pyo.Var(m.T, bounds=(0, battery_power_mw))
    m.imp = pyo.Var(m.T, bounds=(0, None))
    limit = float(export_limit_mw) if export_limit_mw is not None else 1e9
    m.exp = pyo.Var(m.T, bounds=(0, limit))
    m.cur = pyo.Var(m.T, bounds=(0, None))
    m.soc = pyo.Var(m.T, bounds=(battery_capacity_mwh * soc_min, battery_capacity_mwh * soc_max))

    eta = np.sqrt(round_trip_efficiency)

    def balance_rule(m, t):
        return wind[t] + pv[t] + m.imp[t] + m.dis[t] == load[t] + m.chg[t] + m.exp[t] + m.cur[t]

    def soc_rule(m, t):
        if t == 0:
            return m.soc[t] == battery_capacity_mwh * initial_soc + eta * m.chg[t] - m.dis[t] / eta
        return m.soc[t] == m.soc[t - 1] + eta * m.chg[t] - m.dis[t] / eta

    m.balance = pyo.Constraint(m.T, rule=balance_rule)
    m.soc_balance = pyo.Constraint(m.T, rule=soc_rule)

    def obj_rule(m):
        return sum(pe[t] * 1e3 * m.exp[t] - pi[t] * 1e3 * m.imp[t] for t in m.T)

    m.obj = pyo.Objective(rule=obj_rule, sense=pyo.maximize)

    solver = pyo.SolverFactory("highs")
    results = solver.solve(m)

    status = str(results.solver.termination_condition)
    # 求解未达最优时必须显式报错（不许把非最优/空解当成结果返回）。
    # 调用方（如 MPC）会捕获该异常并降级为规则策略，且降级会发 RuntimeWarning。
    if status not in ("optimal", "locallyOptimal"):
        raise RuntimeError(f"MILP 求解未达最优：{status}（求解器可用性/模型规模需排查）")
    return MILPResult(
        charge_mw=np.array([pyo.value(m.chg[t]) for t in m.T]),
        discharge_mw=np.array([pyo.value(m.dis[t]) for t in m.T]),
        soc=np.array([pyo.value(m.soc[t]) for t in m.T]),
        import_mw=np.array([pyo.value(m.imp[t]) for t in m.T]),
        export_mw=np.array([pyo.value(m.exp[t]) for t in m.T]),
        curtail_mw=np.array([pyo.value(m.cur[t]) for t in m.T]),
        objective=pyo.value(m.obj),
        status=status,
    )
