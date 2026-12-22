"""真实负荷数据接入（OPSD 开放电力系统数据 + 通用 CSV）.

数据源
------
* **OPSD**（Open Power System Data, data.open-power-system-data.org）：
  欧洲多国逐时实际负荷（ENTSO-E Transparency 口径），本项目抽取 2019 年
  德国(DE)、法国(FR) 全年逐时负荷，落地为 `data/loads/opsd_2019_DE_FR.csv`（样例，已入库）。
* **通用 CSV**：任意 `timestamp, load_mw` 两列即可导入（兼容用户自有数据）。

设计
----
* 读取后统一返回 ``LoadSeries``（MW，逐时），与 `models.load` 口径一致。
* 自动处理空值（线性插值）与时间排序。
* 支持按比例缩放到目标年电量/峰值电量（真实曲线 + 目标规模组合）。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..config import DATA_DIR
from ..models.load import LoadSeries

LOAD_DIR = DATA_DIR / "loads"

# 已入库的 OPSD 样例（2019 年，德国/法国逐时负荷，单位 MW）
OPSD_SAMPLE = LOAD_DIR / "opsd_2019_DE_FR.csv"
_OPSD_COLUMNS = {"DE": "DE_load_mw", "FR": "FR_load_mw"}


def load_opsd_sample(country: str = "DE", *, scale_to_annual_mwh: float | None = None) -> LoadSeries:
    """读取入库的 OPSD 真实负荷样例（DE / FR）。

    参数
    ----
    country : "DE" 或 "FR"
    scale_to_annual_mwh : 若给定，则把曲线线性缩放到该年电量（用于"真实形状 + 目标规模"）
    """
    country = country.upper()
    if country not in _OPSD_COLUMNS:
        raise ValueError(f"country 必须是 {list(_OPSD_COLUMNS)} 之一，收到 {country}")
    if not OPSD_SAMPLE.exists():
        raise FileNotFoundError(
            f"缺少 OPSD 样例 {OPSD_SAMPLE}；请运行 scripts/fetch_opsd_load.py 生成。"
        )
    import pandas as pd

    df = pd.read_csv(OPSD_SAMPLE)
    col = _OPSD_COLUMNS[country]   # 按国家取对应列
    # 非数值转 NaN，再补齐缺测
    values = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    values = _fill_nan(values)
    series = LoadSeries(values)
    if scale_to_annual_mwh is not None and series.annual_energy_mwh > 0:
        # 按目标年电量线性缩放（保持真实形状）
        series = LoadSeries(values * (scale_to_annual_mwh / series.annual_energy_mwh))
    return series


def load_csv(path: str | Path, column: str = "load_mw") -> LoadSeries:
    """通用 CSV 导入：``timestamp, <column>``，缺测自动插值。"""
    import pandas as pd

    df = pd.read_csv(path)
    if column not in df.columns:
        raise ValueError(f"CSV 缺少列 {column}，现有列：{list(df.columns)}")
    if "timestamp" in df.columns or "utc_timestamp" in df.columns:
        # 有时间列则按时间排序，保证时序连续
        tscol = "timestamp" if "timestamp" in df.columns else "utc_timestamp"
        df = df.sort_values(tscol)
    values = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
    return LoadSeries(_fill_nan(values))


def _fill_nan(values: np.ndarray) -> np.ndarray:
    if np.all(np.isnan(values)):
        raise ValueError("负荷序列全部为缺测值")
    if np.any(np.isnan(values)):
        # 线性插值补齐缺测点
        idx = np.arange(len(values))
        good = ~np.isnan(values)
        values = np.interp(idx, idx[good], values[good])
    return values


def resample_to_hours(series: LoadSeries, n_hours: int) -> LoadSeries:
    """把负荷序列重采样到指定年时长（如 8760h）。

    若原序列更长则截取；更短则循环拼接。
    """
    v = series.values_mw
    if len(v) >= n_hours:
        return LoadSeries(v[:n_hours])       # 原序列更长：截取前 n 小时
    reps = int(np.ceil(n_hours / len(v)))    # 原序列更短：循环拼接
    return LoadSeries(np.tile(v, reps)[:n_hours])
