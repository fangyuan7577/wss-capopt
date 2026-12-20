"""场景生成与缩减测试."""
import numpy as np
import pytest

from wss_capopt.uncertainty import (
    ScenarioSet,
    build_scenario_set,
    generate_scenarios,
    perturb_scenario,
    reduce_scenarios,
)


def _base(T=24):
    h = np.arange(T)
    wind = 5.0 + 1.0 * np.sin(2 * np.pi * h / 24)
    pv = np.where((h >= 8) & (h < 16), 4.0, 0.0)
    load = np.full(T, 6.0)
    return wind, pv, load


def test_perturb_nonnegative_and_shape():
    wind, pv, load = _base()
    rng = np.random.default_rng(0)
    w, p, ld = perturb_scenario(wind, pv, load, rng)
    assert w.shape == wind.shape
    assert np.all(w >= 0) and np.all(p >= 0) and np.all(ld >= 0)


def test_generate_scenarios_count_and_weights():
    wind, pv, load = _base()
    scs = generate_scenarios(wind, pv, load, n_scenarios=50, seed=1)
    assert len(scs) == 50
    total = sum(s.weight for s in scs)
    assert total == pytest.approx(1.0, rel=1e-9)


def test_reduce_scenarios_k():
    wind, pv, load = _base()
    scs = generate_scenarios(wind, pv, load, n_scenarios=100, seed=2)
    reps = reduce_scenarios(scs, k=5)
    assert len(reps) <= 5
    total = sum(r.weight for r in reps)
    assert total == pytest.approx(1.0, rel=1e-6)


def test_reduce_more_than_available():
    wind, pv, load = _base()
    scs = generate_scenarios(wind, pv, load, n_scenarios=3, seed=3)
    reps = reduce_scenarios(scs, k=10)
    assert len(reps) == 3
    assert sum(r.weight for r in reps) == pytest.approx(1.0, rel=1e-6)


def test_build_scenario_set():
    wind, pv, load = _base()
    ss = build_scenario_set(wind, pv, load, n_scenarios=60, n_reduced=4, seed=4)
    assert isinstance(ss, ScenarioSet)
    assert len(ss) <= 4
    assert ss.weights.sum() == pytest.approx(1.0, rel=1e-6)
    # expected 应用
    vals = np.arange(len(ss), dtype=float)
    e = ss.expected(vals)
    assert 0 <= e <= len(ss)
