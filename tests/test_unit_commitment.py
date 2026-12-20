"""机组启停（unit commitment）0-1 互斥测试。"""
import numpy as np
import pytest

from wss_capopt.optimization.milp import solve_dispatch_milp

pytest.importorskip("pyomo")


def _case(n=6):
    wind = np.array([6.0, 6.0, 0.0, 0.0, 0.0, 0.0])
    pv = np.zeros(n)
    load = np.full(n, 2.0)
    pi = np.array([0.3, 0.3, 1.2, 1.2, 0.3, 0.3])
    return wind, pv, load, pi


def test_uc_exclusive_charge_discharge():
    wind, pv, load, pi = _case()
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=10, battery_power_mw=5,
        price_import=pi, price_export=0.1, unit_commitment=True,
    )
    assert r.u_charge is not None and r.u_discharge is not None
    # 充放互斥：任一时刻不能同时为 1
    for u_c, u_d in zip(r.u_charge, r.u_discharge):
        assert u_c + u_d <= 1 + 1e-9
    # 充电量受 0-1 门控
    assert np.all(r.charge_mw <= 5 * r.u_charge + 1e-6)
    assert np.all(r.discharge_mw <= 5 * r.u_discharge + 1e-6)


def test_uc_exclusive_import_export():
    wind, pv, load, pi = _case()
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=10, battery_power_mw=5,
        price_import=pi, price_export=0.1, unit_commitment=True,
    )
    for u_i, u_e in zip(r.u_import, r.u_export):
        assert u_i + u_e <= 1 + 1e-9


def test_uc_energy_balance_holds():
    wind, pv, load, pi = _case()
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=10, battery_power_mw=5,
        price_import=pi, price_export=0.1, unit_commitment=True,
    )
    lhs = wind + pv + r.import_mw + r.discharge_mw
    rhs = load + r.charge_mw + r.export_mw + r.curtail_mw
    assert np.allclose(lhs, rhs, atol=1e-4)


def test_uc_default_off_returns_none_flags():
    wind, pv, load, pi = _case()
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=10, battery_power_mw=5,
    )
    # 默认 LP：无启停变量
    assert r.u_charge is None and r.u_discharge is None
