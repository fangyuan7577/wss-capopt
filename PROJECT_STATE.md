# PROJECT_STATE — 项目当前状态（交接用）

> 初始化于自动改进循环启动时（种子文档，由只读审计生成）。**易腐烂字段（HEAD / 用例数 / 覆盖率）每轮前重新核对。**
> 核对命令：`git log --oneline -1`、`.venv\Scripts\python.exe -m pytest -q`、`.venv\Scripts\python.exe -m ruff check src tests`

## 1. 项目定位

《wss-capopt —— 风光储综合能源容量规划与运行优化》：给定风光资源与负荷，做风光储容量规划、运行调度（规则 / MPC / 两阶段随机）与经济性评估（LCOE / NPV / IRR / 回收期）。
形态：Python 库 + CLI（8 子命令：run / scan / optimize / compare / mc / export / real / sam）+ Streamlit 看板工程原型。核心是容量-运行联合 MILP（0-1 投资 + 代表日 + CRF 年化）+ PyPSA 对标 + 内部自洽校验。

## 2. 当前状态

| 项 | 值 |
|---|---|
| 版本 | `1.1.0`（`pyproject.toml` / `__init__.__version__` / README 三处一致） |
| 分支 | `main`（工作区应保持干净） |
| 测试 | **217 用例（216 passed + 1 skipped）**，skip 为需网络（`WSS_ALLOW_NET=1`） |
| 覆盖率 | **约 84%**（`--cov-fail-under=75` 在 CI 强制；`cli.py` 79%、`charts.py` 100%、`load.py` 87%） |
| 代码规模 | 约 36 个源文件 / 约 5400 行有效代码；27 个 `test_*.py` + conftest |
| 环境 | 项目内 `.venv/`（Python 3.13 + pytest 9.2.0）；命令见下 |
| CI | 有（lint + test 3.10/3.11/3.12） |
| 基线自检 | `pytest -q` 全绿、`ruff check src tests` 全绿、`compileall src` 通过、无 `\ufffd` |

## 3. 关键口径（详见 docs/FORMULAS.md 与 README）

- 单位契约：功率 MW、能量 MWh、电价 元/kWh、金额 元。
- 折现期约定 t=1..n（历史踩坑点，改动须拍板）。
- 已知简化：不允许亏损结转、折旧默认 20 年、股东/全投资同折现率。
- 真实数据北京风电 CF≈0.13、光伏≈0.15、LCOE≈0.47 元/kWh（与合成数据差距大，正常但需暴露）。

## 4. 目录 / 关键文件

```
src/wss_capopt/config.py            物理常量与默认经济参数 ★需授权
src/wss_capopt/models/              wind / pv / load / storage 物理口径 ★需授权
src/wss_capopt/economics/metrics.py LCOE/NPV/IRR/回收期（折现期约定）★需授权
src/wss_capopt/optimization/        joint_opt.py（CRF/代表日/SOC/惩罚）、milp.py ★需授权
src/wss_capopt/pipeline/__init__.py 端到端编排；_build_cashflow ★需授权（含 D3）
src/wss_capopt/strategies/          规则/MPC/两阶段随机
src/wss_capopt/dispatch/            调度
src/wss_capopt/uncertainty/         蒙特卡洛 / 敏感性
src/wss_capopt/validation/          PyPSA / windpowerlib / 内部自洽 / sam_compare.py（约547行）
src/wss_capopt/viz/dashboard.py     Streamlit 看板（coverage 显示 0%）
src/wss_capopt/cli.py               CLI 8 子命令（覆盖率约 49%）
tests/                              27 个 test_*.py
docs/FORMULAS.md / VALIDATION.md / SELF_CHECK.md / DEVELOPMENT.md
```

## 5. 自动改进循环进展

- 第 1 轮（2026-12-27）：**补 CLI 参数解析与摘要纯函数覆盖**——`tests/test_cli.py` 新增 13 用例
  （8 子命令参数解析 + 错误分支 + `_float_list`/`_pretty_summary`/`_pretty_mc`），不触发求解器；
  `cli.py` 行覆盖 59%→68%，测试 163→176（175 passed + 1 skipped）。纯测试，无语义变化。
- 第 2 轮（2026-12-27）：**`battery_life_degradation` 补测试 + FORMULAS 追溯**——新增
  `tests/test_storage_life.py` 7 用例（线性/零循环/5% 封顶/不除零/单调/值域）；FORMULAS 储能表
  「循环寿命折算」测试列由「待补」指向真实用例，并注明「库里有、未接入主流程」。测试 176→183。
  纯测试/文档，未改 `models/storage.py` 实现（接入/删除仍待用户拍板）。
- 第 3 轮（2026-12-27）：**尾流模型 + 需量电费补测试**——新增 `tests/test_wake_and_demand.py` 13 用例，
  覆盖 `wake_deficit_gaussian` / `farm_wind_speeds` / `peak_demand_charge`；FORMULAS 补 3 行追溯
  （均注明「未接入主流程」）。测试 183→196。纯测试/文档，未改实现。
  ⚠ **待拍板缺陷**：`wake_deficit_gaussian` 近场（x≈0）未归一化钳位，形心亏损可 >1（x=150m,r=0 得 1.1056）；
  函数未接入主流程，测试仅对 x≥1D 有效域设不变量，修（钳位 <1）属 `models/wind.py` 需授权改动。
- 第 4 轮（2026-12-27，**经用户授权改动需授权清单文件**）：**尾流缺陷修复 + 三个函数接入主流程**
  - 修复 `wake_deficit_gaussian` 近场亏损 >1 → 钳位 `[0,1)`；
  - `TurbineSpec.enable_wake=True` 时 `run_scenario` 用 `farm_wind_speeds` 叠加尾流（默认关闭）；
  - `demand_charge_per_mw_year>0` 时 `peak_demand_charge` 计入年成本；`storage_degradation_cost_per_mwh>0`
    时 `battery_life_degradation`（按年放电量/容量折循环）计入年成本；默认 0 既有数值不变。
  - 改动：`config.py`、`models/wind.py`、`pipeline/__init__.py`（含 `_build_cashflow`）、`pipeline/real.py`、
    `optimization/capacity_scan.py`、`viz/dashboard.py`、`models/storage.py`（docstring）；新增 `tests/test_pipeline_integration.py`。
  - 测试 196→204（新增 `tests/test_pipeline_integration.py` 7 用例 + `test_wake_and_demand.py` 1 近场钳位用例）。
- 第 5 轮（2026-12-27）：**补 `cmd_scan` 端到端冒烟 + CLI 进度回调覆盖**——`tests/test_cli.py` 增 4 用例
  （极小网格 scan JSON、两个进度回调 tty/非 tty 分支）；`cli.py` 行覆盖 **68%→79%**；测试 204→208。
  纯测试，无语义变化。
- 第 6 轮（2026-12-27）：**补 `viz.charts` 未测公开函数**——`tests/test_charts.py` 增 4 用例
  （`revenue_waterfall`、`curtailment_profile` 截断/短序列）；`viz/charts.py` 行覆盖 **78%→100%**；
  总覆盖率 82%→83%；测试 208→211。纯测试，无语义变化。
- 第 7 轮（2026-12-27）：**补 `models/load.py` 未覆盖分支**——`tests/test_load.py` 增 3 用例
  （`TOUTariff.price_series` 月份筛选、`load_from_csv` 正常/缺列报错）；`models/load.py` 行覆盖
  **77%→87%**；总覆盖率 83%→84%；测试 211→214。纯测试，无语义变化。
- 第 8 轮（2026-12-27，CI 修复）：**vendor powerpath-core 修 CI ImportError**——`074e040` 让
  `economics/metrics.py` 顶层 import 本地包 `powerpath_core`，但该包不在 PyPI、`pyproject.toml` 未声明、
  CI 不安装 → test (3.11) Run tests exit 2。修法：vendor `_vendor/powerpath_core`（MIT），
  metrics 优先外部、缺失回退；新增 `tests/test_vendor_core.py` 3 用例。测试 214→217。
- 已登记口径缺陷（**须授权不得自动改**）：`pipeline/__init__.py::_build_cashflow` 的 `yearly_revenue`
  恒为常数而 `annual_energy` 逐年 0.5% 衰减 → NPV 现金流与 LCOE 分母口径不一致。

## 6. 功能实现程度（如实，别夸大）

| 功能 | 状态 |
|---|---|
| 风光/负荷/储能核心模型、容量扫描 + 联合 MILP、规则/MPC/两阶段随机 | ✅ 真接入 |
| 融资税务 / 环境收益 / 并网容量约束 / UC | ✅ 真接入（后三者可选开关） |
| PyPSA / windpowerlib / 内部自洽 / SAM 对标 | ✅ 真能跑（SAM 仅缺实际输出 CSV） |
| 蒙特卡洛 / 敏感性龙卷风 | ✅ 已接入（仅「固定容量+规则策略」；资源/负荷为合成数据） |
| 储能循环成本 | ❌ 完全未实现（连参数都没有） |
| 储能需量管理、峰谷套利 | ⚠ `peak_demand_charge()` 已接入经济段（开关 `demand_charge_per_mw_year`，默认 0）；削峰策略未做 |
| 风电尾流、风场聚合 | ✅ `farm_wind_speeds` 已接入 `run_scenario`（开关 `TurbineSpec.enable_wake`，默认关闭）；单排布局简化 |
| 储能容量衰减成本 | ⚠ `battery_life_degradation` 已接入经济段（开关 `storage_degradation_cost_per_mwh`，默认 0）；仍是单年模型，未做逐年容量递减 |
| 负荷 CSV 导入、分时电价 | ⚠ 函数在，未接入调度 |

## 7. 待办 / 可继续方向

- CLI 覆盖率提升（第 1 轮已 59%→68%，仍可继续加 scan/optimize 低算例冒烟）。
- 第 4 轮接入项全为**可选开关（默认关闭）**：是否把需求电费/衰减成本/尾流设为默认开启，需用户拍板。
- 衰减魔法数 0.005 改引用 `config` 常量（数值不变，但触 `config.py` 需先问）。
- dashboard coverage 采集修正；sam_compare.py 拆分（风险中）。
- 储能循环成本 / 需量管理策略接入；真实数据同源 mc（新功能）。
