# NEXT_PROMPT — 下一轮唯一目标

> 规则：每轮结束前复盘摩擦点并重写本文件；删除已完成/过时项；硬约束永远保留；本文件 ≤ 60 行。

## 唯一主目标
**补 `cli.py::cmd_scan` 端到端冒烟**（当前 `cli.py` 未覆盖的最大单块：117–140 行）。
**注意：第 4 轮已把尾流（`TurbineSpec.enable_wake`）/需量电费（`demand_charge_per_mw_year`）/
储能衰减成本（`storage_degradation_cost_per_mwh`）接入主流程（默认关闭），下一步可考虑 CLI 暴露这些开关。**
`cmd_scan` 用 `capacity_scan`（规则调度网格扫描，**不涉 MILP/求解器**），可用极小网格在秒级跑通。

- 现状：`build_parser` 的 scan 参数解析已测，但 `cmd_scan` 函数体（生成基准出力→网格扫描→打印最优 JSON）未覆盖。
- 做法：在 `tests/test_cli.py` 加 1 个用例：`main(["scan","--wind","0,10","--pv","0","--battery","0"])`，
  断言 rc==0、stdout 为可解析 JSON、含 `wind_mw`/`npv` 等 `CapacityPoint` 字段。
- 边界：**不要跑 optimize（MILP 会慢/依赖 highspy）**；scan 网格保持 ≤3 个点、单点最快。

## 验收标准（可量化）
1. 新增 1 个 `cmd_scan` 端到端用例，`cli.py` 行覆盖率较 68% 继续提升（目标 ≥ 75%）。
2. `.venv\Scripts\python.exe -m pytest -q` 全绿（用例数 ≥ 197）；ruff 全绿；`compileall src` 通过；无 `\ufffd`。
3. 若 scan 冒烟 >15s 属超预期，改用更小网格或标记慢测；不引入外部服务。

## 次目标（最多 2 个）
- 次 1：调研 `viz/charts.py` 是否仍有未测公开函数（仅调研，补测不触授权文件）。

## 已知风险
- scan 内部会调用 `run_scenario` 生成 1 年逐时基准（8760 步，秒级）；网格 3 点 × 每点规则调度，注意总时长。
- 若因慢而不稳，可退化为「只断言 parser + monkeypatch run_scenario/capacity_scan」的轻量测试。

## 禁止事项（硬约束，不得删除）
- 不修改 pv-calc、scada-platform；不整仓扫描无关目录；单文件 > 400 行先局部读。
- 中文源码 UTF-8；禁止 PowerShell 批量替换 / Set-Content 改中文；禁止 `\ufffd`；编码核对用 Python 读字节。
- 单位契约写死：功率 MW、能量 MWh、电价 元/kWh、金额 元；不同量纲相加前先统一。
- **禁改核心（需用户授权）**：`config.py`、`models/wind.py`、`models/pv.py`、`models/load.py`、`models/storage.py`、`economics/metrics.py`、`optimization/joint_opt.py`、`optimization/milp.py`、`pipeline/__init__.py`（`_build_cashflow`）。
- 已登记口径缺陷（未授权不得改）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue` 恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。
- 待授权缺陷（第 3 轮登记）：`models/wind.py::wake_deficit_gaussian` 近场未钳位（形心亏损可 >1），修须授权。
- 不主动 git push、不自动发 Release（默认只本地 commit）。
- 测试不全绿 / ruff 不过不进入下一功能；失败只输出摘要并自修，最多 3 轮。
- 只开 1 个主目标；新增测试断言按正确行为写，禁止删用例/改断言凑绿。
