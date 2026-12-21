# 开发与架构说明

## 分层设计

```
config (参数/常量)
   │
models (wind / pv / load / storage)   ← 纯函数/轻状态，可单独测试
   │
dispatch (规则调度 / 能量平衡)          ← 输入风光荷 + 容量 → DispatchResult
   │
economics (LCOE/NPV/IRR)              ← 输入现金流 → 指标
   │
optimization (容量扫描 / MILP)         ← 调用 dispatch + economics
strategies (规则 / MPC / 随机)         ← 统一 DispatchStrategy 接口
uncertainty (蒙特卡洛 / 敏感性)        ← 包裹任意评估函数
   │
viz (Plotly/Streamlit) · pipeline (端到端) · cli
```

## 关键数据契约

- `DispatchResult`：逐时曲线 + 汇总指标（见 `dispatch/simulator.py`）。
- `CapacityPoint`：一个容量方案 + NPV/IRR/LCOE/弃电率/自给率（见 `optimization/capacity_scan.py`）。
- `CashFlowResult`：现金流与财务指标（见 `economics/metrics.py`）。

## 单位约定

| 量 | 单位 |
|---|---|
| 功率 | MW |
| 能量 | MWh |
| 时间步 | 1 h |
| 电价 | 元/kWh |
| 金额 | 元 |

## 测试

```bash
pytest -q
pytest -q --cov=wss_capopt --cov-report=term-missing
```

## 编码规范

- 行宽 120（ruff）。
- 模型层禁止依赖 UI；`viz` 只依赖 `plotly`，`dashboard` 只依赖 streamlit。
- 新增物理公式请同步 `docs/FORMULAS.md` 与对应测试。

## 后续扩展点

- `optimization/milp.py`：可加入机组启停全时段建模（当前 `unit_commitment=True` 仅互斥充放/购售）。
- `strategies/__init__.py`：两阶段随机的追索器若要换实现，需保持"不静默降级"（见 AGENTS 四.6）。
- `uncertainty`：`cli mc` 与看板「不确定性分析」区块已提供蒙特卡洛/龙卷风入口；后续可加二维相关性。
