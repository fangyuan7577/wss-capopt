import numpy as np
import pytest

from wss_capopt.config import PVSpec
from wss_capopt.models import pv


def test_pv_power_linear_in_poa():
    # 出力应与 POA 辐照成正比（标况附近线性）
    spec = PVSpec()
    p1 = pv.pv_power_output(np.array([500.0]), np.array([25.0]), 1.0, spec)
    p2 = pv.pv_power_output(np.array([1000.0]), np.array([25.0]), 1.0, spec)
    assert p2[0] == pytest.approx(2 * p1[0], rel=1e-6)


def test_pv_temperature_derating():
    # 组件温度升高应使出力下降（温度折损）
    spec = PVSpec()
    p_cool = pv.pv_power_output(np.array([1000.0]), np.array([10.0]), 1.0, spec)
    p_hot = pv.pv_power_output(np.array([1000.0]), np.array([60.0]), 1.0, spec)
    assert p_hot[0] < p_cool[0]


def test_pv_degradation_over_years():
    # 第 10 年出力应低于第 1 年（年衰减）
    spec = PVSpec()
    y1 = pv.pv_power_output(np.array([1000.0]), np.array([25.0]), 1.0, spec, year=1)
    y10 = pv.pv_power_output(np.array([1000.0]), np.array([25.0]), 1.0, spec, year=10)
    assert y10[0] < y1[0]


def test_pv_not_exceed_capacity():
    # 超高辐照下出力也不得超过扣除系统损耗后的额定容量
    spec = PVSpec()
    p = pv.pv_power_output(np.array([1500.0]), np.array([25.0]), 1.0, spec)
    assert p[0] <= 1.0


def test_cell_temperature_noct():
    # NOCT 模型：Tcell = Tamb + (NOCT-20)/800 × POA
    t = pv.cell_temperature_noct(np.array([800.0]), np.array([25.0]), noct=45.0)
    assert t[0] == pytest.approx(25.0 + (45 - 20) / 800 * 800)


def test_solar_position_noon_positive():
    # 正午太阳高度角应为正
    alt, _ = pv.solar_position(np.array([12.0]), 30.0, np.array([172]))
    assert alt[0] > 0


def test_poa_nonnegative():
    # 倾斜面辐照不应出现负值
    n = 24
    ghi = np.full(n, 500.0)
    alt = np.linspace(-30, 90, n)
    az = np.full(n, 180.0)
    poa = pv.poa_from_ghi_split(ghi, alt, 25.0, 180.0, az)
    assert np.all(poa >= 0)
