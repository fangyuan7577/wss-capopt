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


@pytest.fixture(scope="session", autouse=True)
def _ascii_tempdir_guard():
    """会话级兜底：Windows 中文用户名下把临时目录切到 ASCII 目录。

    防止 PyPSA/HiGHS 因临时目录含非 ASCII 字符而静默返回 Empty 模型（见
    validation/benchmark.py 的 ensure_ascii_tempdir）。即便调用方忘了调，也不会红。
    """
    try:
        from wss_capopt.validation.benchmark import ensure_ascii_tempdir

        ensure_ascii_tempdir()
    except Exception:
        # 兜底失败不应阻断整个测试会话，交由具体测试用例自行暴露问题
        pass
    yield


@pytest.fixture
def simple_hourly():
    """返回 24h 的典型风光荷曲线（简单构造，便于断言）。"""
    n = 24
    hours = np.arange(n)
    wind = np.full(n, 2.0)
    pv = np.where((hours >= 8) & (hours < 16), 1.0, 0.0)
    load = np.full(n, 2.5)
    return wind, pv, load
