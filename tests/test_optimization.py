import numpy as np
import pytest

from wss_capopt.optimization.capacity_scan import capacity_scan
from wss_capopt.uncertainty import monte_carlo


def _dummy_eval(wind, pv, load, price):
    # 收益随电价线性变化，便于检查蒙特卡洛分布形态
    return 1e6 * (price - 0.3), 0.08


def test_monte_carlo_distribution():
    res = monte_carlo(_dummy_eval, n_samples=200, seed=1, base_price=0.35)
    assert len(res.npv_samples) == 200
    assert res.npv_p10 <= res.npv_p50 <= res.npv_p90


def test_capacity_scan_selects_best():
    n = 24
    wind_unit = np.full(n, 0.5)
    pv_unit = np.where((np.arange(n) % 24 >= 8) & (np.arange(n) % 24 < 16), 0.6, 0.0)
    load = np.full(n, 20.0)
    scan = capacity_scan(
        wind_grid=[10, 20],
        pv_grid=[10, 20],
        battery_grid=[0],
        wind_unit_mw_series=wind_unit,
        pv_unit_mw_series=pv_unit,
        load_mw=load,
    )
    assert len(scan.points) == 4
    best = scan.best_by("npv")
    assert best in scan.points


def test_milp_or_skip():
    """若未安装 Pyomo/highspy，则跳过。"""
    pytest.importorskip("pyomo")
    from wss_capopt.optimization.milp import solve_dispatch_milp

    n = 24
    wind = np.full(n, 5.0)
    pv = np.zeros(n)
    load = np.full(n, 10.0)
    res = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=20.0, battery_power_mw=10.0,
    )
    assert res.status  # 有终止状态
    assert len(res.charge_mw) == n
