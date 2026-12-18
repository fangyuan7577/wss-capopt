"""真实场景（真实气象）端到端测试.

依赖本地天气缓存或网络；无缓存时跳过，避免 CI 因网络抖动失败。
"""
import numpy as np
import pytest

from wss_capopt.pipeline import run_real_scenario


def _has_cache() -> bool:
    from wss_capopt.data_sources.openmeteo import CACHE_DIR

    return CACHE_DIR.exists() and any(CACHE_DIR.glob("*.json"))


needs_data = pytest.mark.skipif(
    not _has_cache() and __import__("os").environ.get("WSS_ALLOW_NET") != "1",
    reason="无本地天气缓存且未允许联网",
)


@needs_data
def test_real_scenario_runs():
    r = run_real_scenario(
        wind_mw=150, pv_mw=120, battery_mwh=100, battery_power_mw=50,
        latitude=39.9, longitude=116.4, year=2024, annual_load_mwh=400_000,
    )
    s = r.summary()
    n = len(r.dispatch.hours)
    # 容量因子应在合理物理区间（北京：风电 0.08~0.30，光伏 0.10~0.22）
    wind_cf = r.dispatch.wind_mw.sum() / 150 / n
    pv_cf = r.dispatch.pv_mw.sum() / 120 / n
    assert 0.05 < wind_cf < 0.35, f"风电 CF 异常: {wind_cf}"
    assert 0.08 < pv_cf < 0.25, f"光伏 CF 异常: {pv_cf}"
    # 出力不超装机
    assert r.dispatch.wind_mw.max() <= 150 + 1e-6
    assert r.dispatch.pv_mw.max() <= 120 + 1e-6
    # 能量守恒
    d = r.dispatch
    lhs = d.wind_mw + d.pv_mw + d.grid_import_mwh + d.battery_discharge_mw
    rhs = d.load_mw + d.battery_charge_mw + d.grid_export_mwh + d.curtail_mwh
    assert np.allclose(lhs, rhs, atol=1e-4)
    assert np.isfinite(s["lcoe"])
