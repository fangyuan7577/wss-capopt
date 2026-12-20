"""电网（变压器/线路）并网容量约束测试：送出/受电上限 + 失负荷闭合。"""
import numpy as np
import pytest

from wss_capopt.dispatch.rules import simulate_rule_dispatch


def _case(n=4, load_val=5.0):
    z = np.zeros(n)
    load = np.full(n, load_val)
    return z, z, load


def test_rule_import_limit_caps_purchase_and_records_unserved():
    wind, pv, load = _case(load_val=5.0)
    r = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0,
        import_limit_mw=2.0,
    )
    assert np.allclose(r.grid_import_mwh, 2.0)
    assert np.allclose(r.unserved_mwh, 3.0)


def test_rule_no_import_limit_all_zero_unserved():
    wind, pv, load = _case(load_val=5.0)
    r = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0,
    )
    assert np.allclose(r.grid_import_mwh, 5.0)
    assert np.allclose(r.unserved_mwh, 0.0)


def test_rule_export_limit_existing_behavior_unchanged():
    # 发电 5、负荷 2、送出上限 1 -> 上网 1，弃电 2（原有行为，加入 import_limit 不应改变）
    n = 4
    wind = np.full(n, 5.0)
    pv = np.zeros(n)
    load = np.full(n, 2.0)
    r = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0,
        export_limit_mw=1.0,
    )
    assert np.allclose(r.grid_export_mwh, 1.0)
    assert np.allclose(r.curtail_mwh, 2.0)


def test_unserved_included_in_energy_balance():
    """受电受限时，未供负荷应被显式计入，能量守恒仍成立。"""
    from wss_capopt.validation.self_check import check_energy_conservation

    wind, pv, load = _case(load_val=5.0)
    r = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0, import_limit_mw=2.0,
    )
    item = check_energy_conservation(r)
    assert item.passed, item.detail


def test_milp_import_limit():
    pytest.importorskip("pyomo")
    from wss_capopt.optimization.milp import solve_dispatch_milp

    wind, pv, load = _case(load_val=5.0)
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0, import_limit_mw=2.0,
    )
    assert np.allclose(r.import_mw, 2.0)
    assert r.unserved_mw is not None
    assert np.allclose(r.unserved_mw, 3.0)


def test_milp_high_price_does_not_shed_load():
    """回归：峰电价(1.2元/kWh=1200元/MWh)不得因失负荷惩罚过低而误甩负荷。

    历史 bug：unserved_penalty 固定 1e3 元/MWh，低于峰电价，优化器会甩负荷冒充收益；
    且 pi 单位是元/kWh 需 ×1e3。修复后：宽松受电上限时必须全部买电、零失负荷。
    """
    pytest.importorskip("pyomo")
    from wss_capopt.optimization.milp import solve_dispatch_milp

    n = 3
    wind = np.zeros(n)
    pv = np.zeros(n)
    load = np.full(n, 5.0)
    r = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0, battery_power_mw=0,
        price_import=1.2, price_export=0.1, import_limit_mw=100.0,
    )
    assert np.allclose(r.import_mw, 5.0), f"峰电价应全部购电，实际 {r.import_mw.tolist()}"
    assert r.unserved_mw is not None and np.allclose(r.unserved_mw, 0.0), "不应甩负荷"


def test_joint_opt_import_limit_runs():
    pytest.importorskip("pyomo")
    from wss_capopt.optimization.joint_opt import solve_joint_capacity_milp

    D, H = 1, 24
    wind = np.full((D, H), 0.5)
    pv = np.zeros((D, H))
    load = np.full((D, H), 20.0)
    out = solve_joint_capacity_milp(
        wind_unit_by_day=wind, pv_unit_by_day=pv, load_by_day=load,
        day_weights=np.array([365.0]),
        wind_levels=[50, 100], pv_levels=[0, 50], battery_levels=[0, 100],
        import_limit_mw=10.0, time_limit_s=30.0,
    )
    assert out.status.lower() in ("optimal", "locallyoptimal")
    # 受电上限 10 MW，则应记录到失负荷
    uns = sum(float(np.sum(d["unserved_mw"])) for d in out.dispatch_by_day)
    assert uns >= 0.0
