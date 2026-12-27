"""第 4 轮「接入主流程」集成测试：需量电费 / 储能容量衰减 / 风电尾流。

验证三件事：
  1. 默认参数（未开启）时经济口径与接入前一致：新增成本项恒为 0，NPV 不受影响；
  2. 显式开启后，新成本项正确进入年成本并压低 NPV，且明细字段可自洽复算；
  3. 尾流开关关闭时风出力不变，开启后（单排多机）整场出力下降。
"""
import numpy as np
import pytest

from wss_capopt.config import EconomicParams, RunConfig, TurbineSpec
from wss_capopt.pipeline import run_scenario

_BASE = dict(n_hours=240, seed=7)
_CAP = dict(wind_mw=50, pv_mw=40, battery_mwh=20, battery_power_mw=10)


def _summary(config):
    return run_scenario(**_CAP, config=config).summary()


def test_default_has_zero_extra_costs_and_positive_peak():
    s = _summary(RunConfig(**_BASE))
    # 默认 economics 两项单价为 0 → 附加成本恒为 0
    assert s["demand_charge_yuan"] == 0.0
    assert s["battery_degradation_cost_yuan"] == 0.0
    # 峰值需量仍如实给出（供展示/后续接入），等于负荷最大值
    assert s["peak_demand_mw"] > 0.0


def test_demand_charge_enters_cost_and_lowers_npv():
    base_npv = _summary(RunConfig(**_BASE))["npv"]
    price = 500_000.0  # 元/MW·年
    econ = EconomicParams(demand_charge_per_mw_year=price)
    s = _summary(RunConfig(**_BASE, economics=econ))
    # 需量电费 = 峰值需量 × 单价（明细自洽）
    assert s["demand_charge_yuan"] == pytest.approx(s["peak_demand_mw"] * price, rel=1e-6)
    assert s["demand_charge_yuan"] > 0.0
    # 新增年成本 → NPV 下降
    assert s["npv"] < base_npv


def test_storage_degradation_cost_enters_cost_and_lowers_npv():
    base_npv = _summary(RunConfig(**_BASE))["npv"]
    price = 1_000_000.0  # 元/(MWh·年) 每单位年衰减容量
    econ = EconomicParams(storage_degradation_cost_per_mwh=price)
    s = _summary(RunConfig(**_BASE, economics=econ))
    # 年等效循环次数 > 0（有储能且确有放电）
    assert s["battery_annual_cycles"] > 0.0
    assert 0.0 <= s["battery_degradation_rate"] <= 0.05
    # 明细自洽：成本 = 衰减率 × 储能容量(20) × 单价
    assert s["battery_degradation_cost_yuan"] == pytest.approx(
        s["battery_degradation_rate"] * 20.0 * price, rel=1e-6
    )
    assert s["battery_degradation_cost_yuan"] > 0.0
    assert s["npv"] < base_npv


def test_wake_off_matches_no_wake():
    # 默认 enable_wake=False：风出力与「未启用尾流」的场景完全一致
    s_default = _summary(RunConfig(**_BASE))
    s_explicit_off = _summary(RunConfig(**_BASE, turbine=TurbineSpec(enable_wake=False)))
    assert s_default["annual_gen_mwh"] == pytest.approx(s_explicit_off["annual_gen_mwh"], rel=1e-12)


def test_wake_single_turbine_equals_no_wake():
    # 单机无上游 → 尾流不产生亏损，出力不变
    s_base = _summary(RunConfig(**_BASE))
    s_wake1 = _summary(RunConfig(**_BASE, turbine=TurbineSpec(enable_wake=True, n_turbines=1)))
    assert s_wake1["annual_gen_mwh"] == pytest.approx(s_base["annual_gen_mwh"], rel=1e-9)


def test_wake_multi_turbine_reduces_wind_output():
    # 单排 3 机、5D 间距 → 后排受尾流，整场出力下降
    s_base = _summary(RunConfig(**_BASE))
    s_wake3 = _summary(RunConfig(**_BASE, turbine=TurbineSpec(
        enable_wake=True, n_turbines=3, wake_spacing_d=5.0)))
    assert s_wake3["annual_gen_mwh"] < s_base["annual_gen_mwh"]
    # 下降幅度应合理（尾流亏损量级，不应接近 0）
    assert s_wake3["annual_gen_mwh"] > 0.3 * s_base["annual_gen_mwh"]


def test_capacity_scan_honors_demand_charge():
    # 容量扫描路径（evaluate_capacity_point）也应计入需量电费，开启后 NPV 下降
    from wss_capopt.optimization.capacity_scan import evaluate_capacity_point

    n = 48
    wind_unit = np.full(n, 0.3)
    pv_unit = np.zeros(n)
    load = np.full(n, 20.0)
    kw = dict(wind_mw=50, pv_mw=0, battery_mwh=0, battery_power_mw=0,
              wind_unit_mw_series=wind_unit, pv_unit_mw_series=pv_unit, load_mw=load)
    pt_off = evaluate_capacity_point(**kw, econ=EconomicParams())
    pt_on = evaluate_capacity_point(
        **kw, econ=EconomicParams(demand_charge_per_mw_year=500_000.0))
    assert pt_on.npv < pt_off.npv
