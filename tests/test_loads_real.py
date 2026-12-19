"""真实负荷数据（OPSD）测试."""
import numpy as np
import pytest

from wss_capopt.data_sources.loads import (
    OPSD_SAMPLE,
    load_csv,
    load_opsd_sample,
    resample_to_hours,
)

has_sample = pytest.mark.skipif(
    not OPSD_SAMPLE.exists(), reason="缺少 OPSD 样例 CSV"
)


@has_sample
def test_load_opsd_sample_de():
    s = load_opsd_sample("DE")
    assert len(s) == 8760
    # 德国 2019 年负荷：年电量约 4.9e8 MWh，峰值约 7.6e4 MW
    assert 3e8 < s.annual_energy_mwh < 6e8
    assert 5e4 < s.peak_mw < 1e5
    assert s.min_mw > 0


@has_sample
def test_load_opsd_sample_fr():
    s = load_opsd_sample("FR")
    assert len(s) == 8760
    assert s.annual_energy_mwh > 0
    # FR 有 5 个缺测，应已被插值填掉
    assert not np.any(np.isnan(s.values_mw))


@has_sample
def test_load_opsd_scale():
    s = load_opsd_sample("DE", scale_to_annual_mwh=100_000.0)
    assert s.annual_energy_mwh == pytest.approx(100_000.0, rel=1e-6)


def test_load_opsd_invalid_country():
    with pytest.raises(ValueError):
        load_opsd_sample("XX")


@has_sample
def test_resample_to_hours():
    s = load_opsd_sample("DE")
    r = resample_to_hours(s, 8760)
    assert len(r) == 8760

    r2 = resample_to_hours(s, 17520)
    assert len(r2) == 17520


def test_load_csv_roundtrip(tmp_path):
    p = tmp_path / "load.csv"
    p.write_text("timestamp,load_mw\n2024-01-01 00:00,10\n2024-01-01 01:00,12\n", encoding="utf-8")
    s = load_csv(p, column="load_mw")
    assert len(s) == 2
    assert s.values_mw[1] == 12.0
