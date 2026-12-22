"""中立的数据类：跨层共享的简单容器.

放在这里是为了避免反向依赖——`Scenario` 同时被 `strategies`（两阶段随机策略）
与 `uncertainty`（场景生成/缩减）使用，若定义在 `strategies` 里，则
`uncertainty -> strategies` 形成"工具层依赖策略层"的不合理方向。

本模块只依赖 numpy，无任何副作用，任何层都可安全导入。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Scenario:
    """随机规划中的单个场景（概率 + 时序）。"""

    weight: float          # 场景概率权重
    wind_mw: np.ndarray    # 该场景风电逐时出力（MW）
    pv_mw: np.ndarray      # 该场景光伏逐时出力（MW）
    load_mw: np.ndarray    # 该场景逐时负荷（MW）
