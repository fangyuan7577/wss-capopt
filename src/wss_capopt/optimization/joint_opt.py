"""容量-运行联合优化（真正的 MILP：0-1 投资变量 + 代表日降规模）.

与 `milp.py` 的区别：
    * `milp.py`      = 给定容量，求最优调度（**LP**，连续变量）
    * 本模块         = 容量也是决策变量，用 **0-1 档位选择**（**MILP**），
                       在"投资成本 vs 运行收益"之间做真正的权衡

建模要点
--------
1. **离散投资决策**：风光储各有若干候选容量档位，用二进制 y_k ∈ {0,1} 选择，
   容量 = Σ_k level_k · y_k（同一资源最多选一档，用 Σ_k y_k ≤ 1 保证）。
2. **代表日降规模**：把全年压成 D 个"代表日"（每季一个典型日 × 24h），
   每个代表日带权重 w_d（权重之和 = 365 天），目标函数按权重放大到全年。
3. **年化投资**：用资本回收系数 CRF 把一次性 CAPEX 摊成等额年成本，
   使目标函数成为"年净收益"，与恒定年现金流下的 NPV 最大化等价：
        CRF = r(1+r)^n / ((1+r)^n - 1)
4. **储能耦合**：储能容量/功率随 0-1 选择线性缩放；未建储能则充放被压为 0。
5. **SOC 循环**：每个代表日要求首尾 SOC 相等（prev(t=0) 视为当日末时段），
   防止模型用"跨日白嫖电量"造假收益。

若未装 Pyomo/highspy，`solve_joint_capacity_milp` 会抛 ImportError 并提示降级方案。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import EconomicParams


# --------------------------------------------------------------------------- #
# 结果容器
# --------------------------------------------------------------------------- #
@dataclass
class JointOptResult:
    """联合优化结果。"""

    wind_mw: float
    pv_mw: float
    battery_mwh: float
    battery_power_mw: float
    capex: float
    annual_net_benefit: float        # 年化净收益（元/年，已扣运维与年化投资）
    annual_revenue: float            # 年售电/购电净收入（元/年）
    annual_opex: float
    annualized_capex: float
    crf: float
    curtailment_rate: float
    self_sufficiency: float
    status: str
    objective: float                 # 求解器目标值（= annual_net_benefit）
    # 环境收益（仅当 include_environmental=True 时非零，默认 0）
    annual_carbon_benefit: float = 0.0   # 碳减排收益（元/年）
    annual_green_cert_benefit: float = 0.0  # 绿证收益（元/年）
    # 每个代表日的逐时调度（list，元素为 dict）
    dispatch_by_day: list[dict] = field(default_factory=list)


def capital_recovery_factor(rate: float, years: int) -> float:
    """资本回收系数 CRF = r(1+r)^n / ((1+r)^n - 1)；r=0 时退化为 1/n。"""
    if rate <= 0:
        return 1.0 / years                  # 零折现率：简单均摊
    # 标准年金现值系数的倒数
    f = (1.0 + rate) ** years
    return rate * f / (f - 1.0)


# --------------------------------------------------------------------------- #
# 代表日构建
# --------------------------------------------------------------------------- #
def build_representative_days(
    wind_unit: np.ndarray,
    pv_unit: np.ndarray,
    load_mw: np.ndarray,
    n_days: int = 4,
    hours_per_day: int = 24,
) -> dict:
    """把全年逐时序列按"季节分段取平均"压成 n_days 个代表日。

    参数
    ----
    wind_unit, pv_unit : 每 MW 装机的归一化出力（0~1），长度需为整年
    load_mw            : 逐时负荷（MW）
    n_days             : 代表日数量（默认 4 = 四季）
    hours_per_day      : 每日小时数（默认 24）

    返回
    ----
    dict:
        wind  : (n_days, hours_per_day)
        pv    : (n_days, hours_per_day)
        load  : (n_days, hours_per_day)
        weights : (n_days,)  各代表日代表的天数，总和 = 365
    """
    wind_unit = np.asarray(wind_unit, dtype=float)
    pv_unit = np.asarray(pv_unit, dtype=float)
    load = np.asarray(load_mw, dtype=float)
    total_hours = len(load)
    if len(wind_unit) != total_hours or len(pv_unit) != total_hours:
        raise ValueError("wind/pv/load 长度必须一致")
    if total_hours % hours_per_day != 0:
        raise ValueError("序列长度必须是 hours_per_day 的整数倍")

    n_full_days = total_hours // hours_per_day
    # 先按日重排成 (天, 小时) 矩阵
    W = wind_unit.reshape(n_full_days, hours_per_day)
    P = pv_unit.reshape(n_full_days, hours_per_day)
    L = load.reshape(n_full_days, hours_per_day)

    # 均分到 n_days 个连续段，段内取平均 => 代表日
    segments = np.array_split(np.arange(n_full_days), n_days)
    # 每段内按小时列取平均，得到该代表日的 24 小时形状
    wind_d = np.array([W[seg].mean(axis=0) for seg in segments])
    pv_d = np.array([P[seg].mean(axis=0) for seg in segments])
    load_d = np.array([L[seg].mean(axis=0) for seg in segments])
    # 各代表日代表的天数，归一化到全年 365 天
    weights = np.array([len(seg) for seg in segments], dtype=float)
    weights = weights / weights.sum() * 365.0

    return {"wind": wind_d, "pv": pv_d, "load": load_d, "weights": weights}


# --------------------------------------------------------------------------- #
# 主体：容量-运行联合 MILP
# --------------------------------------------------------------------------- #
def solve_joint_capacity_milp(
    *,
    wind_unit_by_day: np.ndarray,   # (D, H) 每 MW 装机归一化出力
    pv_unit_by_day: np.ndarray,     # (D, H)
    load_by_day: np.ndarray,        # (D, H) MW
    day_weights: np.ndarray,        # (D,) 代表天数，和=365
    wind_levels: list[float],       # 候选风电容量档位 (MW)
    pv_levels: list[float],         # 候选光伏容量档位 (MW)
    battery_levels: list[float],    # 候选储能容量档位 (MWh)
    battery_power_ratio: float = 0.5,   # 储能功率 = 容量 × ratio (1/h)
    econ: EconomicParams | None = None,
    price_import: float | np.ndarray | None = None,
    price_export: float | np.ndarray | None = None,
    round_trip_efficiency: float = 0.88,
    soc_min_frac: float = 0.10,
    soc_max_frac: float = 0.90,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
    time_limit_s: float = 120.0,
    include_environmental: bool = False,
) -> JointOptResult:
    """求解"风光储容量-运行"联合优化（MILP）。

    决策变量：
        y_wind[k], y_pv[k], y_bat[k] ∈ {0,1}   —— 容量档位选择
        chg[d,t], dis[d,t], imp[d,t], exp[d,t], cur[d,t], soc[d,t] —— 逐时段运行

    目标（max 年净收益）：
        Σ_d w_d Σ_t [pe·exp - pi·imp]
        - opex_fraction · capex
        - CRF · capex
        + （可选，include_environmental=True）环境收益

    include_environmental
    ---------------------
    默认 False —— 目标函数**不含**环境收益，保持既有口径不变。
    置为 True 时追加两项（均按上网电量计，元/年）：
        * 碳减排收益 = 上网电量(MWh) × 1000 × carbon_factor(kg/kWh) / 1000
                        × carbon_price(元/吨)
        * 绿证收益   = 上网电量(MWh) × green_cert_price(元/MWh)
    注意：只对**上网电量**计环境收益（自用电量的减排收益归属用户侧，本模型不重复计入），
    这是模型边界选择，已在 README 与 FORMULAS 中注明。
    """
    try:
        import pyomo.environ as pyo
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "需要 Pyomo + highspy 求解器：pip install pyomo highspy。"
            "未安装时可退回 optimization.capacity_scan 做规则调度网格扫描（非联合最优）。"
        ) from exc

    if econ is None:
        econ = EconomicParams()
    wind_unit_by_day = np.asarray(wind_unit_by_day, dtype=float)
    pv_unit_by_day = np.asarray(pv_unit_by_day, dtype=float)
    load_by_day = np.asarray(load_by_day, dtype=float)
    day_weights = np.asarray(day_weights, dtype=float)
    D, H = load_by_day.shape

    pi = econ.price_import if price_import is None else price_import
    pe = econ.price_export if price_export is None else price_export
    # 允许逐时段电价（D,H）：若为标量则广播
    pi_arr = np.broadcast_to(np.asarray(pi, dtype=float), (D, H))
    pe_arr = np.broadcast_to(np.asarray(pe, dtype=float), (D, H))

    # 年化系数
    crf = capital_recovery_factor(econ.discount_rate, econ.project_life_years)  # 一次性投资摊成年成本
    capex_w = econ.capex_wind_per_mw
    capex_p = econ.capex_pv_per_mw
    capex_b = econ.capex_storage_per_mwh
    capex_bp = econ.capex_storage_per_mw
    opex_frac = econ.opex_fraction          # 年运维占投资比例

    # 环境收益单价（元/MWh，仅对上网电量计）
    #   碳减排：carbon_factor kg/kWh × price 元/吨 => 元/kWh = factor/1000 × price
    #           => 元/MWh = factor/1000 × price × 1000 = factor × price
    carbon_per_mwh = econ.carbon_factor_kg_per_kwh * econ.carbon_price_per_ton   # 元/MWh
    gc_per_mwh = econ.green_cert_price_per_mwh                                    # 元/MWh
    env_per_mwh = (carbon_per_mwh + gc_per_mwh) if include_environmental else 0.0

    eta = np.sqrt(round_trip_efficiency)    # 单向效率

    m = pyo.ConcreteModel()
    m.D = pyo.RangeSet(0, D - 1)            # 代表日集合
    m.H = pyo.RangeSet(0, H - 1)            # 每日时段集合
    m.KW = pyo.RangeSet(0, len(wind_levels) - 1)     # 风电档位集合
    m.KP = pyo.RangeSet(0, len(pv_levels) - 1)       # 光伏档位集合
    m.KB = pyo.RangeSet(0, len(battery_levels) - 1)  # 储能档位集合

    # ---- 0-1 投资决策 ----
    m.yw = pyo.Var(m.KW, domain=pyo.Binary)
    m.yp = pyo.Var(m.KP, domain=pyo.Binary)
    m.yb = pyo.Var(m.KB, domain=pyo.Binary)
    # 同一资源最多选一个档位（互斥选择）
    m.c_wind = pyo.Constraint(expr=sum(m.yw[k] for k in m.KW) <= 1)
    m.c_pv = pyo.Constraint(expr=sum(m.yp[k] for k in m.KP) <= 1)
    m.c_bat = pyo.Constraint(expr=sum(m.yb[k] for k in m.KB) <= 1)

    # 容量 = Σ 档位值 × 0-1 选择（线性表达式，随决策变量变化）
    cap_wind = sum(wind_levels[k] * m.yw[k] for k in m.KW)     # MW，线性表达式
    cap_pv = sum(pv_levels[k] * m.yp[k] for k in m.KP)
    cap_bat = sum(battery_levels[k] * m.yb[k] for k in m.KB)   # MWh

    # ---- 运行变量 ----
    m.chg = pyo.Var(m.D, m.H, bounds=(0, None))
    m.dis = pyo.Var(m.D, m.H, bounds=(0, None))
    imp_ub = float(import_limit_mw) if import_limit_mw is not None else None
    m.imp = pyo.Var(m.D, m.H, bounds=(0, imp_ub))
    exp_ub = float(export_limit_mw) if export_limit_mw is not None else 1e6
    m.exp = pyo.Var(m.D, m.H, bounds=(0, exp_ub))
    m.cur = pyo.Var(m.D, m.H, bounds=(0, None))
    m.soc = pyo.Var(m.D, m.H, bounds=(0, None))

    # 受电容量受限时允许失负荷（高惩罚计入目标），否则不加该变量。
    # 惩罚须高于任何可能购电价（峰电价可达 1.2 元/kWh=1200 元/MWh），否则会误甩负荷。
    # pi_arr 单位元/kWh，×1e3 换成元/MWh 再取 100 倍余量。
    limited_import = import_limit_mw is not None
    if limited_import:
        m.uns = pyo.Var(m.D, m.H, bounds=(0, None))
        unserved_penalty = max(1.0e3, 100.0 * float(np.max(pi_arr)) * 1e3)
    else:
        m.uns = None
        unserved_penalty = 0.0

    # ---- 约束 ----
    def balance_rule(m, d, t):
        # 该时段风光实际出力 = 单位出力 × 已选容量
        wind_gen = wind_unit_by_day[d, t] * cap_wind
        pv_gen = pv_unit_by_day[d, t] * cap_pv
        # 功率平衡：供给（风光+购电+放电+失负荷）= 需求（负荷+充电+上网+弃电）
        if m.uns is not None:
            return (wind_gen + pv_gen + m.imp[d, t] + m.dis[d, t] + m.uns[d, t]
                    == load_by_day[d, t] + m.chg[d, t] + m.exp[d, t] + m.cur[d, t])
        return wind_gen + pv_gen + m.imp[d, t] + m.dis[d, t] == load_by_day[d, t] + m.chg[d, t] + m.exp[d, t] + m.cur[d, t]

    # 充放功率上限：chg ≤ battery_power_ratio * cap_bat
    m.chg_power = pyo.Constraint(m.D, m.H, rule=lambda m, d, t: m.chg[d, t] <= battery_power_ratio * cap_bat)
    m.dis_power = pyo.Constraint(m.D, m.H, rule=lambda m, d, t: m.dis[d, t] <= battery_power_ratio * cap_bat)

    # SOC 上/下限随容量缩放
    m.soc_hi = pyo.Constraint(m.D, m.H, rule=lambda m, d, t: m.soc[d, t] <= soc_max_frac * cap_bat)
    m.soc_lo = pyo.Constraint(m.D, m.H, rule=lambda m, d, t: m.soc[d, t] >= soc_min_frac * cap_bat)

    # SOC 演进 + 当日首尾一致（循环）
    def soc_rule(m, d, t):
        # SOC 演进；t=0 时引用当日末时段，形成"日循环"（首尾 SOC 相等）
        if t == 0:
            prev = m.soc[d, H - 1]  # 当日末时段作为"前一时段"，保证日循环
        else:
            prev = m.soc[d, t - 1]
        return m.soc[d, t] == prev + eta * m.chg[d, t] - m.dis[d, t] / eta

    m.balance = pyo.Constraint(m.D, m.H, rule=balance_rule)
    m.soc_balance = pyo.Constraint(m.D, m.H, rule=soc_rule)

    # 说明：储能采用"日循环"建模——首尾 SOC 必须相等（见 soc_rule 中 t=0 引用末时段），
    # 因此模型无法靠"初始电量白嫖"或"跨日转移"造假收益，SOC 只受上下限约束，
    # 具体充放时序完全由优化器在窗口内决定。

    # ---- 目标：年净收益 ----
    def obj_rule(m):
        # 运行净收益（按代表日权重折到全年，电价元/kWh × 1e3 换元/MWh）
        operating = sum(
            day_weights[d] * (
                pe_arr[d, t] * 1e3 * m.exp[d, t] - pi_arr[d, t] * 1e3 * m.imp[d, t]
            )
            for d in m.D for t in m.H
        )
        if m.uns is not None:
            # 扣除失负荷惩罚
            operating -= unserved_penalty * sum(
                day_weights[d] * m.uns[d, t] for d in m.D for t in m.H
            )
        # 环境收益：仅对上网电量计（env_per_mwh=0 时该项为 0，等价于不加）
        if env_per_mwh:
            env = env_per_mwh * sum(day_weights[d] * m.exp[d, t] for d in m.D for t in m.H)
        else:
            env = 0.0
        capex = (
            capex_w * cap_wind
            + capex_p * cap_pv
            + capex_b * cap_bat
            + capex_bp * battery_power_ratio * cap_bat
        )
        # 年净收益 = 运行净收益 + 环境收益 - 年运维 - 年化投资
        return operating + env - opex_frac * capex - crf * capex

    m.obj = pyo.Objective(rule=obj_rule, sense=pyo.maximize)

    # ---- 求解 ----
    solver = pyo.SolverFactory("highs")
    try:
        solver.options["time_limit"] = time_limit_s
    except Exception:
        pass
    results = solver.solve(m)
    status = str(results.solver.termination_condition)
    # 求解未达最优必须显式报错（不许把不可行/超时/空解当结果返回，见 AGENTS 四.6）。
    if status not in ("optimal", "locallyOptimal"):
        raise RuntimeError(
            f"联合优化求解未达最优：{status}（可尝试增大 time_limit_s、减少代表日或档位数）"
        )

    # ---- 提取 ----
    def sel(levels, setn, var):
        # 在 0-1 选择变量中找出被选中的档位，返回其容量值
        for k in setn:
            if pyo.value(var[k]) and pyo.value(var[k]) > 0.5:
                return float(levels[int(k)])
        return 0.0

    w_sel = sel(wind_levels, m.KW, m.yw)
    p_sel = sel(pv_levels, m.KP, m.yp)
    b_sel = sel(battery_levels, m.KB, m.yb)
    b_power = battery_power_ratio * b_sel   # 储能功率 = 容量 × 比例

    # 汇总投资、年运维与年化投资
    capex_total = (
        capex_w * w_sel + capex_p * p_sel + capex_b * b_sel + capex_bp * b_power
    )
    annual_opex = opex_frac * capex_total
    annualized_capex = crf * capex_total

    # 运行统计（按权重汇总到全年）
    total_gen = 0.0
    total_cur = 0.0
    total_load = 0.0
    total_imp = 0.0
    total_exp = 0.0
    total_rev = 0.0
    dispatch_by_day = []
    for d in range(D):
        wgt = day_weights[d]   # 该代表日代表的天数
        day_gen = wind_unit_by_day[d] * w_sel + pv_unit_by_day[d] * p_sel   # 当日逐时发电
        day_cur = np.array([pyo.value(m.cur[d, t]) for t in range(H)])
        day_imp = np.array([pyo.value(m.imp[d, t]) for t in range(H)])
        day_chg = np.array([pyo.value(m.chg[d, t]) for t in range(H)])
        day_dis = np.array([pyo.value(m.dis[d, t]) for t in range(H)])
        day_exp = np.array([pyo.value(m.exp[d, t]) for t in range(H)])
        day_soc = np.array([pyo.value(m.soc[d, t]) for t in range(H)])
        day_uns = (
            np.array([pyo.value(m.uns[d, t]) for t in range(H)]) if m.uns is not None
            else np.zeros(H)
        )
        # 按天数权重累加到全年统计
        total_gen += wgt * day_gen.sum()
        total_cur += wgt * day_cur.sum()
        total_load += wgt * load_by_day[d].sum()
        total_imp += wgt * day_imp.sum()
        total_exp += wgt * day_exp.sum()
        total_rev += wgt * float(
            np.sum(pe_arr[d] * day_exp * 1e3 - pi_arr[d] * day_imp * 1e3)
        )
        dispatch_by_day.append(
            {
                "day": d,
                "weight_days": wgt,
                "wind_mw": wind_unit_by_day[d] * w_sel,
                "pv_mw": pv_unit_by_day[d] * p_sel,
                "load_mw": load_by_day[d].copy(),
                "charge_mw": day_chg,
                "discharge_mw": day_dis,
                "import_mw": day_imp,
                "export_mw": day_exp,
                "curtail_mw": day_cur,
                "soc_mwh": day_soc,
                "unserved_mw": day_uns,
            }
        )

    curtailment_rate = total_cur / total_gen if total_gen > 0 else 0.0      # 弃电率
    self_sufficiency = 1.0 - total_imp / total_load if total_load > 0 else 0.0  # 自给率
    annual_net = pyo.value(m.obj)   # 目标值即年净收益
    # 环境收益明细（未开启时为 0，便于对账）
    annual_carbon = carbon_per_mwh * total_exp if include_environmental else 0.0
    annual_gc = gc_per_mwh * total_exp if include_environmental else 0.0

    return JointOptResult(
        wind_mw=w_sel,
        pv_mw=p_sel,
        battery_mwh=b_sel,
        battery_power_mw=b_power,
        capex=capex_total,
        annual_net_benefit=annual_net,
        annual_revenue=total_rev,
        annual_opex=annual_opex,
        annualized_capex=annualized_capex,
        crf=crf,
        curtailment_rate=curtailment_rate,
        self_sufficiency=self_sufficiency,
        status=status,
        objective=annual_net,
        annual_carbon_benefit=annual_carbon,
        annual_green_cert_benefit=annual_gc,
        dispatch_by_day=dispatch_by_day,
    )
