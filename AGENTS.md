# AGENTS.md · wss-capopt 项目专属约束

> 通用协作纪律（编辑 / 编码铁律 / 验证 / 缺陷 / Git / README 风格）见工作区根 `AGENTS.md`，会自动加载，本文件不再重复。
> 本文件只写「本项目专属」内容与差异；两者冲突时，以本文件更具体的条款为准。

《wss-capopt —— 风光储综合能源容量规划与运行优化》：Python 库 + 优化求解 + 交互看板。
代码位于 `src/wss_capopt`，测试位于 `tests`。**可信度上限 = 计算口径的可信度。**

## 1. 架构分层（不要反向依赖）

- `models`（wind/pv/load/storage）与 `economics` 是**纯计算层**，禁止 import UI / 网络 / 文件副作用。
- `viz` 只依赖 `plotly`；`viz.dashboard` 只依赖 `streamlit`；**计算层不许反向 import `viz`**。
- 端到端编排只在 `pipeline`；`cli` 只做参数解析与调用，不塞业务逻辑。

## 2. 单位契约（写死，不许混）

功率 **MW** / 能量 **MWh** / 时间步 **1 h** / 电价 **元/kWh** / 金额 **元**。跨模块传数组前先确认单位，别把 kW 当 MW 传。

## 3. 核心口径「需授权」清单（改动前必须先问用户）

- `src/wss_capopt/models/*.py`（物理模型：功率曲线、风切变、POA、SOC、效率、衰减）
- `src/wss_capopt/economics/metrics.py`（LCOE / NPV / IRR / 回收期口径）
- `src/wss_capopt/config.py` 的物理常量与默认经济参数（如 `AIR_DENSITY_STANDARD`、`capex_*`）
- `src/wss_capopt/optimization/joint_opt.py`、`optimization/milp.py`（CRF / 代表日 / SOC / 惩罚）
- `src/wss_capopt/pipeline/__init__.py::_build_cashflow`
- 改动须注明「本次经授权改动了 `<文件>`」并补测试。

## 4. 公式可追溯（硬性）

改任何公式 / 常数 ⇒ 同步 `docs/FORMULAS.md` 与 `tests/`，三者必须对得上。**只改代码不改表 = 未完成。**

## 5. 合成数据免责 / 求解器降级（不许静默失败）

- `pipeline.run_scenario` 默认用**合成气象/负荷**演示；对外输出/报告必须标「演示数据，不构成真实项目依据」。
- 依赖 `pyomo + highspy`：**求解器不可用必须显式报错并提示降级到 `capacity_scan`**，禁止悄悄返回错误结果或空解。MPC 单窗口求解失败会降级为规则策略并抛 `RuntimeWarning`——**降级必须可见**。

## 6. 测试底线

新增物理/经济函数**必须带测试**；关键不变量必测：能量守恒（供给+购电+放电 = 负荷+充电+上网+弃电）、SOC 上下限不越界、IRR 处 NPV≈0。

## 7. 环境与命令

- 项目内 `.venv/`（Python 3.13）。测试：`.venv\Scripts\python.exe -m pytest -q`（当前 **216 passed + 1 skipped**；覆盖率约 **84%**，`--cov-fail-under=75`）
- 行宽 120；提交前 `ruff check src tests`
- 版本号：`pyproject.toml` 的 `version` 与 `src/wss_capopt/__init__.py` 的 `__version__` **必须一致**

## 8. 与通用规范的差异

- 测试较快，AI **可以**自跑 `pytest -q` / `ruff` 自检；核心口径判定由用户拍板。
