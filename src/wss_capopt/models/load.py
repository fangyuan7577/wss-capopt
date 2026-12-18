"""负荷模型：多类型负荷、周末/节假日差异、CSV 导入、分时电价.

设计目标：
    * 提供若干典型负荷模板（居民 / 工业 / 商业），可直接生成逐时负荷曲线
    * 支持工作日/周末/节假日 三种日型的形状差异与缩放
    * 支持从 CSV 导入实测负荷（列：timestamp, load_mw 或 load_kw）
    * 分时电价（TOU）向量化：给定峰/平/谷时段与电价
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


# --------------------------------------------------------------------------- #
# 典型负荷模板（归一化日形状，均值≈1）
# --------------------------------------------------------------------------- #
def _residential_shape() -> np.ndarray:
    """居民：早晚双峰。"""
    h = np.arange(24)
    base = 0.6
    morning = np.exp(-((h - 8) ** 2) / (2 * 2.0 ** 2)) * 0.8
    evening = np.exp(-((h - 19) ** 2) / (2 * 2.5 ** 2)) * 1.0
    shape = base + morning + evening
    return shape / shape.mean()


def _industrial_shape() -> np.ndarray:
    """工业：白天平顶，夜间低谷。"""
    h = np.arange(24)
    shape = np.where((h >= 8) & (h < 18), 1.35, 0.55)
    # 平滑边界
    shape = np.convolve(shape, np.array([0.2, 0.6, 0.2]), mode="same")
    return shape / shape.mean()


def _commercial_shape() -> np.ndarray:
    """商业：白天高峰，夜间极低。"""
    h = np.arange(24)
    shape = 0.35 + 1.0 * np.exp(-((h - 14) ** 2) / (2 * 4.0 ** 2))
    return shape / shape.mean()


LOAD_TEMPLATES = {
    "residential": _residential_shape,
    "industrial": _industrial_shape,
    "commercial": _commercial_shape,
}


@dataclass
class LoadSpec:
    """负荷配置。"""

    load_type: str = "industrial"
    annual_energy_mwh: float = 50_000.0     # 年用电量
    peak_load_mw: float | None = None       # 若给定则优先于年电量缩放
    weekend_scale: float = 0.85             # 周末相对工作日的缩放
    holiday_scale: float = 0.70             # 节假日缩放
    holidays: list[int] = field(default_factory=list)  # 一年中的第几天（1-366）


class LoadSeries:
    """逐时负荷序列容器。"""

    def __init__(self, values_mw: np.ndarray):
        self.values_mw = np.asarray(values_mw, dtype=float)

    def __len__(self) -> int:
        return int(self.values_mw.shape[0])

    @property
    def annual_energy_mwh(self) -> float:
        return float(np.sum(self.values_mw))  # 逐时 MW·1h = MWh

    @property
    def peak_mw(self) -> float:
        return float(np.max(self.values_mw))

    @property
    def min_mw(self) -> float:
        return float(np.min(self.values_mw))


def generate_load_series(
    n_hours: int,
    spec: LoadSpec,
    *,
    start_weekday: int = 0,  # 0=Monday
    rng: np.random.Generator | None = None,
    noise: float = 0.03,
) -> LoadSeries:
    """生成逐时负荷曲线（MW）。

    * 先得到归一化日形状
    * 叠加周末/节假日缩放
    * 加少量噪声
    * 按年电量或峰值缩放到目标
    """
    if rng is None:
        rng = np.random.default_rng()
    if spec.load_type not in LOAD_TEMPLATES:
        raise ValueError(f"未知负荷类型: {spec.load_type}，可选 {list(LOAD_TEMPLATES)}")

    day_shape = LOAD_TEMPLATES[spec.load_type]()
    hours = np.arange(n_hours)
    hour_of_day = hours % 24
    day_index = hours // 24

    values = day_shape[hour_of_day].astype(float)

    # 周末 / 节假日缩放
    weekday = (start_weekday + day_index) % 7
    weekend_mask = weekday >= 5
    values[weekend_mask] *= spec.weekend_scale

    if spec.holidays:
        holiday_set = set(spec.holidays)
        for d in range(int(day_index.max()) + 1):
            if (d + 1) in holiday_set:
                values[day_index == d] *= spec.holiday_scale

    # 噪声
    values *= 1.0 + rng.normal(0.0, noise, size=n_hours)

    # 缩放到目标
    if spec.peak_load_mw is not None:
        scale = spec.peak_load_mw / values.max()
    else:
        scale = spec.annual_energy_mwh / values.sum()
    return LoadSeries(values * scale)


def load_from_csv(path: str | Path, column: str = "load_mw") -> LoadSeries:
    """从 CSV 读取逐时负荷。

    CSV 需含一列 ``column``（默认 load_mw），可选 timestamp 列做排序。
    """
    import pandas as pd

    df = pd.read_csv(path)
    if "timestamp" in df.columns:
        df = df.sort_values("timestamp")
    if column not in df.columns:
        raise ValueError(f"CSV 中找不到列 '{column}'，现有列：{list(df.columns)}")
    return LoadSeries(df[column].to_numpy(dtype=float))


# --------------------------------------------------------------------------- #
# 分时电价
# --------------------------------------------------------------------------- #
@dataclass
class TOUTariff:
    """分时电价（元/kWh）。"""

    peak_hours: set[int] = field(default_factory=lambda: {10, 11, 12, 13, 14, 15, 18, 19, 20})
    peak_price: float = 1.10
    flat_price: float = 0.65
    valley_price: float = 0.30
    peak_months: set[int] = field(default_factory=lambda: {7, 8, 9, 12, 1})

    def price_series(self, n_hours: int, month_of_hour: np.ndarray | None = None) -> np.ndarray:
        hours = np.arange(n_hours)
        hour_of_day = hours % 24
        prices = np.full(n_hours, self.flat_price, dtype=float)
        in_peak_hour = np.isin(hour_of_day, list(self.peak_hours))
        if month_of_hour is None:
            prices[in_peak_hour] = self.peak_price
        else:
            peak = in_peak_hour & np.isin(month_of_hour, list(self.peak_months))
            prices[peak] = self.peak_price
        return prices
