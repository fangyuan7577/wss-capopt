"""运行仿真与规则调度子包."""

from .simulator import DispatchResult
from .rules import simulate_rule_dispatch, dispatch_revenue

__all__ = ["DispatchResult", "simulate_rule_dispatch", "dispatch_revenue"]
