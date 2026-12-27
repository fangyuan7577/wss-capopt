"""Streamlit 交互看板入口.

用法：
    streamlit run src/wss_capopt/viz/dashboard.py
或在项目根：
    .venv\\Scripts\\streamlit run src\\wss_capopt\\viz\\dashboard.py

功能：左侧调参（风电/光伏/储能容量、电价、折现率），右侧展示
    * 核心指标卡片（NPV / IRR / LCOE / 弃电率 / 自给率）
    * 逐时能量流
    * 策略对比（规则 / MPC / 两阶段随机）
    * 容量扫描热力图
    * 不确定性分析（蒙特卡洛 NPV 分布 + 灵敏度龙卷风）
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

from wss_capopt.config import EconomicParams, RunConfig, TurbineSpec  # noqa: E402
from wss_capopt.optimization.capacity_scan import capacity_scan  # noqa: E402
from wss_capopt.pipeline import run_scenario  # noqa: E402
from wss_capopt.viz import charts  # noqa: E402


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="风光储容量规划与运行优化", layout="wide")
    st.title("风光储综合能源容量规划与运行优化")
    st.caption("容量规划 · 运行调度 · 经济评估（演示数据）")

    # 缓存仿真：滑块微调时若关键参数未变则不重算（纯性能优化，不改结果）
    @st.cache_data(show_spinner=False)
    def _run(wind_mw, pv_mw, battery_mwh, battery_power, mean_wind, annual_load,
             discount, price_export, finance_tuple, enable_wake, n_turbines, wake_spacing):
        econ = EconomicParams(discount_rate=discount, price_export=price_export)
        finance_cfg = None
        if finance_tuple is not None:
            # 启用融资：把债务比例/利率/期限与税率打包成配置
            from wss_capopt.economics.finance import TaxParams

            debt_ratio, loan_rate, loan_years = finance_tuple
            finance_cfg = {
                "debt_ratio": debt_ratio, "loan_rate": loan_rate, "loan_years": loan_years,
                "tax": TaxParams(income_tax_rate=0.25, depreciation_years=20),
            }
        # 尾流开关（默认关闭：保持既有数值；开启后整场按单排机位叠加尾流亏损）
        turbine = TurbineSpec(
            enable_wake=bool(enable_wake), n_turbines=int(n_turbines), wake_spacing_d=float(wake_spacing),
        )
        cfg = RunConfig(economics=econ, finance=finance_cfg, turbine=turbine)
        return run_scenario(
            wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh,
            battery_power_mw=battery_power, config=cfg,
            mean_wind_speed=mean_wind, annual_load_mwh=annual_load,
        )

    with st.sidebar:
        # ---- 左侧调参区 ----
        st.header("容量方案")
        wind_mw = st.slider("风电容量 (MW)", 0.0, 300.0, 100.0, 5.0)
        pv_mw = st.slider("光伏容量 (MW)", 0.0, 300.0, 80.0, 5.0)
        battery_mwh = st.slider("储能容量 (MWh)", 0.0, 400.0, 100.0, 10.0)
        battery_power = st.slider("储能功率 (MW)", 0.0, 200.0, 50.0, 5.0)
        st.header("资源 / 负荷")
        mean_wind = st.slider("年均风速 (m/s)", 3.0, 12.0, 7.5, 0.1)
        annual_load = st.number_input("年用电量 (MWh)", value=50_000.0, step=1000.0)
        st.header("风电尾流（可选）")
        enable_wake = st.checkbox("启用风场尾流（单排机位）", value=False)
        n_turbines = st.slider("机位数", 1, 20, 5, 1, disabled=not enable_wake)
        wake_spacing = st.slider("机位间距 (D)", 3.0, 12.0, 5.0, 0.5, disabled=not enable_wake)
        st.header("经济参数")
        discount = st.slider("折现率", 0.0, 0.15, 0.07, 0.005)
        price_export = st.number_input("上网电价 (元/kWh)", value=0.35, step=0.01)
        st.header("融资（可选）")
        enable_finance = st.checkbox("启用债务杠杆 + 所得税", value=False)
        debt_ratio = st.slider("债务占比", 0.0, 0.9, 0.7, 0.05, disabled=not enable_finance)
        loan_rate = st.slider("贷款利率", 0.0, 0.12, 0.045, 0.005, disabled=not enable_finance)
        loan_years = st.slider("贷款年限", 5, 25, 15, 1, disabled=not enable_finance)

    finance_tuple = (debt_ratio, loan_rate, loan_years) if enable_finance else None
    econ = EconomicParams(discount_rate=discount, price_export=price_export)
    with st.spinner("仿真中…"):
        # 触发一次完整场景仿真（结果带缓存）
        result = _run(
            wind_mw, pv_mw, battery_mwh, battery_power, mean_wind, annual_load,
            discount, price_export, finance_tuple, enable_wake, n_turbines, wake_spacing,
        )

    s = result.summary()
    # ---- 核心指标卡片 ----
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("NPV", f"{s['npv']/1e4:,.0f} 万元")
    c2.metric("IRR", f"{s['irr']*100:.2f} %" if np.isfinite(s["irr"]) else "—")
    c3.metric("LCOE", f"{s['lcoe']:.3f} 元/kWh")
    c4.metric("弃电率", f"{s['curtailment_rate']*100:.2f} %")
    c5.metric("自给率", f"{s['self_sufficiency']*100:.2f} %")

    if enable_finance and "equity_irr" in s:
        # 启用融资时额外展示股东口径指标
        st.subheader("融资口径（股东视角）")
        f1, f2, f3, f4 = st.columns(4)
        f1.metric("股东投入", f"{s['equity_investment']/1e4:,.0f} 万元")
        f2.metric("贷款额", f"{s['debt']/1e4:,.0f} 万元")
        f3.metric("股东 NPV", f"{s['equity_npv']/1e4:,.0f} 万元")
        f4.metric(
            "股东 IRR",
            f"{s['equity_irr']*100:.2f} %" if np.isfinite(s["equity_irr"]) else "—",
        )
        st.caption("注：股东口径含债务本息与所得税；税前、全自有资金口径见上方卡片。")

    st.plotly_chart(charts.dispatch_profile(result.dispatch), width='stretch')

    # ---- 策略对比 ----
    st.subheader("运行策略对比")
    st.caption(
        "MPC / 两阶段随机是逐窗口求解，在全年 8760h 上很慢。这里默认只对比**前 N 小时**"
        "（代表性窗口，结果按该窗口口径对比，不是全年值）；要看全年请用命令行 `wss-capopt compare`。"
    )
    cmp_hours = st.select_slider(
        "对比窗口时长（小时）", options=[168, 336, 720, 1440, 8760], value=720,
    )
    if st.button("对比 规则 / MPC / 两阶段随机"):
        # 取前 cmp_hours 小时作为对比窗口（全年逐时优化过慢）
        from wss_capopt.strategies import (
            MPCStrategy,
            RuleStrategy,
            TwoStageStochasticStrategy,
            compare_strategies,
        )
        from wss_capopt.uncertainty import build_scenario_set

        with st.spinner(f"策略对比计算中（{cmp_hours}h 窗口）…"):
            n = min(cmp_hours, len(result.dispatch.load_mw))   # 窗口长度不越界
            w = result.dispatch.wind_mw[:n]
            p = result.dispatch.pv_mw[:n]
            ld = result.dispatch.load_mw[:n]
            # 先按场景生成 + 缩减构造随机场景集（供两阶段随机策略）
            ss = build_scenario_set(w, p, ld, n_scenarios=40, n_reduced=5, seed=7)
            strategies = [
                RuleStrategy(price_import=econ.price_import, price_export=econ.price_export),
                MPCStrategy(price_import=econ.price_import, price_export=econ.price_export),
                TwoStageStochasticStrategy(
                    ss.scenarios,
                    price_import=econ.price_import,
                    price_export=econ.price_export,
                    recourse=MPCStrategy(price_import=econ.price_import, price_export=econ.price_export),
                ),
            ]
            cmp = compare_strategies(
                wind_mw=w, pv_mw=p, load_mw=ld,
                battery_capacity_mwh=battery_mwh, battery_power_mw=battery_power,
                price_import=econ.price_import, price_export=econ.price_export,
                strategies=strategies,
            )
        st.dataframe(
            [
                {
                    "策略": c.name,
                    "净收入(元)": round(c.annual_revenue, 0),
                    "购电(MWh)": round(c.annual_import_mwh, 2),
                    "上网(MWh)": round(c.annual_export_mwh, 2),
                    "弃电(MWh)": round(c.annual_curtail_mwh, 2),
                    "自给率": round(c.self_sufficiency, 4),
                }
                for c in cmp
            ],
            width='stretch',
        )

    # ---- 容量扫描 ----
    scan_fine = st.checkbox("细网格（更慢：7×7 而非 5×5）", value=False, key="scan_fine")
    if st.button("运行容量扫描（风电×光伏）"):
        # 网格规模：细网格 7×7，否则 5×5
        wind_grid = [0, 50, 100, 150, 200, 250, 300] if scan_fine else [0, 50, 100, 150, 200]
        pv_grid = [0, 40, 80, 120, 160, 200, 240] if scan_fine else [0, 40, 80, 120, 160]
        n_total = len(wind_grid) * len(pv_grid)
        prog = st.progress(0.0, text=f"扫描中…（{len(wind_grid)}×{len(pv_grid)} 网格）")

        def _scan_cb(done, total, _pt):
            # 扫描进度回调：更新进度条
            prog.progress(min(done / total, 1.0), text=f"扫描中… {done}/{total}")

        # 用当前算例的"单位容量曲线"在网格上扫描
        scan = capacity_scan(
            wind_grid=wind_grid,
            pv_grid=pv_grid,
            battery_grid=[battery_mwh],
            wind_unit_mw_series=result.dispatch.wind_mw / max(wind_mw, 1e-9),
            pv_unit_mw_series=result.dispatch.pv_mw / max(pv_mw, 1e-9),
            load_mw=result.dispatch.load_mw,
            econ=econ,
            progress_callback=_scan_cb,
        )
        prog.progress(1.0, text=f"扫描完成（{n_total} 个方案）")
        xs, ys, m = scan.to_matrix("wind_mw", "pv_mw", "npv")
        st.plotly_chart(charts.capacity_heatmap(xs, ys, m), width='stretch')
        best = scan.best_by("npv")
        st.success(
            f"最优（NPV 最高）：风电 {best.wind_mw:.0f} MW · 光伏 {best.pv_mw:.0f} MW · "
            f"储能 {best.battery_mwh:.0f} MWh → NPV {best.npv/1e4:,.0f} 万元，"
            f"LCOE {best.lcoe:.3f} 元/kWh"
        )

    # ---- 不确定性分析（蒙特卡洛 + 灵敏度）----
    st.subheader("不确定性分析（蒙特卡洛 + 灵敏度）")
    st.caption(
        "对**当前容量方案**做蒙特卡洛：风/光/荷/电价按正态乘子扰动，逐样本用与主流程相同的"
        "调度/现金流重算 NPV/IRR，给出 P10/P50/P90 与 NPV>0 概率；并做单因素灵敏度龙卷风。"
        "资源/负荷基于合成数据（演示口径）；样本数越大越平滑、越慢。"
    )
    mc_cols = st.columns(4)
    mc_samples = mc_cols[0].number_input("样本数", min_value=20, max_value=1000, value=200, step=20, key="mc_n")
    mc_price_cv = mc_cols[1].slider("电价 CV", 0.0, 0.30, 0.10, 0.01, key="mc_price_cv")
    mc_wind_cv = mc_cols[2].slider("风速 CV", 0.0, 0.30, 0.08, 0.01, key="mc_wind_cv")
    mc_load_cv = mc_cols[3].slider("负荷 CV", 0.0, 0.30, 0.05, 0.01, key="mc_load_cv")
    if st.button("运行不确定性分析"):
        from wss_capopt.uncertainty.mc_driver import analyze_capacity_case

        with st.spinner(f"蒙特卡洛计算中（{mc_samples} 样本）…"):
            # 对当前容量方案做 MC + 灵敏度
            ua = analyze_capacity_case(
                wind_mw=wind_mw, pv_mw=pv_mw, battery_mwh=battery_mwh, battery_power_mw=battery_power,
                config=RunConfig(economics=econ), mean_wind_speed=mean_wind,
                annual_load_mwh=annual_load, n_samples=int(mc_samples),
                wind_cv=float(mc_wind_cv), load_cv=float(mc_load_cv), price_cv=float(mc_price_cv),
            )
        st.session_state["_mc_result"] = ua

    ua = st.session_state.get("_mc_result")
    if ua is not None:
        # 展示分位数卡片与两张图
        mc = ua.monte_carlo
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("NPV P50", f"{mc['npv']['p50']/1e4:,.0f} 万元")
        m2.metric("NPV P10", f"{mc['npv']['p10']/1e4:,.0f} 万元")
        m3.metric("NPV P90", f"{mc['npv']['p90']/1e4:,.0f} 万元")
        m4.metric("NPV>0 概率", f"{mc['probability_positive_npv']*100:.1f} %")
        st.caption(
            f"基准 NPV {ua.case['base_npv']/1e4:,.0f} 万元；"
            f"IRR P10/P50/P90 {mc['irr']['p10']*100:.2f}% / {mc['irr']['p50']*100:.2f}% / "
            f"{mc['irr']['p90']*100:.2f}%；样本 {mc['n_samples']}、seed {mc['seed']}。"
        )
        dist_col, tornado_col = st.columns(2)
        with dist_col:
            st.plotly_chart(charts.npv_distribution(ua.npv_samples), width='stretch')
        with tornado_col:
            if ua.tornado:
                st.plotly_chart(charts.tornado_chart(ua.tornado), width='stretch')
            else:
                st.info("灵敏度项不足（装配容量/电价均为 0 时无法扰动）。")

    # ---- SAM 对标（用户上传自己的 SAM 数据）----
    st.divider()
    st.subheader("SAM 对标（上传你自己的 SAM 数据）")
    st.caption(
        "说明：平台会按你提供的**系统参数**自行跑一遍「固定容量 + 规则策略」，再与你导入的 SAM 结果逐指标对比。"
        "若想让两边**完全同源**（消除气象/负荷数据差异），可再上传与 SAM 同一套的气象/负荷 CSV。"
        "只做固定容量单场景对比，不对 MPC/随机优化对标。"
    )
    sam_in_file = st.file_uploader(
        "① SAM 输入参数 CSV（模板见 docs/sam/inputs_template.csv，含 side=SAM 行）",
        type=["csv"], key="sam_in",
    )
    sam_out_file = st.file_uploader(
        "② SAM 输出结果 CSV（模板见 docs/sam/outputs_template.csv，含 side=SAM 行）",
        type=["csv"], key="sam_out",
    )
    with st.expander("③ 可选：与 SAM 同源的气象 / 负荷 CSV（消除数据源差异，推荐）"):
        st.caption(
            "气象 CSV 列：时间 + `ghi`(W/m²) + `temp`(℃) + `wind...100`(m/s)；"
            "负荷 CSV 列：时间 + `load`(MW)。列名按关键字自动识别，单位可写进列名（如 `wind_kmh`）。"
        )
        weather_file = st.file_uploader("气象 CSV（可选）", type=["csv"], key="sam_weather")
        load_file = st.file_uploader("负荷 CSV（可选）", type=["csv"], key="sam_load")

    if sam_in_file is not None and sam_out_file is not None:
        if st.button("运行 SAM 对标"):
            import tempfile

            # 把上传文件落盘到临时目录，交给 sam_compare 处理
            from wss_capopt.validation.sam_compare import (
                compare_with_ours,
                compare_with_ours_same_source,
            )

            try:
                with tempfile.TemporaryDirectory() as _tmp:
                    td = Path(_tmp)  # 不要覆盖 _tmp 本身，否则退出时目录不会被清理
                    p_in = td / "inputs.csv"
                    p_out = td / "outputs.csv"
                    p_in.write_bytes(sam_in_file.getvalue())
                    p_out.write_bytes(sam_out_file.getvalue())
                    p_w = p_l = None
                    # 若上传了同源气象/负荷，一并落盘
                    if weather_file is not None:
                        p_w = td / "weather.csv"
                        p_w.write_bytes(weather_file.getvalue())
                    if load_file is not None:
                        p_l = td / "load.csv"
                        p_l.write_bytes(load_file.getvalue())
                    if p_w is not None or p_l is not None:
                        res, notes = compare_with_ours_same_source(
                            p_in, p_out, weather_csv=p_w, load_csv=p_l
                        )
                    else:
                        res, notes = compare_with_ours(p_in, p_out), []
                if notes:
                    st.info("数据来源：" + "；".join(notes))
                st.markdown(res.to_markdown())
                st.download_button(
                    "下载对标报告 (Markdown)",
                    data=res.to_markdown() + "\n",
                    file_name=f"sam_report_{res.case_name}.md",
                    mime="text/markdown",
                )
                st.caption(
                    f"结论：{'✅ 无 fail 项' if res.all_ok else '❌ 存在超阈值项，见上表'}；"
                    f"共比较 {len(res.rows)} 项指标。"
                )
            except (ValueError, FileNotFoundError) as exc:
                st.error(f"对标失败：{exc}")


if __name__ == "__main__":
    main()
