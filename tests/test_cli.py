"""CLI 子命令测试：run / compare / export 的端到端冒烟。"""
import json

import pytest

from wss_capopt.cli import main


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
