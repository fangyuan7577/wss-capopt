# 贡献指南（Contributing）

感谢关注「PowerPath Plan · 风光储综合能源容量规划与运行优化」。本项目是 Python 工程原型，覆盖物理建模、容量-运行联合优化（MILP）、运行策略对比与 PyPSA 对标验证（详见 README）。

## 开发环境

```bash
git clone https://github.com/fangyuan7577/wss-capopt.git
cd wss-capopt
python -m venv .venv
.venv\Scripts\activate            # Windows；Linux/macOS: source .venv/bin/activate

# 安装共享内核 powerpath-core（不在 PyPI，用 git 安装或本地 editable）
pip install "powerpath-core @ git+https://github.com/fangyuan7577/powerpath-core@v0.1.0"
# 本地开发时可改用：pip install -e ../powerpath-core

# 安装（核心 / 完整优化 / 可视化 / 开发）
pip install -e ".[full,viz,dev]"
```

## 运行与测试

```bash
# 运行
python -m wss_capopt.cli run --wind 100 --pv 80 --battery 100 --power 50

# 测试与覆盖率
.venv\Scripts\python.exe -m pytest -q --cov-fail-under=75

# 提交前 lint
ruff check src tests
```

> 行宽 120；版本号 `pyproject.toml` 的 `version` 与 `src/wss_capopt/__init__.py` 的 `__version__` 必须一致。

## 目录结构

| 路径 | 说明 |
|---|---|
| `src/wss_capopt/models/` | 风/光/储/负荷物理模型（纯计算层，禁 import UI/网络） |
| `src/wss_capopt/economics/` | LCOE / NPV / IRR / 回收期 + 融资税务 |
| `src/wss_capopt/optimization/` | 容量扫描 + 容量-运行联合 MILP |
| `src/wss_capopt/strategies/` | MPC / 规则 / 两阶段随机规划 |
| `src/wss_capopt/uncertainty/` | 蒙特卡洛 + 敏感性 |
| `src/wss_capopt/validation/` | 自洽校验 + 解析算例 + PyPSA 对标 + SAM 对比 |
| `src/wss_capopt/_vendor/powerpath_core/` | vendored 财务内核（唯一源见 powerpath-core CONTRACT §7，勿手改） |
| `docs/FORMULAS.md` | 公式 ↔ 源码 ↔ 测试 追溯表 |
| `AGENTS.md` | AI 协作与本项目编辑纪律 |

## 代码规范

- 单位契约：功率 **MW** / 能量 **MWh** / 时间步 **1 h** / 电价 **元/kWh** / 金额 **元**，跨模块勿混。
- `models` 与 `economics` 是纯计算层，禁止 import UI / 网络 / 文件副作用；`viz` 只依赖 plotly/streamlit，计算层不许反向 import `viz`。
- 修改任一公式/常数后，请同步更新 `docs/FORMULAS.md` 与 `tests/`，三者必须对得上。
- 关键不变量必测：能量守恒、SOC 上下限、IRR 处 NPV≈0。
- 依赖 pyomo + highspy，求解器不可用必须显式报错并提示降级到 `capacity_scan`，禁止静默返回错误结果。

## 提交与发版

- 提交信息建议用约定式前缀：`feat:` / `fix:` / `docs:` / `test:` / `chore:` / `ci:`。
- 发版流程见 `CHANGELOG.md` 与 `releases/`；每个 Release 附 `SHA256SUMS.txt`。

## 报告问题

请使用 Issue 模板，附上：复现命令、`cli` 参数、输出摘要、环境信息（Python/求解器版本）、涉及公式时附参考实现与数值。
