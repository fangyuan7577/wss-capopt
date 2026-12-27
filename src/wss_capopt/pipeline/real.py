"""真实气象 + 真实数据的端到端场景（与合成数据版 `run_scenario` 对应）.

`run_real_scenario` 用 Open-Meteo 真实气象驱动 pvlib/windpowerlib 出力，
其余（负荷、调度、经济）复用与合成版相同的模块，保证口径一致、可直接对比。

注意：负荷目前仍为模板生成（无公开逐时负荷源），文档中明确标注。
"""
from __future__ import annotations

import numpy as np

from ..config import RunConfig
from ..data_sources.openmeteo import (
    fetch_weather,
    pv_output_from_weather,
    wind_output_from_weather,
)
from ..dispatch.rules import simulate_rule_dispatch
from ..models.load import LoadSpec, generate_load_series
from . import ScenarioResult, _build_cashflow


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
    # 抓取整年真实气象（有本地缓存，离线可复现）
    ws = fetch_weather(
        latitude, longitude,
        f"{year}-01-01", f"{year}-12-31",
    )
    n = len(ws)

    # 用真实气象算风光逐时出力
    wind_series = wind_output_from_weather(ws, wind_mw, config.turbine)
    pv_series = pv_output_from_weather(ws, pv_mw, config.pv, tilt_deg=tilt_deg)

    if load_source == "opsd":
        # 真实负荷：读取 OPSD 样例并重采样到当年长度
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
        # 模板负荷（假设值）：按负荷类型与年电量生成
        rng = np.random.default_rng(config.seed)
        load_spec = LoadSpec(load_type=load_type, annual_energy_mwh=annual_load_mwh)
        load_mw = generate_load_series(n, load_spec, rng=rng).values_mw

    # 规则调度 + 经济（与合成版共用同一套口径）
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
    capex, yearly_net, life, cf, opex, extras = _build_cashflow(
        wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw, res=res, econ=econ,
        battery_spec=config.battery,
    )
    return ScenarioResult.assemble(
        wind_mw=wind_mw,
        pv_mw=pv_mw,
        battery_mwh=battery_mwh,
        battery_power_mw=battery_power_mw,
        res=res,
        cf=cf,
        extras=extras,
    )
