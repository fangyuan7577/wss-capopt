# 更新日志（CHANGELOG）

本文件记录 wss-capopt 的累计变更；每个版本的对外发布说明另见 `releases/<tag>.md`。
版本号遵循 `MAJOR.MINOR.PATCH`，与 `pyproject.toml`、`src/wss_capopt/__init__.py` 保持一致。

---

## [Unreleased]

### 新增

- **CLI 子命令 `compare`**：同一算例横向对比多种运行策略（`rule` / `mpc`），输出各策略的
  年发电量、购电量、上网量、弃电量、净收益、自给率、弃电率（JSON）。
- **CLI 子命令 `export`**：跑一个容量方案并把 8760 行逐时调度结果导出为 CSV
  （`hour,wind_mw,pv_mw,...`），便于落地分析。
- `tests/test_cli.py`：覆盖 `run` / `export` / `compare` 与新加的策略校验。

### 修复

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

### 变更

- **固定 ruff 规则集**（`pyproject.toml` 的 `[tool.ruff.lint] select = ["E4","E7","E9","F","I"]`）。
  此前不声明 `select`，不同 ruff 版本默认规则集会漂移，CI 的 lint 步骤时红时绿；
  现锁定经典集合，保证可复现。
- **CI 质量门禁收口**：
  - lint 步骤去掉 `|| true`（此前 ruff 报错也静默通过，形同虚设），改为真实拦截；
  - 测试步骤加 `--cov-fail-under=75`（当前覆盖率约 78%），防止覆盖率无声下滑。
- 清理一批 ruff 报出的问题：未使用导入 / 导入排序（`I001`、`F401`）、
  未使用局部变量（`F841`）、歧义变量名（`E741`，如 `l` → `ld`/`lo`）。
  均为等价重构，不改变任何计算结果；测试用例数保持 113（112 passed + 1 skipped）。

---

## [1.0.0] - 2026-12

首个正式版本：风光储容量规划 + 运行调度 + 经济性评估的 Python 工程原型。
完整内容见 [`releases/v1.0.0.md`](releases/v1.0.0.md)。

（更早的逐次提交明细见 git 提交历史。）
