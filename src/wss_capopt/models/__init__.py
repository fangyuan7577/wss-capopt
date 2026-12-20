"""物理与资源模型子包.

    wind        风电：Weibull / 风切变 / 空气密度 / 功率曲线 / 尾流
    pv          光伏：POA / 温度 / 出力 / 衰减
    load        负荷：多类型模板 / 周末节假日 / CSV 导入 / 分时电价
    storage     储能：SOC / 效率 / 衰减 / 寿命 / 循环成本
"""
from . import pv, wind

__all__ = ["wind", "pv"]
