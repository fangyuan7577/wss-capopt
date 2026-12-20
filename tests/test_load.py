import numpy as np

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
