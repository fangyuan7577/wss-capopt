"""命令行入口：``wss-capopt``.

用法示例：
    python -m wss_capopt.cli scan --wind 0,50,100 --pv 0,40,80 --battery 0,100
    python -m wss_capopt.cli run --wind 100 --pv 80 --battery 100 --power 50
"""
from __future__ import annotations

import argparse
import json

from .config import EconomicParams, RunConfig
from .optimization.capacity_scan import capacity_scan
from .pipeline import run_scenario


def _float_list(s: str) -> list[float]:
    return [float(x) for x in s.split(",") if x.strip() != ""]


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
    print(json.dumps(result.summary(), ensure_ascii=False, indent=2))
    return 0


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

    rows = compare_strategies(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=args.battery, battery_power_mw=args.power,
        price_import=args.price_import, price_export=args.price_export,
        export_limit_mw=args.export_limit, import_limit_mw=args.import_limit,
        strategies=strategies,
    )
    print(json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=2))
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
    except (ValueError, FileNotFoundError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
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
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
