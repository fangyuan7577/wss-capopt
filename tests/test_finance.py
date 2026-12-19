"""融资与税务模型测试."""
import numpy as np
import pytest

from wss_capopt.economics.finance import (
    TaxParams,
    annuity_payment,
    build_loan_schedule,
    compare_leverage,
    compute_financed_cashflow,
    straight_line_depreciation,
)


# --------------------------------------------------------------------------- #
# 贷款摊还
# --------------------------------------------------------------------------- #
def test_annuity_payment_known_value():
    # P=100 万, 4.5%, 15 年 => 年还款约 9.312 万
    p = annuity_payment(1_000_000, 0.045, 15)
    assert p == pytest.approx(93_113, rel=1e-3)


def test_annuity_zero_rate():
    assert annuity_payment(1_000_000, 0.0, 10) == pytest.approx(100_000)


def test_loan_schedule_fully_amortized():
    ls = build_loan_schedule(700_000, 0.045, 15)
    # 本金合计必须等于借款额，年末余额为 0
    assert ls.principal_paid.sum() == pytest.approx(700_000, rel=1e-9)
    assert ls.balance[-1] == pytest.approx(0.0, abs=1e-6)


def test_loan_interest_decreasing():
    ls = build_loan_schedule(700_000, 0.045, 15)
    # 等额本息下利息逐年递减
    assert np.all(np.diff(ls.interest) < 0)
    # 第一年利息 = 本金 × 利率
    assert ls.interest[0] == pytest.approx(700_000 * 0.045, rel=1e-9)


# --------------------------------------------------------------------------- #
# 折旧
# --------------------------------------------------------------------------- #
def test_straight_line_depreciation():
    dep = straight_line_depreciation(1_000_000, 20, 25)
    assert len(dep) == 25
    assert dep[:20].sum() == pytest.approx(1_000_000)
    assert np.allclose(dep[:20], 50_000)
    assert np.all(dep[20:] == 0)


def test_depreciation_shorter_than_life():
    dep = straight_line_depreciation(500_000, 30, 25)
    # 折旧年限超过寿命 => 只在寿命内摊完（按 min 处理，取寿命长度均摊）
    assert len(dep) == 25
    assert dep.sum() == pytest.approx(500_000)


# --------------------------------------------------------------------------- #
# 融资现金流
# --------------------------------------------------------------------------- #
def _case(**kw):
    life = 25
    base = dict(
        capex=10_000_000,
        yearly_revenue=np.full(life, 1_700_000),
        yearly_opex=np.full(life, 200_000),
        discount_rate=0.07,
        life_years=life,
    )
    base.update(kw)
    return base


def test_no_debt_equity_equals_capex():
    """无杠杆时，股东投入 = 全部 capex，股东 IRR 应等于全投资 IRR。"""
    res = compute_financed_cashflow(debt_ratio=0.0, **_case())
    assert res.equity_investment == pytest.approx(10_000_000)
    assert res.debt == 0.0
    # 无杠杆时两者现金流相同（利息=0）
    assert res.equity_irr == pytest.approx(res.project_irr, rel=1e-9)


def test_debt_reduces_equity_investment():
    res = compute_financed_cashflow(debt_ratio=0.7, **_case())
    assert res.debt == pytest.approx(7_000_000)
    assert res.equity_investment == pytest.approx(3_000_000)
    # 股东现金流首年投入 = -300 万
    assert res.equity_cashflow[0] == pytest.approx(-3_000_000)


def test_tax_with_interest_shield():
    """股东口径应税额含利息，因此税更低（利息税盾）。"""
    tax = TaxParams(income_tax_rate=0.25, depreciation_years=20)
    res = compute_financed_cashflow(debt_ratio=0.7, tax=tax, **_case())
    # 第 1 年：EBIT=150万，折旧=50万，利息=31.5万 => 应税 68.5万 => 税 17.125万
    assert res.interest[0] == pytest.approx(315_000, rel=1e-6)
    assert res.taxable_income[0] == pytest.approx(1_500_000 - 500_000 - 315_000, rel=1e-6)
    assert res.income_tax[0] == pytest.approx(0.25 * 685_000, rel=1e-6)


def test_project_tax_excludes_interest():
    """全投资口径的税基不含利息（否则会把杠杆税盾算进项目收益）。"""
    tax = TaxParams(income_tax_rate=0.25, depreciation_years=20)
    res = compute_financed_cashflow(debt_ratio=0.7, tax=tax, **_case())
    # 全投资口径：EBIT=150万，折旧=50万 => 应税 100万
    no_debt = compute_financed_cashflow(debt_ratio=0.0, tax=tax, **_case())
    # 两种杠杆下 project 现金流首年经营净流应一致（都不含利息）
    assert res.project_cashflow[1] == pytest.approx(no_debt.project_cashflow[1], rel=1e-9)


def test_leverage_boosts_equity_irr_when_project_positive():
    """项目收益率高于贷款利率时，加杠杆应抬高权益 IRR。"""
    c = compare_leverage(debt_ratio=0.7, **_case())
    assert c.with_debt.equity_irr > c.no_debt.equity_irr
    assert c.equity_irr_gain > 0


def test_zero_revenue_negative_npv():
    res = compute_financed_cashflow(
        capex=10_000_000,
        yearly_revenue=np.zeros(25),
        yearly_opex=np.full(25, 200_000),
        discount_rate=0.07,
        life_years=25,
        debt_ratio=0.5,
    )
    assert res.equity_npv < 0
    # 无收入时不应缴税（应税为负，不退税）
    assert np.all(res.income_tax == 0)
