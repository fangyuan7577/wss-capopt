"""场景生成与场景缩减（供两阶段随机规划使用）.

两阶段随机规划的标准流程：
    1) **生成**大量候选场景（风、光、负荷同时扰动，可含相关性）
    2) **缩减**：用 K-means 聚类把 N 个原始场景压成 K 个代表场景，
       簇内场景数 / N 即为该代表场景的概率权重
    3) 把 (代表场景, 权重) 交给 ``TwoStageStochasticStrategy`` 做追索调度

提供的接口：
    perturb_scenario     单场景扰动（风/光/荷按正态乘子）
    generate_scenarios   批量生成候选场景
    reduce_scenarios     聚类缩减（scikit-learn 可用时用 KMeans，否则用分位数采样兜底）
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..scenario import Scenario


# --------------------------------------------------------------------------- #
# 单场景扰动
# --------------------------------------------------------------------------- #
def perturb_scenario(
    wind_mw: np.ndarray,
    pv_mw: np.ndarray,
    load_mw: np.ndarray,
    rng: np.random.Generator,
    *,
    wind_cv: float = 0.10,
    pv_cv: float = 0.08,
    load_cv: float = 0.05,
    correlation: float = -0.3,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """生成一个扰动场景。

    用"整体乘子 + 少量逐时噪声"建模：整体乘子反映资源年际差异，
    逐时噪声反映短期波动。风-光整体乘子可按 ``correlation`` 负相关。
    """
    # 二元相关正态（风、光整体乘子）
    z = rng.standard_normal(3)   # 三个独立标准正态：风、光、荷
    z_w = z[0]
    # 用相关系数把光乘子与风乘子关联（负相关：风光互补）
    z_p = correlation * z[0] + np.sqrt(max(1 - correlation ** 2, 0.0)) * z[1]
    z_l = z[2]

    # 整体乘子，下限 0.05 防止出现极端小值
    w_mult = max(1.0 + wind_cv * z_w, 0.05)
    p_mult = max(1.0 + pv_cv * z_p, 0.05)
    l_mult = max(1.0 + load_cv * z_l, 0.05)

    # 逐时微扰（形状抖动）
    n = len(load_mw)
    w_noise = 1.0 + rng.normal(0.0, wind_cv * 0.15, n)
    p_noise = 1.0 + rng.normal(0.0, pv_cv * 0.15, n)
    l_noise = 1.0 + rng.normal(0.0, load_cv * 0.10, n)

    return (
        np.clip(np.asarray(wind_mw, float) * w_mult * w_noise, 0, None),
        np.clip(np.asarray(pv_mw, float) * p_mult * p_noise, 0, None),
        np.clip(np.asarray(load_mw, float) * l_mult * l_noise, 0, None),
    )


def generate_scenarios(
    wind_mw: np.ndarray,
    pv_mw: np.ndarray,
    load_mw: np.ndarray,
    n_scenarios: int = 200,
    *,
    seed: int = 42,
    **kwargs,
) -> list[Scenario]:
    """批量生成等概率候选场景（未缩减）。"""
    rng = np.random.default_rng(seed)
    scenarios: list[Scenario] = []
    for _ in range(n_scenarios):
        # 每个场景等概率（权重 1/n）
        w, p, ld = perturb_scenario(wind_mw, pv_mw, load_mw, rng, **kwargs)
        scenarios.append(Scenario(weight=1.0 / n_scenarios, wind_mw=w, pv_mw=p, load_mw=ld))
    return scenarios


# --------------------------------------------------------------------------- #
# 场景缩减（聚类）
# --------------------------------------------------------------------------- #
def _flatten(sc: Scenario) -> np.ndarray:
    # 把风/光/荷三段拼成一个长向量，作为聚类特征
    return np.concatenate([sc.wind_mw, sc.pv_mw, sc.load_mw])


def reduce_scenarios(
    scenarios: list[Scenario],
    k: int = 8,
    *,
    random_state: int = 0,
) -> list[Scenario]:
    """用 KMeans 把 N 个场景聚成 k 个代表场景，权重 = 簇占比。

    若无 scikit-learn，退回"按总发电量分位数抽样"的确定性兜底。
    """
    n = len(scenarios)
    if n <= k:
        # 场景数不足 k 个：全部保留，仅归一化权重
        total = sum(s.weight for s in scenarios) or n
        return [Scenario(weight=s.weight / total, wind_mw=s.wind_mw, pv_mw=s.pv_mw, load_mw=s.load_mw) for s in scenarios]

    X = np.vstack([_flatten(s) for s in scenarios])   # 特征矩阵 (n, 3T)

    try:
        from sklearn.cluster import KMeans
        from sklearn.preprocessing import StandardScaler

        # 标准化后聚类，避免量纲差异主导距离
        Xs = StandardScaler().fit_transform(X)
        km = KMeans(n_clusters=k, n_init=10, random_state=random_state).fit(Xs)
        labels = km.labels_   # 每个场景所属簇
        reps: list[Scenario] = []
        for c in range(k):
            idx = np.where(labels == c)[0]
            if len(idx) == 0:
                continue
            # 簇占比作为该代表场景的概率
            w = len(idx) / n
            # 代表场景 = 簇内各场景的逐时均值
            reps.append(
                Scenario(
                    weight=float(w),
                    wind_mw=np.mean([scenarios[i].wind_mw for i in idx], axis=0),
                    pv_mw=np.mean([scenarios[i].pv_mw for i in idx], axis=0),
                    load_mw=np.mean([scenarios[i].load_mw for i in idx], axis=0),
                )
            )
        # 权重归一化，保证和为 1
        total_w = sum(r.weight for r in reps)
        for r in reps:
            r.weight /= total_w
        return reps
    except ImportError:
        # 兜底：按总发电量分位数挑选 k 个场景
        score = np.array([s.wind_mw.sum() + s.pv_mw.sum() for s in scenarios])
        order = np.argsort(score)
        # 在排序后的序列上等间距取 k 个位置
        picks = np.linspace(0, n - 1, k).round().astype(int)
        reps = []
        for idx in np.unique(order[picks]):
            s = scenarios[int(idx)]
            reps.append(Scenario(weight=1.0 / len(picks), wind_mw=s.wind_mw, pv_mw=s.pv_mw, load_mw=s.load_mw))
        # 兜底同样归一化权重
        total_w = sum(r.weight for r in reps)
        for r in reps:
            r.weight /= total_w
        return reps


@dataclass
class ScenarioSet:
    """一组代表场景 + 概率权重。"""

    scenarios: list[Scenario]

    def __len__(self) -> int:
        return len(self.scenarios)

    @property
    def weights(self) -> np.ndarray:
        # 取各场景权重并归一化
        w = np.array([s.weight for s in self.scenarios], dtype=float)
        return w / w.sum()

    def expected(self, values: np.ndarray) -> float:
        """给定每个场景的标量结果，返回期望值。"""
        # 概率加权平均
        return float(np.sum(self.weights * np.asarray(values, dtype=float)))


def build_scenario_set(
    wind_mw: np.ndarray,
    pv_mw: np.ndarray,
    load_mw: np.ndarray,
    *,
    n_scenarios: int = 200,
    n_reduced: int = 8,
    seed: int = 42,
    **kwargs,
) -> ScenarioSet:
    """生成 + 缩减，返回可直接喂给两阶段随机规划的场景集。"""
    raw = generate_scenarios(wind_mw, pv_mw, load_mw, n_scenarios=n_scenarios, seed=seed, **kwargs)
    reps = reduce_scenarios(raw, k=n_reduced)
    return ScenarioSet(scenarios=reps)
