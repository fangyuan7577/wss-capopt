"""对标验证测试：解析算例 + PyPSA 交叉校验.

PyPSA 未安装时仅跳过交叉校验部分（解析校验始终运行）。
"""
import numpy as np
import pytest

from wss_capopt.validation.benchmark import (
    analytic_battery_arbitrage,
    analytic_no_storage,
    ensure_ascii_tempdir,
    run_validation,
    _solve_ours,
    _solve_pypsa,
    _build_case,
)


def test_analytic_no_storage():
    r = analytic_no_storage()
    assert r["export_mwh"] == pytest.approx(4.0, abs=1e-6)
    assert r["import_mwh"] == pytest.approx(0.0, abs=1e-6)
    assert r["curtail_mwh"] == pytest.approx(8.0, abs=1e-6)
    assert r["objective"] == pytest.approx(1400.0, abs=1e-3)


def test_analytic_battery_arbitrage():
    r = analytic_battery_arbitrage()
    # 目标值应符合闭式成本公式
    assert r["objective"] == pytest.approx(r["expected_objective"], rel=1e-4)
    # 谷时充电、峰时放电
    assert r["charge_in_cheap_hours"] == pytest.approx(22.222, rel=1e-2)
    assert r["discharge_in_peak_hours"] == pytest.approx(18.0, rel=1e-2)


def test_ensure_ascii_tempdir():
    d = ensure_ascii_tempdir()
    # 返回的目录应可用于写 ASCII 文件
    assert isinstance(d, str)


def test_pypsa_crosscheck_objective():
    pytest.importorskip("pypsa")
    case = _build_case()
    ours = _solve_ours(case)
    py = _solve_pypsa(case)
    # 目标值与各电量应在机器精度内一致
    assert ours["objective"] == pytest.approx(py["objective"], rel=1e-6)
    assert ours["import_mwh"] == pytest.approx(py["import_mwh"], rel=1e-6)
    assert ours["charge_mwh"] == pytest.approx(py["charge_mwh"], rel=1e-6)
    assert ours["discharge_mwh"] == pytest.approx(py["discharge_mwh"], rel=1e-6)
    assert ours["curtail_mwh"] == pytest.approx(py["curtail_mwh"], abs=1e-6)


def test_windpowerlib_crosscheck_table_curve():
    """查表功率曲线应与 windpowerlib 一致（机器精度）。

    注意比的必须是 TablePowerCurve（查表插值），不是 PowerCurve（三次曲线拟合），
    后者与 windpowerlib 的插值方式本就不同。
    """
    pytest.importorskip("windpowerlib")
    from wss_capopt.validation.benchmark import windpowerlib_crosscheck

    r = windpowerlib_crosscheck()
    assert r["max_abs_diff_mw"] < 1e-9, f"与 windpowerlib 偏差过大: {r['max_abs_diff_mw']}"


def test_full_validation_report_passes():
    pytest.importorskip("pypsa")
    report = run_validation()
    failed = [c.name for c in report.checks if not c.passed]
    assert not failed, f"未通过的校验项：{failed}"
