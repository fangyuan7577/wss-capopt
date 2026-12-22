"""内部自洽校验：不依赖任何外部软件，只验证本项目自身的物理与经济一致性.

为什么需要
----------
外部对标（PyPSA / SAM）回答"跟别人算得一样吗"，但**前提是自己内部先自洽**。
如果能量不守恒、SOC 越界、弃电率与电量对不上，那对外比对了也没有意义。

本模块的 5 类校验
----------------
1. **能量守恒**：逐时 gen + 购电 + 放电 == 负荷 + 充电 + 上网 + 弃电
2. **SOC 边界**：0 ≤ soc_min ≤ soc(t) ≤ soc_max ≤ 1（无储能时 soc 恒为 0）
3. **弃电率核对**：curtailment_rate == Σ弃电 / Σ发电，且弃电量与"发电-直供-充电-上网"闭合
4. **LCOE 与 NPV/IRR 口径一致性**：若把电价恰好定在 LCOE，则 NPV 必然为 0、IRR 必然等于折现率
   （这是 LCOE 的定义推论，能同时验证三个指标用的是同一套现金流）
5. **固定容量 + 规则策略基线**：用手算得出来的固定算例，逐值核对规则调度引擎的输出

所有校验返回结构化结果，既可写入报告，也可在 pytest 中断言。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import BatterySpec
from ..dispatch.simulator import DispatchResult
from ..economics.metrics import compute_cashflow, lcoe


# --------------------------------------------------------------------------- #
# 结果容器
# --------------------------------------------------------------------------- #
@dataclass
class CheckItem:
    """单条自洽校验结果。"""

    name: str
    passed: bool
    detail: str
    max_error: float = 0.0       # 观测到的最大偏差（用于排序/定位）
    tolerance: float = 0.0


@dataclass
class SelfCheckReport:
    items: list[CheckItem] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(i.passed for i in self.items)

    def to_markdown(self) -> str:
        lines = [
            "# 内部自洽校验报告（SELF-CHECK）",
            "",
            "> 由 `python -m wss_capopt.validation.self_check` 生成，请勿手改。",
            "",
            f"- 全部通过：{'✅ 是' if self.all_passed else '❌ 否'}",
            f"- 校验项数：{len(self.items)}",
            "",
            "| 校验项 | 结果 | 最大偏差 | 容差 | 说明 |",
            "|---|:--:|---:|---:|---|",
        ]
        for i in self.items:
            mark = "✅" if i.passed else "❌"
            lines.append(
                f"| {i.name} | {mark} | {i.max_error:.3e} | {i.tolerance:.3e} | {i.detail} |"
            )
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 1. 能量守恒
# --------------------------------------------------------------------------- #
def check_energy_conservation(result: DispatchResult, rel_tol: float = 1e-6) -> CheckItem:
    """逐时校验：gen + 购电 + 放电 == 负荷 + 充电 + 上网 + 弃电。"""
    gen = np.asarray(result.gen_total_mw, dtype=float)
    uns = getattr(result, "unserved_mwh", None)
    if uns is None or len(uns) != len(gen):
        uns = np.zeros_like(gen)   # 无失负荷数组时按 0 处理
    # 供给侧 = 发电 + 购电 + 放电 + 失负荷
    lhs = gen + result.grid_import_mwh + result.battery_discharge_mw + uns
    # 需求侧 = 负荷 + 充电 + 上网 + 弃电
    rhs = result.load_mw + result.battery_charge_mw + result.grid_export_mwh + result.curtail_mwh
    err = np.abs(lhs - rhs)
    scale = max(float(np.max(np.abs(rhs))) if len(rhs) else 0.0, 1.0)   # 相对容差的基准量级
    max_err = float(err.max()) if err.size else 0.0
    tol = rel_tol * scale   # 绝对容差
    return CheckItem(
        name="能量守恒（逐时）",
        passed=bool(max_err <= tol),
        detail=f"最大绝对偏差 {max_err:.3e}（{len(err)} 个小时）",
        max_error=max_err,
        tolerance=tol,
    )


# --------------------------------------------------------------------------- #
# 2. SOC 边界
# --------------------------------------------------------------------------- #
def check_soc_bounds(
    result: DispatchResult,
    battery_capacity_mwh: float,
    spec: BatterySpec | None = None,
    tol: float = 1e-9,
) -> CheckItem:
    """校验 SOC 落在 [soc_min, soc_max]；无储能时 SOC 应恒为 0。"""
    spec = spec or BatterySpec()
    soc = np.asarray(result.soc, dtype=float)
    if battery_capacity_mwh <= 0:
        # 无储能：SOC 应恒为 0
        max_err = float(np.max(np.abs(soc))) if soc.size else 0.0
        return CheckItem(
            name="SOC 边界（无储能应为 0）",
            passed=bool(max_err <= tol),
            detail="未配置储能，SOC 应恒为 0",
            max_error=max_err,
            tolerance=tol,
        )
    # 分别测量低于下限与高于上限的越界量
    below = np.clip(spec.soc_min - soc, 0.0, None)
    above = np.clip(soc - spec.soc_max, 0.0, None)
    max_err = float(max(below.max() if below.size else 0.0, above.max() if above.size else 0.0))
    return CheckItem(
        name="SOC 边界",
        passed=bool(max_err <= 1e-6),
        detail=f"应满足 {spec.soc_min:.2f} ≤ SOC ≤ {spec.soc_max:.2f}，实测 "
               f"[{soc.min():.4f}, {soc.max():.4f}]",
        max_error=max_err,
        tolerance=1e-6,
    )


# --------------------------------------------------------------------------- #
# 3. 弃电率核对
# --------------------------------------------------------------------------- #
def check_curtailment_consistency(result: DispatchResult, rel_tol: float = 1e-9) -> CheckItem:
    """校验弃电率的两种算法一致，且弃电量与逐时电量平衡闭合。"""
    annual_gen = float(np.sum(result.gen_total_mw))
    annual_cur = float(np.sum(result.curtail_mwh))
    rate_field = float(result.curtailment_rate)
    rate_calc = annual_cur / annual_gen if annual_gen > 0 else 0.0   # 重算弃电率
    rate_err = abs(rate_field - rate_calc)

    # 弃电量闭合：弃电 == 发电 - 直供 - 充电 - 上网
    # 其中 直供 = min(gen, load) 由规则调度保证；这里用 to_load 反推更严格：
    #   gen = to_load_direct + charge + export + curtail，而 to_load = 直供 + 放电
    direct = np.asarray(result.to_load_mwh) - result.battery_discharge_mw   # 反推新能源直供量
    # 由能量平衡反推弃电量
    implied = (
        result.gen_total_mw - direct - result.battery_charge_mw
        - result.grid_export_mwh
    )
    energy_err = float(np.max(np.abs(implied - result.curtail_mwh))) if len(implied) else 0.0
    scale = max(float(np.max(np.abs(result.gen_total_mw))) if len(implied) else 0.0, 1.0)
    tol = rel_tol * scale
    passed = bool(rate_err <= 1e-12 and energy_err <= tol)
    return CheckItem(
        name="弃电率与弃电量核对",
        passed=passed,
        detail=f"弃电率字段 {rate_field:.6f} vs 重算 {rate_calc:.6f}；"
               f"逐时弃电量闭合误差 {energy_err:.3e}",
        max_error=max(rate_err, energy_err),
        tolerance=tol,
    )


# --------------------------------------------------------------------------- #
# 4. LCOE 与 NPV/IRR 口径一致性
# --------------------------------------------------------------------------- #
def check_lcoe_npv_irr_consistency(
    *,
    capex: float,
    yearly_opex: np.ndarray | float,
    annual_energy_mwh: np.ndarray | float,
    discount_rate: float,
    life_years: int,
    tol: float = 1e-6,
) -> CheckItem:
    """把电价恰好定为 LCOE 时，NPV 应为 0、IRR 应等于折现率。

    推导：LCOE = (Capex + Σ Opex_t/(1+r)^t) / Σ (E_t/(1+r)^t)。
    令 Revenue_t = LCOE·E_t，则
        NPV = -Capex + Σ (Revenue_t − Opex_t)/(1+r)^t
            = -Capex + LCOE·Σ E_t/(1+r)^t − Σ Opex_t/(1+r)^t
            = 0
    同时 NPV 在 r=LCOE 处为 0，故 IRR = r。三者用的是同一套现金流才算自洽。
    """
    L = lcoe(capex, yearly_opex, annual_energy_mwh, discount_rate, life_years)
    energy = np.broadcast_to(np.asarray(annual_energy_mwh, dtype=float), (life_years,)).copy()
    # 假设电价恰好等于 LCOE
    revenue = L * energy * 1e3  # 元/kWh × MWh × 1000 = 元
    cf = compute_cashflow(
        capex=capex,
        yearly_revenue=revenue,
        yearly_opex=np.broadcast_to(np.asarray(yearly_opex, dtype=float), (life_years,)).copy(),
        annual_energy_mwh=energy,
        discount_rate=discount_rate,
        life_years=life_years,
    )
    npv_err = abs(cf.npv) / max(capex, 1.0)   # 相对投资归一化
    irr_err = abs(cf.irr - discount_rate) if np.isfinite(cf.irr) else float("inf")
    passed = bool(npv_err <= tol and irr_err <= tol)
    return CheckItem(
        name="LCOE ↔ NPV/IRR 口径一致性",
        passed=passed,
        detail=f"令电价=LCOE({L:.5f}元/kWh) 时 NPV={cf.npv:.3e}（应≈0）、"
               f"IRR={cf.irr:.6f}（应≈{discount_rate:.4f}）",
        max_error=max(npv_err, irr_err),
        tolerance=tol,
    )


# --------------------------------------------------------------------------- #
# 5. 固定容量 + 规则策略基线（手算核对）
# --------------------------------------------------------------------------- #
def fixed_capacity_rule_baseline() -> tuple[bool, str]:
    """一个完全手算得出来的固定算例，逐值核对规则调度引擎。

    算例（4 小时，无储能，上网限额 1 MW）：
        wind = [5, 5, 0, 0]，load = [2, 2, 2, 2]，price_export=0.35, price_import=0.65
    手算：
        h0/h1：发电 5，直供 2，盈余 3 → 上网 1、弃电 2
        h2/h3：发电 0，缺额 2 → 购电 2
        合计：发电 10、上网 2、弃电 4、购电 4
        收益 = 2×0.35×1000 − 4×0.65×1000 = 700 − 2600 = −1900 元
    """
    from ..dispatch.rules import dispatch_revenue, simulate_rule_dispatch

    wind = np.array([5.0, 5.0, 0.0, 0.0])
    pv = np.zeros(4)
    load = np.array([2.0, 2.0, 2.0, 2.0])
    # 固定算例：上网限额 1 MW，无储能
    res = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0.0, battery_power_mw=0.0,
        export_limit_mw=1.0, price_import=0.65, price_export=0.35,
    )
    exp_export = float(res.grid_export_mwh.sum())
    exp_curtail = float(res.curtail_mwh.sum())
    exp_import = float(res.grid_import_mwh.sum())
    exp_gen = float(res.gen_total_mw.sum())
    exp_rev = dispatch_revenue(res, 0.65, 0.35)   # 收益 = 上网收入 - 购电成本

    # 与手算期望值逐项对比
    checks = {
        "发电": (exp_gen, 10.0),
        "上网": (exp_export, 2.0),
        "弃电": (exp_curtail, 4.0),
        "购电": (exp_import, 4.0),
        "收益": (exp_rev, -1900.0),
    }
    bad = [f"{k}: 实测 {v[0]:.4f} != 期望 {v[1]:.4f}" for k, v in checks.items() if abs(v[0] - v[1]) > 1e-6]
    ok = not bad
    detail = "无储能 4h 手算算例逐值一致（发电10/上网2/弃电4/购电4/收益-1900）" if ok else "; ".join(bad)
    return ok, detail


def fixed_capacity_battery_baseline() -> tuple[bool, str]:
    """含储能的固定算例（往返效率取 1.0，便于手算）。

    4 小时：wind=[3,3,0,0]，load=[1,2,2,1]，储能 10MWh/10MW，SOC 0.1~0.9，初值 0.5，η=1
        h0：发电3，直供1，盈余2 → 充电2（SOC 5→7）
        h1：发电3，直供2，盈余1 → 充电1（SOC 7→8）
        h2：发电0，缺额2 → 放电2（SOC 8→6）
        h3：发电0，缺额1 → 放电1（SOC 6→5）
    合计：充电 3、放电 3，SOC 收回 0.5，无上网无购电，无弃电。
    """
    from ..dispatch.rules import simulate_rule_dispatch

    spec = BatterySpec(round_trip_efficiency=1.0, soc_min=0.1, soc_max=0.9, initial_soc=0.5)
    # 含储能算例：往返效率取 1 便于手算
    res = simulate_rule_dispatch(
        wind_mw=np.array([3.0, 3.0, 0.0, 0.0]),
        pv_mw=np.zeros(4),
        load_mw=np.array([1.0, 2.0, 2.0, 1.0]),
        battery_capacity_mwh=10.0,
        battery_power_mw=10.0,
        battery_spec=spec,
    )
    chg = float(res.battery_charge_mw.sum())
    dis = float(res.battery_discharge_mw.sum())
    imp = float(res.grid_import_mwh.sum())
    exp = float(res.grid_export_mwh.sum())
    cur = float(res.curtail_mwh.sum())
    soc_end = float(res.soc[-1])
    checks = {
        "充电": (chg, 3.0),
        "放电": (dis, 3.0),
        "购电": (imp, 0.0),
        "上网": (exp, 0.0),
        "弃电": (cur, 0.0),
        "末态SOC": (soc_end, 0.5),
    }
    bad = [f"{k}: 实测 {v[0]:.4f} != 期望 {v[1]:.4f}" for k, v in checks.items() if abs(v[0] - v[1]) > 1e-6]
    ok = not bad
    detail = "含储能 4h 手算算例一致（充3/放3/SOC回0.5）" if ok else "; ".join(bad)
    return ok, detail


# --------------------------------------------------------------------------- #
# 汇总：跑完整自洽校验
# --------------------------------------------------------------------------- #
def run_self_checks(
    *,
    dispatch: DispatchResult,
    battery_capacity_mwh: float,
    battery_spec: BatterySpec | None = None,
    capex: float = 10_000_000.0,
    yearly_opex: float = 150_000.0,
    annual_energy_mwh: float = 20_000.0,
    discount_rate: float = 0.07,
    life_years: int = 25,
) -> SelfCheckReport:
    """跑全部内部自洽校验。

    ``dispatch`` 建议传一个"固定容量 + 规则策略"的结果，这样第 1~3 项才有物理意义；
    第 4 项是纯经济口径校验，与调度无关。
    """
    report = SelfCheckReport()
    # 1~3：调度物理自洽
    report.items.append(check_energy_conservation(dispatch))
    report.items.append(check_soc_bounds(dispatch, battery_capacity_mwh, battery_spec))
    report.items.append(check_curtailment_consistency(dispatch))
    # 4：经济口径自洽
    report.items.append(
        check_lcoe_npv_irr_consistency(
            capex=capex, yearly_opex=yearly_opex, annual_energy_mwh=annual_energy_mwh,
            discount_rate=discount_rate, life_years=life_years,
        )
    )
    # 5：两个固定容量手算基线
    ok1, d1 = fixed_capacity_rule_baseline()
    report.items.append(CheckItem("固定容量规则基线（无储能）", ok1, d1))
    ok2, d2 = fixed_capacity_battery_baseline()
    report.items.append(CheckItem("固定容量规则基线（含储能）", ok2, d2))
    return report


def _demo_dispatch() -> tuple[DispatchResult, float]:
    """构造一个带储能的确定性算例，供命令行/报告使用。"""
    from ..dispatch.rules import simulate_rule_dispatch

    n = 24
    h = np.arange(n)
    wind = 4.0 + 1.5 * np.sin(2 * np.pi * h / 24 + np.pi)
    pv = np.where((h >= 8) & (h < 17), 4.0 * np.sin(np.pi * (h - 8) / 9), 0.0)
    load = 5.0 + 1.0 * np.sin(2 * np.pi * (h - 8) / 24)
    res = simulate_rule_dispatch(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=8.0, battery_power_mw=4.0,
    )
    return res, 8.0


def main() -> int:
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    dispatch, cap = _demo_dispatch()
    report = run_self_checks(dispatch=dispatch, battery_capacity_mwh=cap)
    print(report.to_markdown())
    return 0 if report.all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
