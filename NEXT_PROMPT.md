# NEXT_PROMPT — 下一轮唯一目标

> 规则：每轮结束前复盘摩擦点并重写本文件；删除已完成/过时项；硬约束永远保留；本文件 ≤ 60 行。

## 唯一主目标
**调查并修正 `viz/dashboard.py` 覆盖率恒为 0% 的采集问题**（PROJECT_STATE 待办项「dashboard coverage 采集修正」）。

- 现状：`tests/test_dashboard.py` 用 Streamlit `AppTest.from_file(DASH)` 跑看板，用例通过但
  `--cov` 报 `dashboard.py 0%`（164 行全未覆盖）。怀疑 AppTest 在独立线程/子进程里 exec 脚本，
  coverage 未追踪到；或 dashboard 被以脚本方式执行未计入。
- 做法：先在 `tests/test_dashboard.py` 或 `conftest.py` 做最小验证（打印 `sys.settrace` / coverage
  的 `get_data()` 是否含 dashboard.py），确定是「没被测到」还是「测了没采到」。
- 若确认是采集问题：改测试/coverage 配置让 dashboard 被计入（**不触授权文件**，dashboard.py 属 viz 层）。
- 若无法在不引入重型依赖的前提下修复：记录结论到 PROJECT_STATE，并把下一轮目标切换到
  「补 `validation/sam_compare.py` 未覆盖分支（76%）」。

## 验收标准（可量化）
1. 给出根因结论（1-2 句）并写进 PROJECT_STATE；若可修，则 dashboard.py 覆盖率 > 0%。
2. `.venv\Scripts\python.exe -m pytest -q` 全绿（用例数 ≥ 214）；ruff 全绿；`compileall src` 通过；无 `\ufffd`。
3. 不引入新依赖；不修改 `viz/dashboard.py` 核心逻辑（除非确属修复）。

## 次目标（最多 2 个）
- 次 1：继续补 `validation/sam_compare.py`（76%）未覆盖分支的纯函数测试。

## 已知风险
- AppTest + coverage 的交互可能依赖 streamlit 版本；若改 conftest 需确认不影响其它 214 用例。
- 本地跑 `--cov=wss_capopt.viz.dashboard` 偶发 numpy 「cannot load module more than once per process」
  （全量 `--cov=wss_capopt` 时正常）——若遇此错改用全量覆盖率口径，不要反复重试。

## 禁止事项（硬约束，不得删除）
- 不修改 pv-calc、scada-platform；不整仓扫描无关目录；单文件 > 400 行先局部读。
- 中文源码 UTF-8；禁止 PowerShell 批量替换 / Set-Content 改中文；禁止 `\ufffd`；编码核对用 Python 读字节。
- 单位契约写死：功率 MW、能量 MWh、电价 元/kWh、金额 元；不同量纲相加前先统一。
- **禁改核心（需用户授权）**：`config.py`、`models/wind.py`、`models/pv.py`、`models/load.py`、`models/storage.py`、`economics/metrics.py`、`optimization/joint_opt.py`、`optimization/milp.py`、`pipeline/__init__.py`（`_build_cashflow`）。
- 已登记口径缺陷（未授权不得改）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue` 恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。
- 不主动 git push、不自动发 Release（默认只本地 commit）。
- 测试不全绿 / ruff 不过不进入下一功能；失败只输出摘要并自修，最多 3 轮。
- 只开 1 个主目标；新增测试断言按正确行为写，禁止删用例/改断言凑绿。
