# 公式 ↔ 源码 ↔ 测试 追溯表

> 修改任一公式，请同步本表与对应测试。

## 风电

| 公式 | 源码 | 测试 |
|---|---|---|
| Weibull 均值 μ = c·Γ(1+1/k) | `models/wind.py::weibull_mean` | `test_wind.py::test_weibull_mean_roundtrip` |
| 风切变幂律 v=v_ref·(h/h_ref)^α | `models/wind.py::wind_shear_power_law` | `test_wind.py::test_wind_shear_power_law_increases_with_height` |
| 风切变对数律 | `models/wind.py::wind_shear_log_law` | `test_wind.py::test_wind_shear_log_law` |
| 空气密度 ρ=p/(R·T) | `models/wind.py::air_density` | `test_wind.py::test_air_density_standard` |
| 功率曲线三段式 | `models/wind.py::PowerCurve.power` | `test_wind.py::test_power_curve_regions` |
| Jensen 尾流亏损 | `models/wind.py::wake_deficit_jensen` | `test_wind.py::test_wake_deficit_decreases_with_distance` |

## 光伏

| 公式 | 源码 | 测试 |
|---|---|---|
| POA 各向同性 | `models/pv.py::poa_irradiance` | `test_pv.py::test_poa_nonnegative` |
| NOCT 组件温度 | `models/pv.py::cell_temperature_noct` | `test_pv.py::test_cell_temperature_noct` |
| 功率温度折损 | `models/pv.py::pv_power_output` | `test_pv.py::test_pv_temperature_derating` |
| 年衰减 | `models/pv.py::pv_power_output` | `test_pv.py::test_pv_degradation_over_years` |

## 储能

| 公式 | 源码 | 测试 |
|---|---|---|
| SOC 演进 + 效率 | `models/storage.py::BatterySimulator.step` | `test_storage_dispatch.py` |
| 循环寿命折算 | `models/storage.py::battery_life_degradation` | 待补 |

## 经济

| 公式 | 源码 | 测试 |
|---|---|---|
| NPV=Σ CF_t/(1+r)^t | `economics/metrics.py::_npv` | `test_economics.py::test_compute_cashflow_consistency` |
| IRR（二分法 NPV=0） | `economics/metrics.py::irr` | `test_economics.py::test_irr_known_case` |
| 回收期（线性插值） | `economics/metrics.py::payback_period` | `test_economics.py::test_payback_period` |
| LCOE | `economics/metrics.py::lcoe` | `test_economics.py::test_lcoe_positive` |
