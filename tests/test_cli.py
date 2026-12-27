"""CLI 子命令测试：run / compare / export 的端到端冒烟，外加参数解析与摘要纯函数覆盖。"""
import json

import pytest

from wss_capopt.cli import _float_list, _pretty_mc, _pretty_summary, build_parser, main


def test_cli_run(capsys):
    rc = main(["run", "--wind", "10", "--pv", "8", "--battery", "10", "--power", "5"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["wind_mw"] == 10
    assert "npv" in out


def test_cli_export_creates_csv(tmp_path):
    out = tmp_path / "dispatch.csv"
    rc = main([
        "export", "--wind", "10", "--pv", "8", "--battery", "10", "--power", "5",
        "-o", str(out),
    ])
    assert rc == 0
    assert out.exists()
    lines = out.read_text(encoding="utf-8").splitlines()
    # 表头 + 8760 行逐时数据
    assert lines[0].startswith("hour,wind_mw,pv_mw")
    assert len(lines) == 8761


@pytest.mark.parametrize("strategies", ["rule", "rule,mpc"])
def test_cli_compare(capsys, strategies):
    pytest.importorskip("pyomo")
    rc = main([
        "compare", "--wind", "10", "--pv", "8", "--battery", "10", "--power", "5",
        "--strategies", strategies,
    ])
    assert rc == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == len(strategies.split(","))
    assert all("annual_revenue" in r and "name" in r for r in rows)


def test_cli_compare_rejects_unknown_strategy():
    with pytest.raises(SystemExit):
        main(["compare", "--strategies", "rule,nope"])


def test_cli_mc_json(capsys):
    rc = main([
        "mc", "--wind", "10", "--pv", "8", "--battery", "10", "--power", "5",
        "--samples", "8", "--seed", "1", "--json",
    ])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["case"]["wind_mw"] == 10
    assert "monte_carlo" in out and "tornado" in out
    assert len(out["tornado"]) >= 3


# ---------------------------------------------------------------------------
# 参数解析 / 摘要素函数：纯函数覆盖，不进入求解器，保持快且离线
# ---------------------------------------------------------------------------

_SUBCOMMANDS = ["run", "scan", "optimize", "compare", "export", "mc", "real", "sam"]


def test_float_list_parses_and_skips_blanks():
    assert _float_list("0,50,100,150") == [0.0, 50.0, 100.0, 150.0]
    # 空项（多余逗号 / 空格）被忽略
    assert _float_list("1,,2, ,3") == [1.0, 2.0, 3.0]
    assert _float_list("") == []


def test_build_parser_registers_all_subcommands():
    parser = build_parser()
    # 8 个子命令全部可被解析进对应 handler
    for name in _SUBCOMMANDS:
        ns = parser.parse_args(
            ["sam", "--inputs", "a.csv", "--outputs", "b.csv"]
            if name == "sam" else [name]
        )
        assert ns.cmd == name
        assert callable(ns.func)


def test_parser_scan_and_optimize_grids_are_kept_as_string():
    parser = build_parser()
    ns = parser.parse_args(["scan", "--wind", "0,50", "--pv", "0,40", "--battery", "0,100"])
    # scan/optimize 的容量档位保持字符串，交由 _float_list 解析（不提前转 float）
    assert ns.wind == "0,50" and ns.pv == "0,40" and ns.battery == "0,100"
    assert ns.export_limit is None and ns.import_limit is None


def test_parser_grid_constraints_limit():
    parser = build_parser()
    ns = parser.parse_args(["run", "--export-limit", "30", "--import-limit", "40"])
    assert ns.export_limit == 30.0 and ns.import_limit == 40.0


def test_parser_run_defaults():
    parser = build_parser()
    ns = parser.parse_args(["run"])
    assert ns.wind == 100.0 and ns.pv == 80.0 and ns.battery == 100.0 and ns.power == 50.0
    assert ns.json is False


def test_parser_json_flag_on_run_and_mc():
    parser = build_parser()
    assert parser.parse_args(["run", "--json"]).json is True
    assert parser.parse_args(["mc", "--json"]).json is True


def test_parser_compare_unit_commitment_and_strategies():
    # --unit-commitment 存在即可启用；策略列表允许任意字符串（非法在 cmd_compare 里拦）
    parser = build_parser()
    ns = parser.parse_args(["compare", "--unit-commitment", "--strategies", "rule,mpc"])
    assert ns.unit_commitment is True and ns.strategies == "rule,mpc"


def test_parser_sam_requires_inputs_outputs():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["sam"])  # 缺 required 的 --inputs/--outputs
    ns = parser.parse_args(
        ["sam", "--inputs", "i.csv", "--outputs", "o.csv", "--auto-ours"]
    )
    assert ns.inputs == "i.csv" and ns.outputs == "o.csv" and ns.auto_ours is True


def test_parser_requires_subcommand():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args([])  # 无子命令 → argparse 报错退出


def test_pretty_summary_formats_key_metrics():
    summary = {
        "wind_mw": 100.0, "pv_mw": 80.0, "battery_mwh": 100.0, "battery_power_mw": 50.0,
        "annual_gen_mwh": 250000.0, "curtailment_rate": 0.05, "self_sufficiency": 0.62,
        "annual_unserved_mwh": 12.0,
        "npv": 2.5e7, "irr": 0.09, "lcoe": 0.41, "payback_years": 8.3,
    }
    text = _pretty_summary(summary)
    assert "容量方案与经济指标" in text
    assert "风电" in text and "100.0" in text
    assert "失负荷" in text            # annual_unserved 分支
    assert "NPV" in text and "万元" in text   # 大额走万元
    assert "9.00 %" in text            # IRR 格式化


def test_pretty_summary_handles_extreme_irr():
    text = _pretty_summary({"irr": 5_000_000.0, "npv": 100.0, "lcoe": 0.3,
                            "payback_years": 3.0})
    # IRR 异常大显示占位符 "—"，而不是天文数字
    assert "—" in text
    assert "元" in text                # 小额走"元"


def test_pretty_mc_renders_distribution_and_tornado():
    payload = {
        "case": {"wind_mw": 100.0, "pv_mw": 80.0, "battery_mwh": 100.0,
                 "battery_power_mw": 50.0, "base_npv": 1.2e7},
        "monte_carlo": {
            "npv": {"p10": 0.8e7, "p50": 1.2e7, "p90": 1.6e7, "mean": 1.2e7, "cv": 0.15},
            "irr": {"p50": 0.08},
            "n_samples": 200, "seed": 42, "probability_positive_npv": 0.9,
        },
        "tornado": [
            {"parameter": "wind", "npv_low": 1.0e7, "npv_high": 1.4e7, "swing": 0.4e7},
            {"parameter": "pv", "npv_low": 1.1e7, "npv_high": 1.3e7, "swing": 0.2e7},
        ],
    }
    text = _pretty_mc(payload)
    assert "不确定性分析" in text
    assert "P10/P50/P90" in text
    assert "灵敏度" in text
    assert "wind" in text and "摆动" in text


def test_main_rejects_unknown_subcommand():
    with pytest.raises(SystemExit):
        main(["nope"])
