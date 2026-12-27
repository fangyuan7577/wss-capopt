"""尾流模型与需量电费测试（models/wind.py 尾流 / models/storage.py::peak_demand_charge）。

这些函数目前**未接入 pipeline**（wind.py 尾流、storage.py 需量管理均为独立工具）。
本轮只补测试，不改实现逻辑，因此断言只写「物理不变量」与「实现契约」，不绑定风向正负约定：
    * 尾流只会降低风速（有效风速 ≤ 自由流），不会凭空增大；
    * 尾流亏损随下游距离 / 径向距离增大而减小；
    * 单机（无上游）时有效风速 = 自由流；
    * 需量电费 = 峰值 × 单价，空输入给 (0, 0)。
"""
import numpy as np
import pytest

from wss_capopt.models.storage import peak_demand_charge
from wss_capopt.models.wind import (
    TurbineLayoutEntry,
    farm_wind_speeds,
    wake_deficit_gaussian,
    wake_deficit_jensen,
)

# --------------------------- wake_deficit_gaussian ---------------------------

def test_gaussian_deficit_decreases_with_downstream_distance():
    d_near = wake_deficit_gaussian(150.0, 0.0, 150.0)      # 1 倍直径下游
    d_far = wake_deficit_gaussian(1500.0, 0.0, 150.0)      # 10 倍直径下游
    assert d_far < d_near


def test_gaussian_deficit_decreases_with_radial_distance():
    on_axis = wake_deficit_gaussian(450.0, 0.0, 150.0)
    off_axis = wake_deficit_gaussian(450.0, 80.0, 150.0)
    assert off_axis < on_axis


def test_gaussian_deficit_in_unit_interval():
    # 钳位后：任意距离（含近场 x=0）亏损都应落在 [0, 1)。
    for x in (0.0, 50.0, 150.0, 450.0, 3000.0):
        for r in (0.0, 20.0, 100.0, 400.0):
            d = wake_deficit_gaussian(x, r, 150.0)
            assert 0.0 <= d < 1.0


def test_gaussian_center_deficit_clamped_below_one_near_field():
    # 修复前：x=150m,r=0 形心亏损 ≈ 1.1056（>1，物理不可能）；钳位后 < 1。
    d = wake_deficit_gaussian(150.0, 0.0, 150.0)
    assert d < 1.0


# --------------------------- jensen vs gaussian ---------------------------

def test_jensen_deficit_decreases_with_distance():
    # 既有回归：Jensen 亏损随下游距离递减
    assert wake_deficit_jensen(10 * 150, 150) < wake_deficit_jensen(2 * 150, 150)


# --------------------------- farm_wind_speeds ---------------------------

def test_farm_single_turbine_equals_free_stream():
    fs = np.array([8.0, 6.0, 4.0])
    res = farm_wind_speeds(fs, [TurbineLayoutEntry(0.0, 0.0)], 150.0)
    assert res.shape == (1, 3)
    np.testing.assert_allclose(res[0], fs)


@pytest.mark.parametrize("model", ["jensen", "gaussian"])
def test_farm_no_turbine_exceeds_free_stream(model):
    fs = np.full(4, 8.0)
    layout = [TurbineLayoutEntry(0.0, 0.0), TurbineLayoutEntry(300.0, 0.0)]
    res = farm_wind_speeds(fs, layout, 150.0, model=model)
    assert res.shape == (2, 4)
    # 尾流只会降速：所有机组有效风速 ≤ 自由流，且非负有限
    assert np.all(res <= fs + 1e-12)
    assert np.all(res >= 0.0)
    assert np.all(np.isfinite(res))


@pytest.mark.parametrize("model", ["jensen", "gaussian"])
def test_farm_aligned_turbines_produce_a_deficit(model):
    # 两台顺风排列时，至少一台机组受尾流影响（有效风速严格小于自由流）
    fs = np.full(3, 8.0)
    layout = [TurbineLayoutEntry(0.0, 0.0), TurbineLayoutEntry(300.0, 0.0)]
    res = farm_wind_speeds(fs, layout, 150.0, model=model)
    assert res.min() < 8.0


def test_farm_output_shape_is_turbines_by_hours():
    fs = np.linspace(3.0, 12.0, 24)
    layout = [TurbineLayoutEntry(0.0, 0.0), TurbineLayoutEntry(400.0, 0.0),
              TurbineLayoutEntry(800.0, 0.0)]
    res = farm_wind_speeds(fs, layout, 150.0)
    assert res.shape == (3, 24)


# --------------------------- peak_demand_charge ---------------------------

def test_peak_demand_charge_uses_max_and_price():
    peak, charge = peak_demand_charge(np.array([1.0, 3.0, 2.0]), 100.0)
    assert peak == pytest.approx(3.0)
    assert charge == pytest.approx(3.0 * 100.0)


def test_peak_demand_charge_empty_returns_zero():
    peak, charge = peak_demand_charge(np.array([]), 100.0)
    assert peak == 0.0 and charge == 0.0


def test_peak_demand_charge_zero_price():
    peak, charge = peak_demand_charge(np.array([5.0, 2.0]), 0.0)
    assert peak == pytest.approx(5.0) and charge == 0.0
