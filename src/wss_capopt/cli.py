"""命令行入口：``wss-capopt``.

用法示例：
    python -m wss_capopt.cli scan --wind 0,50,100 --pv 0,40,80 --battery 0,100
    python -m wss_capopt.cli run --wind 100 --pv 80 --battery 100 --power 50
"""
from __future__ import annotations

import argparse
import json

import numpy as np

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
    )
    best = scan.best_by("npv")
    print(json.dumps(best.__dict__, ensure_ascii=False, indent=2))
    return 0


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
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("scan", help="容量扫描并给出最优方案")
    s.add_argument("--wind", type=str, default="0,50,100,150")
    s.add_argument("--pv", type=str, default="0,40,80,120")
    s.add_argument("--battery", type=str, default="0,100,200")
    s.add_argument("--mean-wind", type=float, default=7.5)
    s.add_argument("--load", type=float, default=50_000.0)
    s.set_defaults(func=cmd_scan)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
