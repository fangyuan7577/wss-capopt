"""示例 2：容量扫描与容量-运行联合优化 (MILP).

演示内容
--------
1. **容量扫描**：在"风电 × 光伏"网格上逐点评估，画 NPV 热力图
2. **联合优化 MILP**：把风光储档位作为 0-1 决策变量，求最优配置

两者对比：
    * 容量扫描 = 固定储能、网格穷举（每点跑规则调度）
    * 联合 MILP = 投资与运行同时优化（代表日 + CRF 年化），能给出"该不该建储能"

运行：
    .venv\\Scripts\\python.exe examples\\02_capacity_optimization.py

产物：
    scan_heatmap.png      容量扫描 NPV 热力图
    （MILP 结果打印到控制台）
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))   # 允许直接以脚本方式导入 wss_capopt

from wss_capopt.config import EconomicParams, RunConfig  # noqa: E402
from wss_capopt.optimization.capacity_scan import capacity_scan  # noqa: E402
from wss_capopt.optimization.joint_opt import (  # noqa: E402
    build_representative_days,
    solve_joint_capacity_milp,
)
from wss_capopt.pipeline import run_scenario  # noqa: E402

OUT = ROOT / "examples" / "output"
OUT.mkdir(parents=True, exist_ok=True)


def main() -> int:
    # 用合成数据生成 1 年单位出力与负荷（示例 1 展示了真实数据用法）
    cfg = RunConfig(n_hours=8760, seed=42)
    base = run_scenario(
        wind_mw=100.0, pv_mw=100.0, battery_mwh=0.0, battery_power_mw=0.0,
        config=cfg, annual_load_mwh=300_000.0,
    )
    wind_unit = base.dispatch.wind_mw / 100.0
    pv_unit = base.dispatch.pv_mw / 100.0
    load = base.dispatch.load_mw
    econ = EconomicParams(price_import=0.65, price_export=0.30)

    # ------------------------------------------------------------------ #
    # 1) 容量扫描
    # ------------------------------------------------------------------ #
    print("=== 1. 容量扫描（风电 × 光伏，储能固定 100MWh）===")
    # 候选网格：风电 × 光伏，储能固定 100 MWh
    wind_grid = [0, 50, 100, 150, 200, 250]
    pv_grid = [0, 50, 100, 150, 200]
    scan = capacity_scan(
        wind_grid=wind_grid, pv_grid=pv_grid, battery_grid=[100.0],
        wind_unit_mw_series=wind_unit, pv_unit_mw_series=pv_unit, load_mw=load,
        econ=econ, battery_power_ratio=0.5,
    )
    best = scan.best_by("npv")
    print(f"  最优方案：风电 {best.wind_mw:.0f} MW + 光伏 {best.pv_mw:.0f} MW")
    print(f"    NPV {best.npv/1e4:,.0f} 万元，LCOE {best.lcoe:.3f} 元/kWh，"
          f"弃电率 {best.curtailment_rate*100:.1f}%，自给率 {best.self_sufficiency*100:.1f}%")

    xs, ys, m = scan.to_matrix("wind_mw", "pv_mw", "npv")
    # 画 NPV 热力图
    _plot_heatmap(xs, ys, m)

    # ------------------------------------------------------------------ #
    # 2) 联合优化 MILP
    # ------------------------------------------------------------------ #
    print("\n=== 2. 容量-运行联合优化（MILP，真 0-1 投资决策）===")
    # 把全年压成 4 个代表日，降低 MILP 规模
    rep = build_representative_days(wind_unit, pv_unit, load, n_days=4, hours_per_day=24)
    try:
        opt = solve_joint_capacity_milp(
            wind_unit_by_day=rep["wind"], pv_unit_by_day=rep["pv"], load_by_day=rep["load"],
            day_weights=rep["weights"],
            wind_levels=[0, 50, 100, 150, 200, 250],
            pv_levels=[0, 50, 100, 150, 200],
            battery_levels=[0, 50, 100, 200, 300],
            econ=econ,
            export_limit_mw=120.0,
        )
        print(f"  求解状态：{opt.status}")
        print(f"  最优配置：风电 {opt.wind_mw:.0f} MW + 光伏 {opt.pv_mw:.0f} MW "
              f"+ 储能 {opt.battery_mwh:.0f} MWh / {opt.battery_power_mw:.0f} MW")
        print(f"  投资 {opt.capex/1e4:,.0f} 万元，年化投资 {opt.annualized_capex/1e4:,.0f} 万元")
        print(f"  年净收益 {opt.annual_net_benefit/1e4:,.0f} 万元，CRF {opt.crf:.4f}")
        print(f"  弃电率 {opt.curtailment_rate*100:.1f}%，自给率 {opt.self_sufficiency*100:.1f}%")
    except ImportError as e:
        print(f"  跳过（未安装求解器）：{e}")

    return 0


def _plot_heatmap(xs, ys, m) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        # 以万元为单位画热力图
        fig, ax = plt.subplots(figsize=(8, 5.5))
        im = ax.imshow(m / 1e4, origin="lower", aspect="auto", cmap="viridis")
        ax.set_xticks(range(len(xs)))
        ax.set_xticklabels([f"{x:.0f}" for x in xs])
        ax.set_yticks(range(len(ys)))
        ax.set_yticklabels([f"{y:.0f}" for y in ys])
        ax.set_xlabel("风电容量 (MW)")
        ax.set_ylabel("光伏容量 (MW)")
        ax.set_title("容量扫描：NPV（万元），储能 100 MWh")
        for i in range(len(ys)):
            for j in range(len(xs)):
                # 只在有效（非 NaN）单元格上标数值
                if np.isfinite(m[i, j]):
                    ax.text(j, i, f"{m[i, j]/1e4:,.0f}", ha="center", va="center",
                            color="white", fontsize=8)
        fig.colorbar(im, ax=ax, label="NPV (万元)")
        fig.tight_layout()
        fig.savefig(OUT / "scan_heatmap.png", dpi=130)
        plt.close(fig)
        print(f"  热力图已保存：{OUT / 'scan_heatmap.png'}")
    except ImportError:
        print("  未安装 matplotlib，跳过绘图")


if __name__ == "__main__":
    raise SystemExit(main())
