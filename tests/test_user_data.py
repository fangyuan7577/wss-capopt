"""用户自带数据（同源对标）测试：气象/负荷 CSV 解析 + 同源对标链路。"""
import numpy as np
import pytest

from wss_capopt.data_sources.user_data import (
    load_load_csv,
    load_weather_csv,
)
from wss_capopt.validation.sam_compare import (
    compare_with_ours_same_source,
    run_ours_from_series,
)


def _write_weather(tmp_path, n=48, kmh=False):
    unit_col = "wind_speed_100m_kmh" if kmh else "wind_speed_100m"
    lines = ["timestamp,ghi_wm2,temp_c," + unit_col]
    for i in range(n):
        h = i % 24
        day = i // 24 + 1
        ghi = max(0.0, 800 * np.sin(np.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0
        temp = 10 + 5 * np.sin(2 * np.pi * h / 24)
        wind = (8 + 2 * np.sin(2 * np.pi * h / 24)) * (3.6 if kmh else 1.0)
        lines.append(f"2024-01-{day:02d}T{h:02d}:00:00Z,{ghi},{temp},{wind}")
    p = tmp_path / "weather.csv"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _write_load(tmp_path, n=48):
    lines = ["timestamp,load_mw"]
    for i in range(n):
        lines.append(f"2024-01-{i//24+1:02d}T{i%24:02d}:00:00Z,{50 + 10*np.sin(2*np.pi*i/24)}")
    p = tmp_path / "load.csv"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def test_load_weather_csv_basic(tmp_path):
    loaded = load_weather_csv(_write_weather(tmp_path, n=48))
    assert len(loaded.series) == 48
    assert np.all(loaded.series.ghi_wm2 >= 0)
    assert loaded.series.wind_speed_100m.mean() > 0


def test_load_weather_csv_kmh_converted(tmp_path):
    ms = load_weather_csv(_write_weather(tmp_path, kmh=False)).series.wind_speed_100m
    kmh = load_weather_csv(_write_weather(tmp_path, kmh=True)).series.wind_speed_100m
    # 列名标 km/h 时自动 /3.6，结果应与 m/s 版接近
    assert np.allclose(ms, kmh, rtol=1e-6)


def test_load_load_csv_mw(tmp_path):
    arr = load_load_csv(_write_load(tmp_path))
    assert len(arr) == 48
    assert arr.mean() == pytest.approx(50.0, abs=1.0)


def test_run_ours_from_series_uses_uploaded_data(tmp_path):
    w = _write_weather(tmp_path)
    ld = _write_load(tmp_path)
    inputs = {"wind_mw": 100, "pv_mw": 80, "battery_mwh": 100, "battery_power_mw": 50}
    out, notes = run_ours_from_series(inputs, weather_csv=w, load_csv=ld)
    assert out["annual_gen_mwh"] > 0
    assert any("气象文件" in n for n in notes)
    assert any("负荷文件" in n for n in notes)


def test_run_ours_from_series_load_length_mismatch_raises(tmp_path):
    w = _write_weather(tmp_path, n=48)
    bad_load = tmp_path / "bad.csv"
    bad_load.write_text("timestamp,load_mw\n2024-01-01T00:00:00Z,50\n", encoding="utf-8")
    with pytest.raises(ValueError, match="不一致"):
        run_ours_from_series({"wind_mw": 100, "pv_mw": 80}, weather_csv=w, load_csv=bad_load)


def test_compare_with_ours_same_source_roundtrip(tmp_path):
    w = _write_weather(tmp_path)
    ld = _write_load(tmp_path)
    inp_csv = tmp_path / "inputs.csv"
    inp_csv.write_text(
        "case_name,side,wind_mw,pv_mw,battery_mwh,battery_power_mw,price_import,price_export\n"
        "c1,SAM,100,80,100,50,0.65,0.35\n",
        encoding="utf-8",
    )
    # 先算 ours 作为 SAM 值 -> 应 0 偏差
    out, _ = run_ours_from_series(
        {"wind_mw": 100, "pv_mw": 80, "battery_mwh": 100, "battery_power_mw": 50,
         "price_import": 0.65, "price_export": 0.35},
        weather_csv=w, load_csv=ld,
    )
    sam_out = tmp_path / "sam_out.csv"
    sam_out.write_text(
        "case_name,side,annual_gen_mwh,lcoe\n"
        f"c1,SAM,{out['annual_gen_mwh']},{out['lcoe']}\n",
        encoding="utf-8",
    )
    res, notes = compare_with_ours_same_source(inp_csv, sam_out, weather_csv=w, load_csv=ld)
    gen = next(r for r in res.rows if r.metric == "annual_gen_mwh")
    assert gen.verdict == "ok"
    assert gen.rel_diff == pytest.approx(0.0, abs=1e-9)
    assert notes
