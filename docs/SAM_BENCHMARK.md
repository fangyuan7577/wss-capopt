# SAM 对标输入/输出清单与场景定义

> **状态：比较引擎已实现；尚缺 SAM 的真实输出（外部依赖，不阻塞主线）**
>
> `validation/sam_compare.py` 的 `compare()` 已实现：读入两侧输入/输出 CSV，
> 先校验 SAM 与 ours 参数一致，再按阈值逐指标判定（年发电量 3% / LCOE 5% / NPV·IRR 定性），
> 输出 Markdown 表。**但仓库里没有 SAM 的实际输出**，所以"跑一次真实对标"仍需你提供
> `outputs_x.csv` 里 SAM 那一行（见下）。在此之前可用合成夹具验证引擎本身（`tests/test_sam_compare.py`）。
>
> **对标范围限定**：只做 **固定容量 + 规则策略** 的**单场景**对比。
> 不对 MPC / 两阶段随机做 SAM 对标——SAM 没有等价实现，硬对比没有意义。

---

## 一、为什么只对比"固定容量 + 规则策略"

SAM（System Advisor Model）是单系统性能与经济仿真工具，它的能力边界是：

| 能力 | SAM | 本项目 |
|---|---|---|
| 固定容量的逐时发电与调度 | ✅ | ✅ 可对比 |
| 经济性（LCOE / NPV / IRR） | ✅ | ✅ 可对比 |
| 容量优化（选多大） | ❌ 需手动扫"Parametric" | ✅ |
| MPC 滚动优化 | ❌ | ✅ |
| 两阶段随机规划 | ❌ | ✅ |
| 多能互补（风+光+储）联合 | ⚠️ 需手工搭 PV+Battery+Wind 多个模块 | ✅ |

**因此对标的交集只有**：给定同一组容量、同一套气象/负荷/电价、同一调度规则，比较逐时发电量与经济指标。
超出这个范围的差异（比如"为什么你的 IRR 更高"）**不能**归因于模型错误，因为算法目标不同。

---

## 二、输入清单（我方需要的 SAM 侧参数）

把这些参数原样抄进 `docs/sam/inputs_template.csv`。缺一项就无法复现算例。

### 2.1 系统构成

| 参数 | 说明 | 单位 | 示例 |
|---|---|---|---|
| `case_name` | 算例名（唯一） | — | `bj_w150_p100_b100` |
| `wind_mw` | 风电装机 | MW | 150 |
| `pv_mw` | 光伏装机（DC） | MW | 100 |
| `pv_ac_mw` | 光伏逆变器容量（AC） | MW | 90 |
| `battery_mwh` | 电池容量 | MWh | 100 |
| `battery_power_mw` | 电池功率 | MW | 50 |
| `battery_rte` | 往返效率 | — | 0.88 |
| `battery_soc_min` / `soc_max` | SOC 上下限 | — | 0.10 / 0.90 |
| `battery_initial_soc` | 初始 SOC | — | 0.50 |

### 2.2 气象与资源

| 参数 | 说明 | 单位 |
|---|---|---|
| `latitude` / `longitude` | 场址坐标 | 度 |
| `weather_file` | 气象文件名（SAM 用的 EPW/CSV） | — |
| `weather_year` | 气象年份 | 年 |
| `tilt_deg` / `azimuth_deg` | 光伏倾角 / 方位角 | 度 |
| `albedo` | 地面反射率 | — |
| `wind_hub_height_m` | 轮毂高度 | m |
| `wind_power_curve_file` | 功率曲线文件名 | — |

### 2.3 负荷与电价

| 参数 | 说明 | 单位 |
|---|---|---|
| `load_file` | 逐时负荷文件名 | — |
| `annual_load_mwh` | 年用电量 | MWh |
| `price_import` | 购电价（或分时电价文件） | 元/kWh |
| `price_export` | 上网电价 | 元/kWh |
| `export_limit_mw` | 并网限额 | MW |

### 2.4 经济参数

| 参数 | 说明 | 单位 |
|---|---|---|
| `discount_rate` | 名义折现率 | — |
| `project_life_years` | 项目寿命 | 年 |
| `capex_wind_per_mw` | 风电单位投资 | 元/MW |
| `capex_pv_per_mw` | 光伏单位投资 | 元/MW |
| `capex_battery_per_mwh` | 电池单位投资（容量） | 元/MWh |
| `capex_battery_per_mw` | 电池单位投资（功率） | 元/MW |
| `opex_annual` | 年运维费（或占比） | 元 或 — |
| `inflation_rate` | 通胀率 | — |
| `tax_rate` | 所得税率（若启用税务口径） | — |
| `debt_ratio` / `loan_rate` / `loan_years` | 融资（若启用） | — / — / 年 |

---

## 三、输出清单（我方需要的 SAM 侧结果）

填进 `docs/sam/outputs_template.csv`。

### 3.1 能量指标

| 字段 | 说明 | 单位 |
|---|---|---|
| `annual_gen_mwh` | 年总发电量（风+光） | MWh |
| `annual_wind_mwh` | 风电年发电量 | MWh |
| `annual_pv_mwh` | 光伏年发电量 | MWh |
| `annual_curtail_mwh` | 年弃电量 | MWh |
| `curtailment_rate` | 弃电率 = 弃电/发电 | — |
| `annual_charge_mwh` | 储能年充电量 | MWh |
| `annual_discharge_mwh` | 储能年放电量 | MWh |
| `annual_import_mwh` | 年购电量 | MWh |
| `annual_export_mwh` | 年上网电量 | MWh |
| `self_sufficiency` | 自给率 | — |

### 3.2 经济指标

| 字段 | 说明 | 单位 |
|---|---|---|
| `capex_total` | 总投资 | 元 |
| `lcoe` | 平准化度电成本 | 元/kWh |
| `npv` | 净现值 | 元 |
| `irr` | 内部收益率 | — |
| `payback_years` | 回收期 | 年 |
| `annual_revenue` | 年收益（售电−购电） | 元/年 |

### 3.3 可选：逐时曲线（用于逐时对标）

若要逐时对比，需要 SAM 导出 8760 行逐时结果，字段见 `docs/sam/timeseries_template.csv`。

---

## 四、对标执行流程（SAM 结果到位后）

> 本平台面向**你自己或其他使用者**：平台会按你给的**系统参数**自行复现一遍「固定容量 + 规则策略」，
> 你只需放 **SAM 那一侧**的数据。两种用法：看板上传（推荐）或命令行。

### 方式 A：看板上传（推荐，无需手改 CSV）

看板底部「**SAM 对标（上传你自己的 SAM 数据）**」区块：

1. 上传 **① SAM 输入参数 CSV**（`docs/sam/inputs_template.csv` 格式，至少含 `side=SAM` 一行）；
2. 上传 **② SAM 输出结果 CSV**（`docs/sam/outputs_template.csv` 格式，`side=SAM` 一行，填 SAM 导出的结果）；
3. （**推荐**）在「③ 可选：与 SAM 同源的气象/负荷 CSV」里上传与 SAM **同一套**的气象/负荷文件，
   让两边完全同源，消除数据源差异；
4. 点「运行 SAM 对标」→ 平台自动算我方、逐指标对比、生成报告，可一键下载 Markdown。

### 方式 B：命令行

```bash
# 只用 SAM 数据（平台自算我方，气象/负荷用合成数据）：
python -m wss_capopt.cli sam --inputs docs/sam/inputs_x.csv --outputs docs/sam/outputs_x.csv --auto-ours --out docs/sam/REPORT.md

# 同源对标（再加与 SAM 同一套的气象/负荷文件，最严谨）：
python -m wss_capopt.cli sam --inputs docs/sam/inputs_x.csv --outputs docs/sam/outputs_x.csv \
       --weather-csv docs/sam/weather.csv --load-csv docs/sam/load.csv --out docs/sam/REPORT.md
```

若你想**两侧输出都手动填**（不用平台自算），去掉 `--auto-ours` 且不传 `--weather-csv/--load-csv`，
此时 outputs.csv 需含 `SAM` 与 `ours` 两行，且 inputs.csv 两侧输入参数必须一致。

### 同源气象 / 负荷 CSV 格式（列名按关键字自动识别，单位可写进列名）

| 文件 | 必需列 | 说明 |
|---|---|---|
| 气象 CSV | 时间列（含 `time`/`timestamp`/`date`）+ 辐照列（含 `ghi`/`shortwave`，W/m²）+ 气温列（含 `temp`，℃）+ 风速列（含 `wind`+`100`，m/s） | 若只有 `wind`+`10` 列，自动用对数律外推到 100m；列名含 `km/h` 会自动换算 m/s |
| 负荷 CSV | 时间列 + 负荷列（含 `load`，MW） | 列名含 `kw`（非 mwh）会 /1000 换算成 MW |

> 上传后平台会用你给的气象/负荷**重算我方出力**（与 SAM 完全同源），再做逐指标对比。
> 行数必须与时间轴对齐（负荷与气象行数不一致会报错提示）。

### 判定标准（建议）

| 指标 | 可接受偏差 | 说明 |
|---|---|---|
| 年发电量 | < 3% | 差异主要来自气象/功率曲线/POA 算法 |
| 弃电率 | ±3 个百分点 | 取决于调度规则细节 |
| LCOE | < 5% | 受投资口径、运维假设影响 |
| NPV / IRR | 定性一致（正负号、量级） | 现金流假设不同则不宜精确比 |

> 注意：一旦年发电量偏差 > 3%，**先查气象输入与功率曲线**，而不是怀疑优化算法。

---

## 五、我方已就绪的部分

| 项 | 状态 |
|---|---|
| 固定容量 + 规则策略单场景运行 | ✅ `pipeline.run_scenario` / `cli run` |
| 逐时结果导出 | ✅ `cli export`（CSV，含 unserved 列） |
| 经济指标输出 | ✅ `ScenarioResult.summary()` |
| 对比脚本 | ✅ `validation/sam_compare.py`（引擎已实现，待 SAM 真实输出填表运行） |
| 内部自洽校验 | ✅ `validation/self_check.py`（**对标前必须先全绿**） |

---

## 六、模板文件

- [`inputs_template.csv`](sam/inputs_template.csv) —— 输入参数模板（含示例行）
- [`outputs_template.csv`](sam/outputs_template.csv) —— 输出结果模板（含示例行）
- [`timeseries_template.csv`](sam/timeseries_template.csv) —— 逐时曲线模板（8760 行结构示例）
