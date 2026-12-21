"""命令行入口：``wss-capopt``.

用法示例：
    python -m wss_capopt.cli scan --wind 0,50,100 --pv 0,40,80 --battery 0,100
    python -m wss_capopt.cli run --wind 100 --pv 80 --battery 100 --power 50
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import EconomicParams, RunConfig
from .optimization.capacity_scan import capacity_scan
from .pipeline import run_scenario


def _float_list(s: str) -> list[float]:
    return [float(x) for x in s.split(",") if x.strip() != ""]


def _pretty_summary(s: dict) -> str:
    """把一个场景的指标排成人读摘要（保留 JSON 给脚本用，另加这块便于人看）。"""
    def money(v):
        return f"{v/1e4:,.1f} 万元" if abs(v) >= 1e4 else f"{v:,.0f} 元"

    irr = s.get("irr")
    irr_txt = f"{irr*100:.2f} %" if isinstance(irr, (int, float)) and abs(irr) < 1e6 else "—"
    lines = [
        "=" * 46,
        "  容量方案与经济指标",
        "=" * 46,
        f"  风电 {s.get('wind_mw', 0):>8.1f} MW    光伏 {s.get('pv_mw', 0):>8.1f} MW",
        f"  储能 {s.get('battery_mwh', 0):>8.1f} MWh  功率 {s.get('battery_power_mw', 0):>8.1f} MW",
        "-" * 46,
        f"  年发电量   {s.get('annual_gen_mwh', 0):>14,.0f} MWh",
        f"  弃电率     {s.get('curtailment_rate', 0)*100:>13.2f} %",
        f"  自给率     {s.get('self_sufficiency', 0)*100:>13.2f} %",
    ]
    if s.get("annual_unserved_mwh"):
        lines.append(f"  失负荷     {s['annual_unserved_mwh']:>14,.1f} MWh（电网受电受限）")
    lines += [
        "-" * 46,
        f"  NPV        {money(s.get('npv', 0)):>18}",
        f"  IRR        {irr_txt:>18}",
        f"  LCOE       {s.get('lcoe', 0):>15.4f} 元/kWh",
        f"  回收期     {s.get('payback_years', 0):>15.2f} 年",
        "=" * 46,
    ]
    return "\n".join(lines)


def cmd_run(args: argparse.Namespace) -> int:
    result = run_scenario(
        wind_mw=args.wind,
        pv_mw=args.pv,
        battery_mwh=args.battery,
        battery_power_mw=args.power,
        mean_wind_speed=args.mean_wind,
        annual_load_mwh=args.load,
        config=RunConfig(),
        export_limit_mw=args.export_limit,
        import_limit_mw=args.import_limit,
    )
    summary = result.summary()
    # 输出格式自适应：显式 --json 或输出被重定向(管道/测试捕获)时给 JSON（不破坏脚本契约）；
    # 仅在交互式终端里给人读摘要。行为对程序完全一致，只改终端观感。
    want_json = getattr(args, "json", False) or (not sys.stdout.isatty())
    if want_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(_pretty_summary(summary))
        print("\n（如需机器可读 JSON，加 --json 或重定向输出）")
    return 0


def _make_scan_progress(label: str = "容量扫描"):
    """扫描进度回调：在交互终端里以 \\r 刷新一行进度（不污染 stdout 的 JSON）。

    非交互（管道/测试）时静默，保证机器契约不变。
    """
    tty = sys.stderr.isatty()

    def _cb(done: int, total: int, _pt) -> None:
        if tty and total:
            sys.stderr.write(f"\r{label} {done}/{total} ...")
            sys.stderr.flush()
            if done == total:
                sys.stderr.write("\n")
                sys.stderr.flush()

    return _cb


def _make_strategy_progress(names: list[str]):
    """策略对比进度回调：逐个策略开始时在 stderr 提示（终端才显示）。"""
    tty = sys.stderr.isatty()
    idx = {"i": 0}

    def _cb() -> None:
        if tty:
            idx["i"] += 1
            sys.stderr.write(f"\r策略对比 {idx['i']}/{len(names)}：{names[idx['i']-1]} ...")
            sys.stderr.flush()
            if idx["i"] == len(names):
                sys.stderr.write("\n")
                sys.stderr.flush()

    return _cb


def cmd_scan(args: argparse.Namespace) -> int:
    # 用基准运行生成单位出力与负荷曲线
    base = run_scenario(
        wind_mw=1.0, pv_mw=1.0, battery_mwh=0.0, battery_power_mw=0.0,
        mean_wind_speed=args.mean_wind, annual_load_mwh=args.load,
    )
    wind_unit = base.dispatch.wind_mw  # 1 MW 装机下的逐时出力
    pv_unit = base.dispatch.pv_mw
    load = base.dispatch.load_mw
    econ = EconomicParams()
    scan = capacity_scan(
        wind_grid=_float_list(args.wind),
        pv_grid=_float_list(args.pv),
        battery_grid=_float_list(args.battery),
        wind_unit_mw_series=wind_unit,
        pv_unit_mw_series=pv_unit,
        load_mw=load,
        econ=econ,
        export_limit_mw=args.export_limit,
        import_limit_mw=args.import_limit,
        progress_callback=_make_scan_progress("容量扫描"),
    )
    best = scan.best_by("npv")
    print(json.dumps(best.__dict__, ensure_ascii=False, indent=2))
    return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    from .optimization.joint_opt import (
        build_representative_days,
        solve_joint_capacity_milp,
    )

    # 先生成 1 年逐时单位出力与负荷
    base = run_scenario(
        wind_mw=100.0, pv_mw=100.0, battery_mwh=0.0, battery_power_mw=0.0,
        mean_wind_speed=args.mean_wind, annual_load_mwh=args.load,
    )
    wind_unit = base.dispatch.wind_mw / 100.0
    pv_unit = base.dispatch.pv_mw / 100.0
    load = base.dispatch.load_mw
    rep = build_representative_days(wind_unit, pv_unit, load, n_days=args.days, hours_per_day=24)

    econ = EconomicParams(price_import=args.price_import, price_export=args.price_export)
    out = solve_joint_capacity_milp(
        wind_unit_by_day=rep["wind"], pv_unit_by_day=rep["pv"], load_by_day=rep["load"],
        day_weights=rep["weights"],
        wind_levels=_float_list(args.wind), pv_levels=_float_list(args.pv),
        battery_levels=_float_list(args.battery),
        econ=econ, export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
    )
    payload = {
        "status": out.status,
        "wind_mw": out.wind_mw,
        "pv_mw": out.pv_mw,
        "battery_mwh": out.battery_mwh,
        "battery_power_mw": out.battery_power_mw,
        "capex_yuan": out.capex,
        "annual_net_benefit_yuan": out.annual_net_benefit,
        "annual_revenue_yuan": out.annual_revenue,
        "annual_opex_yuan": out.annual_opex,
        "annualized_capex_yuan": out.annualized_capex,
        "crf": out.crf,
        "curtailment_rate": out.curtailment_rate,
        "self_sufficiency": out.self_sufficiency,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """同一算例上横向对比多种运行策略（规则 / MPC / …）。"""
    from .strategies import MPCStrategy, RuleStrategy, compare_strategies

    base = run_scenario(
        wind_mw=args.wind, pv_mw=args.pv, battery_mwh=args.battery,
        battery_power_mw=args.power,
        mean_wind_speed=args.mean_wind, annual_load_mwh=args.load,
        export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
    )
    wind = base.dispatch.wind_mw
    pv = base.dispatch.pv_mw
    load = base.dispatch.load_mw

    registry = {
        "rule": lambda: RuleStrategy(
            price_import=args.price_import, price_export=args.price_export,
            export_limit_mw=args.export_limit, import_limit_mw=args.import_limit),
        "mpc": lambda: MPCStrategy(
            price_import=args.price_import, price_export=args.price_export,
            export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
            unit_commitment=args.unit_commitment),
    }
    names = [n.strip() for n in args.strategies.split(",") if n.strip()]
    unknown = [n for n in names if n not in registry]
    if unknown:
        raise SystemExit(f"未知策略: {unknown}，可选: {sorted(registry)}")
    strategies = [registry[n]() for n in names]

    # 逐策略进度提示（终端可见，stderr，不影响 stdout 的 JSON 契约）
    _progress = _make_strategy_progress(names)
    _wrapped = []
    for _s in strategies:
        _orig_run = _s.run

        def _run_with_progress(*a, _orig=_orig_run, **_kw):
            _progress()
            return _orig(*a, **_kw)

        _s.run = _run_with_progress
        _wrapped.append(_s)

    rows = compare_strategies(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=args.battery, battery_power_mw=args.power,
        price_import=args.price_import, price_export=args.price_export,
        export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
        strategies=_wrapped,
    )
    print(json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=2))
    return 0


def _pretty_mc(s: dict) -> str:
    """把不确定性分析结果排成人读摘要。"""
    case = s["case"]
    mc = s["monte_carlo"]

    def money(v):
        return f"{v/1e4:,.1f} 万元" if abs(v) >= 1e4 else f"{v:,.0f} 元"

    npv = mc["npv"]
    irr = mc["irr"]
    irr_txt = f"{irr['p50']*100:.2f} %" if isinstance(irr["p50"], (int, float)) and abs(irr["p50"]) < 1e6 else "—"
    lines = [
        "=" * 52,
        "  不确定性分析（蒙特卡洛 + 灵敏度）",
        "=" * 52,
        f"  算例  风电 {case['wind_mw']:.1f} MW / 光伏 {case['pv_mw']:.1f} MW / "
        f"储能 {case['battery_mwh']:.1f} MWh / 功率 {case['battery_power_mw']:.1f} MW",
        f"  样本  {mc['n_samples']} 次（seed={mc['seed']}）",
        "-" * 52,
        f"  基准 NPV      {money(case['base_npv']):>18}",
        f"  NPV P10/P50/P90 {money(npv['p10'])} / {money(npv['p50'])} / {money(npv['p90'])}",
        f"  NPV 均值/波动  {money(npv['mean'])}   CV {npv['cv']*100:.1f} %",
        f"  NPV>0 概率    {mc['probability_positive_npv']*100:>13.1f} %",
        f"  IRR P50       {irr_txt:>18}",
        "-" * 52,
        "  灵敏度（NPV 摆动幅度，从大到小）",
    ]
    for e in s["tornado"]:
        lines.append(
            f"    {e['parameter']:<8} {money(e['npv_low'])} → {money(e['npv_high'])}"
            f"（摆动 {money(e['swing'])}）"
        )
    lines.append("=" * 52)
    return "\n".join(lines)


def cmd_mc(args: argparse.Namespace) -> int:
    """对一个容量方案做蒙特卡洛 + 灵敏度分析。"""
    from .uncertainty.mc_driver import analyze_capacity_case

    result = analyze_capacity_case(
        wind_mw=args.wind,
        pv_mw=args.pv,
        battery_mwh=args.battery,
        battery_power_mw=args.power,
        mean_wind_speed=args.mean_wind,
        annual_load_mwh=args.load,
        n_samples=args.samples,
        seed=args.seed,
        wind_cv=args.wind_cv,
        pv_cv=args.pv_cv,
        load_cv=args.load_cv,
        price_cv=args.price_cv,
    )
    payload = result.to_dict()
    want_json = getattr(args, "json", False) or (not sys.stdout.isatty())
    if want_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_pretty_mc(payload))
        print("\n（如需机器可读 JSON，加 --json 或重定向输出）")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """跑一个容量方案并把逐时调度结果导出为 CSV。"""
    import csv

    result = run_scenario(
        wind_mw=args.wind, pv_mw=args.pv, battery_mwh=args.battery,
        battery_power_mw=args.power,
        mean_wind_speed=args.mean_wind, annual_load_mwh=args.load,
        export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
    )
    d = result.dispatch
    cols = [
        "hour", "wind_mw", "pv_mw", "load_mw", "gen_total_mw",
        "battery_charge_mw", "battery_discharge_mw", "soc",
        "to_load_mwh", "curtail_mwh", "grid_export_mwh", "grid_import_mwh", "unserved_mwh",
    ]
    n = len(d.hours)
    uns = getattr(d, "unserved_mwh", None)
    with open(args.output, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for i in range(n):
            w.writerow([
                int(d.hours[i]), d.wind_mw[i], d.pv_mw[i], d.load_mw[i], d.gen_total_mw[i],
                d.battery_charge_mw[i], d.battery_discharge_mw[i], d.soc[i],
                d.to_load_mwh[i], d.curtail_mwh[i], d.grid_export_mwh[i], d.grid_import_mwh[i],
                float(uns[i]) if uns is not None and len(uns) == n else 0.0,
            ])
    print(json.dumps({"output": args.output, "rows": n}, ensure_ascii=False))
    return 0


def cmd_real(args: argparse.Namespace) -> int:
    from .pipeline.real import run_real_scenario

    result = run_real_scenario(
        wind_mw=args.wind, pv_mw=args.pv, battery_mwh=args.battery,
        battery_power_mw=args.power,
        latitude=args.lat, longitude=args.lon, year=args.year,
        annual_load_mwh=args.load,
        load_source=args.load_source, load_country=args.load_country,
    )
    payload = result.summary()
    src = "OPSD 真实负荷" if args.load_source == "opsd" else "模板假设负荷"
    payload["note"] = f"真实气象(Open-Meteo) + {src}"
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_sam(args: argparse.Namespace) -> int:
    """SAM 对标：读 SAM 输入/输出 CSV，可选传入同源气象/负荷文件。"""
    from .validation.sam_compare import (
        compare,
        compare_with_ours,
        compare_with_ours_same_source,
    )

    try:
        if args.weather_csv or args.load_csv:
            result, notes = compare_with_ours_same_source(
                args.inputs, args.outputs,
                weather_csv=args.weather_csv, load_csv=args.load_csv,
            )
            for nline in notes:
                print(f"[数据] {nline}")
        elif args.auto_ours:
            result = compare_with_ours(args.inputs, args.outputs)
        else:
            result = compare(args.inputs, args.outputs)
    except FileNotFoundError as exc:
        print(f"[错误] 找不到文件：{exc.filename or exc}；请检查路径，CSV 模板见 docs/sam/", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"[对标失败] {exc}", file=sys.stderr)
        return 2
    print(result.to_markdown())
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(result.to_markdown() + "\n")
    return 0 if result.all_ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wss-capopt", description="风光储容量规划与运行优化平台 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="运行单个容量方案的仿真")
    r.add_argument("--wind", type=float, default=100.0)
    r.add_argument("--pv", type=float, default=80.0)
    r.add_argument("--battery", type=float, default=100.0)
    r.add_argument("--power", type=float, default=50.0)
    r.add_argument("--mean-wind", type=float, default=7.5)
    r.add_argument("--load", type=float, default=50_000.0)
    r.add_argument("--export-limit", type=float, default=None, help="并网送出容量上限 (MW)，不填则不限")
    r.add_argument("--import-limit", type=float, default=None, help="电网受电容量上限 (MW)，不填则不限")
    r.add_argument("--json", action="store_true", help="输出机器可读 JSON（默认输出人读摘要）")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("scan", help="容量扫描并给出最优方案")
    s.add_argument("--wind", type=str, default="0,50,100,150")
    s.add_argument("--pv", type=str, default="0,40,80,120")
    s.add_argument("--battery", type=str, default="0,100,200")
    s.add_argument("--mean-wind", type=float, default=7.5)
    s.add_argument("--load", type=float, default=50_000.0)
    s.add_argument("--export-limit", type=float, default=None, help="并网送出容量上限 (MW)")
    s.add_argument("--import-limit", type=float, default=None, help="电网受电容量上限 (MW)")
    s.set_defaults(func=cmd_scan)

    o = sub.add_parser("optimize", help="容量-运行联合优化（MILP，真 0-1 投资决策）")
    o.add_argument("--wind", type=str, default="0,50,100,150,200", help="风电候选档位 (MW)")
    o.add_argument("--pv", type=str, default="0,40,80,120,160", help="光伏候选档位 (MW)")
    o.add_argument("--battery", type=str, default="0,50,100,150,200", help="储能候选档位 (MWh)")
    o.add_argument("--export-limit", type=float, default=None, help="并网限额 (MW)，不填则不限")
    o.add_argument("--import-limit", type=float, default=None, help="电网受电容量上限 (MW)，不填则不限")
    o.add_argument("--price-import", type=float, default=0.65)
    o.add_argument("--price-export", type=float, default=0.35)
    o.add_argument("--mean-wind", type=float, default=7.5)
    o.add_argument("--load", type=float, default=200_000.0)
    o.add_argument("--days", type=int, default=4, help="代表日数量")
    o.set_defaults(func=cmd_optimize)

    rr = sub.add_parser("real", help="真实气象(Open-Meteo)驱动的容量方案仿真")
    rr.add_argument("--wind", type=float, default=150.0)
    rr.add_argument("--pv", type=float, default=120.0)
    rr.add_argument("--battery", type=float, default=100.0)
    rr.add_argument("--power", type=float, default=50.0)
    rr.add_argument("--lat", type=float, default=39.9, help="纬度（默认北京）")
    rr.add_argument("--lon", type=float, default=116.4, help="经度（默认北京）")
    rr.add_argument("--year", type=int, default=2024)
    rr.add_argument("--load", type=float, default=400_000.0)
    rr.add_argument("--load-source", choices=["template", "opsd"], default="template",
                    help="负荷来源：template(模板) 或 opsd(OPSD 真实负荷)")
    rr.add_argument("--load-country", choices=["DE", "FR"], default="DE")
    rr.set_defaults(func=cmd_real)

    c = sub.add_parser("compare", help="同一算例横向对比多种运行策略（规则 / MPC）")
    c.add_argument("--wind", type=float, default=100.0)
    c.add_argument("--pv", type=float, default=80.0)
    c.add_argument("--battery", type=float, default=100.0)
    c.add_argument("--power", type=float, default=50.0)
    c.add_argument("--mean-wind", type=float, default=7.5)
    c.add_argument("--load", type=float, default=50_000.0)
    c.add_argument("--price-import", type=float, default=0.65)
    c.add_argument("--price-export", type=float, default=0.35)
    c.add_argument("--export-limit", type=float, default=None, help="并网送出容量上限 (MW)")
    c.add_argument("--import-limit", type=float, default=None, help="电网受电容量上限 (MW)")
    c.add_argument("--unit-commitment", action="store_true",
                   help="MPC 窗口启用 0-1 启停（充放/购售互斥），更真实但更慢")
    c.add_argument("--strategies", type=str, default="rule,mpc", help="逗号分隔的策略名，如 rule,mpc")
    c.set_defaults(func=cmd_compare)

    e = sub.add_parser("export", help="跑一个容量方案并把逐时调度结果导出为 CSV")
    e.add_argument("--wind", type=float, default=100.0)
    e.add_argument("--pv", type=float, default=80.0)
    e.add_argument("--battery", type=float, default=100.0)
    e.add_argument("--power", type=float, default=50.0)
    e.add_argument("--mean-wind", type=float, default=7.5)
    e.add_argument("--load", type=float, default=50_000.0)
    e.add_argument("--export-limit", type=float, default=None, help="并网送出容量上限 (MW)")
    e.add_argument("--import-limit", type=float, default=None, help="电网受电容量上限 (MW)")
    e.add_argument("--output", "-o", type=str, default="dispatch.csv", help="输出 CSV 路径")
    e.set_defaults(func=cmd_export)

    m = sub.add_parser("mc", help="对一个容量方案做蒙特卡洛 + 灵敏度分析")
    m.add_argument("--wind", type=float, default=100.0)
    m.add_argument("--pv", type=float, default=80.0)
    m.add_argument("--battery", type=float, default=100.0)
    m.add_argument("--power", type=float, default=50.0)
    m.add_argument("--mean-wind", type=float, default=7.5)
    m.add_argument("--load", type=float, default=50_000.0)
    m.add_argument("--samples", type=int, default=200, help="蒙特卡洛样本数")
    m.add_argument("--seed", type=int, default=42, help="随机种子（结果可复现）")
    m.add_argument("--wind-cv", type=float, default=0.08, help="风速扰动变异系数")
    m.add_argument("--pv-cv", type=float, default=0.06, help="光伏扰动变异系数")
    m.add_argument("--load-cv", type=float, default=0.05, help="负荷扰动变异系数")
    m.add_argument("--price-cv", type=float, default=0.10, help="电价扰动变异系数")
    m.add_argument("--json", action="store_true", help="输出机器可读 JSON（默认输出人读摘要）")
    m.set_defaults(func=cmd_mc)

    sm = sub.add_parser("sam", help="SAM 对标：用户提供 SAM 数据，逐指标比对（可自动算我方）")
    sm.add_argument("--inputs", required=True, help="SAM 输入参数 CSV（docs/sam/inputs_template.csv 格式）")
    sm.add_argument("--outputs", required=True, help="SAM 输出结果 CSV（docs/sam/outputs_template.csv 格式）")
    sm.add_argument("--auto-ours", action="store_true",
                    help="由平台按 SAM 参数自算「我方」结果（用户只需放 SAM 数据）")
    sm.add_argument("--weather-csv", default=None,
                    help="可选：与 SAM 同源的气象 CSV（含 time/ghi/temp/wind100 列），用于同源对标")
    sm.add_argument("--load-csv", default=None,
                    help="可选：与 SAM 同源的负荷 CSV（含 time/load 列，MW）")
    sm.add_argument("--out", default=None, help="可选：Markdown 报告写入路径")
    sm.set_defaults(func=cmd_sam)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except FileNotFoundError as exc:
        # 文件不存在：给出人话提示 + 原始信息（不吞掉，便于定位）
        print(f"[错误] 找不到文件：{exc.filename or exc}", file=sys.stderr)
        print("       请检查路径是否正确；CSV 模板见 docs/sam/。", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[已取消]", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
