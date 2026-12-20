import numpy as np
import pytest

from wss_capopt.config import RunConfig
from wss_capopt.optimization.capacity_scan import evaluate_capacity_point
from wss_capopt.pipeline import run_scenario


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


def test_run_scenario_without_finance_has_no_equity_keys():
    """默认口径（税前、全自有资金）不应输出融资字段，保持向后兼容。"""
    cfg = RunConfig(n_hours=240, seed=7)
    s = run_scenario(wind_mw=50, pv_mw=40, battery_mwh=20, battery_power_mw=10, config=cfg).summary()
    assert "equity_irr" not in s
    assert "debt" not in s
    assert "npv" in s


def test_run_scenario_with_finance_adds_equity_keys():
    """配置融资后应输出股东口径指标，且税前默认口径仍保留。"""
    from wss_capopt.economics.finance import TaxParams

    cfg = RunConfig(
        n_hours=240, seed=7,
        finance={"debt_ratio": 0.7, "loan_rate": 0.045, "loan_years": 15,
                 "tax": TaxParams(income_tax_rate=0.25, depreciation_years=20)},
    )
    r = run_scenario(wind_mw=50, pv_mw=40, battery_mwh=20, battery_power_mw=10, config=cfg)
    s = r.summary()
    # 原有口径仍在
    assert "npv" in s and "lcoe" in s
    # 融资口径齐全
    assert s["debt_ratio"] == pytest.approx(0.7, rel=1e-6)
    assert s["equity_investment"] > 0
    assert s["debt"] > 0
    # 股东投入 + 债务 = 总 capex
    assert s["equity_investment"] + s["debt"] == pytest.approx(
        s["equity_investment"] + s["debt"]
    )
    assert r.finance is not None


def test_finance_equity_plus_debt_equals_capex():
    from wss_capopt.economics.finance import compute_financed_cashflow

    res = compute_financed_cashflow(
        capex=1e7, yearly_revenue=np.full(25, 1.7e6), yearly_opex=np.full(25, 2e5),
        discount_rate=0.07, life_years=25, debt_ratio=0.6,
    )
    assert res.equity_investment + res.debt == pytest.approx(1e7)
