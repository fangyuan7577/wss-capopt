# NEXT_PROMPT — 下一轮唯一目标

> 初始化于自动改进循环启动时（种子文档，由只读审计生成）。
> 规则：每轮结束前复盘摩擦点并重写本文件；删除已完成/过时项；硬约束永远保留；本文件 ≤ 60 行。

## 唯一主目标
**补 CLI 冒烟测试，守住 stdout JSON 契约**（`src/wss_capopt/cli.py` 覆盖率约 49%）。

- 现状：8 个子命令（run / scan / optimize / compare / mc / export / real / sam）与错误分支大量未覆盖，重构易无声破坏 stdout JSON 输出。
- 做法：在 `tests/test_cli.py` 对 `build_parser()` 各子命令做参数解析冒烟（含 `--json`、`--export-limit/--import-limit`、未知策略报错 `SystemExit`），**不依赖求解器、不真跑长算例**。

## 验收标准（可量化）
1. `tests/test_cli.py` 新增用例覆盖每个子命令至少 1 次参数解析 + 1 次错误分支。
2. `cli.py` 覆盖率较现状 49% 明显提升（目标 ≥ 60%，以 `pytest --cov` 实测为准）。
3. `.venv\Scripts\python.exe -m pytest -q` 全绿（用例数 ≥ 163）；`-m ruff check src tests` 全绿；`compileall src` 通过；无 `\ufffd`。
4. 不改任何 stdout JSON 字段名（对外契约）。

## 次目标（最多 2 个）
- 次 1：`pipeline/__init__.py:114-117` 发电量衰减魔法数 `0.005` 改为引用 `config` 常量（**数值不变**，纯可追溯；若需新增常量，因触 `config.py` 须先问）。
- 次 2：`battery_life_degradation` 补测试 + 更新 `docs/FORMULAS.md:39` 追溯行（**接入主流程或删除的决定先问用户**）。

## 已知风险
- CLI 若真触发求解器会慢/依赖 highspy；冒烟测试必须只测参数解析与错误分支，不进入求解。
- 若提 `config` 常量，触「需授权清单」，须停下问用户，不得擅自新增。

## 禁止事项（硬约束，不得删除）
- 不修改 pv-calc、scada-platform；不整仓扫描无关目录；单文件 > 400 行先局部读。
- 中文源码 UTF-8；禁止 PowerShell 批量替换 / Set-Content 改中文；禁止 `\ufffd`；编码核对用 Python 读字节。
- 单位契约写死：功率 MW、能量 MWh、电价 元/kWh、金额 元；不同量纲相加前先统一。
- **禁改核心（需用户授权）**：`config.py`、`models/wind.py`、`models/pv.py`、`models/load.py`、`models/storage.py`、`economics/metrics.py`、`optimization/joint_opt.py`、`optimization/milp.py`、`pipeline/__init__.py`（`_build_cashflow`）。
- 已登记口径缺陷（未授权不得改）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue` 恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。
- 不主动 git push、不自动发 Release（默认只本地 commit）。
- 测试不全绿 / ruff 不过不进入下一功能；失败只输出摘要并自修，最多 3 轮。
- 只开 1 个主目标；新增测试断言按正确行为写，禁止删用例/改断言凑绿。
