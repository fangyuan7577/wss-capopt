"""运行策略测试：规则 / MPC / 两阶段随机 + 策略对比."""
import numpy as np
import pytest

from wss_capopt.strategies import (
    MPCConfig,
    MPCStrategy,
    Scenario,
    TwoStageStochasticStrategy,
    compare_strategies,
)

pytest.importorskip("pyomo")


def _tou_case(T=24):
    h = np.arange(T)
    load = np.full(T, 10.0)
    wind = np.zeros(T)
    pv = np.zeros(T)
    pi = np.where((h >= 18) & (h < 22), 1.20, np.where(h < 7, 0.30, 0.70))
    pe = 0.20
    return wind, pv, load, pi, pe


def test_mpc_beats_rule_under_tou():
    """纯购电+峰谷价差：MPC 应能谷充峰放，收入高于规则策略（规则不用储能）。

    注意：MPC 在谷时**从电网买电充电**，总购电量可能略增，但把电量搬到峰时用，
    购电成本大降，因此比较的是净收入（revenue = 售电收入 - 购电成本）。
    """
    wind, pv, load, pi, pe = _tou_case()
    cmp = compare_strategies(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=100, battery_power_mw=50,
        price_import=pi, price_export=pe,
    )
    rule, mpc = cmp[0], cmp[1]
    assert mpc.annual_revenue > rule.annual_revenue, "MPC 应优于规则策略（净收入更高）"


def test_mpc_energy_balance():
    wind, pv, load, pi, pe = _tou_case()
    s = MPCStrategy(price_import=pi, price_export=pe)
    r = s.run(wind_mw=wind, pv_mw=pv, load_mw=load,
              battery_capacity_mwh=100, battery_power_mw=50)
    lhs = r.wind_mw + r.pv_mw + r.grid_import_mwh + r.battery_discharge_mw
    rhs = r.load_mw + r.battery_charge_mw + r.grid_export_mwh + r.curtail_mwh
    assert np.allclose(lhs, rhs, atol=1e-4)


def test_mpc_soc_within_bounds():
    wind, pv, load, pi, pe = _tou_case()
    s = MPCStrategy(price_import=pi, price_export=pe)
    r = s.run(wind_mw=wind, pv_mw=pv, load_mw=load,
              battery_capacity_mwh=100, battery_power_mw=50)
    assert np.all(r.soc >= 0.10 - 1e-6)
    assert np.all(r.soc <= 0.90 + 1e-6)


def test_mpc_no_battery_falls_back_to_rule():
    wind, pv, load, pi, pe = _tou_case()
    s = MPCStrategy(price_import=pi, price_export=pe)
    r = s.run(wind_mw=wind, pv_mw=pv, load_mw=load,
              battery_capacity_mwh=0, battery_power_mw=0)
    assert r.battery_charge_mw.sum() == 0
    assert r.battery_discharge_mw.sum() == 0


def test_mpc_solve_every_reduces_calls():
    """solve_every>1 时仍应产出合法结果（执行步长>1）。"""
    wind, pv, load, pi, pe = _tou_case()
    s = MPCStrategy(MPCConfig(horizon_hours=24, solve_every=4), price_import=pi, price_export=pe)
    r = s.run(wind_mw=wind, pv_mw=pv, load_mw=load,
              battery_capacity_mwh=100, battery_power_mw=50)
    lhs = r.wind_mw + r.pv_mw + r.grid_import_mwh + r.battery_discharge_mw
    rhs = r.load_mw + r.battery_charge_mw + r.grid_export_mwh + r.curtail_mwh
    assert np.allclose(lhs, rhs, atol=1e-4)


def test_two_stage_weights_and_output():
    T = 24
    h = np.arange(T)
    base_wind = np.full(T, 5.0)
    base_pv = np.where((h >= 8) & (h < 16), 3.0, 0.0)
    base_load = np.full(T, 6.0)
    scenarios = [
        Scenario(weight=0.5, wind_mw=base_wind, pv_mw=base_pv, load_mw=base_load),
        Scenario(weight=0.5, wind_mw=base_wind * 0.8, pv_mw=base_pv * 0.8, load_mw=base_load),
    ]
    st = TwoStageStochasticStrategy(scenarios, price_import=0.65, price_export=0.35)
    r = st.run(battery_capacity_mwh=10, battery_power_mw=5)
    # 期望风电 = 0.5*5 + 0.5*4 = 4.5
    assert np.allclose(r.wind_mw, 4.5)
    assert len(r.hours) == T


def test_mpc_solver_unavailable_warns_not_silent(monkeypatch):
    """求解器导入失败时必须降级且发 RuntimeWarning（不许静默降级）。"""
    import sys

    # 把已加载的 milp 模块置为 None，使 `from ..optimization.milp import ...` 抛 ImportError
    monkeypatch.setitem(sys.modules, "wss_capopt.optimization.milp", None)
    wind, pv, load, pi, pe = _tou_case()
    s = MPCStrategy(price_import=pi, price_export=pe)
    with pytest.warns(RuntimeWarning, match="降级"):
        r = s.run(wind_mw=wind, pv_mw=pv, load_mw=load,
                  battery_capacity_mwh=100, battery_power_mw=50)
    # 降级后仍是合法结果（等价规则策略）
    assert len(r.hours) == len(load)
