"""build_dispatch_result 与 ScenarioResult.assemble 的口径一致性测试。

瘦身重构（多处 DispatchResult/ScenarioResult 构造收敛到统一工厂）不得改变任何数值，
这里把工厂的计算与"手算公式"逐项对照，并锁定规则策略/场景合并的既有比率口径。
"""
import numpy as np

from wss_capopt.dispatch.simulator import build_dispatch_result
from wss_capopt.pipeline import ScenarioResult


def test_build_dispatch_result_matches_manual_formula():
    n = 6
    wind = np.array([1.0, 2.0, 0.0, 3.0, 0.0, 1.0])
    pv = np.array([0.0, 1.0, 2.0, 0.0, 1.0, 0.0])
    load = np.array([2.0, 2.0, 2.0, 2.0, 2.0, 2.0])
    charge = np.array([0.0, 1.0, 0.0, 0.0, 0.0, 0.0])
    discharge = np.array([0.0, 0.0, 0.0, 0.0, 0.5, 0.0])
    soc = np.array([0.5] * n)
    to_load = np.array([1.0, 2.0, 2.0, 2.0, 1.5, 1.0])
    curtail = np.array([0.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    export = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    imp = np.array([1.0, 0.0, 0.0, 0.0, 0.5, 1.0])
    res = build_dispatch_result(
        wind, pv, load, charge, discharge, soc, to_load, curtail, export, imp,
    )
    gen = wind + pv
    assert res.gen_total_mw.tolist() == gen.tolist()
    assert res.annual_gen_mwh == float(gen.sum())
    assert res.annual_load_mwh == float(load.sum())
    assert res.annual_curtail_mwh == float(curtail.sum())
    assert res.curtailment_rate == float(curtail.sum()) / float(gen.sum())
    assert res.self_sufficiency == 1.0 - float(imp.sum()) / float(load.sum())
    assert res.self_consumption == float(to_load.sum()) / float(gen.sum())
    assert res.renewable_fraction == float(gen.sum()) / float(load.sum())
    # unserved 缺省应为全零
    assert np.array_equal(res.unserved_mwh, np.zeros(n))


def test_assemble_fills_fields():
    n = 3
    z = np.zeros(n)
    d = build_dispatch_result(z, z, z, z, z, z, z, z, z, z)
    sr = ScenarioResult.assemble(
        wind_mw=10.0, pv_mw=8.0, battery_mwh=5.0, battery_power_mw=2.5,
        res=d, cf=object(), finance=None,
    )
    assert sr.wind_mw == 10.0 and sr.pv_mw == 8.0
    assert sr.battery_mwh == 5.0 and sr.battery_power_mw == 2.5
    assert sr.dispatch is d
