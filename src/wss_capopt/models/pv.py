"""光伏物理与资源模型（与 pv-calc 口径对齐，可复用）.

包含：
    * 简化太阳位置 (solar position) —— 无 pvlib 依赖时的纯 numpy 兜底
    * 倾斜面 POA 辐照转换（各向同性天空模型）
    * 组件温度模型（NOCT / 简化 Faiman）
    * 功率换算（含温度折损、系统损耗、首年与逐年衰减）
    * 若安装 pvlib，则可在 ``use_pvlib=True`` 时代理到 pvlib 做更高精度计算
"""
from __future__ import annotations

import numpy as np

from ..config import STC_IRRADIANCE, STC_TEMPERATURE, PVSpec


# --------------------------------------------------------------------------- #
# 太阳几何（简化但可用；pvlib 存在时建议用 pvlib）
# --------------------------------------------------------------------------- #
def declination_deg(day_of_year: np.ndarray) -> np.ndarray:
    """Cooper 公式：太阳赤纬角。"""
    return 23.45 * np.sin(np.radians(360.0 * (284 + day_of_year) / 365.0))


def solar_position(
    timestamps_utc_hour: np.ndarray, latitude_deg: float, day_of_year: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """返回 (太阳高度角, 方位角)，单位度。

    采用简单的时角法（未含时差方程 refinement），用于无 pvlib 时的兜底。
    """
    lat = np.radians(latitude_deg)                # 纬度转弧度
    decl = np.radians(declination_deg(day_of_year))  # 太阳赤纬转弧度
    # 时角：以正午为 0，每小时 15°
    hour_angle = np.radians(15.0 * (np.asarray(timestamps_utc_hour, dtype=float) - 12.0))
    # 高度角的正弦（球面三角关系）
    sin_alt = np.sin(lat) * np.sin(decl) + np.cos(lat) * np.cos(decl) * np.cos(hour_angle)
    altitude = np.degrees(np.arcsin(np.clip(sin_alt, -1.0, 1.0)))
    # 方位角（以正北为 0，顺时针）
    cos_az = (
        np.sin(decl) - np.sin(lat) * np.sin(np.radians(altitude))
    ) / (np.cos(lat) * np.cos(np.radians(altitude)) + 1e-9)
    azimuth = np.degrees(np.arccos(np.clip(cos_az, -1.0, 1.0)))
    # 下午时角为正，方位角取对称值（镜像到西半侧）
    azimuth = np.where(hour_angle > 0, 360.0 - azimuth, azimuth)
    return altitude, azimuth


# --------------------------------------------------------------------------- #
# POA 辐照
# --------------------------------------------------------------------------- #
def poa_irradiance(
    ghi: np.ndarray,
    dni: np.ndarray,
    dhi: np.ndarray,
    altitude_deg: np.ndarray,
    azimuth_deg: np.ndarray,
    tilt_deg: float,
    surface_azimuth_deg: float,
    albedo: float = 0.2,
) -> np.ndarray:
    """倾斜面总辐照 POA（各向同性天空）。

    POA = DNI·cos(AOI) + DHI·(1+cosβ)/2 + GHI·albedo·(1-cosβ)/2
    """
    alt = np.radians(altitude_deg)              # 太阳高度角
    az = np.radians(azimuth_deg)                # 太阳方位角
    beta = np.radians(tilt_deg)                 # 组件倾角
    gamma = np.radians(surface_azimuth_deg)     # 组件朝向方位角

    # 入射角余弦：直射分量按 cos(AOI) 折算到倾斜面
    cos_aoi = (
        np.sin(alt) * np.cos(beta)
        + np.cos(alt) * np.sin(beta) * np.cos(az - gamma)
    )
    cos_aoi = np.clip(cos_aoi, 0.0, None)       # 背向太阳时取 0，不产生负辐照
    # 倾斜面总辐照 = 直射 + 散射（各向同性天空）+ 地面反射
    poa = (
        dni * cos_aoi
        + dhi * (1.0 + np.cos(beta)) / 2.0
        + ghi * albedo * (1.0 - np.cos(beta)) / 2.0
    )
    return np.clip(poa, 0.0, None)


def poa_from_ghi_split(
    ghi: np.ndarray,
    altitude_deg: np.ndarray,
    tilt_deg: float,
    surface_azimuth_deg: float,
    azimuth_deg: np.ndarray,
    albedo: float = 0.2,
) -> np.ndarray:
    """仅给定 GHI 时，用 Erbs 简化拆分 DNI/DHI 再算 POA。"""
    ghi = np.asarray(ghi, dtype=float)
    sin_alt = np.sin(np.radians(np.clip(np.asarray(altitude_deg, dtype=float), 0, 90)))
    clearness = np.where(sin_alt > 0, ghi / (STC_IRRADIANCE * sin_alt + 1e-9), 0.0)
    # Erbs 关系的粗简化：k_d ≈ 1.0 - 0.09·kt (kt<0.22) ... 这里用平滑近似
    kd = np.clip(1.0 - 0.5 * clearness, 0.10, 1.0)
    dhi = ghi * kd
    dni = np.where(sin_alt > 0, (ghi - dhi) / (sin_alt + 1e-9), 0.0)
    return poa_irradiance(ghi, dni, dhi, altitude_deg, azimuth_deg, tilt_deg, surface_azimuth_deg, albedo)


# --------------------------------------------------------------------------- #
# 组件温度
# --------------------------------------------------------------------------- #
def cell_temperature_noct(
    poa_wm2: np.ndarray, ambient_c: np.ndarray, noct: float = 45.0
) -> np.ndarray:
    """NOCT 模型：Tcell = Tamb + (NOCT-20)/800 · POA。"""
    return np.asarray(ambient_c, dtype=float) + (noct - 20.0) / 800.0 * np.asarray(poa_wm2, dtype=float)


# --------------------------------------------------------------------------- #
# 功率换算
# --------------------------------------------------------------------------- #
def pv_power_output(
    poa_wm2: np.ndarray,
    cell_temp_c: np.ndarray,
    capacity_mw: float,
    spec: PVSpec,
    *,
    year: int = 1,
) -> np.ndarray:
    """由 POA 与组件温度计算光伏交流出力（MW）。

    P = Cap · (POA/1000) · (1 + γ·(Tcell - 25)) · (1 - loss) · degradation(year)
    """
    poa = np.asarray(poa_wm2, dtype=float)
    tcell = np.asarray(cell_temp_c, dtype=float)
    # 温度折损因子：以 25℃ 为基准，按功率温度系数线性修正，负值时钳到 0
    temp_factor = 1.0 + spec.temp_coeff_pmax * (tcell - STC_TEMPERATURE)
    temp_factor = np.clip(temp_factor, 0.0, None)
    # 年衰减：第 1 年不衰减，之后逐年按固定比例递减
    degr = (1.0 - spec.degradation_per_year) ** (year - 1)
    # 标况折算后乘以系统综合损耗（线损/逆变器/污损等）
    power = capacity_mw * (poa / STC_IRRADIANCE) * temp_factor * (1.0 - spec.system_loss) * degr
    # 上限不超过扣除系统损耗后的额定容量
    return np.clip(power, 0.0, capacity_mw * (1.0 - spec.system_loss))


# --------------------------------------------------------------------------- #
# 简化 GHI 合成（用于无外部气象数据时的演示/测试）
# --------------------------------------------------------------------------- #
def synthetic_ghi(n_hours: int, day_of_year: np.ndarray, latitude_deg: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """合成逐时 GHI 与环境温度（用于演示 / 单元测试，非真实数据）。"""
    hours = np.arange(n_hours)
    local_hour = hours % 24
    alt, _ = solar_position(local_hour, latitude_deg, day_of_year)
    clear_sky = np.clip(np.sin(np.radians(alt)), 0, None) * STC_IRRADIANCE
    cloud = rng.uniform(0.5, 1.0, size=n_hours)
    ghi = clear_sky * cloud * 0.85
    ambient = 15.0 + 12.0 * np.sin(2 * np.pi * (day_of_year - 100) / 365.0) + 8.0 * np.clip(np.sin(np.radians(alt)), 0, None)
    return ghi, ambient
