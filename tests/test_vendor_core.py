"""powerpath-core vendor 回退的守护测试（第 8 轮修复 CI 用）。

背景：`economics/metrics.py` 顶层原样 `from powerpath_core import ...`，
但 powerpath-core 只是工作区本地 editable 包（不在 PyPI、不在 GitHub），
CI 的 `pip install -e ".[full,dev]"` 不会安装它 → Run tests 收集期 ImportError。

修法：把 powerpath-core 0.2.0 的纯财务内核 vendor 进 `wss_capopt/_vendor/powerpath_core`，
`metrics.py` 优先外部包、缺失时回退到随包副本。

本文件守护：
  1. vendor 副本存在且可导入；
  2. vendor 副本与 `VENDORED.sha256` 清单逐字节一致（防漂移）；
  3. vendor 副本与外部 powerpath_core（若已安装）逐值等价；
  4. `metrics` 的公开函数在两种来源下数值一致（只测纯数值，不依赖求解器）。
"""
import hashlib
from pathlib import Path

import numpy as np
import pytest

VENDOR_DIR = Path(__file__).resolve().parents[1] / "src" / "wss_capopt" / "_vendor" / "powerpath_core"
MANIFEST = VENDOR_DIR / "VENDORED.sha256"


def test_vendor_bytes_identical_to_manifest():
    """vendor 的 4 个文件与 VENDORED.sha256 清单逐字节一致。"""
    assert MANIFEST.exists(), "缺少 VENDORED.sha256（由 powerpath-core scripts/sync_vendor.py 生成）"
    expected = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if line.strip():
            h, name = line.split()
            expected[name] = h

    assert set(expected) == {"finance.py", "units.py", "__init__.py", "LICENSE"}
    for name, want in expected.items():
        # 与 sync_vendor.py 的 sha256 口径一致：CRLF 归一化为 LF 再算 hash
        got = hashlib.sha256(
            (VENDOR_DIR / name).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        assert got == want, f"{name} 与清单不一致（vendor 被改动？请从 powerpath-core 重新同步）"


def test_vendor_copy_is_importable():
    from wss_capopt._vendor import powerpath_core as v

    assert v.__version__ == "0.2.0"
    # 纯原语冒烟
    assert v.npv([-100.0, 60.0, 60.0], 0.1) == pytest.approx(4.132231404958667)
    assert v.payback([-100.0, 60.0, 60.0]) == pytest.approx(1.6666666, rel=1e-5)
    assert v.lcoe(100.0, [5.0], [10.0], 0.07) > 0


def test_vendor_matches_external_core_if_installed():
    """本地装了 powerpath-core 时，vendor 副本应与它逐值一致（防漂移）。"""
    pytest.importorskip("powerpath_core")
    import powerpath_core as ext

    from wss_capopt._vendor import powerpath_core as v

    cf = [-100.0, 30.0, 40.0, 50.0, 60.0]
    assert v.npv(cf, 0.07) == pytest.approx(ext.npv(cf, 0.07), rel=1e-12)
    assert v.payback(cf) == pytest.approx(ext.payback(cf), rel=1e-12)
    assert v.discounted_payback(cf, 0.07) == pytest.approx(ext.discounted_payback(cf, 0.07), rel=1e-12)
    assert v.lcoe(100.0, [5.0, 6.0], [10.0, 11.0], 0.07) == pytest.approx(
        ext.lcoe(100.0, [5.0, 6.0], [10.0, 11.0], 0.07), rel=1e-12
    )


def test_metrics_matches_vendor_primitives():
    """metrics 公开函数（由 core 委托）与 vendor 原语数值一致。"""
    from wss_capopt._vendor import powerpath_core as v
    from wss_capopt.economics import metrics

    cf = [-100.0, 30.0, 40.0, 50.0, 60.0]
    assert metrics._npv(np.array(cf), 0.07) == pytest.approx(v.npv(cf, 0.07), rel=1e-12)
    assert metrics.payback_period(np.array(cf)) == pytest.approx(v.payback(cf), rel=1e-12)
    assert metrics.discounted_payback_period(np.array(cf), 0.07) == pytest.approx(
        v.discounted_payback(cf, 0.07), rel=1e-12
    )
