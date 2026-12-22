"""端到端编排：资源 → 出力 → 负荷 → 调度 → 经济 → 结果.

``run_scenario`` 是平台的主入口，接受 RunConfig，串起各模块，
输出一个 ``ScenarioResult`` 供看板 / 报告 / 测试使用。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import RunConfig
from ..dispatch.rules import dispatch_revenue, simulate_rule_dispatch
from ..dispatch.simulator import DispatchResult
from ..economics.metrics import CashFlowResult, compute_cashflow
from ..models import load as load_model
from ..models import pv as pv_model
from ..models import wind as wind_model


@dataclass
class ScenarioResult:
    dispatch: DispatchResult
    cashflow: CashFlowResult
    wind_mw: float
    pv_mw: float
    battery_mwh: float
    battery_power_mw: float
    finance: object | None = None   # Optional[economics.finance.FinanceResult]

    @classmethod
    def assemble(
        cls,
        *,
        wind_mw: float,
        pv_mw: float,
        battery_mwh: float,
        battery_power_mw: float,
        res: DispatchResult,
        cf: CashFlowResult,
        finance: object | None = None,
    ) -> "ScenarioResult":
        """统一由容量参数 + 调度结果 + 现金流组装场景结果（run_scenario / run_with_series /
        run_real_scenario 共用，避免三处重复填字段）。"""
        return cls(
            dispatch=res,
            cashflow=cf,
            wind_mw=wind_mw,
            pv_mw=pv_mw,
            battery_mwh=battery_mwh,
            battery_power_mw=battery_power_mw,
            finance=finance,
        )

    def summary(self) -> dict:
        out = {
            "wind_mw": self.wind_mw,
            "pv_mw": self.pv_mw,
            "battery_mwh": self.battery_mwh,
            "battery_power_mw": self.battery_power_mw,
            "annual_gen_mwh": self.dispatch.annual_gen_mwh,
            "annual_unserved_mwh": float(np.sum(self.dispatch.unserved_mwh))
            if getattr(self.dispatch, "unserved_mwh", None) is not None
            and len(getattr(self.dispatch, "unserved_mwh")) > 0
            else 0.0,
            "curtailment_rate": self.dispatch.curtailment_rate,
            "self_sufficiency": self.dispatch.self_sufficiency,
            # 税前、全自有资金口径（默认，便于与 pv-calc 对齐）
            "npv": self.cashflow.npv,
            "irr": self.cashflow.irr,
            "lcoe": self.cashflow.lcoe,
            "payback_years": self.cashflow.payback_years,
        }
        if self.finance is not None:
            f = self.finance
            out.update(
                {
                    "debt_ratio": (f.debt / (f.equity_investment + f.debt)) if (f.equity_investment + f.debt) > 0 else 0.0,
                    "equity_investment": f.equity_investment,
                    "debt": f.debt,
                    "equity_npv": f.equity_npv,
                    "equity_irr": f.equity_irr,
                    "project_npv_after_tax": f.project_npv,
                    "project_irr_after_tax": f.project_irr,
                }
            )
        return out


def _build_cashflow(
    *,
    wind_mw: float,
    pv_mw: float,
    battery_mwh: float,
    battery_power_mw: float,
    res: DispatchResult,
    econ,
) -> tuple[float, float, int, CashFlowResult]:
    """按"税前、全自有资金"口径组装 capex 与现金流。

    这是 run_scenario / run_with_series / real.run_real_scenario 共用的经济段，
    抽出来避免三处逐字重复（改口径时只改一处）。返回 (capex, yearly_net, life, cashflow)。
    """
    # 初始投资：风光按 MW、储能按能量+功率两部分
    capex = (
        wind_mw * econ.capex_wind_per_mw
        + pv_mw * econ.capex_pv_per_mw
        + battery_mwh * econ.capex_storage_per_mwh
        + battery_power_mw * econ.capex_storage_per_mw
    )
    yearly_net = dispatch_revenue(res, econ.price_import, econ.price_export)   # 年净收益
    opex = capex * econ.opex_fraction     # 年运维（按投资比例）
    life = econ.project_life_years        # 项目寿命
    # 发电量逐年衰减（统一按 0.5%/年简化）
    annual_energy = np.array(
        [res.annual_gen_mwh * (1 - 0.005) ** (y - 1) for y in range(1, life + 1)]
    )
    # 组装现金流并计算 NPV/IRR/回收期/LCOE
    cf = compute_cashflow(
        capex=capex,
        yearly_revenue=np.full(life, yearly_net),
        yearly_opex=np.full(life, opex),
        annual_energy_mwh=annual_energy,
        discount_rate=econ.discount_rate,
        life_years=life,
    )
    return capex, yearly_net, life, cf


def run_scenario(
    *,
    wind_mw: float,
    pv_mw: float,
    battery_mwh: float,
    battery_power_mw: float,
    config: RunConfig | None = None,
    mean_wind_speed: float = 7.5,
    latitude_deg: float = 30.0,
    load_type: str = "industrial",
    annual_load_mwh: float = 50_000.0,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
) -> ScenarioResult:
    """跑一个给定容量的完整场景（演示数据为合成气象/负荷）。"""
    if config is None:
        config = RunConfig()
    rng = np.random.default_rng(config.seed)   # 固定随机种子，保证可复现
    n = config.n_hours
    day_of_year = (np.arange(n) // 24) % 365 + 1   # 每个小时对应的年中日序

    # ---- 风电 ----
    # 先生成 10m 风速，再用幂律外推到轮毂高度
    ws_base = wind_model.generate_wind_speed_series(n, mean_wind_speed, k=2.0, rng=rng)
    ws_hub = wind_model.wind_shear_power_law(ws_base, h_ref=10.0, h_target=config.turbine.hub_height_m)
    pc = wind_model.PowerCurve(
        rated_power_mw=config.turbine.rated_power_mw,
        cut_in_speed=config.turbine.cut_in_speed,
        rated_speed=config.turbine.rated_speed,
        cut_out_speed=config.turbine.cut_out_speed,
    )
    wind_unit = wind_model.wind_power_output(
        ws_hub, pc, n_turbines=1, air_density=1.225, density_correction=True
    )
    # 单机功率曲线输出 / 单机额定 = 每 MW 装机的归一化出力（0~1），
    # 再乘以目标装机 wind_mw，得到整个风场的逐时 MW 出力（与光伏 pv_unit 口径一致）。
    wind_unit_per_mw = wind_unit / config.turbine.rated_power_mw
    wind_series = wind_unit_per_mw * wind_mw

    # ---- 光伏 ----
    ghi, ambient = pv_model.synthetic_ghi(n, day_of_year, latitude_deg, rng)
    hours_local = (np.arange(n) % 24).astype(float)
    alt, az = pv_model.solar_position(hours_local, latitude_deg, day_of_year)
    poa = pv_model.poa_from_ghi_split(ghi, alt, config.pv.tilt_deg, config.pv.azimuth_deg, az)
    tcell = pv_model.cell_temperature_noct(poa, ambient, config.pv.noct)
    # 注意：capacity_mw=1.0 时，pv_power_output 返回逐时"单位出力系数"（0~1，
    # 即每 MW 装机的出力），不是真实 MW，因此下面再乘以 pv_mw 得到场站出力。
    pv_unit = pv_model.pv_power_output(poa, tcell, capacity_mw=1.0, spec=config.pv)

    # ---- 负荷 ----
    load_spec = load_model.LoadSpec(load_type=load_type, annual_energy_mwh=annual_load_mwh)
    load_series = load_model.generate_load_series(n, load_spec, rng=rng)

    # ---- 调度 ----
    # 规则策略逐时调度（风光出力按装机缩放后交给引擎）
    res = simulate_rule_dispatch(
        wind_mw=wind_series,
        pv_mw=pv_unit * pv_mw,
        load_mw=load_series.values_mw,
        battery_capacity_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        battery_spec=config.battery,
        price_import=config.economics.price_import,
        price_export=config.economics.price_export,
        export_limit_mw=export_limit_mw,
        import_limit_mw=import_limit_mw,
    )

    # ---- 经济 ----
    econ = config.economics
    capex, yearly_net, life, cf = _build_cashflow(
        wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw, res=res, econ=econ,
    )
    opex = capex * econ.opex_fraction

    # ---- 可选：融资/税务口径（仅当配置了杠杆或税率>0 才计算）----
    fin = None
    if getattr(config, "finance", None) is not None:
        from ..economics.finance import compute_financed_cashflow

        fcfg = config.finance
        # 用 finance 配置覆盖贷款利率/期限/税率等，得到股东口径结果
        fin = compute_financed_cashflow(
            capex=capex,
            yearly_revenue=np.full(life, yearly_net),
            yearly_opex=np.full(life, opex),
            discount_rate=econ.discount_rate,
            life_years=life,
            debt_ratio=fcfg.get("debt_ratio", 0.0),
            loan_rate=fcfg.get("loan_rate", 0.045),
            loan_years=fcfg.get("loan_years", 15),
            tax=fcfg.get("tax"),
        )

    return ScenarioResult.assemble(
        wind_mw=wind_mw,
        pv_mw=pv_mw,
        battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        res=res,
        cf=cf,
        finance=fin,
    )


def run_real_scenario(*args, **kwargs):
    """真实气象版场景（惰性导入，避免硬依赖网络模块）。见 pipeline/real.py。"""
    from .real import run_real_scenario as _impl

    return _impl(*args, **kwargs)


def run_with_series(
    *,
    wind_series_mw: np.ndarray,
    pv_series_mw: np.ndarray,
    load_mw: np.ndarray,
    wind_mw: float,
    pv_mw: float,
    battery_mwh: float,
    battery_power_mw: float,
    config: RunConfig | None = None,
    export_limit_mw: float | None = None,
    import_limit_mw: float | None = None,
) -> ScenarioResult:
    """用**现成的**逐时风光/负荷序列跑调度 + 经济（不生成任何数据）。

    供「同源数据」场景使用：调用方已用用户自带的气象/负荷文件算好逐时序列，
    这里只做调度与现金流，保证口径与 `run_scenario` 完全一致。
    """
    if config is None:
        config = RunConfig()
    econ = config.economics

    # 直接用传入的逐时序列做规则调度，不生成任何数据
    res = simulate_rule_dispatch(
        wind_mw=np.asarray(wind_series_mw, dtype=float),
        pv_mw=np.asarray(pv_series_mw, dtype=float),
        load_mw=np.asarray(load_mw, dtype=float),
        battery_capacity_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        battery_spec=config.battery,
        price_import=econ.price_import,
        price_export=econ.price_export,
        export_limit_mw=export_limit_mw,
        import_limit_mw=import_limit_mw,
    )

    capex, yearly_net, life, cf = _build_cashflow(
        wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw, res=res, econ=econ,
    )
    return ScenarioResult.assemble(
        wind_mw=wind_mw,
        pv_mw=pv_mw,
        battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        res=res,
        cf=cf,
    )
