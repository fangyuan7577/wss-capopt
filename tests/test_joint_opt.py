"""容量-运行联合优化（MILP）测试.

注意：需要 pyomo + highspy；缺失时整组 skip。
"""
import numpy as np
import pytest

from wss_capopt.optimization.joint_opt import (
    build_representative_days,
    capital_recovery_factor,
)

pyo = pytest.importorskip("pyomo")
from wss_capopt.config import EconomicParams  # noqa: E402
from wss_capopt.optimization.joint_opt import solve_joint_capacity_milp  # noqa: E402


def test_crf_zero_rate():
    assert capital_recovery_factor(0.0, 25) == pytest.approx(1.0 / 25)


def test_crf_positive():
    # r=7%, n=25 时 CRF 约 0.0858
    assert capital_recovery_factor(0.07, 25) == pytest.approx(0.0858, abs=1e-3)


def test_build_representative_days():
    n = 8760
    wind = np.random.default_rng(1).uniform(0, 1, n)
    pvv = np.random.default_rng(2).uniform(0, 1, n)
    load = np.full(n, 20.0)
    rep = build_representative_days(wind, pvv, load, n_days=4, hours_per_day=24)
    assert rep["wind"].shape == (4, 24)
    assert rep["weights"].sum() == pytest.approx(365.0)
    assert np.allclose(rep["load"], 20.0)


def _rep_simple():
    """构造 4 天代表日：负荷恒 20MW，无风光。"""
    load = np.full((1, 24), 20.0)
    wind = np.zeros((1, 24))
    pv = np.zeros((1, 24))
    weights = np.array([365.0])
    return wind, pv, load, weights


def test_milp_storage_arbitrage():
    """纯购电 + 峰谷电价：应选储能，且谷充峰放。"""
    wind, pv, load, weights = _rep_simple()
    D, H = 1, 24
    pi = np.full((D, H), 0.70)
    pi[:, 0:7] = 0.30
    pi[:, 18:22] = 1.20
    out = solve_joint_capacity_milp(
        wind_unit_by_day=wind, pv_unit_by_day=pv, load_by_day=load, day_weights=weights,
        wind_levels=[0.0], pv_levels=[0.0],
        battery_levels=[0, 50, 100, 200],
        econ=EconomicParams(price_export=0.20), price_import=pi, time_limit_s=60,
    )
    assert out.status in ("optimal", "feasible")
    assert out.battery_mwh > 0, "峰谷价差下应选择储能"
    d0 = out.dispatch_by_day[0]
    charge_hours = set(int(t) for t in np.where(d0["charge_mw"] > 0.01)[0])
    discharge_hours = set(int(t) for t in np.where(d0["discharge_mw"] > 0.01)[0])
    # 充电应发生在谷时段(0-6)，放电应发生在峰时段(18-21)
    assert charge_hours <= set(range(0, 7))
    assert discharge_hours <= set(range(18, 22))


def test_milp_energy_balance():
    wind, pv, load, weights = _rep_simple()
    out = solve_joint_capacity_milp(
        wind_unit_by_day=wind, pv_unit_by_day=pv, load_by_day=load, day_weights=weights,
        wind_levels=[0.0], pv_levels=[0.0], battery_levels=[0, 100],
        econ=EconomicParams(), time_limit_s=60,
    )
    d0 = out.dispatch_by_day[0]
    lhs = d0["wind_mw"] + d0["pv_mw"] + d0["import_mw"] + d0["discharge_mw"]
    rhs = d0["load_mw"] + d0["charge_mw"] + d0["export_mw"] + d0["curtail_mw"]
    assert np.allclose(lhs, rhs, atol=1e-4)


def test_milp_soc_daily_cycle():
    """日循环：绕一圈净电量变化 = 0（即 Σ(η·chg − dis/η) ≈ 0，不跨日白嫖电量）。"""
    wind, pv, load, weights = _rep_simple()
    D, H = 1, 24
    pi = np.full((D, H), 0.70)
    pi[:, 0:7] = 0.30
    pi[:, 18:22] = 1.20
    out = solve_joint_capacity_milp(
        wind_unit_by_day=wind, pv_unit_by_day=pv, load_by_day=load, day_weights=weights,
        wind_levels=[0.0], pv_levels=[0.0], battery_levels=[0, 100],
        econ=EconomicParams(price_export=0.20), price_import=pi, time_limit_s=60,
    )
    d0 = out.dispatch_by_day[0]
    eta = np.sqrt(0.88)
    net_energy = np.sum(eta * d0["charge_mw"] - d0["discharge_mw"] / eta)
    assert net_energy == pytest.approx(0.0, abs=1e-3)


def test_milp_selects_no_battery_without_value():
    """无峰谷价差、无风光：储能无价值，应不建（容量 0）。"""
    wind, pv, load, weights = _rep_simple()
    out = solve_joint_capacity_milp(
        wind_unit_by_day=wind, pv_unit_by_day=pv, load_by_day=load, day_weights=weights,
        wind_levels=[0.0], pv_levels=[0.0], battery_levels=[0, 100],
        econ=EconomicParams(price_import=0.65, price_export=0.65), time_limit_s=60,
    )
    assert out.battery_mwh == 0.0


def test_milp_capacity_discrete_selection():
    """选出的容量必须是候选档位之一。"""
    wind, pv, load, weights = _rep_simple()
    res_wind = np.full((1, 24), 0.5)
    wl = [0, 50, 100, 150]
    out = solve_joint_capacity_milp(
        wind_unit_by_day=res_wind, pv_unit_by_day=np.zeros((1, 24)), load_by_day=load,
        day_weights=weights, wind_levels=wl, pv_levels=[0.0], battery_levels=[0],
        econ=EconomicParams(), time_limit_s=60,
    )
    assert out.wind_mw in wl
