import numpy as np
import pytest

from wss_capopt.economics.metrics import compute_cashflow, irr, lcoe, payback_period


def test_irr_known_case():
    # 投资 1000，之后 5 年每年 300 => 约 15.24%
    cf = np.array([-1000.0, 300, 300, 300, 300, 300])
    r = irr(cf)
    assert r == pytest.approx(0.1524, abs=1e-3)


def test_irr_no_sign_change_nan():
    assert np.isnan(irr(np.array([1.0, 2.0, 3.0])))


def test_npv_zero_at_irr():
    cf = np.array([-1000.0, 200, 300, 400, 500])
    r = irr(cf)
    npv = np.sum(cf / (1 + r) ** np.arange(len(cf)))
    assert npv == pytest.approx(0.0, abs=1e-4)


def test_payback_period():
    cf = np.array([-1000.0, 400, 400, 400])
    # 2 年后累计 800，第 3 年转正 => 2 + 200/400 = 2.5
    assert payback_period(cf) == pytest.approx(2.5, abs=1e-6)


def test_payback_never_returns_inf():
    cf = np.array([-1000.0, 100, 100])
    assert payback_period(cf) == float("inf")


def test_lcoe_positive():
    v = lcoe(capex=1e6, annual_opex=2e4, annual_energy_mwh=2000, discount_rate=0.07, life_years=25)
    assert v > 0


def test_compute_cashflow_consistency():
    res = compute_cashflow(
        capex=1e6,
        yearly_revenue=np.full(25, 1e5),
        yearly_opex=np.full(25, 1e4),
        annual_energy_mwh=np.full(25, 2000),
        discount_rate=0.07,
        life_years=25,
    )
    assert res.npv == pytest.approx(np.sum(res.yearly_net / (1.07) ** np.arange(26)))
    assert res.capex == 1e6
