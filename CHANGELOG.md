# 更新日志（CHANGELOG）

本文件记录 wss-capopt 的累计变更；每个版本的对外发布说明另见 `releases/<tag>.md`。
版本号遵循 `MAJOR.MINOR.PATCH`，与 `pyproject.toml`、`src/wss_capopt/__init__.py` 保持一致。

---

## [Unreleased]

### 修复

- **CI 收集期 ImportError：powerpath-core 未声明为依赖、CI 未安装**（v1.1.0 推后 CI 红）：
  `074e040` 让 `economics/metrics.py` 顶层 `from powerpath_core import ...`，但 powerpath-core
  是工作区本地 editable 包（不在 PyPI、不在 GitHub），`pyproject.toml` 没声明、CI 不安装。
  修法：把 powerpath-core 0.1.0 的纯财务内核 **vendor** 进 `src/wss_capopt/_vendor/powerpath_core/`
  （含 MIT LICENSE 与 VENDORED.md 说明），`metrics.py` 优先用外部 `powerpath_core`，
  `ImportError` 时回退到随包副本；新增 `tests/test_vendor_core.py` 3 用例守护两份逐值等价。
  测试 214→217，ruff/compileall 全绿。

---

## [1.1.0] - 2026-12

### 变更

- **第 7 轮（纯测试，无语义变化）：补 `models/load.py` 未覆盖分支**：
  `tests/test_load.py` 新增 3 用例——`TOUTariff.price_series(month_of_hour=)` 峰月份筛选
  （非峰月全平段 / 峰月峰时段取峰价）、`load_from_csv` 正常读列与缺列 `ValueError`。
  `models/load.py` 行覆盖 **77% → 87%**；总覆盖率 83%→84%。验证：`pytest` 214 用例
  （213 passed + 1 skipped）、ruff 全绿、`compileall src` 通过。
- **第 6 轮（纯测试，无语义变化）：补 `viz.charts` 未测公开函数覆盖**：
  `tests/test_charts.py` 新增 4 用例——`revenue_waterfall`（waterfall 轨迹 + 三项 measure +
  初始投资/累计净收益数值自洽）、`curtailment_profile`（bar 轨迹、`n_hours` 截断、短序列不越界）。
  `viz/charts.py` 行覆盖 **78% → 100%**；总覆盖率 82%→83%。验证：`pytest` 211 用例
  （210 passed + 1 skipped）、ruff 全绿、`compileall src` 通过。
- **第 5 轮（纯测试，无语义变化）：补 `cmd_scan` 端到端 + CLI 进度回调覆盖**：
  `tests/test_cli.py` 新增 4 用例——`cmd_scan` 极小网格（wind 0/10、pv 0、battery 0）端到端输出
  `CapacityPoint` JSON（不涉 MILP）；`_make_scan_progress` / `_make_strategy_progress` 的 tty 分支
  写入与非 tty 静默分支。`cli.py` 行覆盖 **68% → 79%**（+11pp，超 75% 目标）。
  验证：`pytest` 208 用例（207 passed + 1 skipped）、ruff 全绿、`compileall src` 通过。
- **第 4 轮（经用户授权改动需授权清单文件）：尾流缺陷修复 + 三个「库里有、未接入」函数接入主流程**
  - **修复 `models/wind.py::wake_deficit_gaussian` 近场亏损 >1**：钳位到 `[0, 1)`（`_WAKE_DEFICIT_MAX`），
    修复 x=150m,r=0 得 1.1056 物理不可能值；`tests/test_wake_and_demand.py` 增补近场钳位用例。
  - **接入 `farm_wind_speeds` 尾流**：`TurbineSpec` 新增 `enable_wake / n_turbines / wake_spacing_d / wind_dir_deg`；
    `run_scenario` 在 `enable_wake=True` 时按单排机位叠加尾流亏损（**默认关闭，既有数值不变**）；
    看板新增尾流开关。
  - **接入 `peak_demand_charge`**：`EconomicParams.demand_charge_per_mw_year`（默认 0）；
    `_build_cashflow` 与 `capacity_scan::evaluate_capacity_point` 在单价>0 时把峰值×单价计入年成本。
  - **接入 `battery_life_degradation`**：`EconomicParams.storage_degradation_cost_per_mwh`（默认 0）；
    按 `年放电量/储能容量` 得年等效循环次数 → 衰减率 → 衰减成本计入年成本。
  - 上述两项新成本默认=0 时对既有 NPV/IRR/LCOE 数值无影响；`ScenarioResult.summary()` 新增
    `peak_demand_mw / demand_charge_yuan / battery_annual_cycles / battery_degradation_rate /
    battery_degradation_cost_yuan` 披露明细；`_build_cashflow` 返回值扩展为 6 元组（3 处调用同步）。
  - 验证：`pytest` 204 用例（203 passed + 1 skipped）全绿、`ruff check src tests` 全绿、`compileall src` 通过、无 `\ufffd`。
    新增 `tests/test_pipeline_integration.py` 7 用例。
- **尾流模型与需量电费补测试 + FORMULAS 追溯（第 3 轮改进包，纯测试/文档，不改实现）**：
  新增 `tests/test_wake_and_demand.py` 13 个用例，覆盖 `models/wind.py::wake_deficit_gaussian`
  （随下游/径向距离递减、有效域值域）、`farm_wind_speeds`（单机=自由流、双模型不越自由流、
  顺风排列产生亏损、shape）、`models/storage.py::peak_demand_charge`（峰值×单价、空输入、零单价）。
  `docs/FORMULAS.md` 增补 Gaussian 尾流 / 多机叠加 / 需量电费三行追溯（均注明「未接入主流程」）。
  验证：`pytest` 196 用例（195 passed + 1 skipped）、`ruff check src tests` 全绿、`compileall src` 通过。
  > ⚠ 测试中发现（**未改，已登记待拍板**）：`wake_deficit_gaussian` 在近场（x≈0）未做归一化钳位，
  > 形心亏损可达 >1（如 x=150m,r=0 得 1.1056）。该函数未接入主流程，测试仅对 x≥1D 的有效域设不变量；
  > 若要修（钳位到 <1）属 `models/wind.py` 需授权改动，待用户决定。
- **`battery_life_degradation` 补测试 + FORMULAS 追溯（第 2 轮改进包，纯测试/文档，不改实现）**：
  新增 `tests/test_storage_life.py` 7 个用例，覆盖 `models/storage.py::battery_life_degradation` 的
  线性折算、零循环、5% 封顶、`cycle_life<=0` 不除零（含负值）、单调性、值域 [0,0.05]。
  `docs/FORMULAS.md` 储能表「循环寿命折算」测试列由「待补」改为指向真实用例，并注明「库里有、未接入主流程」
  （**接入/删除的决定仍待用户拍板，本轮不动实现**）。验证：`pytest` 183 用例（182 passed + 1 skipped）、
  `ruff check src tests` 全绿、`compileall src` 通过。
- **CLI 参数解析与摘要纯函数覆盖（第 1 轮改进包，纯测试，无语义变化）**：`tests/test_cli.py` 新增
  13 个用例，覆盖 `build_parser()` 8 个子命令（run / scan / optimize / compare / export / mc / real / sam）
  的参数解析、错误分支（缺子命令、未知子命令、sam 缺必填项 → `SystemExit`），以及 `_float_list` /
  `_pretty_summary` / `_pretty_mc` 三个人读摘要纯函数（含 IRR 异常大显示「—」、大额走「万元」分支）。
  仅做参数解析与纯函数断言，**不触发求解器、不进入长算例**。`cli.py` 行覆盖率 59% → 68%。
  验证：`pytest` 176 用例（175 passed + 1 skipped）、`ruff check src tests` 全绿、`compileall src` 通过。
  未改动任何 stdout JSON 字段名（对外契约不变）。
- **全量中文注释（纯注释，无语义变化）**：为 `src/wss_capopt` 下全部模块、`examples/` 三个示例、
  `scripts/fetch_opsd_load.py`、`scripts/sync_package_data.py` 及 `tests/test_pv.py`、`tests/test_wind.py`
  补充中文行内注释，说明关键变量、公式实现、分支与约束的物理/经济含义与单位口径。
  经 AST 对比确认未改动任何函数签名、公式、常数或对外数据结构（`DispatchResult` /
  `CapacityPoint` / `CashFlowResult` 字段不变）。
- 顺带修正 `examples/03_strategy_comparison.py` 一处 f-string 无占位符（ruff `F541`，等价改写）。
- 验证：`pytest` 162 passed + 1 skipped、`ruff check src tests examples scripts` 全绿、
  `self_check` 6 项全绿。

## [1.0.1] - 2026-12

### 新增

- **CLI `mc` 子命令 + `uncertainty/mc_driver.py`**：把 `uncertainty` 里此前只有库函数的
  蒙特卡洛 / 灵敏度龙卷风接到具体容量算例上，`cli mc` 直接输出 NPV/IRR 的 P10/P50/P90、
  NPV>0 概率与龙卷风排序（`--samples/--seed/--*-cv` 可调，`--json` 或重定向给机器读）。
  - `uncertainty/mc_driver.py::analyze_capacity_case()`：扰动风速/光伏/负荷/电价后
    **逐样本走 `pipeline.run_with_series` 重算**，与主流程同一套调度/现金流，不另立公式。
  - 基准 NPV 与 `run_scenario` 完全一致（`test_base_npv_matches_run_scenario` 守护）。
  - 只对「固定容量 + 规则策略」做不确定性分析；资源/负荷为 `run_scenario` 的合成数据（演示口径）。
- **看板「不确定性分析」区块**：滑块调样本数与扰动幅度，一键对当前容量方案出
  NPV P10/P50/P90、NPV>0 概率与 IRR 分位数，并画 NPV 分布直方图 + 灵敏度龙卷风。
  与 `cli mc` 共用 `uncertainty/mc_driver.py`，口径一致。
- **`viz.charts.npv_distribution()`**：蒙特卡洛 NPV 直方图。
- **CLI `compare` / `scan` 进度提示**：交互终端在 `stderr` 显示逐策略/逐网格进度
  （`\\r` 刷新）；非交互（管道/测试）静默，`stdout` 的 JSON 契约不变。
  - 支撑：`capacity_scan(progress_callback=...)` 每算完一个方案回调 `(done, total, point)`，
    供看板进度条与 CLI 进度提示复用（既有 `progress=True` 保留）。
- **同源数据对标**：用户可再上传与 SAM **同一套**的气象 / 负荷 CSV，平台据此重算我方出力，
  消除"合成气象 vs SAM 真实气象"的数据源差异，做到 apples-to-apples。
  - `data_sources/user_data.py`：`load_weather_csv` / `load_load_csv`，列名与单位自动识别
    （`ghi/shortwave`、`temp`、`wind+100`、`km/h`/`kw` 等），缺测插值、非负裁剪。
  - `sam_compare.run_ours_from_series()` / `compare_with_ours_same_source()`。
  - CLI `sam` 新增 `--weather-csv` / `--load-csv`；看板 SAM 区块新增「③ 可选：同源气象/负荷」上传。
- **`pipeline.run_with_series()`**：用现成逐时风光/负荷序列跑调度+经济（不生成任何数据），供同源场景复用。
- **`wss-capopt sam` 子命令**：`--inputs` / `--outputs` / `--auto-ours` / `--out`。
  `--auto-ours` 时平台按 SAM 参数自算「我方」结果，用户**只需放自己的 SAM 数据**即可对标。
- **看板新增「SAM 对标（上传你自己的 SAM 数据）」区块**：直接上传两份 CSV，一键对标并下载 Markdown 报告，
  无需手改命令行或文件。
- `sam_compare.run_ours_from_inputs()` / `compare_with_ours()`：由 SAM 侧输入参数复现
  「固定容量 + 规则策略」并生成我方输出；`compare()` 的比对核心抽为 `_compare_rows()` 复用。
- **电网并网容量约束**：`simulate_rule_dispatch(import_limit_mw=...)` / `solve_dispatch_milp(import_limit_mw=...)`
  / `solve_joint_capacity_milp(import_limit_mw=...)` / `pipeline.run_scenario(export_limit_mw, import_limit_mw)`
  支持变压器/线路容量限制。受电受限时无法满足的负荷记为**失负荷 unserved**，在能量守恒里
  显式计入并单独输出（`DispatchResult.unserved_mwh`、`annual_unserved_mwh`、导出 CSV 列）。
  送出上限沿用既有 `export_limit_mw`。不设则无限制（既有口径不变）。
- **机组启停 0-1（unit commitment）**：`solve_dispatch_milp(unit_commitment=True)` 加入
  充放互斥 + 购售互斥整数变量（真 MILP），`MPCStrategy(unit_commitment=True)` 可透传。
  默认关闭以保持 LP 口径与速度。
- **SAM 对标比较引擎**：`validation/sam_compare.py::compare()` 由占位 NotImplementedError
  改为真实实现——校验 SAM/ours 输入参数一致后，按阈值（年发电量 3% / LCOE 5% / NPV·IRR 定性）
  逐指标判定并输出 Markdown。真机对标仍需 SAM 实际输出填入模板；引擎由 `test_sam_compare.py` 覆盖。
- **CLI `compare` 子命令**：同一算例横向对比多种运行策略（`rule` / `mpc`），输出各策略的
  年发电量、购电量、上网量、弃电量、净收益、自给率、弃电率（JSON）。
- **CLI `export` 子命令**：跑一个容量方案并把 8760 行逐时调度结果导出为 CSV
  （`hour,wind_mw,pv_mw,...`），便于落地分析。
- **CLI 选项扩展**：`compare` / `export` 增加 `--export-limit` / `--import-limit`；
  `compare` 增加 `--unit-commitment`；`export` 的 CSV 增加 `unserved_mwh` 列。
- 测试：`tests/test_cli.py` 覆盖 `run` / `export` / `compare` / `mc` 与新加的策略校验。

### 变更

- **内部去重（不改任何口径、数值不变）**：把规则策略、MPC、两阶段随机、`_build_result`、
  `merge_scenario_results` 及 `pipeline` 三处 `ScenarioResult` 构造中重复计算的
  `annual_* / 自给率 / 自消纳率 / 弃电率` 收敛到 `dispatch.simulator.build_dispatch_result()`
  一处；`ScenarioResult.assemble()` 统一场景结果组装。规则策略与场景合并的比率口径
  （前者用 `to_load` 自消纳口径、后者用概率加权）显式保留，行为与原实现逐值一致
  （`test_dispatch_factory.py` 守护）。顺带把 `cli.build_parser` 的重复参数声明收敛为
  `_add_site_params` 帮助函数、删除 `solve_joint_capacity_milp` 中从未使用也无调用方的
  `initial_soc_frac` 形参；`cli.py` 减少约 80 行，总语句数下降、重复块 38→34。
- **删除全仓零引用的死函数（不改行为）**：`models/wind.py::pressure_from_altitude`
  （连带移除随之无用的 `from pathlib import Path`）、`models/wind.py::TablePowerCurve.from_csv`、
  `models/pv.py::pv_annual_energy`。刻意保留 `weibull_cdf`（Weibull API 家族）、
  `load_from_csv` / `peak_demand_charge` / `farm_wind_speeds`（README 明列的独立工具）、
  `battery_life_degradation`（`docs/FORMULAS.md` 追溯表收录，待补）。
- **固定 ruff 规则集**（`pyproject.toml` 的 `[tool.ruff.lint] select = ["E4","E7","E9","F","I"]`）。
  此前不声明 `select`，不同 ruff 版本默认规则集会漂移，CI 的 lint 步骤时红时绿；
  现锁定经典集合，保证可复现。
- **CI 质量门禁收口**：
  - lint 步骤去掉 `|| true`（此前 ruff 报错也静默通过，形同虚设），改为真实拦截；
  - 测试步骤加 `--cov-fail-under=75`（当前覆盖率 80%），防止覆盖率无声下滑。
- 清理一批 ruff 报出的问题：未使用导入 / 导入排序（`I001`、`F401`）、
  未使用局部变量（`F841`）、歧义变量名（`E741`，如 `l` → `ld`/`lo`）。
  均为等价重构，不改变任何计算结果。

### 修复

- 修正 `docs/sam/inputs_template.csv`、`outputs_template.csv` 中 `notes` 列的 GBK 乱码（改为正确 UTF-8 中文）。
- 自洽校验能量守恒式纳入失负荷：gen+购电+放电+**失负荷** = 负荷+充电+上网+弃电（无受电限制时失负荷=0，结论不变）。
- **MPC 求解器不可用时的降级现在可见**（此前静默）。`strategies.MPCStrategy` 在
  `from ..optimization.milp import solve_dispatch_milp` 失败时原先直接退规则、**不发任何提示**，
  现改为发 `RuntimeWarning` 说明"已整体降级为规则策略"；单窗口求解失败已有计数警告保持。
- **MILP 求解非最优不再静默返回解**。`optimization.milp.solve_dispatch_milp` 现校验
  `termination_condition`，非 `optimal`/`locallyOptimal` 时抛 `RuntimeError`（此前会把
  空解/非最优解当结果返回，MPC 侧也因此无法区分"降级"与"正常"）。
- **PyPSA 交叉校验在中文用户名机器上静默失败（"坑 3"升级版）**。
  `validation/benchmark.py::ensure_ascii_tempdir()` 原先只检查 `tempfile.gettempdir()`
  返回的**短路径**（如 `C:\Users\ADMIN~1\...`，纯 ASCII）就判定"路径安全"直接返回；
  但 PyPSA/linopy 落 `.lp` 文件时按**长路径**解析（如 `C:\Users\Admin（无密码）\...`，含全角括号），
  HiGHS 读不到文件 → 返回 `Empty` 模型、`objective=0`，且**不报错**，导致
  `test_pypsa_crosscheck_objective` / `test_full_validation_report_passes` 失败。
  现改为**同时检查短路径与 `realpath` 长路径**，任一含非 ASCII 即切换到 ASCII 临时目录；
  候选目录也做同样校验。修复后默认环境（不手动设 `TMP`/`TEMP`）测试全绿。
  - `tests/conftest.py` 新增会话级 `autouse` fixture 兜底调用 `ensure_ascii_tempdir()`，
    即使某处忘记调用也不会在中文用户名/CI 上复现该缺陷。

---

## [1.0.0] - 2026-12

首个正式版本：风光储容量规划 + 运行调度 + 经济性评估的 Python 工程原型。
完整内容见 [`releases/v1.0.0.md`](releases/v1.0.0.md)。

（更早的逐次提交明细见 git 提交历史。）
