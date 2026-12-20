"""经济性指标子包.

    metrics  税前、全自有资金口径：LCOE / NPV / IRR / 回收期
    finance  可选扩展：债务杠杆、等额本息摊还、折旧税盾、所得税
"""

from .finance import (
    FinanceResult,
    LeverageComparison,
    LoanSchedule,
    TaxParams,
    annuity_payment,
    build_loan_schedule,
    compare_leverage,
    compute_financed_cashflow,
    straight_line_depreciation,
)
from .metrics import (
    CashFlowResult,
    compute_cashflow,
    discounted_payback_period,
    irr,
    lcoe,
    payback_period,
)

__all__ = [
    # metrics
    "CashFlowResult",
    "compute_cashflow",
    "discounted_payback_period",
    "irr",
    "lcoe",
    "payback_period",
    # finance
    "FinanceResult",
    "LeverageComparison",
    "LoanSchedule",
    "TaxParams",
    "annuity_payment",
    "build_loan_schedule",
    "compare_leverage",
    "compute_financed_cashflow",
    "straight_line_depreciation",
]
