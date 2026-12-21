"""wss-capopt —— 风光储综合能源容量规划与运行优化.

给定风光资源与负荷，做容量规划 (planning)、运行调度 (dispatch)、
经济性评估 (economics) 与不确定性分析 (risk)。

子包划分：
    models        物理与资源模型（风电 / 光伏 / 负荷 / 储能）
    economics     财务指标（LCOE / NPV / IRR / 回收期）
    dispatch      运行仿真与规则调度
    optimization  容量优化（MILP）与容量扫描
    strategies    运行策略（规则 / MPC 滚动 / 两阶段随机）
    uncertainty   不确定性（蒙特卡洛 / 敏感性 / 场景生成）
    data_sources  真实数据接入（Open-Meteo 气象 / OPSD 负荷）
    validation    对标验证（解析算例 / PyPSA 交叉校验）
    viz           交互看板（Streamlit + Plotly）
    pipeline      端到端编排
"""

__version__ = "1.0.1"

__all__ = ["__version__"]
