"""示例 3：运行策略对比（规则 / MPC / 两阶段随机）.

演示内容
--------
在同一组风光储容量下，比较三种运行策略的收益与运行指标：
    * **规则策略**：自发自用，储能只吸收余电、只在缺额时放电（不看电价）
    * **MPC**：滚动窗口内用 LP 求解，知道未来电价，可谷充峰放
    * **两阶段随机**：考虑风光荷不确定性，场景缩减后按概率加权追索

为了凸显差异，本示例用**分时电价**（峰谷价差大）+ 中等容量，
让"会不会看未来电价"真正造成收益差别。

运行：
    .venv\\Scripts\\python.exe examples\\03_strategy_comparison.py

产物：
    strategy_compare.png   三策略逐时储能动作对比
    strategy_totals.png    三策略收益/购电/自给率柱状对比
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))   # 允许直接以脚本方式导入 wss_capopt

from wss_capopt.strategies import (  # noqa: E402
    MPCStrategy,
    RuleStrategy,
    TwoStageStochasticStrategy,
    compare_strategies,
)
from wss_capopt.uncertainty import build_scenario_set  # noqa: E402

OUT = ROOT / "examples" / "output"
OUT.mkdir(parents=True, exist_ok=True)


def build_case(days: int = 3):
    T = days * 24
    h = np.arange(T) % 24
    # 风电：夜间偏大；光伏：白天出
    wind = 5.0 + 2.0 * np.sin(2 * np.pi * h / 24 + np.pi)
    pv = np.where((h >= 8) & (h < 17), 6.0 * np.sin(np.pi * (h - 8) / 9), 0.0)
    load = 9.0 + 2.0 * np.sin(2 * np.pi * (h - 8) / 24)
    # 分时电价：谷 0-7 点 0.30，峰 18-21 点 1.10，其余 0.65
    price_import = np.where((h >= 18) & (h < 22), 1.10, np.where(h < 7, 0.30, 0.65))
    price_export = 0.25
    return wind, pv, load, price_import, price_export


def main() -> int:
    wind, pv, load, pi, pe = build_case(days=3)
    battery_mwh, battery_mw = 30.0, 15.0

    print("=== 运行策略对比 ===")
    print(f"算例：{len(load)} 小时，风电峰值 {wind.max():.1f} MW，光伏峰值 {pv.max():.1f} MW，"
          f"负荷 {load.min():.1f}~{load.max():.1f} MW，储能 {battery_mwh:.0f}MWh/{battery_mw:.0f}MW")
    print("电价：谷 0.30（0-7点）、平 0.65、峰 1.10（18-21点）元/kWh\n")

    # 先由原始时序生成场景集并缩减，供两阶段随机策略使用
    ss = build_scenario_set(wind, pv, load, n_scenarios=60, n_reduced=5, seed=7)
    strategies = [
        RuleStrategy(price_import=pi, price_export=pe),
        MPCStrategy(price_import=pi, price_export=pe),
        TwoStageStochasticStrategy(
            ss.scenarios, price_import=pi, price_export=pe,
            recourse=MPCStrategy(price_import=pi, price_export=pe),
        ),
    ]
    cmp = compare_strategies(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=battery_mwh, battery_power_mw=battery_mw,
        price_import=pi, price_export=pe, strategies=strategies,
    )

    print(f"{'策略':<24}{'净收入(元)':>14}{'购电(MWh)':>12}{'弃电(MWh)':>12}{'自给率':>10}")
    print("-" * 74)
    for c in cmp:
        print(f"{c.name:<24}{c.annual_revenue:>14,.0f}{c.annual_import_mwh:>12.2f}"
              f"{c.annual_curtail_mwh:>12.2f}{c.self_sufficiency:>10.3f}")

    rule_rev = cmp[0].annual_revenue
    print()
    for c in cmp[1:]:
        # 相对规则策略的收益增量（百分比）
        gain = c.annual_revenue - rule_rev
        print(f"  {c.name} 相对规则策略：{gain:+,.0f} 元（{(gain/abs(rule_rev)*100 if rule_rev else 0):+.1f}%）")

    _plot(cmp, wind, pv, load, pi, pe, battery_mwh, battery_mw)
    return 0


def _plot(cmp, wind, pv, load, pi, pe, battery_mwh, battery_mw) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        # 生成三种策略的逐时储能轨迹（重新跑一次以取到轨迹）
        ss = build_scenario_set(wind, pv, load, n_scenarios=60, n_reduced=5, seed=7)
        runs = {
            "规则": RuleStrategy(price_import=pi, price_export=pe),
            "MPC": MPCStrategy(price_import=pi, price_export=pe),
            "两阶段随机": TwoStageStochasticStrategy(
                ss.scenarios, price_import=pi, price_export=pe,
                recourse=MPCStrategy(price_import=pi, price_export=pe),
            ),
        }
        fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
        ax = axes[0]
        # 上子图：负荷与风光总出力
        ax.plot(np.arange(len(load)), load, "k", lw=2, label="负荷")
        ax.plot(np.arange(len(load)), wind + pv, color="tab:green", alpha=0.7, label="风光合计出力")
        ax.set_ylabel("功率 (MW)")
        ax.set_title("负荷与风光出力")
        ax.legend(loc="upper right")
        ax.grid(alpha=0.3)

        ax2 = axes[1]
        for name, strat in runs.items():
            # 逐策略跑一遍，取储能净放电轨迹
            r = strat.run(wind_mw=wind, pv_mw=pv, load_mw=load,
                          battery_capacity_mwh=battery_mwh, battery_power_mw=battery_mw)
            # 净放电 = 放电 - 充电（正=放，负=充）
            net = r.battery_discharge_mw - r.battery_charge_mw
            ax2.plot(np.arange(len(load)), net, label=name, lw=1.4)
        ax2.axhline(0, color="gray", lw=0.8)
        ax2.set_xlabel("小时")
        ax2.set_ylabel("储能净放电 (MW，正=放/负=充)")
        ax2.set_title("三策略储能动作对比（注意谷时充电、峰时放电的差异）")
        ax2.legend()
        ax2.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(OUT / "strategy_compare.png", dpi=130)
        plt.close(fig)

        # 汇总柱状
        fig, axes = plt.subplots(1, 3, figsize=(12, 4))
        names = [c.name for c in cmp]
        # 三张柱状图：净收入 / 购电量 / 自给率
        axes[0].bar(names, [c.annual_revenue / 1e4 for c in cmp])
        axes[0].set_title("净收入 (万元)")
        axes[1].bar(names, [c.annual_import_mwh for c in cmp])
        axes[1].set_title("购电量 (MWh)")
        axes[2].bar(names, [c.self_sufficiency for c in cmp])
        axes[2].set_title("自给率")
        for ax in axes:
            ax.grid(axis="y", alpha=0.3)
            ax.tick_params(axis="x", rotation=15)
        fig.tight_layout()
        fig.savefig(OUT / "strategy_totals.png", dpi=130)
        plt.close(fig)
        print(f"\n图已保存：{OUT / 'strategy_compare.png'}")
        print(f"          {OUT / 'strategy_totals.png'}")
    except ImportError:
        print("未安装 matplotlib，跳过绘图")


if __name__ == "__main__":
    raise SystemExit(main())
