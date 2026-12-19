"""全局配置：路径、物理常量与默认工程参数.

所有"魔法数字"集中到这里，模型代码只引用常量，便于审计与对标。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- #
# 路径
# --------------------------------------------------------------------------- #
PKG_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PKG_DIR.parent.parent          # src/wss_capopt -> 项目根
DATA_DIR = PROJECT_ROOT / "data"
CURVE_DIR = DATA_DIR / "power_curves"
LOAD_DIR = DATA_DIR / "loads"
OUTPUT_DIR = PROJECT_ROOT / "outputs"


# --------------------------------------------------------------------------- #
# 物理常量
# --------------------------------------------------------------------------- #
HOURS_PER_YEAR = 8760
SECONDS_PER_HOUR = 3600.0

AIR_DENSITY_STANDARD = 1.225        # kg/m^3，海平面 15℃ 标准空气密度
GRAVITY = 9.80665                   # m/s^2

# Von Karman 常数与地表粗糙度默认值（可用于对数风廓线）
VON_KARMAN = 0.4

# 光伏标况
STC_IRRADIANCE = 1000.0             # W/m^2
STC_TEMPERATURE = 25.0             # ℃


# --------------------------------------------------------------------------- #
# 默认机组 / 组件参数
# --------------------------------------------------------------------------- #
@dataclass
class TurbineSpec:
    """风力机规格（默认值取自陆上主流 4 MW 级机组，仅作缺省）。"""

    name: str = "generic-4MW"
    rated_power_mw: float = 4.0
    rotor_diameter_m: float = 150.0
    hub_height_m: float = 120.0
    cut_in_speed: float = 3.0       # m/s
    rated_speed: float = 11.0       # m/s
    cut_out_speed: float = 25.0     # m/s


@dataclass
class PVSpec:
    """光伏组件 / 系统规格。"""

    module_efficiency: float = 0.21
    temp_coeff_pmax: float = -0.0035     # 1/℃，功率温度系数
    noct: float = 45.0                   # ℃
    system_loss: float = 0.14            # 线损 + 逆变器 + 污损等综合损耗
    degradation_per_year: float = 0.005  # 年衰减率
    tilt_deg: float = 25.0
    azimuth_deg: float = 180.0           # 正南


@dataclass
class BatterySpec:
    """电化学储能规格。"""

    round_trip_efficiency: float = 0.88  # 交流侧往返效率
    soc_min: float = 0.10
    soc_max: float = 0.90
    initial_soc: float = 0.50
    degradation_per_year: float = 0.02   # 年容量衰减
    cycle_life: int = 6000               # 循环寿命（次）
    max_cycles_per_day: float = 1.5


# --------------------------------------------------------------------------- #
# 默认经济参数（元 / 年 口径，仅作缺省，实际由用户覆盖）
# --------------------------------------------------------------------------- #
@dataclass
class EconomicParams:
    discount_rate: float = 0.07
    project_life_years: int = 25
    # 单位投资（元）
    capex_wind_per_mw: float = 6.0e6
    capex_pv_per_mw: float = 3.5e6
    capex_storage_per_mwh: float = 1.6e6
    capex_storage_per_mw: float = 0.8e6
    # 运维（占初始投资年比例）
    opex_fraction: float = 0.015
    # 电价（元/kWh）
    price_export: float = 0.35          # 上网电价
    price_import: float = 0.65          # 用户侧购电价（缺省，可由分时电价覆盖）
    # 环境收益
    carbon_price_per_ton: float = 60.0  # 元/吨
    carbon_factor_kg_per_kwh: float = 0.5810  # 电网排放因子
    green_cert_price_per_mwh: float = 50.0    # 元/MWh 绿证


# --------------------------------------------------------------------------- #
# 运行开关
# --------------------------------------------------------------------------- #
@dataclass
class RunConfig:
    """一次完整仿真的运行参数容器（便于序列化与复用）。"""

    seed: int = 42
    n_hours: int = HOURS_PER_YEAR
    turbine: TurbineSpec = field(default_factory=TurbineSpec)
    pv: PVSpec = field(default_factory=PVSpec)
    battery: BatterySpec = field(default_factory=BatterySpec)
    economics: EconomicParams = field(default_factory=EconomicParams)
    # 可选：融资/税务配置。None 表示走"税前、全自有资金"默认口径。
    # 形如 {"debt_ratio": 0.7, "loan_rate": 0.045, "loan_years": 15,
    #       "tax": TaxParams(...)}；tax 省略时用 TaxParams() 默认值。
    finance: dict | None = None
