"""看板冒烟测试（Streamlit AppTest）。

只做冒烟：首页能渲染、关键指标卡片在、点「运行不确定性分析」不抛异常且出现分位数卡片。
不校验具体数值（数值由 pipeline/uncertainty 的测试守护）。
"""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

DASH = str(Path(__file__).resolve().parents[1] / "src" / "wss_capopt" / "viz" / "dashboard.py")


def _run():
    at = AppTest.from_file(DASH, default_timeout=180)
    at.run()
    return at


def test_dashboard_initial_render():
    at = _run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    # 首页核心指标卡片
    assert "NPV" in labels and "LCOE" in labels and "自给率" in labels


def test_dashboard_uncertainty_button():
    at = _run()
    # 减小样本数加速冒烟（仍满足 number_input 的 min_value=20）
    at.number_input(key="mc_n").set_value(24)
    clicked = False
    for b in at.button:
        if "不确定性" in b.label:
            b.click()
            clicked = True
            break
    assert clicked, "未找到『运行不确定性分析』按钮"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    assert any("P50" in x for x in labels), labels
    assert any("NPV>0" in x for x in labels), labels
