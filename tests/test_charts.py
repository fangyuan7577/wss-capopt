"""viz.charts 图表测试（纯 Plotly，不需要 streamlit 运行时）。"""
import numpy as np
import pytest

pytest.importorskip("plotly")

from wss_capopt.viz import charts  # noqa: E402


def test_capacity_heatmap_builds():
    fig = charts.capacity_heatmap([0, 100, 200], [0, 40, 80], np.arange(9).reshape(3, 3))
    assert len(fig.data) == 1
    assert fig.data[0].type == "heatmap"


def test_npv_distribution_builds():
    samples = np.random.default_rng(0).normal(1e6, 2e5, 500)
    fig = charts.npv_distribution(samples)
    assert len(fig.data) == 1
    assert fig.data[0].type == "histogram"


def test_tornado_chart_accepts_dict_entries():
    entries = [
        {"parameter": "电价", "npv_low": 1.0e6, "npv_high": 3.0e6},
        {"parameter": "装机", "npv_low": 1.5e6, "npv_high": 2.5e6},
    ]
    fig = charts.tornado_chart(entries)
    assert len(fig.data) == 2
    # 以中点为基准，低值应全为负、高值应全为正
    assert all(v < 0 for v in fig.data[0].x)
    assert all(v > 0 for v in fig.data[1].x)


def test_tornado_chart_accepts_entry_objects():
    from wss_capopt.uncertainty import TornadoEntry

    entries = [TornadoEntry("p", 1.0, 2.0, 1.5, 1.0e6, 3.0e6)]
    fig = charts.tornado_chart(entries)
    assert len(fig.data) == 2


def _make_cashflow():
    from wss_capopt.economics.metrics import CashFlowResult

    return CashFlowResult(
        yearly_revenue=np.array([3e6, 3e6, 3e6]),
        yearly_opex=np.array([1e6, 1e6, 1e6]),
        yearly_net=np.array([2e6, 2e6, 2e6]),
        capex=5e6,
        discount_rate=0.07,
        npv=1.2e6,
        irr=0.1,
        payback_years=2.5,
        discounted_payback=3.0,
        lcoe=0.3,
    )


def test_revenue_waterfall_builds():
    """收益瀑布图：初始投资 → 累计运营净收益 → NPV 三步。"""
    fig = charts.revenue_waterfall(_make_cashflow())
    assert len(fig.data) == 1
    assert fig.data[0].type == "waterfall"
    assert list(fig.data[0].measure) == ["relative", "relative", "total"]
    # 初始投资为负、运营净收益累计为 3×(3e6-1e6)=6e6
    assert fig.data[0].y[0] == -5e6
    assert fig.data[0].y[1] == 6e6


def _make_dispatch(hours=10):
    from types import SimpleNamespace

    h = np.arange(hours)
    return SimpleNamespace(
        hours=h,
        curtail_mwh=np.arange(hours, dtype=float),
    )


def test_curtailment_profile_builds_with_limit():
    fig = charts.curtailment_profile(_make_dispatch(10), n_hours=4)
    assert len(fig.data) == 1
    assert fig.data[0].type == "bar"
    assert len(fig.data[0].y) == 4          # 截断到 n_hours
    assert fig.data[0].name == "弃电"


def test_curtailment_profile_handles_short_series():
    # n_hours 超过序列长度时按实际长度，不越界
    fig = charts.curtailment_profile(_make_dispatch(5), n_hours=168)
    assert len(fig.data[0].y) == 5
