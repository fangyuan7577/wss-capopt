"""基于 Pyomo 的 MILP 经济调度（单位容量 / 代表场景）.

模型规模控制：默认使用"代表日"（如 4 个季节典型日 × 24h = 96 时段）做 MILP，
而非直接 8760 全景，避免求解过慢。

目标函数（默认 max 净收益）：
    max  Σ_t [ price_export·exp_t - price_import·imp_t ]
    受约束：
        gen_t + imp_t + dis_t + uns_t = load_t + chg_t + exp_t + curtail_t  (功率平衡)
        soc_t = soc_{t-1} + η_c·chg_t - dis_t/η_d                           (SOC 演进)

模型性质
--------
默认求解为 **LP**（连续变量，快）。当传入 ``unit_commitment=True`` 时加入 0-1 整数变量，
升级为真正的 **MILP**：

    u_chg[t], u_dis[t] ∈ {0,1}   —— 充、放互斥（同一时刻不能既充又放，避免同时充放套利）
    u_imp[t], u_exp[t] ∈ {0,1}   —— 购、售互斥（同一时刻不能既买电又卖电）

    chg[t] ≤ P·u_chg[t],   dis[t] ≤ P·u_dis[t],   u_chg[t]+u_dis[t] ≤ 1
    imp[t] ≤ M·u_imp[t],   exp[t] ≤ L·u_exp[t],   u_imp[t]+u_exp[t] ≤ 1

启停（互斥开合）在物理上更真实，但会显著增加求解时间。默认关闭，保持既有 LP 口径。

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
    unserved_mw: np.ndarray | None = None   # 受电容量不足时的失负荷（无 import 上限时为 0）
    # 0-1 启停状态（仅在 unit_commitment=True 时返回；否则为 None）
    u_charge: np.ndarray | None = None
    u_discharge: np.ndarray | None = None
    u_import: np.ndarray | None = None
    u_export: np.ndarray | None = None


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
    import_limit_mw: float | None = None,
    unit_commitment: bool = False,
) -> MILPResult:
    """给定固定容量，求最优经济调度。

    unit_commitment=True 时加入 0-1 互斥变量（充放互斥 + 购售互斥），成为真正的 MILP；
    否则为纯 LP。默认 False，保持既有口径与速度。
    """
    try:
        import pyomo.environ as pyo
    except ImportError as exc:  # pragma: no cover - 环境相关
        raise ImportError(
            "需要 Pyomo + highspy 求解器：pip install pyomo highspy。"
            "未安装时可退回 optimization.capacity_scan 做规则调度扫描。"
        ) from exc

    n = len(load_mw)
    # 把电价广播到每个时段（元/kWh）
    pi = np.broadcast_to(np.asarray(price_import, dtype=float), (n,)).tolist()
    pe = np.broadcast_to(np.asarray(price_export, dtype=float), (n,)).tolist()
    wind = np.asarray(wind_mw, dtype=float)
    pv = np.asarray(pv_mw, dtype=float)
    load = np.asarray(load_mw, dtype=float)

    m = pyo.ConcreteModel()
    m.T = pyo.RangeSet(0, n - 1)   # 时段集合 0..n-1

    # 决策变量：充/放功率受额定功率约束
    m.chg = pyo.Var(m.T, bounds=(0, battery_power_mw))
    m.dis = pyo.Var(m.T, bounds=(0, battery_power_mw))
    # 购电变量：有受电上限时用上限，否则无上限
    imp_ub = float(import_limit_mw) if import_limit_mw is not None else None
    m.imp = pyo.Var(m.T, bounds=(0, imp_ub))
    # 上网变量：无上网限额时用一个大数代替 ∞
    limit = float(export_limit_mw) if export_limit_mw is not None else 1e9
    m.exp = pyo.Var(m.T, bounds=(0, limit))
    m.cur = pyo.Var(m.T, bounds=(0, None))   # 弃电
    # SOC 变量按其可用上下限约束
    m.soc = pyo.Var(m.T, bounds=(battery_capacity_mwh * soc_min, battery_capacity_mwh * soc_max))

    # 受电容量受限时，允许电网少供（失负荷），需引入 unserved 变量并计入平衡式；
    # 失负荷按一个**远高于任何可能购电价**的高惩罚成本计入目标，避免优化器用"甩负荷"替代购电。
    # 注意：不能写死 1e3——峰电价可达 1.2 元/kWh=1200 元/MWh，会盖过惩罚导致误甩负荷。
    # pi 单位是元/kWh，须先 ×1e3 换成元/MWh，再取 100 倍余量。
    # 取 max(1000, 100×最大购电价[元/MWh])，保证甩负荷永远比购电贵。
    limited_import = import_limit_mw is not None
    if limited_import:
        m.uns = pyo.Var(m.T, bounds=(0, None))   # 失负荷变量
        # 失负荷惩罚取 max(1000, 100×最大购电价[元/MWh])，保证永远比购电贵
        unserved_penalty = max(1.0e3, 100.0 * float(max(pi)) * 1e3)
    else:
        m.uns = None
        unserved_penalty = 0.0

    eta = np.sqrt(round_trip_efficiency)   # 单向效率 = 往返效率开方

    def balance_rule(m, t):
        # 功率平衡：供给（风光+购电+放电+失负荷）= 需求（负荷+充电+上网+弃电）
        if m.uns is not None:
            return (wind[t] + pv[t] + m.imp[t] + m.dis[t] + m.uns[t]
                    == load[t] + m.chg[t] + m.exp[t] + m.cur[t])
        return wind[t] + pv[t] + m.imp[t] + m.dis[t] == load[t] + m.chg[t] + m.exp[t] + m.cur[t]

    def soc_rule(m, t):
        # SOC 演进：首步从初始 SOC 起算，之后每步累加（充电×η - 放电/η）
        if t == 0:
            return m.soc[t] == battery_capacity_mwh * initial_soc + eta * m.chg[t] - m.dis[t] / eta
        return m.soc[t] == m.soc[t - 1] + eta * m.chg[t] - m.dis[t] / eta

    m.balance = pyo.Constraint(m.T, rule=balance_rule)
    m.soc_balance = pyo.Constraint(m.T, rule=soc_rule)

    # ---- 可选：0-1 启停（互斥）约束 ----
    if unit_commitment:
        big_m = 1e6   # 大 M 常数
        exp_cap = limit if limit < big_m else big_m
        imp_cap = imp_ub if imp_ub is not None else big_m
        # 0-1 二进制变量：充、放、购、售各自的开关
        m.u_chg = pyo.Var(m.T, domain=pyo.Binary)
        m.u_dis = pyo.Var(m.T, domain=pyo.Binary)
        m.u_imp = pyo.Var(m.T, domain=pyo.Binary)
        m.u_expv = pyo.Var(m.T, domain=pyo.Binary)
        # 功率 ≤ 上限 × 开关（开关为 0 时该方向必须为 0）
        m.c_chg_ub = pyo.Constraint(m.T, rule=lambda m, t: m.chg[t] <= battery_power_mw * m.u_chg[t])
        m.c_dis_ub = pyo.Constraint(m.T, rule=lambda m, t: m.dis[t] <= battery_power_mw * m.u_dis[t])
        # 充放互斥、购售互斥
        m.c_cd_excl = pyo.Constraint(m.T, rule=lambda m, t: m.u_chg[t] + m.u_dis[t] <= 1)
        m.c_imp_ub = pyo.Constraint(m.T, rule=lambda m, t: m.imp[t] <= imp_cap * m.u_imp[t])
        m.c_exp_ub = pyo.Constraint(m.T, rule=lambda m, t: m.exp[t] <= exp_cap * m.u_expv[t])
        m.c_ie_excl = pyo.Constraint(m.T, rule=lambda m, t: m.u_imp[t] + m.u_expv[t] <= 1)
    else:
        m.u_chg = m.u_dis = m.u_imp = m.u_expv = None

    def obj_rule(m):
        # 净收益 = 上网收入 - 购电成本（电价元/kWh × 1e3 换成元/MWh）
        base = sum(pe[t] * 1e3 * m.exp[t] - pi[t] * 1e3 * m.imp[t] for t in m.T)
        if m.uns is not None:
            # 扣除失负荷惩罚
            base -= unserved_penalty * sum(m.uns[t] for t in m.T)
        return base

    m.obj = pyo.Objective(rule=obj_rule, sense=pyo.maximize)

    solver = pyo.SolverFactory("highs")   # HiGHS 求解器
    results = solver.solve(m)

    status = str(results.solver.termination_condition)
    # 求解未达最优时必须显式报错（不许把非最优/空解当成结果返回）。
    # 调用方（如 MPC）会捕获该异常并降级为规则策略，且降级会发 RuntimeWarning。
    if status not in ("optimal", "locallyOptimal"):
        raise RuntimeError(f"MILP 求解未达最优：{status}（求解器可用性/模型规模需排查）")

    def _vals(var):
        # 把 Pyomo 变量逐时段取值转成 numpy（None 保持 None）
        return np.array([pyo.value(var[t]) for t in m.T]) if var is not None else None

    return MILPResult(
        charge_mw=np.array([pyo.value(m.chg[t]) for t in m.T]),
        discharge_mw=np.array([pyo.value(m.dis[t]) for t in m.T]),
        soc=np.array([pyo.value(m.soc[t]) for t in m.T]),
        import_mw=np.array([pyo.value(m.imp[t]) for t in m.T]),
        export_mw=np.array([pyo.value(m.exp[t]) for t in m.T]),
        curtail_mw=np.array([pyo.value(m.cur[t]) for t in m.T]),
        objective=pyo.value(m.obj),
        status=status,
        unserved_mw=(np.array([pyo.value(m.uns[t]) for t in m.T]) if m.uns is not None else None),
        u_charge=_vals(m.u_chg),
        u_discharge=_vals(m.u_dis),
        u_import=_vals(m.u_imp),
        u_export=_vals(m.u_expv),
    )
