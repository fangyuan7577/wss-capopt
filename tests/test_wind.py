import numpy as np
import pytest

from wss_capopt.models import wind


def test_weibull_mean_roundtrip():
    # 由 k、c 求均值，再由均值反推 c，应能还原
    c = 8.0
    k = 2.0
    mean = wind.weibull_mean(c, k)
    c2 = wind.weibull_c_from_mean(mean, k)
    assert c2 == pytest.approx(c, rel=1e-9)


def test_weibull_pdf_integrates_to_one():
    # Weibull 概率密度在 [0, ∞) 上积分应为 1
    c, k = 7.0, 2.2
    v = np.linspace(0, 40, 20001)
    pdf = wind.weibull_pdf(v, c, k)
    assert np.trapezoid(pdf, v) == pytest.approx(1.0, abs=1e-3)


def test_wind_shear_power_law_increases_with_height():
    # 幂律外推：更高处风速应更大
    v10 = np.array([5.0, 8.0])
    v100 = wind.wind_shear_power_law(v10, 10.0, 100.0, alpha=0.143)
    assert np.all(v100 > v10)


def test_wind_shear_log_law():
    # 对数律外推：100m 风速应高于 10m
    v = wind.wind_shear_log_law(np.array([5.0]), 10.0, 100.0, z0=0.03)
    assert v[0] > 5.0


def test_air_density_standard():
    # 15℃、101325 Pa 下空气密度应接近 1.225 kg/m³
    rho = wind.air_density(15.0, 101325.0)
    assert rho == pytest.approx(1.225, rel=1e-2)


def test_power_curve_regions():
    # 三段式功率曲线：切入前 0、额定区满发、切出后 0、过渡区介于两者
    pc = wind.PowerCurve(rated_power_mw=4.0, cut_in_speed=3.0, rated_speed=11.0, cut_out_speed=25.0)
    # 切入前 0
    assert pc.power(np.array([2.0]))[0] == 0.0
    # 额定区为额定功率
    assert pc.power(np.array([15.0]))[0] == 4.0
    # 切出后 0
    assert pc.power(np.array([26.0]))[0] == 0.0
    # 过渡区介于 0 与额定之间
    p = pc.power(np.array([7.0]))[0]
    assert 0.0 < p < 4.0


def test_power_curve_monotonic_in_transition():
    # 过渡区出力随风速单调不减
    pc = wind.PowerCurve(4.0)
    v = np.linspace(3.0, 11.0, 20)
    p = pc.power(v)
    assert np.all(np.diff(p) >= -1e-9)


def test_table_power_curve():
    # 查表曲线在两点之间做线性插值（7.5 m/s 应为 1.25 MW）
    speeds = np.array([0, 3, 6, 9, 12, 25])
    powers = np.array([0, 0, 0.5, 2.0, 3.0, 3.0])
    tpc = wind.TablePowerCurve(speeds, powers)
    assert tpc.power(np.array([7.5]))[0] == pytest.approx(1.25, rel=1e-3)


def test_wake_deficit_decreases_with_distance():
    # Jensen 尾流亏损随下游距离增大而衰减
    d_near = wind.wake_deficit_jensen(2 * 150, 150)
    d_far = wind.wake_deficit_jensen(10 * 150, 150)
    assert d_near > d_far > 0


def test_generate_wind_series_bounds(rng):
    # 生成的风速时序非负，年均值落在合理区间
    s = wind.generate_wind_speed_series(8760, 7.5, k=2.0, rng=rng)
    assert len(s) == 8760
    assert np.all(s >= 0)
    assert 4.0 < s.mean() < 11.0
