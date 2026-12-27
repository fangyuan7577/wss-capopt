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

# 内置数据目录：pip 安装后只有包内 _data/ 存在；开发时两处都在。
# 读取顺序由 `resolve_data_dir()` 决定（包内优先，回退仓库 data/）。
_PKG_DATA_DIR = PKG_DIR / "_data"             # 随 wheel 分发
_REPO_DATA_DIR = PROJECT_ROOT / "data"        # 开发时仓库副本


def resolve_data_dir() -> Path:
    """返回实际可用的数据根目录。

    优先级：仓库根 `data/`（开发/源码场景，权威副本） > 包内 `_data/`（pip 安装场景）。
    这样本地开发永远读 `data/`，不会误读到可能过期的包内副本；
    pip 安装后仓库 data/ 不存在，自动回退到随包分发的 `_data/`。
    """
    if (_REPO_DATA_DIR / "loads").exists() or (_REPO_DATA_DIR / "power_curves").exists():
        return _REPO_DATA_DIR
    return _PKG_DATA_DIR


DATA_DIR = resolve_data_dir()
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
    # 尾流（可选开关，默认关闭以保持既有数值：关闭时整场按自由流处理）
    enable_wake: bool = False
    n_turbines: int = 1             # 机位数（尾流开启时按沿风向等间距单排排布）
    wake_spacing_d: float = 5.0     # 机位间距（以风轮直径 D 为单位）
    wind_dir_deg: float = 0.0       # 主导风向（度）。单排机位沿 +x 布置，故默认 0°（沿排方向）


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
    # 需量电费（按最大需量计收的容量电价，元/MW·年）。默认 0 = 不计需量电费
    # （保持既有数值）；>0 时经济段把 peak_demand_charge 的结果计入年成本。
    demand_charge_per_mw_year: float = 0.0
    # 储能容量衰减成本，元/(MWh·年) 每单位「年衰减容量」。默认 0 = 不计
    # （保持既有数值）；>0 时经济段把 battery_life_degradation×储能容量×该单价计入年成本。
    storage_degradation_cost_per_mwh: float = 0.0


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
