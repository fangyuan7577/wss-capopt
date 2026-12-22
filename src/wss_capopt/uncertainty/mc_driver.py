"""不确定性分析驱动：把蒙特卡洛 / 灵敏度龙卷风接到具体容量算例上。

``uncertainty`` 包里的 ``monte_carlo`` / ``sensitivity_tornado`` 是通用函数，
需要一个 ``evaluate_fn`` 才能跑。本模块把"给定容量 + 合成资源"的算例包成
两个评估函数交给它们，输出可直接落盘 / 画图的摘要。

口径纪律：本模块**不重新实现任何物理或经济公式**——每个样本都走
``pipeline.run_with_series``，与 ``pipeline.run_scenario`` 是同一套调度与现金流。
这里只做"扰动输入 → 重算 → 汇总分位数"，属于打包与统计，不改动口径。
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..config import EconomicParams, RunConfig
from ..pipeline import run_scenario, run_with_series
from . import monte_carlo, sensitivity_tornado


@dataclass
class UncertaintyAnalysis:
    """一次不确定性分析的完整结果（JSON 友好）。

    ``npv_samples`` 保留全部样本，供看板画分布直方图；**不**进入 ``to_dict()``
    （避免 CLI 的 JSON 体积膨胀，分位数已在 ``monte_carlo`` 摘要里）。
    """

    case: dict
    monte_carlo: dict
    tornado: list[dict]
    npv_samples: np.ndarray

    def to_dict(self) -> dict:
        return {"case": self.case, "monte_carlo": self.monte_carlo, "tornado": self.tornado}


def _econ_from(base: EconomicParams, overrides: dict | None) -> EconomicParams:
    """在基准经济参数上覆盖非 None 的字段（不改变其余默认口径）。"""
    if not overrides:
        return base
    # 先剔除 None，只覆盖显式给定值的字段
    clean = {k: v for k, v in overrides.items() if v is not None}
    return replace(base, **clean) if clean else base


def _safe_irr(value):
    """把银行/现金流口径下可能为 None 的 IRR 转成 float，避免下游 float(None) 报错。"""
    return float(value) if value is not None else float("nan")


def analyze_capacity_case(
    *,
    wind_mw: float = 100.0,
    pv_mw: float = 80.0,
    battery_mwh: float = 100.0,
    battery_power_mw: float = 50.0,
    config: RunConfig | None = None,
    mean_wind_speed: float = 7.5,
    annual_load_mwh: float = 50_000.0,
    load_type: str = "industrial",
    n_samples: int = 200,
    seed: int = 42,
    wind_cv: float = 0.08,
    pv_cv: float = 0.06,
    load_cv: float = 0.05,
    price_cv: float = 0.10,
) -> UncertaintyAnalysis:
    """对给定容量方案做蒙特卡洛 + 灵敏度龙卷风，返回分位数摘要。

    资源与负荷基于 ``run_scenario`` 的合成数据（演示口径），逐样本用
    ``run_with_series`` 重算，保证与主流程一致。
    """
    if config is None:
        config = RunConfig()
    econ = config.economics
    n = config.n_hours
    spec = {
        "wind_mw": float(wind_mw),
        "pv_mw": float(pv_mw),
        "battery_mwh": float(battery_mwh),
        "battery_power_mw": float(battery_power_mw),
    }

    # 基准：用 1 MW 归一化序列，再按目标容量缩放，避免样本间重复生成资源
    base = run_scenario(
        wind_mw=100.0,
        pv_mw=100.0,
        battery_mwh=0.0,
        battery_power_mw=0.0,
        config=config,
        mean_wind_speed=mean_wind_speed,
        annual_load_mwh=annual_load_mwh,
        load_type=load_type,
    )
    wind_unit = base.dispatch.wind_mw / 100.0      # 每 MW 装机的逐时出力 (0~1)
    pv_unit = base.dispatch.pv_mw / 100.0
    load_base = base.dispatch.load_mw
    base_annual_load = float(load_base.sum()) or float(annual_load_mwh)

    # 按目标容量放大的基准风光序列
    wind0 = wind_unit * spec["wind_mw"]
    pv0 = pv_unit * spec["pv_mw"]

    def evaluate(wind_series, pv_series, load_series, price_export):
        # 单个 MC 样本：覆盖上网电价后走统一主流程重算，返回 (NPV, IRR)
        e = replace(econ, price_export=float(price_export))
        cfg_i = replace(config, economics=e)
        res = run_with_series(
            wind_series_mw=wind_series,
            pv_series_mw=pv_series,
            load_mw=load_series,
            wind_mw=spec["wind_mw"],
            pv_mw=spec["pv_mw"],
            battery_mwh=spec["battery_mwh"],
            battery_power_mw=spec["battery_power_mw"],
            config=cfg_i,
        )
        return float(res.cashflow.npv), _safe_irr(res.cashflow.irr)

    mc = monte_carlo(
        evaluate,
        n_samples=n_samples,
        seed=seed,
        wind_cv=wind_cv,
        pv_cv=pv_cv,
        load_cv=load_cv,
        price_cv=price_cv,
        base_wind=wind0,
        base_pv=pv0,
        base_load=load_base,
        base_price=econ.price_export,
    )

    npvs = np.asarray(mc.npv_samples, dtype=float)
    npv_mean = float(np.mean(npvs))                       # NPV 均值
    npv_std = float(np.std(npvs, ddof=1)) if len(npvs) > 1 else 0.0   # 样本标准差
    npv_cv = npv_std / abs(npv_mean) if npv_mean else 0.0  # 变异系数
    mc_summary = {
        "n_samples": int(n_samples),
        "seed": int(seed),
        "cv": {"wind": wind_cv, "pv": pv_cv, "load": load_cv, "price": price_cv},
        "probability_positive_npv": float(mc.probability_positive_npv),
        "npv": {
            "p10": mc.npv_p10,
            "p50": mc.npv_p50,
            "p90": mc.npv_p90,
            "mean": npv_mean,
            "std": npv_std,
            "cv": npv_cv,
        },
        "irr": {"p10": mc.irr_p10, "p50": mc.irr_p50, "p90": mc.irr_p90},
    }

    # ---- 灵敏度龙卷风：围绕基准容量 / 电价扰动，看 NPV 变化幅度 ----
    def evaluate_sens(**kw) -> float:
        # 取扰动后的容量/负荷/电价，其余用基准值
        w_cap = float(kw.get("wind_mw", spec["wind_mw"]))
        p_cap = float(kw.get("pv_mw", spec["pv_mw"]))
        target_load = float(kw.get("annual_load_mwh", base_annual_load))
        e = _econ_from(
            econ,
            {"price_import": kw.get("price_import"), "price_export": kw.get("price_export")},
        )
        cfg_i = replace(config, economics=e)
        res = run_with_series(
            wind_series_mw=wind_unit * w_cap,
            pv_series_mw=pv_unit * p_cap,
            load_mw=load_base * (target_load / base_annual_load),
            wind_mw=w_cap,
            pv_mw=p_cap,
            battery_mwh=spec["battery_mwh"],
            battery_power_mw=spec["battery_power_mw"],
            config=cfg_i,
        )
        return float(res.cashflow.npv)

    base_kwargs = {
        "wind_mw": spec["wind_mw"],
        "pv_mw": spec["pv_mw"],
        "annual_load_mwh": base_annual_load,
        "price_import": econ.price_import,
        "price_export": econ.price_export,
    }

    def span(param: str, lo_mul: float, hi_mul: float):
        # 以基准值 × 上下浮动倍数生成扰动区间；基准非正时无法扰动返回 None
        b = float(base_kwargs.get(param, 0.0))
        return None if b <= 0 else (b * lo_mul, b * hi_mul)

    candidates = {
        "风电装机": span("wind_mw", 0.8, 1.2),
        "光伏装机": span("pv_mw", 0.8, 1.2),
        "年用电量": span("annual_load_mwh", 0.9, 1.1),
        "购电价": span("price_import", 0.8, 1.2),
        "上网电价": span("price_export", 0.8, 1.2),
    }
    # 只保留基准值 > 0 的参数（装机为 0 时无从扰动）
    range_by_key = {k: v for k, v in candidates.items() if v is not None}
    key_to_param = {
        "风电装机": "wind_mw",
        "光伏装机": "pv_mw",
        "年用电量": "annual_load_mwh",
        "购电价": "price_import",
        "上网电价": "price_export",
    }
    entries = []
    if range_by_key:
        # 把中文标签映射回参数名，交给 sensitivity_tornado
        ranges = {key_to_param[k]: rng for k, rng in range_by_key.items()}
        raw = sensitivity_tornado(evaluate_sens, base_kwargs, ranges)
        label_of = {v: k for k, v in key_to_param.items()}
        for e in raw:
            # 重新组织成中文标签 + 波动幅度的字典，便于看板/CLI 使用
            entries.append(
                {
                    "parameter": label_of.get(e.parameter, e.parameter),
                    "key": e.parameter,
                    "low_value": e.low_value,
                    "high_value": e.high_value,
                    "base_value": e.base_value,
                    "npv_low": e.npv_low,
                    "npv_high": e.npv_high,
                    "swing": abs(e.npv_high - e.npv_low),
                }
            )

    case = {
        "wind_mw": spec["wind_mw"],
        "pv_mw": spec["pv_mw"],
        "battery_mwh": spec["battery_mwh"],
        "battery_power_mw": spec["battery_power_mw"],
        "mean_wind_speed": mean_wind_speed,
        "annual_load_mwh": annual_load_mwh,
        "n_hours": int(n),
        "base_npv": evaluate(wind0, pv0, load_base, econ.price_export)[0],  # 基准方案的 NPV
    }

    return UncertaintyAnalysis(case=case, monte_carlo=mc_summary, tornado=entries, npv_samples=npvs)
