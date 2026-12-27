import numpy as np
import pytest

from wss_capopt.models.load import LoadSpec, TOUTariff, generate_load_series


def test_load_annual_energy_matches():
    spec = LoadSpec(load_type="industrial", annual_energy_mwh=50_000.0)
    series = generate_load_series(8760, spec, rng=np.random.default_rng(0), noise=0.0)
    # 逐时 MW·1h 求和即 MWh；无噪声缩放后应≈目标
    assert series.annual_energy_mwh == series.values_mw.sum()
    assert abs(series.annual_energy_mwh - 50_000.0) / 50_000.0 < 0.01


def test_load_peak_matches():
    spec = LoadSpec(load_type="commercial", peak_load_mw=10.0)
    series = generate_load_series(24 * 10, spec, rng=np.random.default_rng(0))
    assert series.peak_mw <= 10.0 * 1.2


def test_weekend_lower_than_weekday():
    spec = LoadSpec(load_type="industrial", annual_energy_mwh=8760.0, weekend_scale=0.5)
    series = generate_load_series(24 * 14, spec, start_weekday=0, rng=np.random.default_rng(1), noise=0.0)
    v = series.values_mw
    # 第 0-4 天为工作日，第 5-6 天为周末；比较日均电量（周末×0.5 应显著更低）
    weekday_daily = v[0 : 24 * 5].reshape(5, 24).sum(axis=1).mean()
    weekend_daily = v[24 * 5 : 24 * 7].reshape(2, 24).sum(axis=1).mean()
    assert weekend_daily < weekday_daily


def test_tou_prices():
    tou = TOUTariff()
    prices = tou.price_series(24)
    assert prices.max() == tou.peak_price
    assert prices.min() == tou.flat_price  # 非峰时段为平价


def test_tou_prices_month_filter():
    """给了月份：仅峰月份 + 峰时段才取峰价，其余平段。"""
    tou = TOUTariff()
    month = np.full(48, 3)          # 非峰月份（3 月）
    prices = tou.price_series(48, month_of_hour=month)
    assert prices.max() == tou.flat_price  # 非峰月份所有时段都是平价
    month7 = np.full(48, 7)         # 峰月份（7 月）
    prices7 = tou.price_series(48, month_of_hour=month7)
    assert prices7.max() == tou.peak_price


def test_load_from_csv_reads_column(tmp_path):
    from wss_capopt.models.load import load_from_csv

    p = tmp_path / "load.csv"
    p.write_text("timestamp,load_mw\n2024-01-01 00:00,10\n2024-01-01 01:00,20\n", encoding="utf-8")
    s = load_from_csv(p)
    assert len(s) == 2
    assert np.allclose(s.values_mw, [10.0, 20.0])


def test_load_from_csv_missing_column_raises(tmp_path):
    from wss_capopt.models.load import load_from_csv

    p = tmp_path / "load.csv"
    p.write_text("timestamp,other\n2024-01-01 00:00,10\n", encoding="utf-8")
    with pytest.raises(ValueError, match="load_mw"):
        load_from_csv(p)
