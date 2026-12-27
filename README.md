# PowerPath Plan · 风光储综合能源容量规划与运行优化

> 🧭 PowerPath 家族导航见 [powerpath-core/docs/FAMILY.md](https://github.com/fangyuan7577/powerpath-core/blob/main/docs/FAMILY.md)。

> 一个 Python 工程原型：给定风光资源与负荷，做风光储容量规划、运行调度与经济性评估。
> 覆盖物理建模、容量-运行联合优化（MILP）、运行策略对比，以及与 PyPSA 的对标验证。

[![CI](https://github.com/fangyuan7577/wss-capopt/actions/workflows/ci.yml/badge.svg)](https://github.com/fangyuan7577/wss-capopt/actions)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

---

## 项目概况

- 风、光、储物理模型 + 逐时能量平衡调度。
- 容量-运行联合优化：风光储档位用 0-1 变量选择，代表日降规模，投资按 CRF 年化。
- 运行策略可对比：规则策略、MPC 滚动优化、两阶段随机规划。
- 经济指标：LCOE / NPV / IRR / 回收期。
- 对标验证：解析算例 + PyPSA 交叉校验（误差在机器精度量级）。
- 气象与负荷支持真实数据（Open-Meteo、OPSD），本地缓存可离线复现。

---

## 功能地图

| 模块 | 能力 | 代码位置 |
|---|---|---|
| **风电** | Weibull 风速、风切变（轮毂外推）、空气密度修正、厂商功率曲线、切出/切入/额定区；尾流（Jensen/Gaussian）与风场聚合：`TurbineSpec.enable_wake=True` 时 `run_scenario` 按单排机位叠加尾流亏损（默认关闭，保持既有数值） | `models/wind.py` · `pipeline/__init__.py` |
| **光伏** | 发电、温度折损、衰减、POA 倾斜面转换、系统损耗 | `models/pv.py` |
| **负荷** | 多类型模板、周末/节假日、分时电价（`TOUTariff` 独立工具，未接入主流程）、**OPSD 真实负荷** | `models/load.py` · `data_sources/loads.py` |
| **储能** | SOC、充放电效率、年衰减、SOC 边界；按循环寿命折算年衰减成本（`storage_degradation_cost_per_mwh>0` 时计入年成本）、需量电费（`demand_charge_per_mw_year>0` 时计入年成本）；**循环成本、需量管理（削峰策略）仍未实现** | `models/storage.py` · `pipeline/__init__.py` |
| **经济** | LCOE、NPV、IRR、静态/动态回收期、现金流 | `economics/metrics.py` |
| **融资与税务** | 债务杠杆、等额本息摊还、直线折旧、利息税盾、所得税、杠杆对比（可选） | `economics/finance.py` |
| **运行调度** | 规则策略逐时能量平衡、弃电/自给率/自消纳统计 | `dispatch/` |
| **优化配置** | 容量扫描（NPV 热力图）、**容量-运行联合 MILP**（0-1 投资 + 代表日 + CRF 年化）、LP 经济调度 | `optimization/` |
| **运行策略** | **MPC 滚动优化（真接 MILP 求解器）** / 规则 / **两阶段随机规划（KMeans 场景缩减）**，统一对比 | `strategies/` |
| **不确定性** | 蒙特卡洛（风/光/荷/价）+ 敏感性龙卷风：`cli mc` 与看板「不确定性分析」区块可直接出 P10/P50/P90 与龙卷风排序；场景生成/缩减供两阶段随机使用 | `uncertainty/` |
| **可视化** | 容量热力图、逐时能量流、收益瀑布、弃电统计、策略对比、Streamlit 看板 | `viz/` |
| **对标验证** | 内部自洽校验（守恒/SOC/弃电率/口径一致性）+ 解析算例 + PyPSA 交叉校验 + windpowerlib 功率曲线校验 | `validation/` |
| **SAM 对标** | 用户自带 SAM 数据 → 平台自算我方逐指标对比（可同源气象/负荷）；`cli sam` / 看板上传 | `validation/sam_compare.py` · `docs/SAM_BENCHMARK.md` |
| **真实数据** | Open-Meteo 真实气象（GHI/温度/风速/风向）+ pvlib POA + OPSD 真实负荷 + 本地缓存 | `data_sources/` |

---

## 快速开始

### 从 Release 安装（推荐，免源码）

到 [Releases](https://github.com/fangyuan7577/wss-capopt/releases) 下载 `.whl` 或 `.tar.gz`：

```bash
pip install wss_capopt-1.1.0-py3-none-any.whl
wss-capopt run --wind 100 --pv 80 --battery 100 --power 50
```

> 每个 Release 附 `SHA256SUMS.txt`，可用 `sha256sum -c SHA256SUMS.txt` 校验。
> 功率曲线与负荷样例已随包分发（`wss_capopt/_data/`），安装后即可离线运行。

### 从源码开发

```bash
# 1) 创建虚拟环境（Python 3.10+）
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/macOS

# 2) 安装共享内核 powerpath-core（不在 PyPI，用 git 安装或本地 editable）
#    （a）推荐：按 tag 从 GitHub 安装
pip install "powerpath-core @ git+https://github.com/fangyuan7577/powerpath-core@v0.2.0"
#    （b）或本地开发时：与本仓库同级 <工作区>/powerpath-core
# pip install -e ../powerpath-core

# 3) 安装（核心 / 完整优化 / 可视化 / 开发）
pip install -e ".[full,viz,dev]"

# 4) 跑一个容量方案
python -m wss_capopt.cli run --wind 100 --pv 80 --battery 100 --power 50

# 5) 容量扫描（规则策略下的网格最优）
python -m wss_capopt.cli scan --wind 0,50,100,150 --pv 0,40,80,120 --battery 0,100,200

# 6) 容量-运行联合优化（MILP，真 0-1 投资决策 + 代表日 + CRF 年化）
python -m wss_capopt.cli optimize --wind 0,50,100,150,200 --pv 0,40,80,120,160 \
    --battery 0,50,100,200 --export-limit 80 --load 300000

# 7) 策略对比（规则 / MPC，输出各策略收益与自给率）
python -m wss_capopt.cli compare --wind 100 --pv 80 --battery 100 --power 50 --strategies rule,mpc

# 8) 导出逐时调度结果到 CSV
python -m wss_capopt.cli export --wind 100 --pv 80 --battery 100 --power 50 -o dispatch.csv

# 9) 不确定性分析（蒙特卡洛 NPV/IRR 分位数 + 灵敏度龙卷风）
python -m wss_capopt.cli mc --wind 100 --pv 80 --battery 100 --power 50 --samples 200

# 9) 启动交互看板
streamlit run src/wss_capopt/viz/dashboard.py
```

**想快速看效果，直接跑示例**（三个脚本，各自输出图表到 `examples/output/`）：
```bash
python examples/01_real_resource.py        # 真实气象 → 风光出力与容量因子
python examples/02_capacity_optimization.py # 容量扫描热力图 + 联合 MILP 优化
python examples/03_strategy_comparison.py   # 规则 / MPC / 两阶段随机 策略对比
```
详见 [`examples/README.md`](examples/README.md)。

Docker：
```bash
docker build -t wss-capopt .
docker run -p 8501:8501 wss-capopt
```

---

## 目录结构

```
wss-capopt/
├── src/wss_capopt/
│   ├── config.py              # 物理常量 / 默认参数 / RunConfig
│   ├── models/                # wind / pv / load / storage
│   ├── economics/             # LCOE / NPV / IRR / 回收期 / 融资与税务
│   ├── dispatch/              # 规则调度 + 逐时能量平衡
│   ├── optimization/          # 容量扫描 + MILP
│   ├── strategies/            # 规则 / MPC / 两阶段随机
│   ├── uncertainty/           # 蒙特卡洛 / 敏感性 / 场景生成
│   ├── data_sources/          # Open-Meteo 气象 / OPSD 负荷
│   ├── validation/            # 自洽校验 / PyPSA / SAM 对标接口
│   ├── viz/                   # Plotly 图表 + Streamlit 看板
│   ├── pipeline/              # 端到端编排
│   └── cli.py                 # 命令行入口
├── examples/                  # 可直接运行的示例脚本（见 examples/README.md）
├── tests/                     # pytest 用例
├── data/                      # 功率曲线 / 负荷样例（构建时同步进包内 _data/）
├── releases/                  # 各版本发版说明（Release 正文来源）
├── scripts/                   # 辅助脚本（数据同步 / 桌面快捷方式 / OPSD 抓取）
├── Dockerfile
├── pyproject.toml
└── .github/workflows/
    ├── ci.yml                 # push/PR：跑测试 + lint
    └── release.yml            # 推 v* 标签：测试 → 构建 sdist/wheel → 发 Release
```

---

## 口径与假设（务必对齐）

- **经济**：税前、全自有资金口径（不含融资/税盾/折旧），与 pv-calc 一致。
- **单位**：功率 MW、能量 MWh、时间步 1h；电价元/kWh。
- **气象数据**：
  - `pipeline.run_scenario` —— **合成气象/负荷**，用于演示与单元测试，**不构成真实项目依据**。
  - `pipeline.run_real_scenario` —— **真实气象**（Open-Meteo 2024 逐时再分析数据，
    本地缓存于 `data/weather/cache/`），经 pvlib POA 与风切变外推计算出力；负荷仍为模板（假设值）。
  - ⚠ 真实数据下北京（39.9°N,116.4°E）风电容量因子约 0.13、光伏约 0.15，
    LCOE 约 0.47 元/kWh——与合成数据算出的乐观值差距很大，**这是正常的、也是必须暴露的**。
- **优化口径**：`cli optimize` 使用容量-运行联合 MILP——风光储各候选档位用 0-1 变量选择，
  全年压缩为若干代表日（默认 4 季 × 24h）加权到 365 天，投资用资本回收系数 CRF 年化。
  目标函数为"年净收益（售电−购电−运维−年化投资）"最大。
- **策略实现状态**：
  - **MPC（模型预测控制）**：已**真正接入 LP 求解器**——滚动窗口内用
    `solve_dispatch_milp` 求解，执行前若干步后前移重求；求解失败的窗口会降级为规则策略
    并发出 `RuntimeWarning`（不静默）。
  - **两阶段随机规划**：已实现场景生成（风/光/荷扰动、含风-光负相关）+ KMeans 场景缩减，
    第二阶段逐场景追索并按概率加权。
- **融资与税务（可选）**：`RunConfig.finance` 为空时，走**税前、全自有资金**口径（默认，与 pv-calc 对齐）；
  填入 `debt_ratio / loan_rate / loan_years / tax` 后，额外输出股东口径（股东投入、贷款额、
  股东 NPV / IRR），同时保留全投资口径。默认简化：不允许亏损结转，折旧默认 20 年。
- **环境收益（可选，默认关闭）**：`include_environmental=True` 时，优化目标追加
  "上网电量 ×（碳单价 + 绿证单价）"，碳单价 = 排放因子(kg/kWh) × 碳价(元/吨)。
  默认关闭以保持既有口径；只对**上网电量**计收益（自用部分的减排归属用户侧，不重复计入）。
- **电网并网容量约束（可选）**：`export_limit_mw`（送出/上网容量上限）与 `import_limit_mw`
  （受电/购电容量上限）可分别设置，模拟变压器/线路容量限制。受电受限而无法满足的负荷记为
  **失负荷 unserved**，在能量守恒里显式计入、单独输出（`annual_unserved_mwh` / 导出 CSV 列），
  不会静默丢失。不设置则等同无限制（既有口径不变）。
- **机组启停 / 0-1 互斥（可选）**：`solve_dispatch_milp(unit_commitment=True)` 或
  `MPCStrategy(unit_commitment=True)` 时，同一时刻充放互斥、购售互斥（0-1 变量，真 MILP），
  物理更真实但更慢，**默认关闭**以保持既有 LP 口径与速度。
- **不确定性分析口径（`cli mc`）**：在给定容量方案上，对风速/光伏/负荷/电价按正态乘子扰动
  （变异系数 `--wind-cv/--pv-cv/--load-cv/--price-cv`，默认 8%/6%/5%/10%），逐样本重算得到
  NPV/IRR 分布并取 P10/P50/P90 与 NPV>0 概率；灵敏度龙卷风对风/光装机、年用电量、购/上网电价
  按 ±20%（负荷 ±10%）单因素扰动，按 NPV 摆动幅度排序。资源与负荷基于 `run_scenario` 的**合成数据**
  （演示口径），样本重算走 `run_with_series`，与主流程同一套调度/现金流；`--seed` 固定随机种子，结果可复现。
- **验证分层**：
  1. **内部自洽校验**（`python -m wss_capopt.validation.self_check`）——
     能量守恒 / SOC 边界 / 弃电率核对 / LCOE↔NPV↔IRR 口径一致性 / 固定容量规则策略手算基线。
     见 [`docs/SELF_CHECK.md`](docs/SELF_CHECK.md)。**任何对外对标前，这层必须先全绿。**
  2. **外部交叉校验**（PyPSA、windpowerlib）—— 见 [`docs/VALIDATION.md`](docs/VALIDATION.md)。
  3. **SAM 对标**：`cli sam` / `validation/sam_compare.py`——平台按 SAM 参数**自算「我方」**，
     用户只需放入自己的 SAM 数据（看板上传或命令行 `--auto-ours`），逐指标按阈值判定并出报告。
     **同源对标**：还可上传与 SAM 同一套的气象/负荷 CSV（`--weather-csv` / `--load-csv`），
     平台据此重算我方出力，消除数据源差异。输入/输出字段与文件格式见 [`docs/SAM_BENCHMARK.md`](docs/SAM_BENCHMARK.md)。
     **对标范围仅限"固定容量 + 规则策略"的单场景对比**；不对 MPC / 两阶段随机做 SAM 对标
     （SAM 无等价实现，硬比无意义）。

---

## 路线图

- [x] 核心物理模型 + 经济指标 + 规则调度
- [x] 容量扫描 + 热力图 + Streamlit 看板骨架
- [x] CI / Docker / 测试框架
- [x] **容量-运行联合 MILP（真 0-1 投资决策 + 代表日 + CRF 年化）**
- [x] **与 PyPSA 对标验证**（目标值与各电量相对误差 < 1e-15，见 [`docs/VALIDATION.md`](docs/VALIDATION.md)）
- [x] **真实气象数据接入**（Open-Meteo + pvlib POA + 本地缓存）
- [x] **MPC 滚动优化真正接入求解器**
- [x] **两阶段随机规划（场景生成 + 聚类 + 追索）**
- [x] **真实逐时负荷数据接入**（OPSD 2019 德/法负荷）
- [x] **融资与税务建模**（债务杠杆 / 摊还 / 折旧税盾 / 所得税，可选口径）
- [x] **环境收益接入优化目标**（碳减排 + 绿证，默认关闭）
- [x] **windpowerlib 交叉校验**（查表功率曲线误差 7e-18）
- [x] **内部自洽校验**（守恒 / SOC / 弃电率 / 口径一致性 / 规则基线，见 [`docs/SELF_CHECK.md`](docs/SELF_CHECK.md)）
- [x] **看板支持策略对比与融资口径**
- [x] **CLI `compare` / `export`**（策略横向对比 / 逐时结果导出 CSV）
- [x] **CLI `mc`**（容量方案的蒙特卡洛 NPV/IRR 分位数 + 灵敏度龙卷风）
- [x] **看板「不确定性分析」区块**（NPV 分布直方图 + 龙卷风 + 分位数卡片）
- [x] **CLI `compare` / `scan` 进度提示**（交互终端逐策略/逐网格进度，stdout 契约不变）
- [x] **CLI `sam` + 看板上传 SAM 数据**（用户自带 SAM 数据，平台自算我方后逐指标对标）
- [x] **同源数据对标**（用户可上传与 SAM 同一套气象/负荷 CSV，平台据此重算，消除数据源差异）
- [x] **电网并网容量约束**（送出/受电上限 + 失负荷显式计入，可选）
- [x] **机组启停 0-1（充放/购售互斥）**（可选，默认关闭）
- [x] **SAM 对标比较引擎**（`sam_compare.py`，校验输入一致 + 逐指标阈值判定；待 SAM 真实输出填表运行）
- [ ] **SAM 真实对标**（引擎就绪，仅缺 SAM 实际输出 CSV）

累计变更记录见 [`CHANGELOG.md`](CHANGELOG.md)。

---

## 许可

MIT © fangyuan7577
