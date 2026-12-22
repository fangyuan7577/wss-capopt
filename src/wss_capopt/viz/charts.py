"""Plotly 图表（与看板解耦，可单独在 notebook / 测试中使用）."""
from __future__ import annotations

import numpy as np


def _go():
    # 惰性导入 plotly，避免未装 viz 依赖时导入本模块就报错
    import plotly.graph_objects as go

    return go


def capacity_heatmap(xs, ys, matrix, *, x_label="风电 (MW)", y_label="光伏 (MW)", title="容量扫描 NPV 热力图"):
    """容量扫描热力图：给定 x/y 网格与 NPV 矩阵。"""
    go = _go()
    fig = go.Figure(
        data=go.Heatmap(
            z=matrix,
            x=xs,
            y=ys,
            colorscale="Viridis",
            colorbar=dict(title="NPV (元)"),
        )
    )
    fig.update_layout(
        title=title, xaxis_title=x_label, yaxis_title=y_label, template="plotly_white"
    )
    return fig


def dispatch_profile(result, *, n_hours: int = 168, title="逐时能量流（前若干小时）"):
    """逐时能量流堆叠图：风电 / 光伏 / 储能放电 / 购电 vs 负荷。"""
    go = _go()
    n = min(n_hours, len(result.hours))   # 只画前 n 小时，避免图太密
    t = result.hours[:n]
    fig = go.Figure()
    # 供给侧堆叠：风电 + 光伏 + 储能放电 + 购电
    fig.add_trace(go.Scatter(x=t, y=result.wind_mw[:n], name="风电", stackgroup="gen"))
    fig.add_trace(go.Scatter(x=t, y=result.pv_mw[:n], name="光伏", stackgroup="gen"))
    fig.add_trace(
        go.Scatter(x=t, y=result.battery_discharge_mw[:n], name="储能放电", stackgroup="gen")
    )
    fig.add_trace(go.Scatter(x=t, y=result.grid_import_mwh[:n], name="购电", stackgroup="gen"))
    # 负荷用粗黑线单独画出，便于与供给对比
    fig.add_trace(go.Scatter(x=t, y=result.load_mw[:n], name="负荷", line=dict(width=3, color="black")))
    fig.update_layout(
        title=title, xaxis_title="小时", yaxis_title="功率 (MW)", template="plotly_white"
    )
    return fig


def revenue_waterfall(cashflow, title="收益瀑布图"):
    """收益瀑布：初始投资 → 累计运营净收益 → NPV。"""
    go = _go()
    capex = cashflow.capex
    op_sum = float(np.sum(cashflow.yearly_revenue - cashflow.yearly_opex))   # 运营净收益累计
    fig = go.Figure(
        go.Waterfall(
            x=["初始投资", "运营净收益(累计)", "NPV"],
            measure=["relative", "relative", "total"],
            y=[-capex, op_sum, 0],
            text=[f"{ -capex/1e4:.0f}万", f"{op_sum/1e4:.0f}万", f"{cashflow.npv/1e4:.0f}万"],
        )
    )
    fig.update_layout(title=title, yaxis_title="金额 (元)", template="plotly_white")
    return fig


def curtailment_profile(result, *, n_hours: int = 168, title="弃电统计"):
    """弃电逐时曲线。"""
    go = _go()
    n = min(n_hours, len(result.hours))
    fig = go.Figure()
    fig.add_trace(go.Bar(x=result.hours[:n], y=result.curtail_mwh[:n], name="弃电"))
    fig.update_layout(title=title, xaxis_title="小时", yaxis_title="弃电 (MWh)", template="plotly_white")
    return fig


def tornado_chart(entries, title="敏感性龙卷风图"):
    """龙卷风图：各参数对 NPV 的影响区间（以基准 NPV 为中心左右展开）。

    ``entries`` 可传 ``uncertainty.TornadoEntry`` 列表，也可传
    ``mc_driver.analyze_capacity_case()`` 返回的 dict 列表（含 parameter/npv_low/npv_high）。
    基准 NPV 取各条目 ``npv_low``/``npv_high`` 的中点（比"用参数值当基准"更稳健）。
    """
    go = _go()

    def _get(e, name, default=None):
        # 同时兼容 dict 与 dataclass/TornadoEntry 两种输入
        return e.get(name, default) if isinstance(e, dict) else getattr(e, name, default)

    names = [_get(e, "parameter") for e in entries]
    lows = [_get(e, "npv_low") for e in entries]
    highs = [_get(e, "npv_high") for e in entries]
    # 基准 NPV 取各条目上下限中点的平均
    base = float(np.mean([(lo + hi) / 2 for lo, hi in zip(lows, highs)])) if entries else 0.0
    fig = go.Figure()
    fig.add_trace(go.Bar(y=names, x=[lo - base for lo in lows], orientation="h", name="低值"))
    fig.add_trace(go.Bar(y=names, x=[h - base for h in highs], orientation="h", name="高值"))
    fig.update_layout(barmode="overlay", title=title, xaxis_title="NPV 变化 (元)", template="plotly_white")
    return fig


def npv_distribution(samples, *, title="NPV 分布（蒙特卡洛）", bins: int = 40):
    """蒙特卡洛 NPV 样本的直方图。"""
    go = _go()
    # 用直方图展示 NPV 样本分布
    fig = go.Figure(data=[go.Histogram(x=np.asarray(samples, dtype=float), nbinsx=bins, name="NPV")])
    fig.update_layout(
        title=title, xaxis_title="NPV (元)", yaxis_title="样本数", template="plotly_white"
    )
    return fig
