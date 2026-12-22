"""SAM 对标：读 SAM 输出与「我方」结果，按阈值逐指标比对.

对标范围（已与用户确认）
------------------------
只做 **固定容量 + 规则策略** 的**单场景**对比：
    同一组容量、同一气象/负荷/电价 → 比年发电量 / 弃电率 / LCOE / NPV / IRR。
**不对** MPC / 两阶段随机做 SAM 对标（SAM 无等价实现，硬比无意义）。

数据契约
--------
两份 CSV，均由 ``docs/sam/*_template.csv`` 演化而来：

* inputs_csv  —— 每行一个 ``side``（``SAM`` / ``ours``）。本模块会先校验两行参数一致，
  不一致直接报错（不允许"带病对比"）。
* outputs_csv —— 每行一个 ``side``（``SAM`` / ``ours``），列为各项指标。

使用方式
--------
    python -m wss_capopt.validation.sam_compare \
        --inputs docs/sam/inputs_x.csv --outputs docs/sam/outputs_x.csv

也可以用 ``compare()`` 在代码里调用。字段定义见 ``docs/SAM_BENCHMARK.md``。
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class ComparisonRow:
    """单个指标的三方对比行。"""

    metric: str
    unit: str
    sam_value: float
    ours_value: float
    abs_diff: float
    rel_diff: float
    verdict: str          # "ok" / "warn" / "fail"


@dataclass
class SamCompareResult:
    """对标结果。"""

    case_name: str
    rows: list[ComparisonRow] = field(default_factory=list)

    @property
    def all_ok(self) -> bool:
        return all(r.verdict != "fail" for r in self.rows)

    def to_markdown(self) -> str:
        lines = [
            f"# SAM 对标报告：{self.case_name}",
            "",
            "| 指标 | 单位 | SAM | 本项目 | 绝对差 | 相对差 | 结论 |",
            "|---|---|---:|---:|---:|---:|:--:|",
        ]
        for r in self.rows:
            rel_txt = "—" if not np.isfinite(r.rel_diff) else f"{r.rel_diff*100:.2f}%"
            lines.append(
                f"| {r.metric} | {r.unit} | {r.sam_value:,.4f} | {r.ours_value:,.4f} "
                f"| {r.abs_diff:,.4f} | {rel_txt} | {r.verdict} |"
            )
        return "\n".join(lines)


# 判定阈值（与 docs/SAM_BENCHMARK.md「判定标准」一致）
DEFAULT_THRESHOLDS = {
    "annual_gen_mwh": 0.03,      # 3%
    "curtailment_rate": 0.03,    # 3 个百分点（按绝对值比较时等价于相对 3%）
    "lcoe": 0.05,                # 5%
    "npv": 0.50,                 # 定性一致即可，放宽到 50%
    "irr": 0.50,
}

# 指标显示单位与比较取向（"rel"=相对差, "abs"=绝对差）
METRIC_META: dict[str, tuple[str, str]] = {
    "annual_gen_mwh": ("MWh", "rel"),
    "annual_wind_mwh": ("MWh", "rel"),
    "annual_pv_mwh": ("MWh", "rel"),
    "annual_curtail_mwh": ("MWh", "rel"),
    "curtailment_rate": ("-", "abs"),
    "annual_charge_mwh": ("MWh", "rel"),
    "annual_discharge_mwh": ("MWh", "rel"),
    "annual_import_mwh": ("MWh", "rel"),
    "annual_export_mwh": ("MWh", "rel"),
    "self_sufficiency": ("-", "abs"),
    "capex_total": ("元", "rel"),
    "lcoe": ("元/kWh", "rel"),
    "npv": ("元", "rel"),
    "irr": ("-", "rel"),
    "payback_years": ("年", "rel"),
    "annual_revenue": ("元/年", "rel"),
}

# 输入侧需要两行完全一致的数值字段（用于"带病对比"校验）
INPUT_NUMERIC_FIELDS = [
    "wind_mw", "pv_mw", "pv_ac_mw", "battery_mwh", "battery_power_mw",
    "battery_rte", "battery_soc_min", "battery_soc_max", "battery_initial_soc",
    "latitude", "longitude", "tilt_deg", "azimuth_deg", "albedo",
    "wind_hub_height_m", "annual_load_mwh", "price_import", "price_export",
    "export_limit_mw", "discount_rate", "project_life_years",
    "capex_wind_per_mw", "capex_pv_per_mw", "capex_battery_per_mwh",
    "capex_battery_per_mw", "opex_annual", "inflation_rate", "tax_rate",
    "debt_ratio", "loan_rate", "loan_years",
]


def _read_csv(path: str | Path) -> list[dict]:
    """读 UTF-8 CSV（兼容带 BOM），返回 DictReader 行列表。"""
    with io.open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _to_float(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None   # 空字符串视为缺值
    try:
        return float(s)
    except ValueError:
        return None   # 非数值也视为缺值（不臆造）


def _pick_side(rows: list[dict], side: str, what: str) -> dict:
    # 在 CSV 行中找出指定 side（SAM / ours）的那一行
    for r in rows:
        if str(r.get("side", "")).strip().lower() == side.lower():
            return r
    raise ValueError(f"{what} 中找不到 side='{side}' 的行（现有 side: "
                     f"{[r.get('side') for r in rows]}）")


def _case_name(rows: list[dict], default: str) -> str:
    # 取第一行非空 case_name；没有则用文件名
    for r in rows:
        name = str(r.get("case_name", "")).strip()
        if name:
            return name
    return default


def validate_inputs(inputs_csv: str | Path) -> str:
    """校验 SAM / ours 两侧输入参数一致，返回 case_name。

    Raises
    ------
    ValueError
        缺少某一侧，或同一字段两侧均非空但不相等。
    """
    rows = _read_csv(inputs_csv)
    if not rows:
        raise ValueError(f"输入 CSV 为空：{inputs_csv}")
    sam = _pick_side(rows, "SAM", "输入 CSV")
    ours = _pick_side(rows, "ours", "输入 CSV")

    mismatches = []
    for k in INPUT_NUMERIC_FIELDS:
        a, b = _to_float(sam.get(k)), _to_float(ours.get(k))
        if a is None or b is None:
            continue   # 任一侧未填则不校验该字段
        # 允许极小的浮点误差
        if abs(a - b) > 1e-9 * max(1.0, abs(a), abs(b)):
            mismatches.append(f"{k}: SAM={a} vs ours={b}")
    if mismatches:
        raise ValueError("输入参数两侧不一致，无法对标：\n  " + "\n  ".join(mismatches))
    return _case_name(rows, Path(inputs_csv).stem)


def compare(inputs_csv: str | Path, outputs_csv: str | Path) -> SamCompareResult:
    """执行 SAM 对标：先校验输入一致，再逐指标比对输出（两侧输出都由用户填）。"""
    case_name = validate_inputs(inputs_csv)
    rows = _read_csv(outputs_csv)
    if not rows:
        raise ValueError(f"输出 CSV 为空：{outputs_csv}")
    sam = _pick_side(rows, "SAM", "输出 CSV")
    ours = _pick_side(rows, "ours", "输出 CSV")
    return _compare_rows(case_name, sam, ours)


def _compare_rows(case_name: str, sam: dict, ours: dict) -> SamCompareResult:
    """给定 SAM/ours 两行输出 dict，逐指标比对（compare 与 compare_with_ours 共用）。"""
    result = SamCompareResult(case_name=case_name)
    # 先按阈值表顺序比关键指标，再比其余存在且两侧都有的数值指标
    ordered = list(DEFAULT_THRESHOLDS.keys()) + [
        k for k in METRIC_META if k not in DEFAULT_THRESHOLDS
    ]
    for metric in ordered:
        if metric not in sam and metric not in ours:
            continue
        sv = _to_float(sam.get(metric))
        ov = _to_float(ours.get(metric))
        if sv is None or ov is None:
            continue  # 任一侧缺值则跳过（不臆造）
        unit, orient = METRIC_META.get(metric, ("", "rel"))
        abs_diff = ov - sv
        if orient == "abs":
            # 绝对差口径（如比率类指标）
            rel_diff = abs(abs_diff)
        elif abs(sv) < 1e-12:
            # SAM 基准为 0 而 ours 非 0：相对差不成立，用绝对差判断（避免 1e15 这种无意义数）
            rel_diff = float("inf") if abs(abs_diff) > 1e-9 else 0.0
        else:
            # 相对差口径
            rel_diff = abs(abs_diff) / abs(sv)

        thr = DEFAULT_THRESHOLDS.get(metric)
        if metric in ("npv", "irr"):
            # 定性：正负号一致即 ok，否则 warn（不让财务口径差异直接判 fail）
            same_sign = (sv >= 0) == (ov >= 0)
            verdict = "ok" if same_sign and rel_diff <= (thr or 0.5) else "warn"
        elif thr is not None:
            # 有阈值指标：阈值内 ok，2 倍阈值内 warn，否则 fail
            if rel_diff <= thr:
                verdict = "ok"
            elif rel_diff <= 2 * thr:
                verdict = "warn"
            else:
                verdict = "fail"
        else:
            # 无阈值指标：默认 10% 内 ok，20% 内 warn，其余 fail
            verdict = "ok" if rel_diff <= 0.10 else ("warn" if rel_diff <= 0.20 else "fail")

        result.rows.append(
            ComparisonRow(
                metric=metric, unit=unit, sam_value=sv, ours_value=ov,
                abs_diff=abs_diff, rel_diff=rel_diff, verdict=verdict,
            )
        )

    if not result.rows:
        raise ValueError("没有可比较的数值指标（任一侧均为空？请至少提供年发电量等关键指标）")
    return result


# --------------------------------------------------------------------------- #
# 平台自算「我方」结果：用户只放 SAM 数据，平台按同一组参数跑固定容量+规则策略
# --------------------------------------------------------------------------- #


def _getf(src: dict, key: str, default: float | None = None) -> float | None:
    # 读取字段并转 float；缺值时用默认值
    v = _to_float(src.get(key))
    return default if v is None else v


def run_ours_from_inputs(inputs: dict) -> dict:
    """按 SAM 侧提供的输入参数，用本项目跑「固定容量 + 规则策略」场景，返回我方输出 dict。

    只用到平台支持的参数；SAM 侧未提供的参数走平台默认值。
    """
    from ..config import EconomicParams
    from ..dispatch.rules import dispatch_revenue

    wind_mw = _getf(inputs, "wind_mw", 0.0) or 0.0
    pv_mw = _getf(inputs, "pv_mw", 0.0) or 0.0
    battery_mwh = _getf(inputs, "battery_mwh", 0.0) or 0.0
    battery_power = _getf(inputs, "battery_power_mw", 0.0) or 0.0
    annual_load = _getf(inputs, "annual_load_mwh", 50_000.0) or 50_000.0
    price_import = _getf(inputs, "price_import", 0.65)
    price_export = _getf(inputs, "price_export", 0.35)
    export_limit = _getf(inputs, "export_limit_mw", None)
    discount = _getf(inputs, "discount_rate", 0.07)
    life = int(_getf(inputs, "project_life_years", 25) or 25)
    capex_w = _getf(inputs, "capex_wind_per_mw", 6.0e6)
    capex_p = _getf(inputs, "capex_pv_per_mw", 3.5e6)
    capex_b = _getf(inputs, "capex_battery_per_mwh", 1.6e6)
    capex_bp = _getf(inputs, "capex_battery_per_mw", 0.8e6)
    opex_annual = _getf(inputs, "opex_annual", None)

    from ..economics.metrics import compute_cashflow
    from ..pipeline import run_scenario

    # 按 SAM 侧参数跑固定容量 + 规则策略场景
    res = run_scenario(
        wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh, battery_power_mw=battery_power,
        mean_wind_speed=_getf(inputs, "mean_wind_speed", 7.5) or 7.5,
        annual_load_mwh=annual_load,
        export_limit_mw=export_limit,
    )
    d = res.dispatch
    # 按输入的投资单价重算 capex
    capex = (
        wind_mw * capex_w + pv_mw * capex_p
        + battery_mwh * capex_b + battery_power * capex_bp
    )
    econ = EconomicParams(
        discount_rate=discount, project_life_years=life,
        capex_wind_per_mw=capex_w, capex_pv_per_mw=capex_p,
        capex_storage_per_mwh=capex_b, capex_storage_per_mw=capex_bp,
        price_import=price_import, price_export=price_export,
    )
    # 年运维：优先用用户给的绝对年运维额，否则按 capex 比例（econ.opex_fraction）
    opex_annual_value = float(opex_annual) if opex_annual is not None else None

    yearly_net = dispatch_revenue(d, econ.price_import, econ.price_export)
    annual_energy = np.array([d.annual_gen_mwh * (1 - 0.005) ** (y - 1) for y in range(1, life + 1)])
    yearly_opex_value = opex_annual_value if opex_annual_value is not None else capex * econ.opex_fraction
    cf = compute_cashflow(
        capex=capex,
        yearly_revenue=np.full(life, yearly_net),
        yearly_opex=np.full(life, yearly_opex_value),
        annual_energy_mwh=annual_energy,
        discount_rate=discount,
        life_years=life,
    )
    return {
        "annual_gen_mwh": d.annual_gen_mwh,
        "annual_wind_mwh": float(np.sum(d.wind_mw)),
        "annual_pv_mwh": float(np.sum(d.pv_mw)),
        "annual_curtail_mwh": d.annual_curtail_mwh,
        "curtailment_rate": d.curtailment_rate,
        "annual_charge_mwh": float(np.sum(d.battery_charge_mw)),
        "annual_discharge_mwh": float(np.sum(d.battery_discharge_mw)),
        "annual_import_mwh": float(np.sum(d.grid_import_mwh)),
        "annual_export_mwh": float(np.sum(d.grid_export_mwh)),
        "self_sufficiency": d.self_sufficiency,
        "capex_total": capex,
        "lcoe": cf.lcoe,
        "npv": cf.npv,
        "irr": cf.irr,
        "payback_years": cf.payback_years,
        "annual_revenue": yearly_net,
    }


def compare_with_ours(inputs_csv: str | Path, sam_outputs_csv: str | Path) -> SamCompareResult:
    """用户只放 SAM 数据：从 inputs 读 SAM 侧参数 → 平台自算「我方」→ 与 SAM 输出对比。

    inputs_csv      —— 至少一行 ``side=SAM`` 的参数行（我方输入由平台据此自动复现）。
    sam_outputs_csv —— 至少一行 ``side=SAM`` 的结果行（或直接一行 SAM 结果）。
    """
    in_rows = _read_csv(inputs_csv)
    if not in_rows:
        raise ValueError(f"输入 CSV 为空：{inputs_csv}")
    sam_in = _pick_side(in_rows, "SAM", "输入 CSV")
    case_name = _case_name(in_rows, Path(inputs_csv).stem)
    ours_out = run_ours_from_inputs(sam_in)

    out_rows = _read_csv(sam_outputs_csv)
    if not out_rows:
        raise ValueError(f"SAM 输出 CSV 为空：{sam_outputs_csv}")
    try:
        sam_out = _pick_side(out_rows, "SAM", "SAM 输出 CSV")
    except ValueError:
        sam_out = out_rows[0]  # 允许只有一行的简化格式
    return _compare_rows(case_name, sam_out, ours_out)


def run_ours_from_series(
    inputs: dict,
    *,
    weather_csv: str | Path | None = None,
    load_csv: str | Path | None = None,
) -> tuple[dict, list[str]]:
    """同源对标：用用户自带的气象/负荷 CSV 算「我方」出力与经济，返回 (输出 dict, 提示列表)。

    - 给了 weather_csv：用它算风光出力（与 SAM 同一套气象，减少数据源差异）；
    - 给了 load_csv：用它作为负荷（与 SAM 同一套负荷）；
    - 两者都可单独给；都未给则等价于合成数据（即 run_ours_from_inputs）。
    """
    from ..config import EconomicParams, RunConfig
    from ..data_sources.openmeteo import pv_output_from_weather, wind_output_from_weather
    from ..data_sources.user_data import load_load_csv, load_weather_csv
    from ..dispatch.rules import dispatch_revenue
    from ..pipeline import run_with_series

    notes: list[str] = []
    wind_mw = _getf(inputs, "wind_mw", 0.0) or 0.0
    pv_mw = _getf(inputs, "pv_mw", 0.0) or 0.0
    battery_mwh = _getf(inputs, "battery_mwh", 0.0) or 0.0
    battery_power = _getf(inputs, "battery_power_mw", 0.0) or 0.0
    price_import = _getf(inputs, "price_import", 0.65)
    price_export = _getf(inputs, "price_export", 0.35)
    export_limit = _getf(inputs, "export_limit_mw", None)
    discount = _getf(inputs, "discount_rate", 0.07)
    life = int(_getf(inputs, "project_life_years", 25) or 25)
    capex_w = _getf(inputs, "capex_wind_per_mw", 6.0e6)
    capex_p = _getf(inputs, "capex_pv_per_mw", 3.5e6)
    capex_b = _getf(inputs, "capex_battery_per_mwh", 1.6e6)
    capex_bp = _getf(inputs, "capex_battery_per_mw", 0.8e6)
    lat = _getf(inputs, "latitude", 0.0) or 0.0
    lon = _getf(inputs, "longitude", 0.0) or 0.0
    tilt = _getf(inputs, "tilt_deg", None)
    annual_load = _getf(inputs, "annual_load_mwh", 50_000.0) or 50_000.0

    econ = EconomicParams(
        discount_rate=discount, project_life_years=life,
        capex_wind_per_mw=capex_w, capex_pv_per_mw=capex_p,
        capex_storage_per_mwh=capex_b, capex_storage_per_mw=capex_bp,
        price_import=price_import, price_export=price_export,
    )
    cfg = RunConfig(economics=econ)

    if weather_csv is not None:
        loaded = load_weather_csv(weather_csv, latitude=lat, longitude=lon)
        notes.extend(loaded.notes)
        ws = loaded.series
        wind_series = wind_output_from_weather(ws, wind_mw, cfg.turbine)
        pv_series = pv_output_from_weather(ws, pv_mw, cfg.pv, tilt_deg=tilt)
        n = len(wind_series)
        notes.append(f"已用你上传的气象文件算风光出力（{n} 小时）。")
    else:
        # 未给气象：退回合成气象（仅演示，不能与 SAM 直接比）
        from ..pipeline import run_scenario

        tmp = run_scenario(wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
                           battery_power_mw=battery_power, annual_load_mwh=annual_load)
        wind_series = tmp.dispatch.wind_mw
        pv_series = tmp.dispatch.pv_mw
        n = len(wind_series)
        notes.append("未提供气象文件，风光出力为合成气象（与 SAM 不同源，偏差不作为模型结论）。")

    if load_csv is not None:
        load_mw = load_load_csv(load_csv)
        if len(load_mw) != n:
            src_desc = "气象文件" if weather_csv is not None else "合成气象序列"
            raise ValueError(
                f"负荷行数({len(load_mw)}) 与{src_desc}行数({n}) 不一致，请对齐时间轴后再上传。"
            )
        notes.append(f"已用你上传的负荷文件（{n} 小时，年电量 {float(np.sum(load_mw)):.0f} MWh）。")
    else:
        if weather_csv is not None:
            from ..models.load import LoadSpec, generate_load_series

            rng = np.random.default_rng(cfg.seed)
            load_mw = generate_load_series(n, LoadSpec(annual_energy_mwh=annual_load), rng=rng).values_mw
            notes.append("未提供负荷文件，负荷为模板生成（假设值）。")
        else:
            load_mw = tmp.dispatch.load_mw

    res = run_with_series(
        wind_series_mw=wind_series, pv_series_mw=pv_series, load_mw=load_mw,
        wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
        battery_power_mw=battery_power, config=cfg, export_limit_mw=export_limit,
    )
    d = res.dispatch
    # 与 SAM 同源场景下的 capex（按输入单价）
    capex = wind_mw * capex_w + pv_mw * capex_p + battery_mwh * capex_b + battery_power * capex_bp
    out = {
        "annual_gen_mwh": d.annual_gen_mwh,
        "annual_wind_mwh": float(np.sum(d.wind_mw)),
        "annual_pv_mwh": float(np.sum(d.pv_mw)),
        "annual_curtail_mwh": d.annual_curtail_mwh,
        "curtailment_rate": d.curtailment_rate,
        "annual_charge_mwh": float(np.sum(d.battery_charge_mw)),
        "annual_discharge_mwh": float(np.sum(d.battery_discharge_mw)),
        "annual_import_mwh": float(np.sum(d.grid_import_mwh)),
        "annual_export_mwh": float(np.sum(d.grid_export_mwh)),
        "self_sufficiency": d.self_sufficiency,
        "capex_total": capex,
        "lcoe": res.cashflow.lcoe,
        "npv": res.cashflow.npv,
        "irr": res.cashflow.irr,
        "payback_years": res.cashflow.payback_years,
        "annual_revenue": float(dispatch_revenue(d, econ.price_import, econ.price_export)),
    }
    return out, notes


def compare_with_ours_same_source(
    inputs_csv: str | Path,
    sam_outputs_csv: str | Path,
    *,
    weather_csv: str | Path | None = None,
    load_csv: str | Path | None = None,
) -> tuple[SamCompareResult, list[str]]:
    """同源对标：用户提供 SAM 数据 + （可选）同一套气象/负荷文件，平台据此算我方再比。"""
    in_rows = _read_csv(inputs_csv)
    if not in_rows:
        raise ValueError(f"输入 CSV 为空：{inputs_csv}")
    sam_in = _pick_side(in_rows, "SAM", "输入 CSV")
    case_name = _case_name(in_rows, Path(inputs_csv).stem)
    ours_out, notes = run_ours_from_series(sam_in, weather_csv=weather_csv, load_csv=load_csv)

    out_rows = _read_csv(sam_outputs_csv)
    if not out_rows:
        raise ValueError(f"SAM 输出 CSV 为空：{sam_outputs_csv}")
    try:
        sam_out = _pick_side(out_rows, "SAM", "SAM 输出 CSV")
    except ValueError:
        sam_out = out_rows[0]
    return _compare_rows(case_name, sam_out, ours_out), notes


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    p = argparse.ArgumentParser(
        prog="sam_compare",
        description="SAM 对标：逐指标比对 SAM 与本项目结果",
    )
    p.add_argument("--inputs", required=True,
                   help="输入参数 CSV（docs/sam/inputs_template.csv 格式，需 SAM 侧一行）")
    p.add_argument("--outputs", required=True,
                   help="SAM 输出结果 CSV（docs/sam/outputs_template.csv 格式，需 SAM 侧一行）")
    p.add_argument("--auto-ours", action="store_true",
                   help="由平台按 --inputs 的 SAM 参数自算「我方」结果（用户只需放 SAM 数据）")
    p.add_argument("--weather-csv", default=None,
                   help="可选：与 SAM 同源的气象 CSV（含 time/ghi/temp/wind100 列），用来自算我方出力")
    p.add_argument("--load-csv", default=None,
                   help="可选：与 SAM 同源的负荷 CSV（含 time/load 列，MW）")
    p.add_argument("--out", default=None, help="可选：把 Markdown 报告写入该路径")
    args = p.parse_args(argv)
    try:
        if args.weather_csv or args.load_csv:
            # 有同源气象/负荷文件：走同源对标
            result, notes = compare_with_ours_same_source(
                args.inputs, args.outputs,
                weather_csv=args.weather_csv, load_csv=args.load_csv,
            )
            for nline in notes:
                print(f"[数据] {nline}")
        elif args.auto_ours:
            # 只放 SAM 数据：平台按参数自算我方
            result = compare_with_ours(args.inputs, args.outputs)
        else:
            # 两侧输出都由用户提供：直接比对
            result = compare(args.inputs, args.outputs)
    except (ValueError, FileNotFoundError) as exc:
        print(f"[对标失败] {exc}")
        return 2
    md = result.to_markdown()
    print(md)
    if args.out:
        # 可选：把 Markdown 报告落盘
        Path(args.out).write_text(md + "\n", encoding="utf-8")
    return 0 if result.all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
