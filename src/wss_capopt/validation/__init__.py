"""对标验证子包.

    benchmark   外部交叉校验：解析算例 + PyPSA + windpowerlib → docs/VALIDATION.md
    self_check  内部自洽校验：能量守恒 / SOC / 弃电率 / LCOE-NPV-IRR / 规则基线
    sam_compare SAM 对标接口（占位，待外部输入）
"""

from .benchmark import (
    ValidationReport,
    analytic_battery_arbitrage,
    analytic_no_storage,
    ensure_ascii_tempdir,
    pypsa_crosscheck,
    run_validation,
    to_markdown,
)
from .self_check import (
    CheckItem,
    SelfCheckReport,
    check_curtailment_consistency,
    check_energy_conservation,
    check_lcoe_npv_irr_consistency,
    check_soc_bounds,
    fixed_capacity_battery_baseline,
    fixed_capacity_rule_baseline,
    run_self_checks,
)

__all__ = [
    # benchmark
    "ValidationReport",
    "analytic_battery_arbitrage",
    "analytic_no_storage",
    "ensure_ascii_tempdir",
    "pypsa_crosscheck",
    "run_validation",
    "to_markdown",
    # self_check
    "CheckItem",
    "SelfCheckReport",
    "check_curtailment_consistency",
    "check_energy_conservation",
    "check_lcoe_npv_irr_consistency",
    "check_soc_bounds",
    "fixed_capacity_battery_baseline",
    "fixed_capacity_rule_baseline",
    "run_self_checks",
]
