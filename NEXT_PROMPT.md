# NEXT_PROMPT — 下一轮唯一目标

> 规则：每轮结束前复盘摩擦点并重写本文件；删除已完成/过时项；硬约束永远保留；本文件 ≤ 60 行。

## 唯一主目标
**给 `models/storage.py::battery_life_degradation` 补测试 + 更新 `docs/FORMULAS.md:39` 追溯行**
（该纯函数现「零测试」，FORMULAS 标「待补」；本轮只补测试与被测口径文档，**不改函数行为、不接入主流程**）。

- 现状：`battery_life_degradation(spec, cycles_per_year) = min(cycles_per_year / max(spec.cycle_life,1), 0.05)`，
  无任何测试引用，FORMULAS 储能表「循环寿命折算」测试列为「待补」。
- 做法：新增 `tests/test_storage_life.py`（或并入 `test_storage_dispatch.py`）覆盖：正常折算
  `cycles/cycle_life`、封顶 5% 分支、`cycle_life<=0` 不除零、单调性；把 FORMULAS L39 测试列改为真实用例名。
- 边界：**接入主流程 / 删除函数**的决定须用户拍板，本轮不做，只在文档注明「库里有、未接入」。

## 验收标准（可量化）
1. `battery_life_degradation` 至少 4 个断言用例，覆盖正常/封顶/不除零/单调。
2. `docs/FORMULAS.md` 储能表「循环寿命折算」测试列不再为「待补」，指向真实用例。
3. `.venv\Scripts\python.exe -m pytest -q` 全绿（用例数 ≥ 180）；ruff 全绿；`compileall src` 通过；无 `\ufffd`。
4. 不改 `models/storage.py` 的函数实现（仅可能加 docstring 说明「未接入」不改逻辑）。

## 次目标（最多 2 个）
- 次 1：dashboard 覆盖率采集修正排查（仅调研，动代码前先看是否需要触须授权文件）。

## 已知风险
- `battery_life_degradation` 所在 `models/storage.py` 属「需授权清单」——**本轮只加测试 + 改文档，不改其逻辑**；
  若发现实现有缺陷，先报告、不擅改。

## 禁止事项（硬约束，不得删除）
- 不修改 pv-calc、scada-platform；不整仓扫描无关目录；单文件 > 400 行先局部读。
- 中文源码 UTF-8；禁止 PowerShell 批量替换 / Set-Content 改中文；禁止 `\ufffd`；编码核对用 Python 读字节。
- 单位契约写死：功率 MW、能量 MWh、电价 元/kWh、金额 元；不同量纲相加前先统一。
- **禁改核心（需用户授权）**：`config.py`、`models/wind.py`、`models/pv.py`、`models/load.py`、`models/storage.py`、`economics/metrics.py`、`optimization/joint_opt.py`、`optimization/milp.py`、`pipeline/__init__.py`（`_build_cashflow`）。
- 已登记口径缺陷（未授权不得改）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue` 恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。
- 不主动 git push、不自动发 Release（默认只本地 commit）。
- 测试不全绿 / ruff 不过不进入下一功能；失败只输出摘要并自修，最多 3 轮。
- 只开 1 个主目标；新增测试断言按正确行为写，禁止删用例/改断言凑绿。
