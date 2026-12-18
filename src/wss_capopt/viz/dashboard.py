"""Streamlit 交互看板入口.

用法：
    streamlit run src/wss_capopt/viz/dashboard.py
或在项目根：
    .venv\\Scripts\\streamlit run src\\wss_capopt\\viz\\dashboard.py

功能：左侧调参（风电/光伏/储能容量、电价、折现率），右侧展示
    * 核心指标卡片（NPV / IRR / LCOE / 弃电率 / 自给率）
    * 逐时能量流
    * 容量扫描热力图
    * 收益瀑布 / 弃电统计
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

# 允许以脚本方式直接运行（把 src 加入 sys.path）
_SRC = Path(__file__).resolve().parents[2]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from wss_capopt.config import RunConfig, EconomicParams  # noqa: E402
from wss_capopt.pipeline import run_scenario  # noqa: E402
from wss_capopt.optimization.capacity_scan import capacity_scan  # noqa: E402
from wss_capopt.viz import charts  # noqa: E402


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="风光储容量规划与运行优化平台", layout="wide")
    st.title("⚡ 风光储综合能源容量规划与运行优化平台")
    st.caption("规划 · 调度 · 经济 · 风险 —— 迷你工业级工具（演示数据）")

    with st.sidebar:
        st.header("容量方案")
        wind_mw = st.slider("风电容量 (MW)", 0.0, 300.0, 100.0, 5.0)
        pv_mw = st.slider("光伏容量 (MW)", 0.0, 300.0, 80.0, 5.0)
        battery_mwh = st.slider("储能容量 (MWh)", 0.0, 400.0, 100.0, 10.0)
        battery_power = st.slider("储能功率 (MW)", 0.0, 200.0, 50.0, 5.0)
        st.header("资源 / 负荷")
        mean_wind = st.slider("年均风速 (m/s)", 3.0, 12.0, 7.5, 0.1)
        annual_load = st.number_input("年用电量 (MWh)", value=50_000.0, step=1000.0)
        st.header("经济参数")
        discount = st.slider("折现率", 0.0, 0.15, 0.07, 0.005)
        price_export = st.number_input("上网电价 (元/kWh)", value=0.35, step=0.01)

    econ = EconomicParams(discount_rate=discount, price_export=price_export)
    cfg = RunConfig(economics=econ)

    with st.spinner("仿真中…"):
        result = run_scenario(
            wind_mw=wind_mw,
            pv_mw=pv_mw,
            battery_mwh=battery_mwh,
            battery_power_mw=battery_power,
            config=cfg,
            mean_wind_speed=mean_wind,
            annual_load_mwh=annual_load,
        )

    s = result.summary()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("NPV", f"{s['npv']/1e4:,.0f} 万元")
    c2.metric("IRR", f"{s['irr']*100:.2f} %")
    c3.metric("LCOE", f"{s['lcoe']:.3f} 元/kWh")
    c4.metric("弃电率", f"{s['curtailment_rate']*100:.2f} %")
    c5.metric("自给率", f"{s['self_sufficiency']*100:.2f} %")

    st.plotly_chart(charts.dispatch_profile(result.dispatch), use_container_width=True)

    if st.button("运行容量扫描（风电×光伏）"):
        with st.spinner("扫描中…（约数十秒）"):
            scan = capacity_scan(
                wind_grid=[0, 50, 100, 150, 200],
                pv_grid=[0, 40, 80, 120, 160],
                battery_grid=[battery_mwh],
                wind_unit_mw_series=result.dispatch.wind_mw / max(wind_mw, 1e-9),
                pv_unit_mw_series=result.dispatch.pv_mw / max(pv_mw, 1e-9),
                load_mw=result.dispatch.load_mw,
                econ=econ,
            )
        xs, ys, m = scan.to_matrix("wind_mw", "pv_mw", "npv")
        st.plotly_chart(charts.capacity_heatmap(xs, ys, m), use_container_width=True)


if __name__ == "__main__":
    main()
