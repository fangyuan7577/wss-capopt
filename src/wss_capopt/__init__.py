"""wss-capopt —— 风光储综合能源容量规划与运行优化平台.

新旗舰项目：规划 (planning) + 调度 (dispatch) + 经济 (economics) + 风险 (risk)
一体的迷你工业级工具。

子包划分：
    models        物理与资源模型（风电 / 光伏 / 负荷 / 储能）
    economics     财务指标（LCOE / NPV / IRR / 回收期）
    dispatch      运行仿真与规则调度
    optimization  容量优化（MILP）与容量扫描
    strategies    运行策略（规则 / MPC 滚动 / 两阶段随机）
    uncertainty   不确定性（蒙特卡洛 / 敏感性）
    viz           交互相看板（Streamlit + Plotly）
    pipeline      端到端编排
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
