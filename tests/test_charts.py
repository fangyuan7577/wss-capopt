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
