"""真实气象数据接入（Open-Meteo Archive API）.

用真实再分析数据替换合成气象，驱动 pvlib / windpowerlib 计算风光出力。

数据源
------
Open-Meteo Archive API（免注册、免费）：
    https://archive-api.open-meteo.com/v1/archive
    逐时字段：shortwave_radiation(GHI, W/m²)、temperature_2m(℃)、
             wind_speed_10m / wind_speed_100m (m/s)、wind_direction_100m(°)

可靠性设计
----------
* **本地缓存**：按 (lat, lon, 起止日期) 缓存到 `data/weather/cache/*.json`，
  离线可复现、避免重复请求。
* **离线回退**：网络不可用时，若缓存存在则用缓存；否则抛明确错误，
  绝不用合成数据冒充真实数据（见 AGENTS.md「合成数据免责」）。
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from ..config import DATA_DIR

API_URL = "https://archive-api.open-meteo.com/v1/archive"
CACHE_DIR = DATA_DIR / "weather" / "cache"

HOURLY_FIELDS = [
    "shortwave_radiation",
    "temperature_2m",
    "wind_speed_10m",
    "wind_speed_100m",
    "wind_direction_100m",
]

R_DRY_AIR = 287.05
GRAVITY = 9.80665


@dataclass
class WeatherSeries:
    """一地点、一段时间内的逐时气象序列（UTC）。"""

    latitude: float
    longitude: float
    elevation_m: float
    times: list[str]              # ISO 字符串
    ghi_wm2: np.ndarray           # 水平面总辐照
    temp_c: np.ndarray            # 2m 气温
    wind_speed_10m: np.ndarray    # m/s
    wind_speed_100m: np.ndarray   # m/s
    wind_dir_100m: np.ndarray     # 度
    source: str = "open-meteo-archive"

    def __len__(self) -> int:
        return len(self.times)


def _cache_key(lat: float, lon: float, start: str, end: str) -> str:
    # 用坐标（4 位小数）+ 起止日期生成稳定的缓存键
    raw = f"{lat:.4f}_{lon:.4f}_{start}_{end}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _cache_path(lat: float, lon: float, start: str, end: str) -> Path:
    # 缓存文件：<md5>.json
    return CACHE_DIR / f"{_cache_key(lat, lon, start, end)}.json"


def _fetch_raw(lat: float, lon: float, start: str, end: str, timeout: float = 30.0) -> dict:
    # 拼接 Open-Meteo Archive API 的查询串（UTC 时区）
    params = (
        f"?latitude={lat}&longitude={lon}"
        f"&start_date={start}&end_date={end}"
        f"&hourly={','.join(HOURLY_FIELDS)}&timezone=UTC"
    )
    url = API_URL + params
    # 带 User-Agent，避免被服务端拒绝
    req = urllib.request.Request(url, headers={"User-Agent": "wss-capopt/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _parse(raw: dict, lat: float, lon: float) -> WeatherSeries:
    h = raw["hourly"]                  # 逐时数据块
    units = raw.get("hourly_units", {})
    # Open-Meteo 默认风速单位是 km/h，必须换算为 m/s（模型全部按 m/s 口径）
    wind_factor = 1.0
    if "km/h" in str(units.get("wind_speed_10m", "")).lower():
        wind_factor = 1.0 / 3.6

    def arr(key, factor: float = 1.0):
        # 把 JSON 列表转 numpy，None 变 NaN，并乘单位换算因子
        return np.array(
            [np.nan if v is None else float(v) * factor for v in h[key]], dtype=float
        )

    return WeatherSeries(
        latitude=lat,
        longitude=lon,
        elevation_m=float(raw.get("elevation", 0.0)),
        times=list(h["time"]),
        ghi_wm2=arr("shortwave_radiation"),
        temp_c=arr("temperature_2m"),
        wind_speed_10m=arr("wind_speed_10m", wind_factor),
        wind_speed_100m=arr("wind_speed_100m", wind_factor),
        wind_dir_100m=arr("wind_direction_100m"),
    )


def fetch_weather(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    *,
    use_cache: bool = True,
    timeout: float = 30.0,
) -> WeatherSeries:
    """抓取逐时气象（优先缓存）。日期格式 'YYYY-MM-DD'。

    缺测值会被线性插值补齐；若整列全缺测则抛错。
    """
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cpath = _cache_path(latitude, longitude, start_date, end_date)

    if use_cache and cpath.exists():
        # 命中缓存：直接读本地 JSON
        raw = json.loads(cpath.read_text(encoding="utf-8"))
    else:
        try:
            raw = _fetch_raw(latitude, longitude, start_date, end_date, timeout)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            # 网络失败：有缓存则回退缓存，否则明确报错（不伪造数据）
            if cpath.exists():
                raw = json.loads(cpath.read_text(encoding="utf-8"))
            else:
                raise RuntimeError(
                    f"Open-Meteo 请求失败（{exc}），且无本地缓存。"
                    f"请检查网络，或先用合成数据路径（pipeline.run_scenario）。"
                ) from exc
        else:
            # 抓取成功：写入缓存，保证离线可复现
            cpath.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    ws = _parse(raw, latitude, longitude)
    _fill_missing_inplace(ws)
    return ws


def _fill_missing_inplace(ws: WeatherSeries) -> None:
    """对每个气象量做线性插值补缺测；全缺测则报错。"""
    for name in ("ghi_wm2", "temp_c", "wind_speed_10m", "wind_speed_100m", "wind_dir_100m"):
        arr = getattr(ws, name)
        if np.all(np.isnan(arr)):
            raise ValueError(f"气象字段 {name} 全部缺测，无法使用。")
        if np.any(np.isnan(arr)):
            # 线性插值补齐个别缺测点
            idx = np.arange(len(arr))
            good = ~np.isnan(arr)
            setattr(ws, name, np.interp(idx, idx[good], arr[good]))


# --------------------------------------------------------------------------- #
# 由气象算风光出力（接 pvlib / windpowerlib）
# --------------------------------------------------------------------------- #
def ghi_to_poa_pvlib(
    ws: WeatherSeries,
    *,
    tilt_deg: float = 25.0,
    azimuth_deg: float = 180.0,
    albedo: float = 0.2,
) -> tuple[np.ndarray, np.ndarray]:
    """用 pvlib 把 GHI 拆成 DNI/DHI 并转倾斜面 POA，返回 (poa, cell_temp)。

    若 pvlib 不可用，回退到本项目 models.pv 的简化实现。
    """
    import pandas as pd

    times = pd.DatetimeIndex(ws.times, tz="UTC")
    try:
        import pvlib

        # 用 pvlib 计算太阳位置、Erbs 拆分与倾斜面辐照（精度更高）
        loc = pvlib.location.Location(ws.latitude, ws.longitude, tz="UTC", altitude=ws.elevation_m)
        sp = loc.get_solarposition(times)
        erbs = pvlib.irradiance.erbs(
            ghi=pd.Series(ws.ghi_wm2, index=times), zenith=sp["zenith"], datetime_or_doy=times
        )
        dni = erbs["dni"].fillna(0.0).to_numpy()
        dhi = erbs["dhi"].fillna(0.0).to_numpy()
        solar_pos = pvlib.irradiance.get_total_irradiance(
            surface_tilt=tilt_deg,
            surface_azimuth=azimuth_deg,
            solar_zenith=sp["zenith"].to_numpy(),
            solar_azimuth=sp["azimuth"].to_numpy(),
            dni=dni,
            ghi=ws.ghi_wm2,
            dhi=dhi,
            albedo=albedo,
        )
        poa = np.nan_to_num(np.asarray(solar_pos["poa_global"], dtype=float), nan=0.0)
        poa = np.clip(poa, 0, None)
        # 组件温度统一用本项目 NOCT 模型（口径可控、与 models.pv 一致）
        from ..models.pv import cell_temperature_noct

        temp_cell = cell_temperature_noct(poa, ws.temp_c)
        return poa, temp_cell
    except ImportError:
        # 无 pvlib：回退到 models.pv 的简化纯 numpy 实现
        from ..models.pv import cell_temperature_noct, poa_from_ghi_split

        hours_local = pd.DatetimeIndex(times).hour.to_numpy()
        alt, az = _simple_solar_pos(hours_local, ws.latitude, times)
        poa = poa_from_ghi_split(ws.ghi_wm2, alt, tilt_deg, azimuth_deg, az, albedo)
        tcell = cell_temperature_noct(poa, ws.temp_c)
        return poa, tcell


def _simple_solar_pos(hours_local, latitude_deg, times):
    # 简化太阳位置（无 pvlib 时的兜底）
    from ..models.pv import solar_position

    day_of_year = times.dayofyear.to_numpy()
    return solar_position(np.asarray(hours_local, dtype=float), latitude_deg, day_of_year)


def pv_output_from_weather(
    ws: WeatherSeries, capacity_mw: float, spec, *, tilt_deg: float | None = None
) -> np.ndarray:
    """由真实气象计算光伏逐时出力（MW）。"""
    from ..models.pv import pv_power_output

    tilt = spec.tilt_deg if tilt_deg is None else tilt_deg
    # 由 POA 与组件温度算逐时出力
    poa, tcell = ghi_to_poa_pvlib(ws, tilt_deg=tilt, azimuth_deg=spec.azimuth_deg)
    return pv_power_output(poa, tcell, capacity_mw=capacity_mw, spec=spec)


def wind_speed_to_hub(
    ws: WeatherSeries,
    hub_height_m: float,
    *,
    z0: float = 0.03,
) -> np.ndarray:
    """把 100m 实测风速外推到轮毂高度。

    若轮毂=100m 直接用；否则用对数律（比幂律更贴近实测），并做空气密度修正前的风速。
    """
    from ..models.wind import wind_shear_log_law

    if abs(hub_height_m - 100.0) < 1e-6:
        return ws.wind_speed_100m.copy()   # 轮毂高度正好 100m，无需外推
    # 用对数律外推到目标轮毂高度
    return wind_shear_log_law(ws.wind_speed_100m, h_ref=100.0, h_target=hub_height_m, z0=z0)


def air_density_from_weather(ws: WeatherSeries) -> np.ndarray:
    """由实测气温与海拔估算空气密度 ρ = p/(R·T)。"""
    # 由海拔按标准大气压公式估算气压（Pa），再代入理想气体状态方程
    p = 101325.0 * (1.0 - 2.25577e-5 * ws.elevation_m) ** 5.25588
    return p / (R_DRY_AIR * (ws.temp_c + 273.15))


def wind_output_from_weather(ws: WeatherSeries, capacity_mw: float, turbine, *, z0: float = 0.03) -> np.ndarray:
    """由真实气象计算风电逐时出力（MW）。"""
    from ..models.wind import PowerCurve, wind_power_output

    v_hub = wind_speed_to_hub(ws, turbine.hub_height_m, z0=z0)
    # 用机组参数构造通用三段式功率曲线
    pc = PowerCurve(
        rated_power_mw=turbine.rated_power_mw,
        cut_in_speed=turbine.cut_in_speed,
        rated_speed=turbine.rated_speed,
        cut_out_speed=turbine.cut_out_speed,
    )
    # 单机出力 / 单机额定 = 归一化系数（0~1），乘总装机
    unit = wind_power_output(v_hub, pc, n_turbines=1, air_density=air_density_from_weather(ws)) / turbine.rated_power_mw
    return unit * capacity_mw


# --------------------------------------------------------------------------- #
# 便捷：拉一年数据
# --------------------------------------------------------------------------- #
def fetch_year(latitude: float, longitude: float, year: int, **kwargs) -> WeatherSeries:
    # 计算整年日期区间（含闰年）
    start = date(year, 1, 1).isoformat()
    end = (date(year + 1, 1, 1) - timedelta(days=1)).isoformat()
    return fetch_weather(latitude, longitude, start, end, **kwargs)
