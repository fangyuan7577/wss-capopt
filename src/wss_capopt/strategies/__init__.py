"""运行策略：规则 / MPC 滚动优化 / 两阶段随机规划.

    base       策略抽象接口（统一输入输出，便于横向对比）
    mpc        模型预测控制：滚动窗口内用优化求解，只执行首步
    stochastic 两阶段随机规划：场景集 + 第一阶段决策 + 第二阶段追索（框架）
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from ..dispatch.simulator import DispatchResult
from ..dispatch.rules import simulate_rule_dispatch


class DispatchStrategy(ABC):
    """运行策略基类：给定风光荷与储能，输出 DispatchResult。"""

    name: str = "base"

    @abstractmethod
    def run(self, *, wind_mw, pv_mw, load_mw, battery_capacity_mwh, battery_power_mw) -> DispatchResult:
        raise NotImplementedError


class RuleStrategy(DispatchStrategy):
    """规则策略（基线）。"""

    name = "rule"

    def __init__(self, battery_spec=None, export_limit_mw=None, price_import=0.65, price_export=0.35):
        self.battery_spec = battery_spec
        self.export_limit_mw = export_limit_mw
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
            price_import=self.price_import,
            price_export=self.price_export,
        )


@dataclass
class MPCConfig:
    """MPC 滚动窗口参数。"""

    horizon_hours: int = 24
    solve_every: int = 1


class MPCStrategy(DispatchStrategy):
    """模型预测控制（滚动优化）策略骨架。

    实现思路：
        * 每个时间步 t，取 [t, t+H) 窗口，用优化器（MILP）在窗口内求解最优储能动作
        * 只执行窗口首步，再前移一格重求
        * 若优化器不可用，退回规则策略（保证 pipeline 可跑通）

    为控制求解规模，默认按代表日（24h）为窗口；真实部署可用更短步长。
    """

    name = "mpc"

    def __init__(self, config: MPCConfig | None = None, price_import=0.65, price_export=0.35):
        self.config = config or MPCConfig()
        self.price_import = price_import
        self.price_export = price_export

    def run(self, *, wind_mw, pv_mw, load_mw, battery_capacity_mwh, battery_power_mw):
        # TODO: 接入 optimization.milp.solve_dispatch_milp，按窗口滚动调用。
        # 当前为可运行基线：整段交给规则策略，保证 pipeline/看板先通。
        return simulate_rule_dispatch(
            wind_mw=wind_mw,
            pv_mw=pv_mw,
            load_mw=load_mw,
            battery_capacity_mwh=battery_capacity_mwh,
            battery_power_mw=battery_power_mw,
            price_import=self.price_import,
            price_export=self.price_export,
        )


@dataclass
class Scenario:
    """随机规划中的单个场景（概率 + 时序）。"""

    weight: float
    wind_mw: np.ndarray
    pv_mw: np.ndarray
    load_mw: np.ndarray


class TwoStageStochasticStrategy(DispatchStrategy):
    """两阶段随机规划策略骨架。

    第一阶段：容量/承诺（此处容量给定，故第一阶段退化为"策略参数"）
    第二阶段：每个场景下追索调度，最小化期望成本

    当前实现：对每个场景跑规则调度，按概率加权汇总期望收益，作为对比基线。
    """

    name = "two-stage-stochastic"

    def __init__(self, scenarios: list[Scenario], price_import=0.65, price_export=0.35):
        if not scenarios:
            raise ValueError("scenarios 不能为空")
        self.scenarios = scenarios
        self.price_import = price_import
        self.price_export = price_export

    def run(self, *, wind_mw=None, pv_mw=None, load_mw=None, battery_capacity_mwh, battery_power_mw):
        results = []
        weights = []
        for sc in self.scenarios:
            r = simulate_rule_dispatch(
                wind_mw=sc.wind_mw,
                pv_mw=sc.pv_mw,
                load_mw=sc.load_mw,
                battery_capacity_mwh=battery_capacity_mwh,
                battery_power_mw=battery_power_mw,
                price_import=self.price_import,
                price_export=self.price_export,
            )
            results.append(r)
            weights.append(sc.weight)
        weights = np.asarray(weights, dtype=float)
        weights /= weights.sum()
        # 返回概率加权后的"代表性"结果（仅供看板展示，细节见 metrics 汇总）
        return merge_scenario_results(results, weights)


def merge_scenario_results(results: list[DispatchResult], weights: np.ndarray) -> DispatchResult:
    """把多场景结果按权重合并为一个代表结果（逐时加权）。"""
    def wsum(attr):
        return sum(w * getattr(r, attr) for w, r in zip(weights, results))

    base = results[0]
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
        annual_gen_mwh=float(sum(w * r.annual_gen_mwh for w, r in zip(weights, results))),
        annual_load_mwh=float(sum(w * r.annual_load_mwh for w, r in zip(weights, results))),
        annual_curtail_mwh=float(sum(w * r.annual_curtail_mwh for w, r in zip(weights, results))),
        curtailment_rate=float(sum(w * r.curtailment_rate for w, r in zip(weights, results))),
        self_sufficiency=float(sum(w * r.self_sufficiency for w, r in zip(weights, results))),
        self_consumption=float(sum(w * r.self_consumption for w, r in zip(weights, results))),
        renewable_fraction=float(sum(w * r.renewable_fraction for w, r in zip(weights, results))),
    )


STRATEGY_REGISTRY = {
    "rule": RuleStrategy,
    "mpc": MPCStrategy,
}
