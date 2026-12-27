"""储能循环寿命折算测试（models/storage.py::battery_life_degradation）。

该函数是「按年循环次数估算年容量衰减比例」的独立纯函数，当前**未接入主流程**
（storage.py 模块 docstring 已注明），本轮只补测试与 FORMULAS 追溯，不改实现。

口径（实现约定，测试即契约）：
    degradation = min(cycles_per_year / max(cycle_life, 1), 0.05)
    —— 年衰减 = 年循环次数 / 循环寿命；分母下限取 1 防除零；结果封顶 5%（0.05）。
"""
import pytest

from wss_capopt.config import BatterySpec
from wss_capopt.models.storage import battery_life_degradation


def test_linear_below_cap():
    # 120 次/年 ÷ 6000 次寿命 = 0.02，未触顶
    spec = BatterySpec(cycle_life=6000)
    assert battery_life_degradation(spec, 120) == pytest.approx(0.02)


def test_zero_cycles_is_zero():
    # 不循环 → 无衰减
    spec = BatterySpec(cycle_life=6000)
    assert battery_life_degradation(spec, 0) == 0.0


def test_capped_at_five_percent():
    # 6000/6000 = 1.0（远超 5%）→ 封顶 0.05
    spec = BatterySpec(cycle_life=6000)
    assert battery_life_degradation(spec, 6000) == pytest.approx(0.05)
    assert battery_life_degradation(spec, 12000) == pytest.approx(0.05)


def test_zero_cycle_life_does_not_divide_by_zero():
    # 循环寿命为 0 时用 max(life,1) 防除零，结果封顶 0.05，而非抛 ZeroDivisionError
    spec = BatterySpec(cycle_life=0)
    assert battery_life_degradation(spec, 100) == pytest.approx(0.05)


def test_negative_cycle_life_does_not_divide_by_zero():
    spec = BatterySpec(cycle_life=-5)
    assert battery_life_degradation(spec, 100) == pytest.approx(0.05)


def test_monotonic_non_decreasing_in_cycles():
    # 循环次数越多，衰减越大（在封顶前严格增，封顶后持平）
    spec = BatterySpec(cycle_life=6000)
    vals = [battery_life_degradation(spec, c) for c in (0, 60, 120, 240, 300, 600)]
    assert all(b >= a for a, b in zip(vals, vals[1:]))


def test_bounded_in_unit_interval():
    spec = BatterySpec(cycle_life=6000)
    for c in (0, 1, 120, 6000, 1e9):
        v = battery_life_degradation(spec, c)
        assert 0.0 <= v <= 0.05
