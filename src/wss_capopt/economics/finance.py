"""融资与税务建模（在税前全自有资金口径之上，扩展出可选的杠杆与税盾）.

背景
----
`economics/metrics.py` 的口径是**税前、全自有资金**（与 pv-calc 保持一致），
不含贷款、折旧、所得税。本模块**不改动**该口径，而是提供一组**可选的**融资/税务
函数，用于回答这类问题：

    * 若 70% 投资靠贷款（利率 4.5%、15 年等额本息），股东 IRR 会变成多少？
    * 折旧抵税（税盾）能把税后 NPV 抬高多少？
    * 有杠杆 vs 无杠杆，哪个股东回报更高、风险更大？

核心概念
--------
* **等额本息**（annuity）：每期还款额 = P·r/(1-(1+r)^-n)，每期利息递减、本金递增。
* **折旧**：直线折旧（年限通常短于项目寿命）；折旧额×税率 = 税盾。
* **应税利润** = 经营净收益 − 折旧 − 利息；所得税 = max(应税利润, 0) × 税率。
* **股东现金流** = 经营净收益 − 利息 − 本金偿还 − 所得税。
* **项目现金流**（全投资口径，供对比）= 经营净收益 − 所得税（不含融资影响）。

口径注意
--------
税法通常允许"亏损结转"，但为保持模型简洁，本模块默认**不允许亏损抵税**
（应税利润 < 0 时当年不缴税、也不产生退税），并在文档中注明该简化。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .metrics import _npv, irr, payback_period


# --------------------------------------------------------------------------- #
# 债务：等额本息摊还表
# --------------------------------------------------------------------------- #
@dataclass
class LoanSchedule:
    """一笔贷款的逐年摊还表（等额本息）。"""

    principal: float
    rate: float
    years: int
    payment: float                 # 每年还款额（本息合计）
    interest: np.ndarray           # 各年利息
    principal_paid: np.ndarray     # 各年偿还本金
    balance: np.ndarray            # 各年末剩余本金

    @property
    def total_interest(self) -> float:
        return float(self.interest.sum())


def annuity_payment(principal: float, rate: float, years: int) -> float:
    """等额本息年还款额。rate=0 时退化为本金均摊。"""
    if years <= 0:
        raise ValueError("years 必须为正")
    if rate <= 0:
        return principal / years                     # 零利率：本金均摊
    # 等额本息公式：P·r·(1+r)^n / ((1+r)^n - 1)
    f = (1.0 + rate) ** years
    return principal * rate * f / (f - 1.0)


def build_loan_schedule(principal: float, rate: float, years: int) -> LoanSchedule:
    """生成等额本息摊还表（逐年）。"""
    if principal < 0:
        raise ValueError("principal 不能为负")
    payment = annuity_payment(principal, rate, years)
    interest = np.zeros(years)          # 各年利息
    principal_paid = np.zeros(years)    # 各年偿还本金
    balance = np.zeros(years)           # 各年末剩余本金
    b = principal                       # 滚动本金余额
    for t in range(years):
        i = b * rate                    # 当年利息 = 期初余额 × 利率
        p = payment - i                 # 当年还本 = 年还款额 - 利息
        # 末年修正浮点误差，确保正好还清
        if t == years - 1:
            p = b
            payment_t = p + i
        else:
            payment_t = payment
        interest[t] = i
        principal_paid[t] = p
        b = b - p                       # 更新剩余本金
        balance[t] = max(b, 0.0)        # 数值兜底，不为负
        _ = payment_t
    return LoanSchedule(
        principal=principal, rate=rate, years=years, payment=payment,
        interest=interest, principal_paid=principal_paid, balance=balance,
    )


# --------------------------------------------------------------------------- #
# 税务
# --------------------------------------------------------------------------- #
@dataclass
class TaxParams:
    """税务参数。"""

    income_tax_rate: float = 0.25        # 企业所得税率
    depreciation_years: int = 20         # 直线折旧年限（通常≤项目寿命）
    allow_loss_carryforward: bool = False  # 是否允许亏损结转（默认不允许，简化）


def straight_line_depreciation(capex: float, years: int, life_years: int) -> np.ndarray:
    """直线折旧：项目前 ``years`` 年每年计提 capex/years，其余年份 0。

    返回长度 ``life_years`` 的数组。
    """
    dep = np.zeros(life_years)
    n = min(years, life_years)          # 折旧年限不得超过项目寿命
    if n > 0:
        dep[:n] = capex / n             # 前 n 年等额计提
    return dep


# --------------------------------------------------------------------------- #
# 带融资/税务的现金流
# --------------------------------------------------------------------------- #
@dataclass
class FinanceResult:
    """融资+税务口径下的完整结果。"""

    # 逐年数组（长度 = 项目寿命；下标 0 表示第 1 年）
    ebit: np.ndarray                # 经营净收益（税前、息前）
    depreciation: np.ndarray
    interest: np.ndarray
    taxable_income: np.ndarray
    income_tax: np.ndarray
    # 现金流
    equity_cashflow: np.ndarray     # 股东口径（含融资），长度 life+1，[0] = -自有资金投入
    project_cashflow: np.ndarray    # 全投资口径（不含融资），长度 life+1，[0] = -capex
    # 指标
    equity_investment: float
    debt: float
    equity_npv: float
    equity_irr: float
    equity_payback: float
    project_npv: float
    project_irr: float
    loan: LoanSchedule | None = None


def compute_financed_cashflow(
    *,
    capex: float,
    yearly_revenue: np.ndarray,
    yearly_opex: np.ndarray,
    discount_rate: float,
    life_years: int,
    debt_ratio: float = 0.0,
    loan_rate: float = 0.045,
    loan_years: int = 15,
    tax: TaxParams | None = None,
) -> FinanceResult:
    """计算"融资 + 所得税"口径的股东现金流与全投资现金流。

    参数
    ----
    capex : 初始投资
    yearly_revenue / yearly_opex : 逐年经营收入与运维（长度可为 life，也可为 1 自动广播）
    discount_rate : 折现率（股东口径用权益成本近似，这里沿用同一折现率以便对比）
    life_years : 项目寿命
    debt_ratio : 债务占比（0~1）；0 表示全自有资金
    loan_rate / loan_years : 贷款利率与期限
    tax : 税务参数；None 时用 TaxParams() 默认值

    说明
    ----
    * 默认**不允许亏损结转**：应税利润为负的年份缴税为 0（不产生退税）。
      这是常见简化，会在文档中注明；如需完整结转请显式扩展。
    """
    if tax is None:
        tax = TaxParams()
    rev = np.broadcast_to(np.asarray(yearly_revenue, dtype=float), (life_years,)).copy()
    opex = np.broadcast_to(np.asarray(yearly_opex, dtype=float), (life_years,)).copy()

    ebit = rev - opex                     # 息税前经营净收益
    # 直线折旧（年限通常短于项目寿命）
    depreciation = straight_line_depreciation(capex, tax.depreciation_years, life_years)

    debt = capex * debt_ratio             # 贷款本金
    equity = capex - debt                 # 自有资金

    if debt > 0 and loan_years > 0:
        loan = build_loan_schedule(debt, loan_rate, loan_years)   # 生成摊还表
        interest = np.zeros(life_years)
        principal_repay = np.zeros(life_years)
        n = min(loan_years, life_years)    # 还款期不超过项目寿命
        interest[:n] = loan.interest[:n]   # 把贷款期内的利息填入项目寿命数组
        principal_repay[:n] = loan.principal_paid[:n]
    else:
        loan = None
        interest = np.zeros(life_years)
        principal_repay = np.zeros(life_years)

    # 应税利润 = 经营净收益 - 折旧 - 利息
    taxable = ebit - depreciation - interest
    if not tax.allow_loss_carryforward:
        tax_base = np.maximum(taxable, 0.0)   # 不允许结转：亏损年份税基取 0
    else:
        # 允许结转：负的应税利润累积到以后年度抵扣
        tax_base = np.zeros(life_years)
        carry = 0.0
        for t in range(life_years):
            v = taxable[t] + carry
            if v > 0:
                tax_base[t] = v           # 抵扣完历史亏损后的应税部分
                carry = 0.0
            else:
                carry = v                 # 继续累积可结转亏损
    income_tax = tax_base * tax.income_tax_rate   # 股东口径所得税

    # 全投资口径的所得税：应税利润**不含利息**（利息是融资带来的，
    # 计入全投资口径会把税盾错误地算成项目本身收益）。
    taxable_project = ebit - depreciation
    if not tax.allow_loss_carryforward:
        tax_base_project = np.maximum(taxable_project, 0.0)
    else:
        tax_base_project = np.zeros(life_years)
        carry = 0.0
        for t in range(life_years):
            v = taxable_project[t] + carry
            if v > 0:
                tax_base_project[t] = v
                carry = 0.0
            else:
                carry = v
    income_tax_project = tax_base_project * tax.income_tax_rate   # 全投资口径所得税

    # 股东现金流：经营净收益 - 利息 - 本金 - 所得税（含利息的税盾，用带利息的所得税）
    equity_cf_years = ebit - interest - principal_repay - income_tax
    # 第 0 年为自有资金投入
    equity_cashflow = np.concatenate(([-equity], equity_cf_years))

    # 全投资现金流：经营净收益 - 所得税（不含融资影响，税基也不含利息）
    project_cf_years = ebit - income_tax_project
    # 第 0 年为全额投资
    project_cashflow = np.concatenate(([-capex], project_cf_years))

    return FinanceResult(
        ebit=ebit,
        depreciation=depreciation,
        interest=interest,
        taxable_income=taxable,
        income_tax=income_tax,
        equity_cashflow=equity_cashflow,
        project_cashflow=project_cashflow,
        equity_investment=float(equity),
        debt=float(debt),
        equity_npv=_npv(equity_cashflow, discount_rate),
        equity_irr=irr(equity_cashflow),
        equity_payback=payback_period(equity_cashflow),
        project_npv=_npv(project_cashflow, discount_rate),
        project_irr=irr(project_cashflow),
        loan=loan,
    )


@dataclass
class LeverageComparison:
    """有杠杆 vs 无杠杆的对比（便于看板/报告展示）。"""

    no_debt: FinanceResult
    with_debt: FinanceResult
    equity_irr_gain: float       # 杠杆带来的权益 IRR 增量
    equity_npv_gain: float


def compare_leverage(
    *,
    capex: float,
    yearly_revenue: np.ndarray,
    yearly_opex: np.ndarray,
    discount_rate: float,
    life_years: int,
    debt_ratio: float = 0.7,
    loan_rate: float = 0.045,
    loan_years: int = 15,
    tax: TaxParams | None = None,
) -> LeverageComparison:
    """对比"全自有资金"与"含债务杠杆"两种融资结构的股东回报。"""
    common = dict(
        capex=capex,
        yearly_revenue=yearly_revenue,
        yearly_opex=yearly_opex,
        discount_rate=discount_rate,
        life_years=life_years,
        loan_rate=loan_rate,
        loan_years=loan_years,
        tax=tax,
    )
    no_debt = compute_financed_cashflow(debt_ratio=0.0, **common)       # 全自有资金
    with_debt = compute_financed_cashflow(debt_ratio=debt_ratio, **common)  # 含杠杆
    return LeverageComparison(
        no_debt=no_debt,
        with_debt=with_debt,
        # 杠杆带来的权益回报增量（IRR 与 NPV 分别相减）
        equity_irr_gain=with_debt.equity_irr - no_debt.equity_irr,
        equity_npv_gain=with_debt.equity_npv - no_debt.equity_npv,
    )
