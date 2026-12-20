"""SAM 对标比较引擎测试（用合成夹具，不需要真的 SAM 输出）。"""
import pytest

from wss_capopt.validation.sam_compare import (
    DEFAULT_THRESHOLDS,
    compare,
    compare_with_ours,
    run_ours_from_inputs,
    validate_inputs,
)

_INPUT_HEADER = "case_name,side,wind_mw,pv_mw,battery_mwh,battery_power_mw,annual_load_mwh,price_import,price_export\n"
_OUTPUT_HEADER = (
    "case_name,side,annual_gen_mwh,curtailment_rate,lcoe,npv,irr,annual_revenue\n"
)


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def _inputs(tmp_path, sam_wind=150.0, ours_wind=150.0):
    text = _INPUT_HEADER + (
        f"case1,SAM,{sam_wind},100,100,50,400000,0.65,0.30\n"
        f"case1,ours,{ours_wind},100,100,50,400000,0.65,0.30\n"
    )
    return _write(tmp_path / "inputs.csv", text)


def _outputs(tmp_path, sam_gen=1000.0, ours_gen=1010.0, sam_irr=0.08, ours_irr=0.09):
    text = _OUTPUT_HEADER + (
        f"case1,SAM,{sam_gen},0.02,0.40,5000000,{sam_irr},7000000\n"
        f"case1,ours,{ours_gen},0.021,0.41,4800000,{ours_irr},6900000\n"
    )
    return _write(tmp_path / "outputs.csv", text)


def test_compare_close_results_pass(tmp_path):
    res = compare(_inputs(tmp_path), _outputs(tmp_path))
    assert res.case_name == "case1"
    metrics = {r.metric for r in res.rows}
    assert "annual_gen_mwh" in metrics
    assert res.all_ok, [r for r in res.rows if r.verdict == "fail"]
    gen = next(r for r in res.rows if r.metric == "annual_gen_mwh")
    # 1000 vs 1010 -> 1% 相对差，应 ok
    assert gen.verdict == "ok"
    assert gen.rel_diff == pytest.approx(0.01, abs=1e-9)


def test_compare_large_deviation_fails(tmp_path):
    # 年发电量差 10% > 3% 阈值，且超过 2 倍 -> fail
    res = compare(_inputs(tmp_path), _outputs(tmp_path, sam_gen=1000.0, ours_gen=1100.0))
    gen = next(r for r in res.rows if r.metric == "annual_gen_mwh")
    assert gen.verdict == "fail"
    assert not res.all_ok


def test_compare_npv_sign_flip_warns(tmp_path):
    # NPV 正负号相反 -> warn（不判 fail）
    text = _OUTPUT_HEADER + (
        "case1,SAM,1000,0.02,0.40,-5000000,0.08,7000000\n"
        "case1,ours,1010,0.021,0.41,4800000,0.09,6900000\n"
    )
    out = _write(tmp_path / "outputs_sign.csv", text)
    res = compare(_inputs(tmp_path), out)
    npv = next(r for r in res.rows if r.metric == "npv")
    assert npv.verdict == "warn"


def test_inputs_mismatch_raises(tmp_path):
    with pytest.raises(ValueError, match="不一致"):
        compare(_inputs(tmp_path, sam_wind=150.0, ours_wind=120.0), _outputs(tmp_path))


def test_missing_side_raises(tmp_path):
    text = _INPUT_HEADER + "case1,ours,150,100,100,50,400000,0.65,0.30\n"
    bad = _write(tmp_path / "only_ours.csv", text)
    with pytest.raises(ValueError, match="SAM"):
        validate_inputs(bad)


def test_empty_outputs_raises(tmp_path):
    empty = _write(tmp_path / "empty.csv", _OUTPUT_HEADER)
    with pytest.raises(ValueError):
        compare(_inputs(tmp_path), empty)


def test_thresholds_documented_consistency(tmp_path):
    # 阈值字典本身是公开契约，做个存在性断言防止被误删
    for k in ("annual_gen_mwh", "curtailment_rate", "lcoe", "npv", "irr"):
        assert k in DEFAULT_THRESHOLDS


# --------------------------------------------------------------------------- #
# 用户只放 SAM 数据、平台自算「我方」的模式
# --------------------------------------------------------------------------- #
def test_run_ours_from_inputs_returns_all_fields():
    inputs = {
        "wind_mw": "100", "pv_mw": "80", "battery_mwh": "100", "battery_power_mw": "50",
        "annual_load_mwh": "50000", "price_import": "0.65", "price_export": "0.35",
    }
    out = run_ours_from_inputs(inputs)
    for k in ("annual_gen_mwh", "lcoe", "npv", "annual_revenue", "capex_total"):
        assert k in out and isinstance(out[k], float)
    assert out["annual_gen_mwh"] > 0


def test_compare_with_ours_uses_sam_inputs(tmp_path):
    """只给 SAM 侧输入+输出，平台自算 ours 并比对。"""
    inp = _write(
        tmp_path / "in.csv",
        "case_name,side,wind_mw,pv_mw,battery_mwh,battery_power_mw,annual_load_mwh\n"
        "c1,SAM,100,80,100,50,50000\n",
    )
    # 先算一次真实 ours，再把 SAM 输出设成等于它（应判 ok）
    ref = run_ours_from_inputs({"wind_mw": 100, "pv_mw": 80, "battery_mwh": 100,
                                "battery_power_mw": 50, "annual_load_mwh": 50000})
    out = _write(
        tmp_path / "out.csv",
        "case_name,side,annual_gen_mwh,lcoe\n"
        f"c1,SAM,{ref['annual_gen_mwh']},{ref['lcoe']}\n",
    )
    res = compare_with_ours(inp, out)
    gen = next(r for r in res.rows if r.metric == "annual_gen_mwh")
    assert gen.verdict == "ok"  # SAM 值 = 平台算出的 ours -> 应一致
    assert gen.rel_diff == pytest.approx(0.0, abs=1e-9)


def test_compare_with_ours_empty_outputs_raises(tmp_path):
    inp = _write(tmp_path / "in.csv", _INPUT_HEADER + "c1,SAM,100,80,100,50,400000,0.65,0.30\n")
    empty = _write(tmp_path / "e.csv", "case_name,side,annual_gen_mwh\n")
    with pytest.raises(ValueError):
        compare_with_ours(inp, empty)
