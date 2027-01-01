# 示例

三个可直接运行的脚本，覆盖从"看资源"到"定容量"再到"选策略"的完整链路。
每个脚本都会把结果图写到 `examples/output/`（该目录不入库）。

## 运行前提

```powershell
cd D:\devspace\wss-capopt
.\.venv\Scripts\python.exe examples\01_real_resource.py
```

依赖已装在 `.venv` 里（numpy / pandas / pvlib / pyomo+highspy / matplotlib）。

## 三个示例

| 脚本 | 演示什么 | 产物 |
|---|---|---|
| `01_real_resource.py` | 拉 Open-Meteo 真实气象，算风光出力与容量因子，看逐月发电量与典型日出力 | `resource_monthly.png`、`resource_profile.png` |
| `02_capacity_optimization.py` | 容量扫描（NPV 热力图）+ 容量-运行联合 MILP（0-1 投资决策） | `scan_heatmap.png` |
| `03_strategy_comparison.py` | 规则 / MPC / 两阶段随机 三策略在同一算例上对比收益 | `strategy_compare.png`、`strategy_totals.png` |

## 示例 1：真实资源评估

```powershell
.\.venv\Scripts\python.exe examples\01_real_resource.py
```

- 地点默认北京（39.9°N, 116.4°E），年份 2024；首次运行联网抓取，之后走本地缓存
  （`data/weather/cache/`），**断网也能跑**
- 输出风电 / 光伏的容量因子与逐月发电量
- 参考结果（北京 2024，100 MW 风 + 100 MW 光）：
  风电 CF ≈ 0.13（年发电约 11 万 MWh），光伏 CF ≈ 0.15（约 12.7 万 MWh）

## 示例 2：容量规划

```powershell
.\.venv\Scripts\python.exe examples\02_capacity_optimization.py
```

- **容量扫描**：固定储能，在"风电 × 光伏"网格上逐点跑规则调度、算 NPV
- **联合 MILP**：风光储档位作为 0-1 变量，代表日降规模，投资按 CRF 年化
- 注意：两个方法结果可能不同——扫描受网格上下界约束，容易"撞边界"；
  MILP 会自己判断该停在哪（本例中因并网限额，MILP 只选了风电）

## 示例 3：运行策略对比

```powershell
.\.venv\Scripts\python.exe examples\03_strategy_comparison.py
```

- 用**分时电价**（谷 0.30 / 平 0.65 / 峰 1.10 元/kWh）凸显策略差异
- 规则策略不看电价，储能只吸收余电；MPC 会"看未来"做谷充峰放
- 参考结果（72 小时算例）：MPC 净收入比规则策略高 **约 33%**

## 说明

- 示例 2、3 用合成气象/负荷，只为演示算法差异，**不代表真实项目结论**。
  真实资源条件下请用示例 1 的方式接真实数据。
- 示例 1 的缓存目录 `data/weather/cache/` 已入库部分数据，clone 后无需联网即可复现。
