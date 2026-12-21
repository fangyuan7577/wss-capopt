"""可视化：Plotly 图表 + Streamlit 看板.

    charts    纯 Plotly 图（容量扫描热力图 / 逐时能量流 / 收益瀑布 / 弃电统计 / 敏感性龙卷风 / NPV 分布）
    dashboard Streamlit 应用入口

charts 仅依赖 plotly + numpy，可在 notebook 或 pytest 中直接调用生成 PNG/HTML。
"""
from .charts import (
    capacity_heatmap,
    curtailment_profile,
    dispatch_profile,
    npv_distribution,
    revenue_waterfall,
    tornado_chart,
)

__all__ = [
    "capacity_heatmap",
    "dispatch_profile",
    "revenue_waterfall",
    "curtailment_profile",
    "tornado_chart",
    "npv_distribution",
]
