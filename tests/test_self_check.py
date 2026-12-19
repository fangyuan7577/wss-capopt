"""内部自洽校验测试：能量守恒 / SOC 边界 / 弃电率 / LCOE-NPV-IRR 一致性 / 规则基线."""
import numpy as np
import pytest

from wss_capopt.config import BatterySpec
from wss_capopt.dispatch.rules import simulate_rule_dispatch
from wss_capopt.validation.self_check import (
    check_curtailment_consistency,
    check_energy_conservation,
    check_lcoe_npv_irr_consistency,
    check_soc_bounds,
    fixed_capacity_battery_baseline,
    fixed_capacity_rule_baseline,
    run_self_checks,
)


def _dispatch_with_battery():
    n = 24
    h = np.arange(n)
    wind = 4.0 + 1.5 * np.sin(2 * np.pi * h / 24 + np.pi)
    pv = np.where((h >= 8) & (h < 17), 4.0 * np.sin(np.pi * (h - 8) / 9), 0.0)
    load = 5.0 + 1.0 * np.sin(2 * np.pi * (h - 8) / 24)
    return simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=8.0, battery_power_mw=4.0,
    )


# --------------------------------------------------------------------------- #
# 1. 能量守恒
# --------------------------------------------------------------------------- #
def test_energy_conservation_passes():
    res = _dispatch_with_battery()
    item = check_energy_conservation(res)
    assert item.passed, item.detail
    assert item.max_error < 1e-9


def test_energy_conservation_detects_tampering():
    """人为篡改上网量后应被检出（验证校验本身有效，不是永远通过）。"""
    res = _dispatch_with_battery()
    res.grid_export_mwh = res.grid_export_mwh + 1.0   # 注入 1 MW 不平衡
    item = check_energy_conservation(res)
    assert not item.passed
    assert item.max_error > 0.9


# --------------------------------------------------------------------------- #
# 2. SOC 边界
# --------------------------------------------------------------------------- #
def test_soc_bounds_passes():
    res = _dispatch_with_battery()
    item = check_soc_bounds(res, battery_capacity_mwh=8.0)
    assert item.passed, item.detail


def test_soc_bounds_no_battery_zero():
    res = simulate_rule_dispatch(
        wind_mw=np.full(10, 3.0), pv_mw=np.zeros(10), load_mw=np.full(10, 2.0),
        battery_capacity_mwh=0.0, battery_power_mw=0.0,
    )
    item = check_soc_bounds(res, battery_capacity_mwh=0.0)
    assert item.passed


# --------------------------------------------------------------------------- #
# 3. 弃电率核对
# --------------------------------------------------------------------------- #
def test_curtailment_consistency():
    # 制造弃电：发电 5、负荷 1、上网限额 1 => 弃电 3/h
    res = simulate_rule_dispatch(
        wind_mw=np.full(10, 5.0), pv_mw=np.zeros(10), load_mw=np.full(10, 1.0),
        battery_capacity_mwh=0.0, battery_power_mw=0.0, export_limit_mw=1.0,
    )
    item = check_curtailment_consistency(res)
    assert item.passed, item.detail
    assert res.curtailment_rate == pytest.approx(0.6, rel=1e-9)


# --------------------------------------------------------------------------- #
# 4. LCOE 与 NPV/IRR 口径一致性（关键：曾查出真 bug）
# --------------------------------------------------------------------------- #
def test_lcoe_npv_irr_consistency():
    item = check_lcoe_npv_irr_consistency(
        capex=10_000_000.0, yearly_opex=150_000.0, annual_energy_mwh=20_000.0,
        discount_rate=0.07, life_years=25,
    )
    assert item.passed, item.detail
    assert item.max_error < 1e-6


def test_lcoe_uses_same_discount_period_as_cashflow():
    """回归测试：lcoe 的折现期必须与 compute_cashflow 一致（t=1..n）。

    历史 bug：lcoe 曾用 t=0..n-1，导致"电价=LCOE 时 NPV 应为 0"不成立（偏 6.5%）。
    """
    from wss_capopt.economics.metrics import compute_cashflow, lcoe

    capex, opex, energy, r, n = 10_000_000.0, 150_000.0, 20_000.0, 0.07, 25
    L = lcoe(capex, opex, energy, r, n)
    cf = compute_cashflow(
        capex=capex, yearly_revenue=np.full(n, L * energy * 1e3),
        yearly_opex=np.full(n, opex), annual_energy_mwh=np.full(n, energy),
        discount_rate=r, life_years=n,
    )
    assert abs(cf.npv) < 1.0          # 元级别容差，相对 capex 可忽略
    assert cf.irr == pytest.approx(r, abs=1e-6)


# --------------------------------------------------------------------------- #
# 5. 固定容量规则基线（手算算例）
# --------------------------------------------------------------------------- #
def test_fixed_capacity_rule_baseline():
    ok, detail = fixed_capacity_rule_baseline()
    assert ok, detail


def test_fixed_capacity_battery_baseline():
    ok, detail = fixed_capacity_battery_baseline()
    assert ok, detail


# --------------------------------------------------------------------------- #
# 汇总
# --------------------------------------------------------------------------- #
def test_run_self_checks_all_pass():
    res = _dispatch_with_battery()
    report = run_self_checks(dispatch=res, battery_capacity_mwh=8.0)
    failed = [i.name for i in report.items if not i.passed]
    assert report.all_passed, f"未通过：{failed}"
