# 公式 ↔ 源码 ↔ 测试 追溯表

> 修改任一公式，请同步本表与对应测试。

## 风电

| 公式 | 源码 | 测试 |
|---|---|---|
| Weibull 均值 μ = c·Γ(1+1/k) | `models/wind.py::weibull_mean` | `test_wind.py::test_weibull_mean_roundtrip` |
| 风切变幂律 v=v_ref·(h/h_ref)^α | `models/wind.py::wind_shear_power_law` | `test_wind.py::test_wind_shear_power_law_increases_with_height` |
| 风切变对数律 | `models/wind.py::wind_shear_log_law` | `test_wind.py::test_wind_shear_log_law` |
| 空气密度 ρ=p/(R·T) | `models/wind.py::air_density` | `test_wind.py::test_air_density_standard` |
| 功率曲线三段式 | `models/wind.py::PowerCurve.power` | `test_wind.py::test_power_curve_regions` |
| 密度修正后钳到额定功率（不超额定） | `models/wind.py::wind_power_output` | `test_data_sources.py::test_wind_output_not_exceed_capacity` |
| Jensen 尾流亏损 | `models/wind.py::wake_deficit_jensen` | `test_wind.py::test_wake_deficit_decreases_with_distance`、`test_wake_and_demand.py` |
| 简化 Gaussian 尾流亏损 | `models/wind.py::wake_deficit_gaussian` | `test_wake_and_demand.py`（近场 x≈0 已钳位到 [0,1)） |
| 多机尾流叠加 (1-Π(1-d)) | `models/wind.py::farm_wind_speeds` | `test_pipeline_integration.py::test_wake_multi_turbine_reduces_wind_output`（`TurbineSpec.enable_wake=True`） |

## 真实气象（Open-Meteo）

| 公式 / 规则 | 源码 | 测试 |
|---|---|---|
| 风速单位 km/h→m/s 换算 | `data_sources/openmeteo.py::_parse` | `test_data_sources.py::test_wind_unit_conversion_kmh_to_ms` |
| 缺测线性插值 | `data_sources/openmeteo.py::_fill_missing_inplace` | `test_data_sources.py::test_missing_values_filled` |
| 100m 风速外推轮毂（对数律） | `data_sources/openmeteo.py::wind_speed_to_hub` | `test_pipeline_real.py`（CF 区间校验） |

## 光伏

| 公式 | 源码 | 测试 |
|---|---|---|
| POA 各向同性 | `models/pv.py::poa_irradiance` | `test_pv.py::test_poa_nonnegative` |
| NOCT 组件温度 | `models/pv.py::cell_temperature_noct` | `test_pv.py::test_cell_temperature_noct` |
| 功率温度折损 | `models/pv.py::pv_power_output` | `test_pv.py::test_pv_temperature_derating` |
| 年衰减 | `models/pv.py::pv_power_output` | `test_pv.py::test_pv_degradation_over_years` |

## 储能

| 公式 | 源码 | 测试 |
|---|---|---|
| SOC 演进 + 效率 | `models/storage.py::BatterySimulator.step` | `test_storage_dispatch.py` |
| 循环寿命折算 | `models/storage.py::battery_life_degradation` | `test_storage_life.py`、`test_pipeline_integration.py::test_storage_degradation_cost_enters_cost_and_lowers_npv`（按年放电量/容量折循环，单价>0 时计入年成本） |
| 需量电费 = 峰值 × 单价 | `models/storage.py::peak_demand_charge` | `test_pipeline_integration.py::test_demand_charge_enters_cost_and_lowers_npv`（`demand_charge_per_mw_year>0` 时计入年成本） |

## 经济

| 公式 | 源码 | 测试 |
|---|---|---|
| NPV=Σ CF_t/(1+r)^t | `economics/metrics.py::_npv` | `test_economics.py::test_compute_cashflow_consistency` |
| IRR（二分法 NPV=0） | `economics/metrics.py::irr` | `test_economics.py::test_irr_known_case` |
| 回收期（线性插值） | `economics/metrics.py::payback_period` | `test_economics.py::test_payback_period` |
| LCOE | `economics/metrics.py::lcoe` | `test_economics.py::test_lcoe_positive` |

> ⚠ **LCOE 折现期约定（2026-12 修正）**：`lcoe()` 的运维/发电量按 **t=1..n** 折现，
> 与 `compute_cashflow`/`_npv`（t=0 为投资年）保持一致。历史版本曾用 t=0..n-1，
> 导致"电价=LCOE 时 NPV 应为 0"不成立（偏 6.5%），已修复。
> 回归测试：`test_self_check.py::test_lcoe_uses_same_discount_period_as_cashflow`，
> 自洽校验：`validation/self_check.py::check_lcoe_npv_irr_consistency`。

## 电网并网容量约束（变压器 / 线路）

> 把"电网"建模为一个有容量上限的双向接口：送出（上网）与受电（购电）各有上限。
> 受电受限而无法满足的负荷记为**失负荷 unserved**，在能量守恒里显式计入、单独输出。

| 规则 / 公式 | 源码 | 测试 |
|---|---|---|
| 送出（上网）上限：export_t = min(盈余, export_limit)；超出部分计弃电 | `dispatch/rules.py::simulate_rule_dispatch` | `test_grid_constraints.py::test_rule_export_limit_existing_behavior_unchanged` |
| 受电上限：import_t = min(缺额, import_limit)；超出部分计失负荷 unserved | `dispatch/rules.py::simulate_rule_dispatch` | `test_grid_constraints.py::test_rule_import_limit_caps_purchase_and_records_unserved` |
| 能量守恒扩展：gen+购电+放电+**失负荷** = 负荷+充电+上网+弃电 | `validation/self_check.py::check_energy_conservation` | `test_grid_constraints.py::test_unserved_included_in_energy_balance` |
| MILP/LP 受电上限（imp≤import_limit），失负荷按高惩罚入目标后少供 | `optimization/milp.py::solve_dispatch_milp` | `test_grid_constraints.py::test_milp_import_limit` |
| 联合优化受电上限（imp≤import_limit，惩罚 1e3 元/MWh） | `optimization/joint_opt.py::solve_joint_capacity_milp` | `test_grid_constraints.py::test_joint_opt_import_limit_runs` |

## 内部自洽校验（validation/self_check.py）

| 校验项 | 源码 | 测试 |
|---|---|---|
| 能量守恒（gen+购电+放电 = 负荷+充电+上网+弃电） | `validation/self_check.py::check_energy_conservation` | `test_self_check.py::test_energy_conservation_passes` |
| SOC 边界 + 无储能时为 0 | `validation/self_check.py::check_soc_bounds` | `test_self_check.py::test_soc_bounds_passes` |
| 弃电率两种算法一致 + 弃电量闭合 | `validation/self_check.py::check_curtailment_consistency` | `test_self_check.py::test_curtailment_consistency` |
| 电价=LCOE ⇒ NPV=0 且 IRR=折现率 | `validation/self_check.py::check_lcoe_npv_irr_consistency` | `test_self_check.py::test_lcoe_npv_irr_consistency` |
| 固定容量 + 规则策略手算基线（无储能 / 含储能） | `validation/self_check.py::fixed_capacity_*_baseline` | `test_self_check.py::test_fixed_capacity_rule_baseline` |

## 融资与税务（economics/finance.py，可选扩展口径）

> 默认口径仍是 metrics 的"税前、全自有资金"；以下为 `compute_financed_cashflow` 的实现依据。

| 公式 | 源码 | 测试 |
|---|---|---|
| 等额本息年还款 A=P·r·(1+r)^n/((1+r)^n−1) | `economics/finance.py::annuity_payment` | `test_finance.py::test_annuity_payment_known_value` |
| 摊还表：本金合计=P、末年余额=0、利息递减 | `economics/finance.py::build_loan_schedule` | `test_finance.py::test_loan_schedule_fully_amortized` / `test_loan_interest_decreasing` |
| 直线折旧 capex/年限（前 n 年） | `economics/finance.py::straight_line_depreciation` | `test_finance.py::test_straight_line_depreciation` |
| 股东应税=EBIT−折旧−利息；全投资应税=EBIT−折旧（不含利息） | `economics/finance.py::compute_financed_cashflow` | `test_finance.py::test_tax_with_interest_shield` / `test_project_tax_excludes_interest` |
| 股东现金流=EBIT−利息−本金−所得税 | `economics/finance.py::compute_financed_cashflow` | `test_finance.py::test_debt_reduces_equity_investment` |
| 杠杆放大权益 IRR（当项目收益率>贷款利率） | `economics/finance.py::compare_leverage` | `test_finance.py::test_leverage_boosts_equity_irr_when_project_positive` |

**已知简化**：默认**不允许亏损结转**（应税利润为负的年份不缴税、也不退税）；
折旧年限默认 20 年（短于 25 年寿命，符合常见税法）；股东口径与全投资口径沿用同一折现率以便对比。

## 优化（容量-运行联合 MILP）

| 公式 / 规则 | 源码 | 测试 |
|---|---|---|
| 资本回收系数 CRF=r(1+r)^n/((1+r)^n−1) | `optimization/joint_opt.py::capital_recovery_factor` | `test_joint_opt.py::test_crf_zero_rate` / `test_crf_positive` |
| 代表日压缩（段内平均 + 权重和=365） | `optimization/joint_opt.py::build_representative_days` | `test_joint_opt.py::test_build_representative_days` |
| 功率平衡 gen+imp+dis = load+chg+exp+cur | `optimization/joint_opt.py::balance_rule` | `test_joint_opt.py::test_milp_energy_balance` |
| SOC 演进 soc_t=soc_{t-1}+η·chg−dis/η（日循环） | `optimization/joint_opt.py::soc_rule` | `test_joint_opt.py::test_milp_soc_daily_cycle` |
| 目标 max Σ_d w_d·(售电−购电) − opex·C − CRF·C | `optimization/joint_opt.py::obj_rule` | `test_joint_opt.py::test_milp_storage_arbitrage` |
| 环境收益（可选）= 上网电量 × (碳单价 + 绿证单价) | `optimization/joint_opt.py::obj_rule` | `test_environmental.py::test_env_on_adds_benefit_matching_breakdown` |
| 碳单价 元/MWh = carbon_factor(kg/kWh) × carbon_price(元/吨) | `optimization/joint_opt.py` | `test_environmental.py::test_env_unit_price_formula` |

## 运行策略

| 规则 / 算法 | 源码 | 测试 |
|---|---|---|
| MPC 滚动窗口（前视 H 步，执行前 step 步，再前移） | `strategies/__init__.py::MPCStrategy.run` | `test_strategies.py::test_mpc_beats_rule_under_tou` |
| MPC 单节点能量平衡（净值法，含电网充电） | `strategies/__init__.py::MPCStrategy.run` | `test_strategies.py::test_mpc_energy_balance` |
| 降级可见（求解失败 → 规则 + RuntimeWarning） | `strategies/__init__.py::MPCStrategy.run` | （行为测试：窗口全部成功时无警告） |
| 两阶段随机：概率加权追索 | `strategies/__init__.py::TwoStageStochasticStrategy` | `test_strategies.py::test_two_stage_weights_and_output` |
| 场景扰动（风/光/荷，风-光负相关） | `uncertainty/scenarios.py::perturb_scenario` | `test_scenarios.py::test_perturb_nonnegative_and_shape` |
| KMeans 场景缩减（簇占比=权重） | `uncertainty/scenarios.py::reduce_scenarios` | `test_scenarios.py::test_reduce_scenarios_k` |

## 机组启停 / 0-1 互斥（unit commitment）

> 默认调度为 LP（快）；`unit_commitment=True` 时加入 0-1 变量升级为 MILP。
> 物理意义：同一时刻不能既充又放、既买又卖（避免用互斥套利钻空子）。

| 规则 / 公式 | 源码 | 测试 |
|---|---|---|
| 充放互斥：chg≤P·u_chg, dis≤P·u_dis, u_chg+u_dis≤1 | `optimization/milp.py::solve_dispatch_milp`（`unit_commitment=True`） | `test_unit_commitment.py::test_uc_exclusive_charge_discharge` |
| 购售互斥：imp≤M·u_imp, exp≤L·u_exp, u_imp+u_exp≤1 | `optimization/milp.py::solve_dispatch_milp` | `test_unit_commitment.py::test_uc_exclusive_import_export` |
| 默认 LP 不启 0-1（保持既有口径与速度） | `optimization/milp.py` | `test_unit_commitment.py::test_uc_default_off_returns_none_flags` |

## SAM 对标（validation/sam_compare.py）

> 只做"固定容量 + 规则策略"的单场景对比；先校验两侧输入一致，再逐指标按阈值判定。

| 规则 | 源码 | 测试 |
|---|---|---|
| 输入一致性校验（SAM/ours 同参数，不一致报错） | `validation/sam_compare.py::validate_inputs` | `test_sam_compare.py::test_inputs_mismatch_raises` |
| 逐指标判定（年发电量 3% / LCOE 5% / NPV·IRR 定性） | `validation/sam_compare.py::compare` | `test_sam_compare.py::test_compare_close_results_pass` / `test_compare_large_deviation_fails` |
| 平台自算「我方」（按 SAM 参数跑固定容量+规则策略） | `validation/sam_compare.py::run_ours_from_inputs` | `test_sam_compare.py::test_run_ours_from_inputs_returns_all_fields` |
| 用户只放 SAM 数据自动对标 | `validation/sam_compare.py::compare_with_ours` | `test_sam_compare.py::test_compare_with_ours_uses_sam_inputs` |
| 同源对标：用用户自带气象/负荷 CSV 算我方出力 | `validation/sam_compare.py::run_ours_from_series` / `compare_with_ours_same_source` | `test_user_data.py::test_run_ours_from_series_uses_uploaded_data` |
| 用户气象/负荷 CSV 解析（列名/单位自动识别） | `data_sources/user_data.py::load_weather_csv` / `load_load_csv` | `test_user_data.py::test_load_weather_csv_basic` / `test_load_weather_csv_kmh_converted` / `test_load_load_csv_mw` |

## 真实负荷（OPSD）

| 规则 | 源码 | 测试 |
|---|---|---|
| 读 OPSD 2019 DE/FR 逐时负荷 + 缺测插值 | `data_sources/loads.py::load_opsd_sample` | `test_loads_real.py::test_load_opsd_sample_de` |
| 线性缩放到目标年电量 | `data_sources/loads.py::load_opsd_sample` | `test_loads_real.py::test_load_opsd_scale` |
