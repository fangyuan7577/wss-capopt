"""风光储综合能源容量规划与运行优化平台 —— 风电物理与资源模型.

覆盖：
    * Weibull 风速分布（形状 k、尺度 c，含均值互推）
    * 风速时序生成（季节/日内调制 + AR(1) 自相关，可复现）
    * 风切变：幂律 (power law) 与对数律 (log law) 轮毂高度外推
    * 空气密度修正（理想气体，含海拔与温度）
    * 厂商功率曲线：通用三次曲线 / CSV 查表 / 线性插值
    * 尾流简化：Jensen/Park 模型 与 简化 Gaussian 模型
    * 风电场聚合（多机排布、尾流叠加）

所有函数均为纯函数，输入 numpy 数组，便于测试与对标 SAM / windpowerlib。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import AIR_DENSITY_STANDARD

# 通用气体常数（干空气，J/(kg·K)）
R_DRY_AIR = 287.05


# --------------------------------------------------------------------------- #
# Weibull 分布
# --------------------------------------------------------------------------- #
def weibull_c_from_mean(mean_speed: float, k: float) -> float:
    """由平均风速与形状参数 k 反推 Weibull 尺度参数 c。

    均值 mu = c * Gamma(1 + 1/k) => c = mu / Gamma(1 + 1/k)
    """
    import math

    return mean_speed / math.gamma(1.0 + 1.0 / k)


def weibull_mean(c: float, k: float) -> float:
    """Weibull 分布的平均风速。"""
    import math

    return c * math.gamma(1.0 + 1.0 / k)


def weibull_pdf(v: np.ndarray, c: float, k: float) -> np.ndarray:
    """Weibull 概率密度。"""
    v = np.asarray(v, dtype=float)
    out = np.zeros_like(v)
    mask = v >= 0
    out[mask] = (k / c) * (v[mask] / c) ** (k - 1) * np.exp(-((v[mask] / c) ** k))
    return out


def weibull_cdf(v: np.ndarray, c: float, k: float) -> np.ndarray:
    """Weibull 累积分布。"""
    v = np.asarray(v, dtype=float)
    return 1.0 - np.exp(-((np.clip(v, 0, None) / c) ** k))


def sample_weibull(n: int, c: float, k: float, rng: np.random.Generator) -> np.ndarray:
    """按 Weibull 分布抽 n 个风速样本。"""
    return c * rng.weibull(k, size=n)


# --------------------------------------------------------------------------- #
# 风速时序生成
# --------------------------------------------------------------------------- #
def generate_wind_speed_series(
    n_hours: int,
    mean_speed: float,
    k: float = 2.0,
    *,
    diurnal_amplitude: float = 0.10,
    seasonal_amplitude: float = 0.15,
    autocorr: float = 0.85,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """生成逐时风速时序（m/s）。

    采用 "Weibull 基础分布 + 季节正弦 + 日内正弦 + AR(1) 平滑" 的合成模型：
        1) 抽 Weibull 偏差 e_t（零均值扰动）
        2) 用 AR(1) 给其注入自相关，得到更接近真实风的持续性
        3) 乘以季节/日内调制因子并从 Weibull 均值出发

    参数
    ----
    n_hours : 时长（小时），通常 8760
    mean_speed : 年平均风速 (m/s)
    k : Weibull 形状参数（2 附近较常见）
    diurnal_amplitude : 日内波动幅度（相对值）
    seasonal_amplitude : 季节波动幅度（相对值）
    autocorr : AR(1) 系数，越接近 1 越平滑
    """
    if rng is None:
        rng = np.random.default_rng()

    c = weibull_c_from_mean(mean_speed, k)
    raw = sample_weibull(n_hours, c, k, rng)          # 独立 Weibull 样本
    dev = raw - mean_speed                            # 零均值化

    # AR(1) 平滑，注入持续性
    ar = np.zeros(n_hours)                            # AR(1) 序列容器
    ar[0] = dev[0]                                    # 首点直接取原始偏差
    for t in range(1, n_hours):
        # 一阶自回归：上一时刻值按 autocorr 权重延续，叠加新扰动
        ar[t] = autocorr * ar[t - 1] + (1.0 - autocorr) * dev[t]

    # 季节调制（年周期）与日内调制（日周期）
    t = np.arange(n_hours)
    # 季节因子：全年正弦波动（冬低夏高）
    seasonal = 1.0 + seasonal_amplitude * np.sin(2 * np.pi * t / 8760.0 - np.pi / 2)
    # 日内因子：24 小时周期正弦波动
    diurnal = 1.0 + diurnal_amplitude * np.sin(2 * np.pi * (t % 24) / 24.0)

    # 基准均值 × 季节/日内因子 + AR(1) 扰动，风速不得为负
    speed = (mean_speed * seasonal * diurnal) + ar
    return np.clip(speed, 0.0, None)


# --------------------------------------------------------------------------- #
# 风切变
# --------------------------------------------------------------------------- #
def wind_shear_power_law(
    v_ref: np.ndarray, h_ref: float, h_target: float, alpha: float = 0.143
) -> np.ndarray:
    """幂律风切变：v(h) = v_ref * (h / h_ref) ** alpha。

    alpha=0.143 为陆上中性大气常用值（1/7 律）。
    """
    return np.asarray(v_ref, dtype=float) * (h_target / h_ref) ** alpha


def wind_shear_log_law(
    v_ref: np.ndarray,
    h_ref: float,
    h_target: float,
    z0: float = 0.03,
) -> np.ndarray:
    """对数律风切变：v(h) = v_ref * ln(h/z0) / ln(h_ref/z0)。

    z0 为地表粗糙度（m）；0.03 对应农田/开阔地。
    """
    v_ref = np.asarray(v_ref, dtype=float)
    # 按对数律把参考高度风速外推到目标高度
    return v_ref * np.log(h_target / z0) / np.log(h_ref / z0)


# --------------------------------------------------------------------------- #
# 空气密度
# --------------------------------------------------------------------------- #
def air_density(temperature_c: float | np.ndarray, pressure_pa: float | np.ndarray) -> np.ndarray:
    """由温度(℃)与气压(Pa)计算空气密度 rho = p / (R·T)（kg/m^3）。"""
    t_k = np.asarray(temperature_c, dtype=float) + 273.15
    return np.asarray(pressure_pa, dtype=float) / (R_DRY_AIR * t_k)


# --------------------------------------------------------------------------- #
# 功率曲线
# --------------------------------------------------------------------------- #
@dataclass
class PowerCurve:
    """通用功率曲线：cut-in ~ rated 用三次曲线，rated ~ cut-out 恒定额定。"""

    rated_power_mw: float
    cut_in_speed: float = 3.0
    rated_speed: float = 11.0
    cut_out_speed: float = 25.0

    def power(self, v: np.ndarray) -> np.ndarray:
        v = np.asarray(v, dtype=float)
        p = np.zeros_like(v)   # 默认在切入以下/切出以上出力为 0
        # 额定区
        p[(v >= self.rated_speed) & (v < self.cut_out_speed)] = self.rated_power_mw
        # 过渡区（三次曲线）
        m = (v >= self.cut_in_speed) & (v < self.rated_speed)
        # 以风能立方关系在切入~额定风速间插值
        p[m] = self.rated_power_mw * (
            (v[m] ** 3 - self.cut_in_speed ** 3)
            / (self.rated_speed ** 3 - self.cut_in_speed ** 3)
        )
        # 超出切出或低于切入 => 0
        return p


class TablePowerCurve:
    """从 (风速, 功率) 表格插值的厂商功率曲线。"""

    def __init__(self, speeds: np.ndarray, powers: np.ndarray):
        self.speeds = np.asarray(speeds, dtype=float)
        self.powers = np.asarray(powers, dtype=float)
        # 基本校验：两表等长、风速严格递增，否则无法插值
        if self.speeds.shape != self.powers.shape:
            raise ValueError("speeds 与 powers 长度必须一致")
        if np.any(np.diff(self.speeds) <= 0):
            raise ValueError("speeds 必须严格递增")

    def power(self, v: np.ndarray) -> np.ndarray:
        v = np.asarray(v, dtype=float)
        # 线性插值；超出表格范围（低于切入/高于切出）取 0
        p = np.interp(v, self.speeds, self.powers, left=0.0, right=0.0)
        return p


# --------------------------------------------------------------------------- #
# 尾流模型
# --------------------------------------------------------------------------- #
# 速度亏损因子上限：有效风速 = 自由流 × (1 - 亏损)，亏损必须 < 1。
# 留极小余量避免有效风速恰为 0；近场简化 Gaussian 公式未归一化时靠它钳位。
_WAKE_DEFICIT_MAX = 1.0 - 1e-9


def wake_deficit_jensen(
    x_downstream: float,
    rotor_diameter: float,
    thrust_coeff: float = 0.8,
    wake_decay: float = 0.05,
) -> float:
    """Jensen/Park 尾流速度亏损因子（中心线）。

    1 - u_wake/u_free = (1 - sqrt(1 - Ct)) * (D / (D + 2·k·x))^2
    """
    factor = (1.0 - np.sqrt(1.0 - thrust_coeff)) * (
        rotor_diameter / (rotor_diameter + 2.0 * wake_decay * x_downstream)
    ) ** 2
    return float(factor)


def wake_deficit_gaussian(
    x_downstream: float,
    radial_distance: float,
    rotor_diameter: float,
    thrust_coeff: float = 0.8,
    wake_decay: float = 0.05,
) -> float:
    """简化 Gaussian 尾流速度亏损（径向高斯分布）。

    形心亏损在近场（x→0）时公式本身会发散并可能 >1，已钳位到 [0, 1)：
    速度亏损因子物理上不可能 ≥ 1（否则有效风速 ≤ 0）。
    """
    sigma = wake_decay * x_downstream + rotor_diameter / np.sqrt(8.0)
    center = (1.0 - np.sqrt(1.0 - thrust_coeff)) * (
        rotor_diameter ** 2
        / (8.0 * sigma ** 2)
    ) * 2.0
    deficit = center * np.exp(-(radial_distance ** 2) / (2.0 * sigma ** 2))
    # 钳位：有效风速 = 自由流 × (1 - 亏损)，亏损须落在 [0, 1)
    if deficit <= 0.0:
        return 0.0
    return float(min(deficit, _WAKE_DEFICIT_MAX))


@dataclass
class TurbineLayoutEntry:
    """风电场中单台机组位置。"""

    x: float
    y: float


def farm_wind_speeds(
    free_stream: np.ndarray,
    layout: list[TurbineLayoutEntry],
    rotor_diameter: float,
    *,
    model: str = "jensen",
    thrust_coeff: float = 0.8,
    wake_decay: float = 0.05,
    wind_dir_deg: float = 270.0,
) -> np.ndarray:
    """按排布与风向，计算各机组受尾流后的有效风速。

    简化假设：所有机组下风向距离按风向投影计算；亏损按 (1-Π(1-deficit)) 叠加。
    返回 shape=(n_turbines, n_hours)。
    """
    n = len(layout)
    free_stream = np.asarray(free_stream, dtype=float)
    result = np.tile(free_stream, (n, 1))   # 先假设各机组均为自由流风速
    theta = np.radians(wind_dir_deg)
    wx, wy = np.cos(theta), np.sin(theta)  # 风向单位向量

    # 逐台机组累加其上游机组的尾流亏损
    for i, ti in enumerate(layout):
        deficit = np.zeros_like(free_stream)   # 该机组累计速度亏损
        for j, tj in enumerate(layout):
            if i == j:
                continue
            # 把两机组位置差投影到顺风/横风两个方向
            dx = (tj.x - ti.x) * wx + (tj.y - ti.y) * wy
            dy = -(tj.x - ti.x) * wy + (tj.y - ti.y) * wx
            if dx <= 0:
                continue  # 上游机组
            if model == "gaussian":
                d = wake_deficit_gaussian(dx, abs(dy), rotor_diameter, thrust_coeff, wake_decay)
            else:
                d = wake_deficit_jensen(dx, rotor_diameter, thrust_coeff, wake_decay)
            # 多个尾流按 (1-Π(1-deficit)) 方式叠加
            deficit = 1.0 - (1.0 - deficit) * (1.0 - d)
        # 有效风速 = 自由流 × (1 - 总亏损)
        result[i] = free_stream * (1.0 - deficit)
    return result


# --------------------------------------------------------------------------- #
# 风电出力（单场聚合）
# --------------------------------------------------------------------------- #
def wind_power_output(
    wind_speed_at_hub: np.ndarray,
    power_curve: PowerCurve | TablePowerCurve,
    *,
    n_turbines: int = 1,
    air_density: float | np.ndarray = AIR_DENSITY_STANDARD,
    density_correction: bool = True,
) -> np.ndarray:
    """由轮毂高度风速计算风电场出力（MW）。

    空气密度修正：P = P_curve(v) * (rho / rho_std)。

    物理约束：密度修正后出力不得超过程序额定功率，否则钳到额定。
    真实机组在额定风速以上由变桨/发电机限功率，功率不随空气密度继续上升。
    """
    p = power_curve.power(wind_speed_at_hub) * n_turbines   # 单机曲线 × 机数
    rated_total = _curve_rated_power(power_curve) * n_turbines  # 全场额定功率
    if density_correction:
        # 按实际/标准空气密度比例修正出力
        p = p * (np.asarray(air_density, dtype=float) / AIR_DENSITY_STANDARD)
    # 钳到 [0, 额定]：密度修正后不得超额定
    return np.clip(p, 0.0, rated_total)


def _curve_rated_power(power_curve) -> float:
    """取功率曲线的额定功率（通用 PowerCurve 有 rated_power_mw；查表曲线取全表最大值）。"""
    rated = getattr(power_curve, "rated_power_mw", None)
    if rated is not None:
        return float(rated)
    powers = np.asarray(getattr(power_curve, "powers", []), dtype=float)
    return float(powers.max()) if powers.size else 0.0
