"""运行策略：规则 / MPC 滚动优化 / 两阶段随机规划.

    RuleStrategy              规则基线（自发自用 + 储能削峰填谷）
    MPCStrategy               模型预测控制：滚动窗口内用 LP/MILP 求解最优储能动作，
                              只执行窗口前若干步，再前移重求（receding horizon）
    TwoStageStochasticStrategy 两阶段随机规划：场景集按概率加权，第二阶段逐场景追索调度

三者输出统一的 ``DispatchResult``，可直接横向对比（见 compare_strategies）。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from ..config import BatterySpec
from ..dispatch.rules import simulate_rule_dispatch
from ..dispatch.simulator import DispatchResult
from ..models.storage import BatterySimulator
from ..scenario import Scenario


class DispatchStrategy(ABC):
    """运行策略基类：给定风光荷与储能，输出 DispatchResult。"""

    name: str = "base"

    @abstractmethod
    def run(self, *, wind_mw, pv_mw, load_mw, battery_capacity_mwh, battery_power_mw) -> DispatchResult:
        raise NotImplementedError


# --------------------------------------------------------------------------- #
# 规则策略
# --------------------------------------------------------------------------- #
class RuleStrategy(DispatchStrategy):
    """规则策略（基线）：自发自用 → 储能削峰填谷 → 余电上网/弃电 → 缺额购电。"""

    name = "rule"

    def __init__(self, battery_spec=None, export_limit_mw=None, import_limit_mw=None,
                 price_import=0.65, price_export=0.35):
        self.battery_spec = battery_spec
        self.export_limit_mw = export_limit_mw
        self.import_limit_mw = import_limit_mw
        self.price_import = price_import
        self.price_export = price_export

    def run(self, *, wind_mw, pv_mw, load_mw, battery_capacity_mwh, battery_power_mw):
        return simulate_rule_dispatch(
            wind_mw=wind_mw,
            pv_mw=pv_mw,
            load_mw=load_mw,
            battery_capacity_mwh=battery_capacity_mwh,
            battery_power_mw=battery_power_mw,
            battery_spec=self.battery_spec,
            export_limit_mw=self.export_limit_mw,
            import_limit_mw=self.import_limit_mw,
            price_import=self.price_import,
            price_export=self.price_export,
        )


# --------------------------------------------------------------------------- #
# MPC 滚动优化
# --------------------------------------------------------------------------- #
@dataclass
class MPCConfig:
    """MPC 滚动窗口参数。"""

    horizon_hours: int = 24      # 预测窗口长度（h）
    solve_every: int = 1         # 每隔多少小时重解一次（>1 可提速）


class MPCStrategy(DispatchStrategy):
    """模型预测控制（滚动优化）策略。

    每个决策点 t：
        1) 取窗口 [t, min(t+H, n))，以当前 SOC 为初值，用 LP 求解窗口内
           最优充放电计划（``optimization.milp.solve_dispatch_milp``）；
        2) 只执行计划的前 ``solve_every`` 步（滚动执行），再前移重求；
        3) 若求解器不可用，退回规则策略（保证可运行）。

    与规则策略相比，MPC 会"向前看"：在知道未来电价/风光的前提下提前调度储能，
    因此在高价时段能更多放电、低价时段更多充电，收益通常不低于规则策略。
    """

    name = "mpc"

    def __init__(
        self,
        config: MPCConfig | None = None,
        price_import=0.65,
        price_export=0.35,
        battery_spec: BatterySpec | None = None,
        export_limit_mw: float | None = None,
        import_limit_mw: float | None = None,
        unit_commitment: bool = False,
    ):
        self.config = config or MPCConfig()
        self.price_import = price_import
        self.price_export = price_export
        self.battery_spec = battery_spec or BatterySpec()
        self.export_limit_mw = export_limit_mw
        self.import_limit_mw = import_limit_mw
        self.unit_commitment = unit_commitment

    def run(self, *, wind_mw, pv_mw, load_mw, battery_capacity_mwh, battery_power_mw):
        wind = np.asarray(wind_mw, dtype=float)
        pv = np.asarray(pv_mw, dtype=float)
        load = np.asarray(load_mw, dtype=float)
        n = len(load)

        # 无储能或超短序列：直接退规则
        if battery_capacity_mwh <= 0 or battery_power_mw <= 0 or n == 0:
            return simulate_rule_dispatch(
                wind_mw=wind, pv_mw=pv, load_mw=load,
                battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
                battery_spec=self.battery_spec, export_limit_mw=self.export_limit_mw,
                import_limit_mw=self.import_limit_mw,
                price_import=self.price_import, price_export=self.price_export,
            )

        try:
            from ..optimization.milp import solve_dispatch_milp
        except Exception as exc:
            # 求解器不可用时退回规则策略，但必须可见（不许静默降级）
            import warnings

            warnings.warn(
                f"MPC 无法加载优化求解器（{exc!r}），已整体降级为规则策略，结果可信度下降。",
                RuntimeWarning,
                stacklevel=2,
            )
            return simulate_rule_dispatch(
                wind_mw=wind, pv_mw=pv, load_mw=load,
                battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
                battery_spec=self.battery_spec, export_limit_mw=self.export_limit_mw,
                import_limit_mw=self.import_limit_mw,
                price_import=self.price_import, price_export=self.price_export,
            )

        H = max(1, int(self.config.horizon_hours))
        step = max(1, int(self.config.solve_every))
        spec = self.battery_spec

        # 状态跟踪
        battery = BatterySimulator(spec, battery_capacity_mwh, battery_power_mw)
        soc_mwh = spec.initial_soc * battery.capacity_mwh

        charge = np.zeros(n)
        discharge = np.zeros(n)
        soc_track = np.zeros(n)
        imp = np.zeros(n)
        exp = np.zeros(n)
        cur = np.zeros(n)
        to_load = np.zeros(n)
        unserved = np.zeros(n)

        # 电价支持标量或逐时数组；逐时数组需按窗口切片，否则长度不匹配
        pi_arr = np.broadcast_to(np.asarray(self.price_import, dtype=float), (n,)) if np.ndim(self.price_import) > 0 else None
        pe_arr = np.broadcast_to(np.asarray(self.price_export, dtype=float), (n,)) if np.ndim(self.price_export) > 0 else None
        pi_scalar = self.price_import
        pe_scalar = self.price_export
        n_fallback = 0
        t = 0
        while t < n:
            end = min(t + H, n)
            soc_frac = soc_mwh / battery.capacity_mwh if battery.capacity_mwh > 0 else 0.0
            soc_frac = min(max(soc_frac, spec.soc_min), spec.soc_max)
            win_pi = pi_arr[t:end] if pi_arr is not None else pi_scalar
            win_pe = pe_arr[t:end] if pe_arr is not None else pe_scalar
            try:
                plan = solve_dispatch_milp(
                    wind_mw=wind[t:end], pv_mw=pv[t:end], load_mw=load[t:end],
                    battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
                    price_import=win_pi, price_export=win_pe,
                    round_trip_efficiency=spec.round_trip_efficiency,
                    soc_min=spec.soc_min, soc_max=spec.soc_max,
                    initial_soc=soc_frac, export_limit_mw=self.export_limit_mw,
                    import_limit_mw=self.import_limit_mw,
                    unit_commitment=self.unit_commitment,
                )
                plan_chg = plan.charge_mw
                plan_dis = plan.discharge_mw
            except Exception:
                # 单窗口求解失败 → 该窗口用规则兜底（计数以便暴露降级，不静默）
                n_fallback += 1
                fb = simulate_rule_dispatch(
                    wind_mw=wind[t:end], pv_mw=pv[t:end], load_mw=load[t:end],
                    battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
                    battery_spec=spec, export_limit_mw=self.export_limit_mw,
                    import_limit_mw=self.import_limit_mw,
                    price_import=win_pi, price_export=win_pe,
                )
                plan_chg = fb.battery_charge_mw
                plan_dis = fb.battery_discharge_mw

            # 执行前 step 步
            n_exec = min(step, end - t)
            for k in range(n_exec):
                tt = t + k
                gen = wind[tt] + pv[tt]

                # 直接执行优化器给出的充/放计划（MPC 允许从电网买电充电做套利，
                # 不再用"是否盈余/缺额"门控——否则谷时买电充能的套利被封死）。
                chg_req = float(plan_chg[k])
                dis_req = float(plan_dis[k])
                st = battery.step(requested_charge_mw=chg_req, requested_discharge_mw=dis_req)

                charge[tt] = st.charge_mw
                discharge[tt] = st.discharge_mw
                soc_mwh = st.soc * battery.capacity_mwh
                soc_track[tt] = st.soc

                # 单节点能量平衡（净值法，与调度器口径一致）：
                #   gen + 购电 + 放电 = 负荷 + 充电 + 上网 + 弃电
                # 净值 = gen - 负荷 - 充电 + 放电；>0 盈余(上网/弃电)，<0 缺额(购电)
                net = gen - load[tt] - st.charge_mw + st.discharge_mw
                if net >= 0:
                    lim = np.inf if self.export_limit_mw is None else self.export_limit_mw
                    allowed = min(net, lim)
                    exp[tt] = allowed
                    cur[tt] = net - allowed
                else:
                    # 受电容量受限时，超出部分记为失负荷
                    lim_imp = np.inf if self.import_limit_mw is None else self.import_limit_mw
                    need = -net
                    allowed_imp = min(need, lim_imp)
                    imp[tt] = allowed_imp
                    unserved[tt] = need - allowed_imp

                # 自用负荷 = 直供 + 储能放电（不超过负荷）
                to_load[tt] = min(gen, load[tt]) + st.discharge_mw

            t += n_exec

        if n_fallback:
            import warnings

            warnings.warn(
                f"MPC 有 {n_fallback} 个窗口求解失败并降级为规则策略，结果可信度下降。",
                RuntimeWarning,
                stacklevel=2,
            )

        return _build_result(
            wind, pv, load, charge, discharge, soc_track, to_load, cur, exp, imp, unserved
        )


# --------------------------------------------------------------------------- #
# 两阶段随机规划
# --------------------------------------------------------------------------- #
# Scenario 定义在 wss_capopt.scenario（中立模块，避免 uncertainty -> strategies 反向依赖）
# 这里重新导入并导出，保持 `from wss_capopt.strategies import Scenario` 的历史用法可用。


class TwoStageStochasticStrategy(DispatchStrategy):
    """两阶段随机规划（场景追索）。

    第一阶段：容量/决策已给定（此处容量固定，故第一阶段是策略本身）；
    第二阶段：对每个场景分别做追索调度，按场景概率加权得到**期望**运行结果与收益。

    第二阶段的调度器可指定：默认规则策略；也可传入 MPC 或优化求解器，
    从而得到"随机 + 优化"的组合。场景集由 ``uncertainty.generate_scenarios`` 生成。
    """

    name = "two-stage-stochastic"

    def __init__(
        self,
        scenarios: list[Scenario],
        price_import=0.65,
        price_export=0.35,
        recourse: DispatchStrategy | None = None,
    ):
        if not scenarios:
            raise ValueError("scenarios 不能为空")
        self.scenarios = scenarios
        self.price_import = price_import
        self.price_export = price_export
        self.recourse = recourse or RuleStrategy(
            price_import=price_import, price_export=price_export
        )

    def run(self, *, wind_mw=None, pv_mw=None, load_mw=None, battery_capacity_mwh, battery_power_mw):
        results = []
        weights = []
        for sc in self.scenarios:
            r = self.recourse.run(
                wind_mw=sc.wind_mw, pv_mw=sc.pv_mw, load_mw=sc.load_mw,
                battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
            )
            results.append(r)
            weights.append(sc.weight)
        weights = np.asarray(weights, dtype=float)
        weights /= weights.sum()
        # 返回概率加权后的"代表性"结果（期望轨迹），供统一接口/看板使用
        return merge_scenario_results(results, weights)


def merge_scenario_results(results: list[DispatchResult], weights: np.ndarray) -> DispatchResult:
    """把多场景结果按权重合并为一个代表结果（逐时加权）。"""
    def wsum(attr):
        return sum(w * getattr(r, attr) for w, r in zip(weights, results))

    base = results[0]
    def _uns(r):
        u = getattr(r, "unserved_mwh", None)
        return u if (u is not None and len(u) == len(base.hours)) else np.zeros(len(base.hours))

    return DispatchResult(
        hours=base.hours,
        wind_mw=wsum("wind_mw"),
        pv_mw=wsum("pv_mw"),
        load_mw=wsum("load_mw"),
        gen_total_mw=wsum("gen_total_mw"),
        battery_charge_mw=wsum("battery_charge_mw"),
        battery_discharge_mw=wsum("battery_discharge_mw"),
        soc=wsum("soc"),
        to_load_mwh=wsum("to_load_mwh"),
        curtail_mwh=wsum("curtail_mwh"),
        grid_export_mwh=wsum("grid_export_mwh"),
        grid_import_mwh=wsum("grid_import_mwh"),
        unserved_mwh=sum(w * _uns(r) for w, r in zip(weights, results)),
        annual_gen_mwh=float(sum(w * r.annual_gen_mwh for w, r in zip(weights, results))),
        annual_load_mwh=float(sum(w * r.annual_load_mwh for w, r in zip(weights, results))),
        annual_curtail_mwh=float(sum(w * r.annual_curtail_mwh for w, r in zip(weights, results))),
        curtailment_rate=float(sum(w * r.curtailment_rate for w, r in zip(weights, results))),
        self_sufficiency=float(sum(w * r.self_sufficiency for w, r in zip(weights, results))),
        self_consumption=float(sum(w * r.self_consumption for w, r in zip(weights, results))),
        renewable_fraction=float(sum(w * r.renewable_fraction for w, r in zip(weights, results))),
    )


# --------------------------------------------------------------------------- #
# 工具：由逐时数组组装 DispatchResult
# --------------------------------------------------------------------------- #
def _build_result(wind, pv, load, charge, discharge, soc, to_load, cur, exp, imp, unserved=None) -> DispatchResult:
    n = len(load)
    gen = wind + pv
    annual_gen = float(gen.sum())
    annual_load = float(load.sum())
    annual_curtail = float(cur.sum())
    annual_import = float(imp.sum())
    if unserved is None:
        unserved = np.zeros(n)
    return DispatchResult(
        hours=np.arange(n),
        wind_mw=wind,
        pv_mw=pv,
        load_mw=load,
        gen_total_mw=gen,
        battery_charge_mw=charge,
        battery_discharge_mw=discharge,
        soc=soc,
        to_load_mwh=to_load,
        curtail_mwh=cur,
        grid_export_mwh=exp,
        grid_import_mwh=imp,
        unserved_mwh=unserved,
        annual_gen_mwh=annual_gen,
        annual_load_mwh=annual_load,
        annual_curtail_mwh=annual_curtail,
        curtailment_rate=annual_curtail / annual_gen if annual_gen > 0 else 0.0,
        self_sufficiency=1.0 - annual_import / annual_load if annual_load > 0 else 0.0,
        self_consumption=float(to_load.sum()) / annual_gen if annual_gen > 0 else 0.0,
        renewable_fraction=annual_gen / annual_load if annual_load > 0 else 0.0,
    )


# --------------------------------------------------------------------------- #
# 策略对比
# --------------------------------------------------------------------------- #
@dataclass
class StrategyComparison:
    name: str
    annual_gen_mwh: float
    annual_import_mwh: float
    annual_export_mwh: float
    annual_curtail_mwh: float
    annual_revenue: float
    self_sufficiency: float
    curtailment_rate: float


def compare_strategies(
    *,
    wind_mw,
    pv_mw,
    load_mw,
    battery_capacity_mwh,
    battery_power_mw,
    price_import,
    price_export,
    export_limit_mw=None,
    import_limit_mw=None,
    strategies: list[DispatchStrategy] | None = None,
) -> list[StrategyComparison]:
    """在同一算例上横向对比多个策略的收益/自给率/弃电率。"""
    from ..dispatch.rules import dispatch_revenue

    if strategies is None:
        strategies = [
            RuleStrategy(price_import=price_import, price_export=price_export,
                         export_limit_mw=export_limit_mw, import_limit_mw=import_limit_mw),
            MPCStrategy(price_import=price_import, price_export=price_export,
                        export_limit_mw=export_limit_mw, import_limit_mw=import_limit_mw),
        ]
    out: list[StrategyComparison] = []
    for strat in strategies:
        res = strat.run(
            wind_mw=wind_mw, pv_mw=pv_mw, load_mw=load_mw,
            battery_capacity_mwh=battery_capacity_mwh, battery_power_mw=battery_power_mw,
        )
        rev = dispatch_revenue(res, price_import, price_export)
        out.append(
            StrategyComparison(
                name=strat.name,
                annual_gen_mwh=res.annual_gen_mwh,
                annual_import_mwh=float(res.grid_import_mwh.sum()),
                annual_export_mwh=float(res.grid_export_mwh.sum()),
                annual_curtail_mwh=res.annual_curtail_mwh,
                annual_revenue=float(rev),
                self_sufficiency=res.self_sufficiency,
                curtailment_rate=res.curtailment_rate,
            )
        )
    return out


STRATEGY_REGISTRY = {
    "rule": RuleStrategy,
    "mpc": MPCStrategy,
}

__all__ = [
    "DispatchStrategy",
    "RuleStrategy",
    "MPCConfig",
    "MPCStrategy",
    "Scenario",
    "TwoStageStochasticStrategy",
    "merge_scenario_results",
    "StrategyComparison",
    "compare_strategies",
    "STRATEGY_REGISTRY",
]
