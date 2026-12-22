"""用户自带数据接入：把用户上传的气象 / 负荷 CSV 读成平台标准序列.

背景
----
平台默认用合成气象/负荷（`pipeline.run_scenario`），与 SAM 用真实气象相比会天然偏差。
要做到「同源对标」，需要让平台用**和 SAM 完全同一套**的气象/负荷文件算出力。
本模块负责读取用户上传的 CSV，并组装成与内置口径一致的 `WeatherSeries` / 负荷数组。

数据格式（尽量宽松、容错）
------------------------
气象 CSV（用于风光出力）：
    * 必须有一列时间（列名含 ``time`` / ``timestamp`` / ``date``）
    * 辐照列名含 ``ghi`` 或 ``shortwave``（W/m²）
    * 气温列名含 ``temp``（℃）
    * 风速列名含 ``wind`` 且含 ``100``（m/s → 100m 风速）；若只有含 ``10`` 的，则按对数律外推
    * 可选：``wind_dir``（度）
    * 风速单位：若列名/表头含 ``km/h`` 会自动 /3.6；否则按 m/s（并在报告里提示）

负荷 CSV：
    * 必须有一列时间 + 一列负荷（列名含 ``load``，单位 MW）；若列名含 ``kw`` 会 /1000

所有读入后都会：排序 → 对齐到同样长度 → 缺测线性插值 → 非负裁剪。
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..data_sources.openmeteo import WeatherSeries


def _read_csv_any(path: str | Path) -> tuple[list[str], list[list[str]]]:
    """读任意编码的 CSV（优先 UTF-8-sig，回退 GBK），返回 (header, rows)。"""
    raw = Path(path).read_bytes()
    text = None
    # 依次尝试常见编码，读到第一个能成功解码的为止
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"无法解码 CSV（尝试 utf-8/gbk 均失败）：{path}")

    import csv

    rows = list(csv.reader(io.StringIO(text)))
    # 丢弃全空行
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ValueError(f"CSV 为空：{path}")
    header = [h.strip() for h in rows[0]]
    return header, rows[1:]


def _find_col(
    header: list[str], *keywords: str, require: bool = True,
    exclude: tuple[str, ...] = (),
) -> int | None:
    """按关键字（全部不区分大小写包含）找列下标，取第一个命中。

    ``exclude`` 中的关键字任一命中即跳过该列（用于排除 wind_dir/wind_direction 等）。
    """
    low = [h.lower() for h in header]
    for i, h in enumerate(low):
        # 所有关键字都命中才算候选列
        if all(k.lower() in h for k in keywords):
            # 命中任一排除关键字则跳过
            if any(x.lower() in h for x in exclude):
                continue
            return i
    if require:
        raise ValueError(f"CSV 缺少包含 {keywords} 的列，现有列：{header}")
    return None


def _to_float(x: str) -> float:
    # 去掉千分位逗号；常见缺测标记统一转 NaN
    s = (x or "").strip().replace(",", "")
    if s == "" or s.lower() in ("na", "nan", "null", "-", "--"):
        return float("nan")
    return float(s)


def _interp_nan(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr, dtype=float)
    if np.all(np.isnan(arr)):
        raise ValueError("某列全部缺测，无法插值。")
    if np.any(np.isnan(arr)):
        # 对缺测点做线性插值
        idx = np.arange(len(arr))
        good = ~np.isnan(arr)
        arr = np.interp(idx, idx[good], arr[good])
    return arr


@dataclass
class LoadedWeather:
    series: WeatherSeries
    notes: list[str]


def _sort_rows_by_time(header: list[str], rows: list[list[str]], ci_time: int) -> tuple[list[list[str]], bool]:
    """按时间列排序行（尽量 ISO 字符串可直接字典序比较）。返回 (rows, 是否发生过重排)。"""
    def key(r):
        # 以时间列字符串直接字典序排序（ISO 格式可直接比较）
        return (r[ci_time] or "").strip()

    ordered = sorted(rows, key=key)
    return ordered, ordered != rows


def load_weather_csv(
    path: str | Path,
    *,
    latitude: float = 0.0,
    longitude: float = 0.0,
    elevation_m: float = 0.0,
) -> LoadedWeather:
    """把用户气象 CSV 读成 WeatherSeries（字段名/单位尽量自动识别）。"""
    header, rows = _read_csv_any(path)
    notes: list[str] = []

    ci_time = _find_col(header, "time", require=False)
    # 时间列可用 time / timestamp / date 三种命名
    if ci_time is None:
        ci_time = _find_col(header, "timestamp", require=False)
    if ci_time is None:
        ci_time = _find_col(header, "date")
    # 按时间排序，避免用户 CSV 乱序导致与 SAM 侧时间轴错位
    rows, reordered = _sort_rows_by_time(header, rows, ci_time)
    if reordered:
        notes.append("已按时间列重新排序（原文件时间非升序）。")
    ci_ghi = _find_col(header, "ghi", require=False)
    if ci_ghi is None:
        ci_ghi = _find_col(header, "shortwave")   # Open-Meteo 常用列名
    ci_temp = _find_col(header, "temp")
    # 风速列必须排除风向列（wind_dir / wind_direction / wd 等），否则会把风向当风速
    _wind_excl = ("dir", "wd", "direction")
    ci_wind100 = _find_col(header, "wind", "100", require=False, exclude=_wind_excl)
    ci_wind10 = (
        _find_col(header, "wind", "10", require=False, exclude=_wind_excl)
        if ci_wind100 is None else None
    )
    # 风向列（可无）：优先 wind_dir/wind_direction，再次 wd
    ci_wdir = _find_col(header, "wind", "dir", require=False)
    if ci_wdir is None:
        ci_wdir = _find_col(header, "wind_direction", require=False)
    if ci_wdir is None:
        ci_wdir = _find_col(header, "wd", require=False)

    times = [r[ci_time].strip() for r in rows]
    ghi = _interp_nan([_to_float(r[ci_ghi]) for r in rows])
    temp = _interp_nan([_to_float(r[ci_temp]) for r in rows])

    if ci_wind100 is None and ci_wind10 is None:
        raise ValueError(f"CSV 缺少风速列（需含 wind+100 或 wind+10，且不能只是风向列），现有列：{header}")

    wind_col = ci_wind100 if ci_wind100 is not None else ci_wind10
    wind_header_low = header[wind_col].lower()
    # 判断风速单位是否为 km/h，需换算成 m/s
    kmh = "km/h" in wind_header_low or "kmh" in wind_header_low
    factor = 1.0 / 3.6 if kmh else 1.0
    if ci_wind100 is not None:
        wind100 = _interp_nan([_to_float(r[ci_wind100]) for r in rows]) * factor
        wind10 = wind100.copy()
        notes.append(f"风速取 100m 列，单位按 {'km/h→m/s' if kmh else 'm/s'}。")
    else:
        wind10 = _interp_nan([_to_float(r[ci_wind10]) for r in rows]) * factor
        # 只有 10m 风速：用对数律外推到 100m
        from ..models.wind import wind_shear_log_law

        wind100 = wind_shear_log_law(wind10, h_ref=10.0, h_target=100.0, z0=0.03)
        notes.append("只有 10m 风速，已用对数律外推到 100m。")

    if ci_wdir is not None:
        wdir = _interp_nan([_to_float(r[ci_wdir]) for r in rows])
    else:
        # 无风向列时按 0°（本项目出力模型不依赖风向）
        wdir = np.zeros(len(rows))
        notes.append("无风向列，按 0° 处理（本项目出力模型不依赖风向）。")

    ghi = np.clip(ghi, 0, None)   # 辐照不取负值
    series = WeatherSeries(
        latitude=latitude, longitude=longitude, elevation_m=elevation_m,
        times=times, ghi_wm2=ghi, temp_c=temp,
        wind_speed_10m=wind10, wind_speed_100m=wind100, wind_dir_100m=wdir,
        source="user-upload",
    )
    return LoadedWeather(series=series, notes=notes)


def load_load_csv(path: str | Path, *, column_hint: str = "load") -> np.ndarray:
    """把用户负荷 CSV 读成逐时 MW 数组（含 KW 自动换算）。"""
    header, rows = _read_csv_any(path)
    ci = _find_col(header, column_hint, require=False)
    if ci is None:
        # 退一步：找第二列当负荷（第一列通常是时间）
        if len(header) < 2:
            raise ValueError(f"负荷 CSV 列不足，现有列：{header}")
        ci = 1
    # 若存在时间列则按时间排序，保证与气象/ SAM 时间轴对齐
    ci_time = _find_col(header, "time", require=False)
    if ci_time is None:
        ci_time = _find_col(header, "timestamp", require=False)
    if ci_time is None:
        ci_time = _find_col(header, "date", require=False)
    if ci_time is not None and ci_time != ci:
        rows, _ = _sort_rows_by_time(header, rows, ci_time)
    is_kw = "kw" in header[ci].lower() and "mwh" not in header[ci].lower()
    vals = _interp_nan([_to_float(r[ci]) for r in rows])
    if is_kw:
        vals = vals / 1000.0   # kW → MW
    return np.clip(vals, 0, None)
