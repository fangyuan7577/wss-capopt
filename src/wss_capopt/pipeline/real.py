"""真实气象 + 真实数据的端到端场景（与合成数据版 `run_scenario` 对应）.

`run_real_scenario` 用 Open-Meteo 真实气象驱动 pvlib/windpowerlib 出力，
其余（负荷、调度、经济）复用与合成版相同的模块，保证口径一致、可直接对比。

注意：负荷目前仍为模板生成（无公开逐时负荷源），文档中明确标注。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import RunConfig
from ..data_sources.openmeteo import (
    fetch_weather,
    pv_output_from_weather,
    wind_output_from_weather,
)
from ..dispatch.rules import dispatch_revenue, simulate_rule_dispatch
from ..dispatch.simulator import DispatchResult
from ..economics.metrics import CashFlowResult, compute_cashflow
from ..models.load import LoadSpec, generate_load_series
from . import ScenarioResult


def run_real_scenario(
    *,
    wind_mw: float,
    pv_mw: float,
    battery_mwh: float,
    battery_power_mw: float,
    latitude: float,
    longitude: float,
    year: int = 2024,
    config: RunConfig | None = None,
    load_type: str = "industrial",
    annual_load_mwh: float = 200_000.0,
    tilt_deg: float | None = None,
) -> ScenarioResult:
    """用真实气象跑一个容量方案。

    气象为 Open-Meteo 2024 年逐时再分析数据（本地缓存，离线可复现）。
    负荷仍为模板（标注为假设值）。
    """
    if config is None:
        config = RunConfig()
    ws = fetch_weather(
        latitude, longitude,
        f"{year}-01-01", f"{year}-12-31",
    )
    n = len(ws)

    wind_series = wind_output_from_weather(ws, wind_mw, config.turbine)
    pv_series = pv_output_from_weather(ws, pv_mw, config.pv, tilt_deg=tilt_deg)

    rng = np.random.default_rng(config.seed)
    load_spec = LoadSpec(load_type=load_type, annual_energy_mwh=annual_load_mwh)
    load_series = generate_load_series(n, load_spec, rng=rng)

    res = simulate_rule_dispatch(
        wind_mw=wind_series,
        pv_mw=pv_series,
        load_mw=load_series.values_mw,
        battery_capacity_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        battery_spec=config.battery,
        price_import=config.economics.price_import,
        price_export=config.economics.price_export,
    )

    econ = config.economics
    capex = (
        wind_mw * econ.capex_wind_per_mw
        + pv_mw * econ.capex_pv_per_mw
        + battery_mwh * econ.capex_storage_per_mwh
        + battery_power_mw * econ.capex_storage_per_mw
    )
    yearly_net = dispatch_revenue(res, econ.price_import, econ.price_export)
    opex = capex * econ.opex_fraction
    life = econ.project_life_years
    annual_energy = np.array([res.annual_gen_mwh * (1 - 0.005) ** (y - 1) for y in range(1, life + 1)])
    cf = compute_cashflow(
        capex=capex,
        yearly_revenue=np.full(life, yearly_net),
        yearly_opex=np.full(life, opex),
        annual_energy_mwh=annual_energy,
        discount_rate=econ.discount_rate,
        life_years=life,
    )
    return ScenarioResult(
        dispatch=res,
        cashflow=cf,
        wind_mw=wind_mw,
        pv_mw=pv_mw,
        battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
    )
