"""真实气象接入测试（Open-Meteo）.

网络测试默认跳过；缓存命中或显式 WSS_ALLOW_NET=1 时才跑在线用例。
核心单位换算与物理约束用离线构造数据验证。
"""
import numpy as np
import pytest

from wss_capopt.data_sources.openmeteo import (
    WeatherSeries,
    _parse,
    _fill_missing_inplace,
    pv_output_from_weather,
    wind_output_from_weather,
)
from wss_capopt.config import PVSpec, TurbineSpec


def _fake_raw(wind_kmh=True):
    """构造 Open-Meteo 风格的原始 JSON（风速单位 km/h）。"""
    T = 6
    return {
        "latitude": 39.9,
        "longitude": 116.4,
        "elevation": 49.0,
        "hourly_units": {
            "time": "iso8601",
            "shortwave_radiation": "W/m²",
            "temperature_2m": "°C",
            "wind_speed_10m": "km/h" if wind_kmh else "m/s",
            "wind_speed_100m": "km/h" if wind_kmh else "m/s",
            "wind_direction_100m": "°",
        },
        "hourly": {
            "time": [f"2024-01-01T{h:02d}:00" for h in range(T)],
            "shortwave_radiation": [0, 50, 200, 400, 300, 100],
            "temperature_2m": [-5, -4, -3, -2, -1, 0],
            "wind_speed_10m": [3.6, 7.2, 10.8, 14.4, 18.0, 21.6],  # km/h => 1..6 m/s
            "wind_speed_100m": [7.2, 14.4, 21.6, 28.8, 36.0, 43.2],  # km/h => 2..12 m/s
            "wind_direction_100m": [180, 185, 190, 195, 200, 205],
        },
    }


def test_wind_unit_conversion_kmh_to_ms():
    """Open-Meteo 默认 km/h，解析时必须换算成 m/s。"""
    ws = _parse(_fake_raw(wind_kmh=True), 39.9, 116.4)
    # 100m 首值 7.2 km/h = 2.0 m/s
    assert ws.wind_speed_100m[0] == pytest.approx(2.0, abs=1e-6)
    assert ws.wind_speed_10m[0] == pytest.approx(1.0, abs=1e-6)


def test_wind_unit_no_conversion_when_ms():
    ws = _parse(_fake_raw(wind_kmh=False), 39.9, 116.4)
    # 已是 m/s 则保持原值
    assert ws.wind_speed_100m[0] == pytest.approx(7.2, abs=1e-6)


def test_missing_values_filled():
    raw = _fake_raw()
    raw["hourly"]["temperature_2m"][2] = None
    ws = _parse(raw, 39.9, 116.4)
    _fill_missing_inplace(ws)
    assert not np.isnan(ws.temp_c).any()


def test_wind_output_not_exceed_capacity():
    """即使空气密度偏高，风电出力也不得超过装机容量。"""
    ws = _parse(_fake_raw(), 39.9, 116.4)
    out = wind_output_from_weather(ws, capacity_mw=100.0, turbine=TurbineSpec())
    assert np.all(out <= 100.0 + 1e-9)
    assert np.all(out >= 0.0)


def test_pv_output_bounds():
    ws = _parse(_fake_raw(), 39.9, 116.4)
    out = pv_output_from_weather(ws, capacity_mw=100.0, spec=PVSpec())
    assert np.all(out <= 100.0 + 1e-9)
    assert np.all(out >= 0.0)


@pytest.mark.skipif(
    __import__("os").environ.get("WSS_ALLOW_NET") != "1",
    reason="需要网络；设置 WSS_ALLOW_NET=1 开启（或命中本地缓存）",
)
def test_fetch_real_weather_online():
    from wss_capopt.data_sources.openmeteo import fetch_weather

    ws = fetch_weather(39.9, 116.4, "2024-01-01", "2024-01-02")
    assert len(ws) == 48
    assert np.nanmax(ws.ghi_wm2) >= 0
    # 真实北京冬季 100m 风速应远小于 30 m/s（若未换算 km/h 会达 40+）
    assert np.nanmax(ws.wind_speed_100m) < 30
