"""不确定性分析驱动（uncertainty.mc_driver）测试。

用真实的全时段（8760h，与 CLI 一致）但**很少的样本**保证测试快；
重点是结构与统计正确性，数值口径由 pipeline/run_with_series 保证
（与 run_scenario 同一套）。
"""
import math

import numpy as np

from wss_capopt.config import RunConfig
from wss_capopt.pipeline import run_scenario
from wss_capopt.uncertainty.mc_driver import analyze_capacity_case


def test_analyze_structure_and_quantiles():
    cfg = RunConfig()
    kw = dict(wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0, battery_power_mw=15.0,
              config=cfg, n_samples=20, seed=7)
    out = analyze_capacity_case(**kw)
    d = out.to_dict()
    assert set(d) == {"case", "monte_carlo", "tornado"}
    mc = d["monte_carlo"]
    assert mc["n_samples"] == 20
    assert mc["npv"]["p10"] <= mc["npv"]["p50"] <= mc["npv"]["p90"]
    assert 0.0 <= mc["probability_positive_npv"] <= 1.0
    assert mc["npv"]["std"] >= 0.0
    # IRR 可能因现金流全负而为 NaN（驱动用 _safe_irr 兜底为 nan），
    # 只要不是 NaN 就必须满足分位序。
    irr = mc["irr"]
    if not any(math.isnan(irr[k]) for k in ("p10", "p50", "p90")):
        assert irr["p10"] <= irr["p50"] <= irr["p90"]


def test_base_npv_matches_run_scenario():
    """基准 NPV 必须与主流程 run_scenario 完全一致（同一口径）。"""
    cfg = RunConfig()
    out = analyze_capacity_case(
        wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0, battery_power_mw=15.0,
        config=cfg, n_samples=8, seed=3,
    )
    ref = run_scenario(
        wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0, battery_power_mw=15.0, config=cfg,
    )
    assert out.case["base_npv"] == ref.cashflow.npv


def test_deterministic_with_seed():
    cfg = RunConfig()
    a = analyze_capacity_case(wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0,
                              battery_power_mw=15.0, config=cfg, n_samples=12, seed=11)
    b = analyze_capacity_case(wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0,
                              battery_power_mw=15.0, config=cfg, n_samples=12, seed=11)
    assert a.monte_carlo["npv"]["p50"] == b.monte_carlo["npv"]["p50"]


def test_tornado_sorted_by_swing():
    cfg = RunConfig()
    out = analyze_capacity_case(wind_mw=30.0, pv_mw=24.0, battery_mwh=30.0,
                                battery_power_mw=15.0, config=cfg, n_samples=6, seed=5)
    entries = out.tornado
    assert len(entries) >= 3
    swings = [e["swing"] for e in entries]
    assert swings == sorted(swings, reverse=True)
    for e in entries:
        assert set(e) >= {"parameter", "key", "low_value", "high_value",
                          "base_value", "npv_low", "npv_high", "swing"}
        assert np.isfinite(e["npv_low"]) and np.isfinite(e["npv_high"])
