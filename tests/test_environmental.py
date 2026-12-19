"""环境收益（碳减排 / 绿证）接入优化目标的测试."""
import numpy as np
import pytest

from wss_capopt.config import EconomicParams

pytest.importorskip("pyomo")
from wss_capopt.optimization.joint_opt import solve_joint_capacity_milp  # noqa: E402
from wss_capopt.optimization.capacity_scan import evaluate_capacity_point  # noqa: E402


def _econ():
    return EconomicParams(
        price_import=0.65, price_export=0.30,
        carbon_price_per_ton=60.0, carbon_factor_kg_per_kwh=0.581,
        green_cert_price_per_mwh=50.0,
    )


def _export_case():
    """风大负荷小 => 必然大量上网，环境收益非零。"""
    D, H = 1, 24
    wind_u = np.full((D, H), 0.9)
    pv_u = np.zeros((D, H))
    load = np.full((D, H), 2.0)
    weights = np.array([365.0])
    return dict(
        wind_unit_by_day=wind_u, pv_unit_by_day=pv_u, load_by_day=load,
        day_weights=weights, wind_levels=[0, 20], pv_levels=[0.0], battery_levels=[0],
        econ=_econ(), export_limit_mw=50.0,
    )


def test_env_default_off_is_zero():
    """默认不开启环境收益：与既有口径一致，明细为 0。"""
    out = solve_joint_capacity_milp(**_export_case(), include_environmental=False)
    assert out.annual_carbon_benefit == 0.0
    assert out.annual_green_cert_benefit == 0.0


def test_env_on_adds_benefit_matching_breakdown():
    """开启后目标值增量 == 碳减排 + 绿证收益（可对账）。"""
    base = _export_case()
    off = solve_joint_capacity_milp(**base, include_environmental=False)
    on = solve_joint_capacity_milp(**base, include_environmental=True)
    delta = on.annual_net_benefit - off.annual_net_benefit
    env = on.annual_carbon_benefit + on.annual_green_cert_benefit
    assert env > 0
    assert delta == pytest.approx(env, rel=1e-9)


def test_env_unit_price_formula():
    """环境单价 = carbon_factor×carbon_price + green_cert（元/MWh）。"""
    out = solve_joint_capacity_milp(**_export_case(), include_environmental=True)
    # 从结果反推：碳/绿证单价应与配置一致
    # carbon_per_mwh = 0.581*60 = 34.86；gc = 50
    if out.annual_green_cert_benefit > 0:
        ratio = out.annual_carbon_benefit / out.annual_green_cert_benefit
        assert ratio == pytest.approx(0.581 * 60 / 50, rel=1e-6)


def test_env_does_not_change_off_case_physical_result():
    """环境收益只影响收益，不改变物理调度（同一容量的调度应可复用）。"""
    base = _export_case()
    off = solve_joint_capacity_milp(**base, include_environmental=False)
    on = solve_joint_capacity_milp(**base, include_environmental=True)
    # 容量选择可能不同（若环境收益改变了最优配置），此处算例下应相同
    assert off.wind_mw == on.wind_mw
    # 逐时上网量应一致（同一调度）
    d_off = off.dispatch_by_day[0]["export_mw"]
    d_on = on.dispatch_by_day[0]["export_mw"]
    assert np.allclose(d_off, d_on, atol=1e-6)


def test_capacity_scan_env_toggle_affects_npv():
    """容量扫描开启环境收益后 NPV 应提高（存在上网时）。"""
    n = 48
    wind_u = np.full(n, 0.9)
    pv_u = np.zeros(n)
    load = np.full(n, 2.0)
    kw = dict(wind_mw=20, pv_mw=0, battery_mwh=0, battery_power_mw=0,
              wind_unit_mw_series=wind_u, pv_unit_mw_series=pv_u, load_mw=load, econ=_econ())
    off = evaluate_capacity_point(**kw, include_environmental=False)
    on = evaluate_capacity_point(**kw, include_environmental=True)
    assert on.npv > off.npv


def test_capacity_scan_env_default_unchanged():
    """不传 include_environmental 时行为与原来一致（默认 False）。"""
    n = 48
    wind_u = np.full(n, 0.9)
    pv_u = np.zeros(n)
    load = np.full(n, 2.0)
    kw = dict(wind_mw=20, pv_mw=0, battery_mwh=0, battery_power_mw=0,
              wind_unit_mw_series=wind_u, pv_unit_mw_series=pv_u, load_mw=load, econ=_econ())
    default = evaluate_capacity_point(**kw)
    explicit_off = evaluate_capacity_point(**kw, include_environmental=False)
    assert default.npv == pytest.approx(explicit_off.npv)
