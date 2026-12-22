"""示例 1：真实气象资源评估与风光出力.

演示内容
--------
1. 用 Open-Meteo 拉取某地一整年真实气象（本地缓存，离线可复现）
2. 用 pvlib / 本项目模型算出风光单位出力和容量因子
3. 输出逐月发电量、典型日出力曲线

运行：
    .venv\\Scripts\\python.exe examples\\01_real_resource.py

产物（写入 examples/output/）：
    resource_monthly.png    逐月发电量 + 容量因子
    resource_profile.png    典型日出力曲线
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))   # 允许直接以脚本方式导入 wss_capopt

from wss_capopt.config import PVSpec, TurbineSpec  # noqa: E402
from wss_capopt.data_sources.openmeteo import (  # noqa: E402
    fetch_weather,
    pv_output_from_weather,
    wind_output_from_weather,
)

OUT = ROOT / "examples" / "output"
OUT.mkdir(parents=True, exist_ok=True)

LAT, LON = 39.9, 116.4      # 北京
YEAR = 2024
WIND_MW, PV_MW = 100.0, 100.0


def main() -> int:
    print(f"拉取 {LAT},{LON} {YEAR} 年逐时气象（首次联网，之后走缓存）...")
    # 抓取整年真实气象（带本地缓存）
    ws = fetch_weather(LAT, LON, f"{YEAR}-01-01", f"{YEAR}-12-31")
    n = len(ws)
    print(f"  获得 {n} 小时数据，海拔 {ws.elevation_m:.0f} m")

    # 由真实气象算风电、光伏逐时出力
    wind = wind_output_from_weather(ws, WIND_MW, TurbineSpec())
    pv = pv_output_from_weather(ws, PV_MW, PVSpec())

    # 容量因子 = 年发电量 / (装机 × 全年小时数)
    wind_cf = float(wind.sum() / WIND_MW / n)
    pv_cf = float(pv.sum() / PV_MW / n)
    print(f"  风电 容量因子 {wind_cf:.3f}，年发电 {wind.sum():,.0f} MWh")
    print(f"  光伏 容量因子 {pv_cf:.3f}，年发电 {pv.sum():,.0f} MWh")

    # 逐月发电量
    n_days = n // 24
    month_of_day = np.repeat(np.arange(12), 0)  # 占位，下面按天数重算
    days_per_month = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]  # 2024 闰年
    wind_monthly, pv_monthly, days_acc = [], [], 0
    for dm in days_per_month:
        # 按月累加逐时发电量
        s, e = days_acc * 24, (days_acc + dm) * 24
        wind_monthly.append(wind[s:e].sum())
        pv_monthly.append(pv[s:e].sum())
        days_acc += dm
    wind_monthly = np.array(wind_monthly)
    pv_monthly = np.array(pv_monthly)
    _ = (n_days, month_of_day)

    print("\n逐月发电量 (MWh):")
    for m in range(12):
        print(f"  {m + 1:2d}月  风电 {wind_monthly[m]:8,.0f}   光伏 {pv_monthly[m]:8,.0f}")

    # ---- 绘图 ----
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        # 指定中文字体，避免图中中文变方块
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False

        months = np.arange(1, 13)
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.bar(months - 0.2, wind_monthly / 1e3, width=0.4, label="风电")
        ax.bar(months + 0.2, pv_monthly / 1e3, width=0.4, label="光伏")
        ax.set_xlabel("月份")
        ax.set_ylabel("发电量 (GWh)")
        ax.set_title(f"逐月发电量（{WIND_MW:.0f} MW 风 + {PV_MW:.0f} MW 光，{YEAR}，北京）")
        ax.set_xticks(months)
        ax.legend()
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(OUT / "resource_monthly.png", dpi=130)
        plt.close(fig)

        # 典型日（选 7 月 15 日）
        day = 196  # 7/15 是当年第 197 天，0-based 196
        s, e = day * 24, (day + 1) * 24
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.plot(np.arange(24), wind[s:e], label="风电", marker="o", ms=3)
        ax.plot(np.arange(24), pv[s:e], label="光伏", marker="s", ms=3)
        ax.set_xlabel("小时")
        ax.set_ylabel("出力 (MW)")
        ax.set_title(f"典型日出力曲线（7月15日，北京，{YEAR}）")
        ax.set_xticks(range(0, 24, 2))
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(OUT / "resource_profile.png", dpi=130)
        plt.close(fig)
        print(f"\n图已保存到 {OUT}")
    except ImportError:
        print("未安装 matplotlib，跳过绘图")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
