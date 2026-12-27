# NEXT_PROMPT — 下一轮唯一目标

> 规则：每轮结束前复盘摩擦点并重写本文件；删除已完成/过时项；硬约束永远保留；本文件 ≤ 60 行。

## 唯一主目标
**补「库里有、未接入 pipeline」的纯函数测试**：`models/wind.py` 的尾流模型
（`wake_deficit_gaussian` / `farm_wind_speeds`）与 `models/storage.py::peak_demand_charge`。
（只加测试与被测口径文档，**不改这些函数的实现**；它们均未接入主流程，属独立工具。）

- 现状：`test_wind.py` 只测了 `wake_deficit_jensen` 随距离递减；gaussian 尾流、`farm_wind_speeds`
  （多机叠加、风向投影、上游判定）与 `peak_demand_charge` 无直接测试。
- 做法：新增 `tests/test_wake_and_demand.py`，覆盖：
  - `wake_deficit_gaussian`：中心亏损随下游距离递减、径向距离越远亏损越小、值域 [0,1)；
  - `farm_wind_speeds`：无上游时等于自由流、shape=(n_turbines, n_hours)、下风向机组风速 ≤ 自由流、
    `model="gaussian"` 与 `"jensen"` 均不崩且亏损非负；
  - `peak_demand_charge`：返回 (峰值, 峰值×单价)、空数组给 (0,0)。
- 边界：`wind.py` / `storage.py` 属「需授权清单」——**本轮只加测试 +（必要时）FORMULAS 追溯行，不改逻辑**。

## 验收标准（可量化）
1. 上述 3 个函数各至少 3 个断言用例，覆盖边界（空输入 / 无上游 / 两种尾流模型）。
2. `.venv\Scripts\python.exe -m pytest -q` 全绿（用例数 ≥ 188）；ruff 全绿；`compileall src` 通过；无 `\ufffd`。
3. 不改 `models/wind.py`、`models/storage.py` 的实现逻辑（仅测试与文档）。

## 次目标（最多 2 个）
- 次 1：dashboard 覆盖率采集是否可本地 measure（仅调研，不动须授权文件）。

## 已知风险
- 尾流/需量函数在授权清单文件内；若测试中发现实现缺陷，先报告用户、不擅改。

## 禁止事项（硬约束，不得删除）
- 不修改 pv-calc、scada-platform；不整仓扫描无关目录；单文件 > 400 行先局部读。
- 中文源码 UTF-8；禁止 PowerShell 批量替换 / Set-Content 改中文；禁止 `\ufffd`；编码核对用 Python 读字节。
- 单位契约写死：功率 MW、能量 MWh、电价 元/kWh、金额 元；不同量纲相加前先统一。
- **禁改核心（需用户授权）**：`config.py`、`models/wind.py`、`models/pv.py`、`models/load.py`、`models/storage.py`、`economics/metrics.py`、`optimization/joint_opt.py`、`optimization/milp.py`、`pipeline/__init__.py`（`_build_cashflow`）。
- 已登记口径缺陷（未授权不得改）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue` 恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。
- 不主动 git push、不自动发 Release（默认只本地 commit）。
- 测试不全绿 / ruff 不过不进入下一功能；失败只输出摘要并自修，最多 3 轮。
- 只开 1 个主目标；新增测试断言按正确行为写，禁止删用例/改断言凑绿。
