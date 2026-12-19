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
    load_source: str = "template",
    load_country: str = "DE",
) -> ScenarioResult:
    """用真实气象（可选真实负荷）跑一个容量方案。

    气象为 Open-Meteo 逐时再分析数据（本地缓存，离线可复现）。

    负荷来源 ``load_source``：
        * ``"template"``（默认）—— 模板生成（假设值）
        * ``"opsd"``           —— OPSD 真实逐时负荷（DE/FR，2019 年），
                                 并按 ``annual_load_mwh`` 缩放到目标规模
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

    if load_source == "opsd":
        from ..data_sources.loads import load_opsd_sample, resample_to_hours

        base = load_opsd_sample(load_country)
        load_values = resample_to_hours(base, n).values_mw
        # 缩放到目标年电量
        if base.annual_energy_mwh > 0:
            # resample 后按实际长度重新缩放到 annual_load_mwh
            cur = load_values.sum()
            if cur > 0:
                load_values = load_values * (annual_load_mwh / cur)
        load_mw = load_values
    else:
        rng = np.random.default_rng(config.seed)
        load_spec = LoadSpec(load_type=load_type, annual_energy_mwh=annual_load_mwh)
        load_mw = generate_load_series(n, load_spec, rng=rng).values_mw

    res = simulate_rule_dispatch(
        wind_mw=wind_series,
        pv_mw=pv_series,
        load_mw=load_mw,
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
