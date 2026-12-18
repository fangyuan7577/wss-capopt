import numpy as np

from wss_capopt.config import RunConfig
from wss_capopt.pipeline import run_scenario
from wss_capopt.optimization.capacity_scan import evaluate_capacity_point


def test_run_scenario_shrunk():
    cfg = RunConfig(n_hours=240, seed=7)
    res = run_scenario(wind_mw=50, pv_mw=40, battery_mwh=20, battery_power_mw=10, config=cfg)
    s = res.summary()
    assert s["annual_gen_mwh"] >= 0
    assert 0.0 <= s["curtailment_rate"] <= 1.0
    assert np.isfinite(s["npv"])
    assert res.dispatch.gen_total_mw.shape[0] == 240


def test_run_scenario_energy_balance():
    cfg = RunConfig(n_hours=168, seed=3)
    res = run_scenario(wind_mw=30, pv_mw=20, battery_mwh=10, battery_power_mw=5, config=cfg)
    d = res.dispatch
    lhs = d.wind_mw + d.pv_mw + d.grid_import_mwh + d.battery_discharge_mw
    rhs = d.load_mw + d.battery_charge_mw + d.grid_export_mwh + d.curtail_mwh
    assert np.allclose(lhs, rhs, atol=1e-5)


def test_evaluate_capacity_point_returns_metrics():
    n = 48
    wind_unit = np.full(n, 0.3)
    pv_unit = np.where((np.arange(n) % 24 >= 8) & (np.arange(n) % 24 < 16), 0.5, 0.0)
    load = np.full(n, 20.0)
    pt = evaluate_capacity_point(
        wind_mw=50, pv_mw=40, battery_mwh=20, battery_power_mw=10,
        wind_unit_mw_series=wind_unit, pv_unit_mw_series=pv_unit, load_mw=load,
    )
    assert pt.wind_mw == 50
    assert np.isfinite(pt.lcoe)
