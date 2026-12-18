import numpy as np
import pytest

from wss_capopt.models.storage import BatterySimulator
from wss_capopt.config import BatterySpec
from wss_capopt.dispatch.rules import simulate_rule_dispatch, dispatch_revenue


def test_battery_charge_respects_soc_max():
    b = BatterySimulator(BatterySpec(), capacity_mwh=100.0, power_mw=50.0)
    for _ in range(20):
        st = b.step(requested_charge_mw=50.0, requested_discharge_mw=0.0)
    assert st.soc <= BatterySpec().soc_max + 1e-9


def test_battery_discharge_respects_soc_min():
    b = BatterySimulator(BatterySpec(), capacity_mwh=100.0, power_mw=50.0)
    for _ in range(20):
        st = b.step(requested_charge_mw=0.0, requested_discharge_mw=50.0)
    assert st.soc >= BatterySpec().soc_min - 1e-9


def test_battery_power_limit():
    b = BatterySimulator(BatterySpec(), capacity_mwh=100.0, power_mw=10.0)
    st = b.step(requested_charge_mw=100.0, requested_discharge_mw=0.0)
    assert st.charge_mw <= 10.0 + 1e-9


def test_dispatch_energy_balance(simple_hourly):
    wind, pv, load = simple_hourly
    res = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=10.0, battery_power_mw=5.0,
    )
    # 每小时 供给 + 购电 + 放电 = 负荷 + 充电 + 上网 + 弃电
    lhs = res.wind_mw + res.pv_mw + res.grid_import_mwh + res.battery_discharge_mw
    rhs = res.load_mw + res.battery_charge_mw + res.grid_export_mwh + res.curtail_mwh
    assert np.allclose(lhs, rhs, atol=1e-6)


def test_dispatch_no_battery():
    wind = np.full(24, 2.0)
    pv = np.zeros(24)
    load = np.full(24, 1.0)
    res = simulate_rule_dispatch(wind_mw=wind, pv_mw=pv, load_mw=load)
    # 无储能：全部盈余上网
    assert res.grid_export_mwh.sum() == pytest.approx(24.0, rel=1e-6)
    assert res.grid_import_mwh.sum() == pytest.approx(0.0, abs=1e-9)


def test_dispatch_load_exceeds_gen():
    wind = np.full(10, 0.5)
    pv = np.zeros(10)
    load = np.full(10, 2.0)
    res = simulate_rule_dispatch(wind_mw=wind, pv_mw=pv, load_mw=load)
    assert res.grid_import_mwh.sum() == pytest.approx(15.0, rel=1e-6)


def test_dispatch_revenue_positive_export():
    wind = np.full(10, 3.0)
    pv = np.zeros(10)
    load = np.full(10, 1.0)
    res = simulate_rule_dispatch(wind_mw=wind, pv_mw=pv, load_mw=load,
                                 price_export=0.35, price_import=0.65)
    rev = dispatch_revenue(res, price_import=0.65, price_export=0.35)
    assert rev > 0


def test_curtailment_with_export_limit():
    wind = np.full(10, 5.0)
    pv = np.zeros(10)
    load = np.full(10, 1.0)
    res = simulate_rule_dispatch(wind_mw=wind, pv_mw=pv, load_mw=load, export_limit_mw=2.0)
    assert res.curtail_mwh.sum() == pytest.approx(20.0, rel=1e-6)
    assert res.curtailment_rate > 0
