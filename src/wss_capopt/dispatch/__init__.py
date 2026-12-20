"""运行仿真与规则调度子包."""

from .rules import dispatch_revenue, simulate_rule_dispatch
from .simulator import DispatchResult

__all__ = ["DispatchResult", "simulate_rule_dispatch", "dispatch_revenue"]
