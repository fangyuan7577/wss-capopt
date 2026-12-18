"""pytest fixtures 与公共工具."""

import sys
from pathlib import Path

import numpy as np
import pytest

# 让测试无需安装即可 import wss_capopt
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture
def rng():
    return np.random.default_rng(42)


@pytest.fixture
def simple_hourly():
    """返回 24h 的典型风光荷曲线（简单构造，便于断言）。"""
    n = 24
    hours = np.arange(n)
    wind = np.full(n, 2.0)
    pv = np.where((hours >= 8) & (hours < 16), 1.0, 0.0)
    load = np.full(n, 2.5)
    return wind, pv, load
