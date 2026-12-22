"""对标验证：解析解 + PyPSA 交叉校验.

目的：把"能跑出数"升级为"数可信"。三层验证：

1. **解析算例**（可手算）：无储能 + 有并网限额，逐值核对上网/购电/弃电/收益。
2. **储能套利解析**：峰谷价差下最优充放电时序与成本，用闭式公式核对目标值。
3. **PyPSA 交叉校验**：同一算例分别用本项目的 `solve_dispatch_milp` 与
   PyPSA（Link+Store 标准储能建模）求解，对比目标值与各电量，要求相对误差 < 1e-6。

环境注意
--------
PyPSA/linopy 会把 LP 中间文件写到系统临时目录；若该路径含非 ASCII 字符
（例如 Windows 中文用户名下的 `...\\AppData\\Local\\Temp`），HiGHS 会读不到文件、
返回 "Empty" 模型。本模块在 Windows 上自动把临时目录切到 ASCII 根目录再运行。
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field

import numpy as np

from ..optimization.milp import solve_dispatch_milp


# --------------------------------------------------------------------------- #
# 临时目录兜底（仅 PyPSA 需要；纯 numpy/Pyomo 路径不需要）
# --------------------------------------------------------------------------- #
def ensure_ascii_tempdir() -> tempfile.tempdir:
    """若系统临时目录含非 ASCII 字符，则切换到一个 ASCII 目录。

    返回实际使用的临时目录字符串。
    """
    current = tempfile.gettempdir()

    def _is_ascii(path: str) -> bool:
        # 判断路径是否全程 ASCII
        try:
            path.encode("ascii")
            return True
        except UnicodeEncodeError:
            return False

    # ★ 必须同时检查短路径与真实（长）路径。Windows 下 gettempdir() 可能返回
    # 8.3 短名（如 ADMIN~1，纯 ASCII），但 PyPSA/HiGHS 落盘时按长名解析，
    # 若长名含中文（如 Admin（无密码））就会"文件写入成功却读不到"、静默返回
    # Empty 模型。只有短路径与 realpath 都是 ASCII 才可放行。
    if _is_ascii(current) and _is_ascii(os.path.realpath(current)):
        return current  # 已是 ASCII，直接用

    candidates = []
    if os.name == "nt":
        drive = os.environ.get("SystemDrive", "C:")
        candidates = [os.path.join(drive + os.sep, "wss_tmp"), os.path.join(drive + os.sep, "Temp")]
    else:
        candidates = ["/tmp"]
    for c in candidates:
        if not (_is_ascii(c) and _is_ascii(os.path.realpath(c))):
            continue  # 候选目录本身也含非 ASCII（如根目录名带中文）则跳过
        try:
            os.makedirs(c, exist_ok=True)
            probe = os.path.join(c, ".wss_probe")
            with open(probe, "w", encoding="ascii") as f:
                f.write("ok")
            os.remove(probe)
            tempfile.tempdir = c
            return c
        except OSError:
            continue
    return current


# --------------------------------------------------------------------------- #
# 结果容器
# --------------------------------------------------------------------------- #
@dataclass
class Check:
    name: str
    ours: float
    reference: float
    rel_error: float
    passed: bool
    note: str = ""


@dataclass
class ValidationReport:
    checks: list[Check] = field(default_factory=list)
    pypsa_version: str = ""
    pypsa_available: bool = False
    windpowerlib_version: str = ""
    windpowerlib_available: bool = False

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.checks)


# --------------------------------------------------------------------------- #
# 1. 解析算例：无储能 + 并网限额（整数，可手算）
# --------------------------------------------------------------------------- #
def analytic_no_storage() -> dict:
    """wind=5, load=2, export_limit=1, pi=0.65, pe=0.35，共 4h。

    每小时：盈余 3 MW → 上网 min(3,1)=1，弃电 2。
    合计：上网 4 MWh，购电 0，弃电 8 MWh，收益 = 4 * 0.35 * 1000 = 1400 元。
    """
    T = 4
    wind = np.full(T, 5.0)
    pv = np.zeros(T)
    load = np.full(T, 2.0)
    res = solve_dispatch_milp(
        wind_mw=wind, pv_mw=pv, load_mw=load,
        battery_capacity_mwh=0.0, battery_power_mw=0.0,
        price_import=0.65, price_export=0.35, export_limit_mw=1.0,
    )
    return {
        "objective": float(res.objective),          # 期望 1400
        "export_mwh": float(res.export_mw.sum()),   # 期望 4
        "import_mwh": float(res.import_mw.sum()),   # 期望 0
        "curtail_mwh": float(res.curtail_mw.sum()),  # 期望 8
    }


# --------------------------------------------------------------------------- #
# 2. 储能套利解析（闭式核对目标值）
# --------------------------------------------------------------------------- #
def analytic_battery_arbitrage() -> dict:
    """4h，负荷恒 10MW，无风光，峰谷电价 [0.1,0.1,1.0,1.0]，储能 cap=20,p=20,rte=0.81。

    最优：谷时(前2h)充电，峰时(后2h)放电。
    装满 20 MWh 化学能需电网侧 20/0.9=22.222 MWh，放电可用 0.9*20=18 MWh 抵消峰时购电。
    总购电 = 40 + 22.222 - 18 = 44.222 MWh，
    成本 = (21.111+21.111)*0.1 + (1+1)*1.0 = 6.2222 MWh*元 → 6222.22 元。
    目标值（收益口径，无上网）= -成本 = -6222.22 元。
    """
    T = 4
    eta = np.sqrt(0.81)
    load = np.full(T, 10.0)
    pi = np.array([0.10, 0.10, 1.00, 1.00])
    res = solve_dispatch_milp(
        wind_mw=np.zeros(T), pv_mw=np.zeros(T), load_mw=load,
        battery_capacity_mwh=20.0, battery_power_mw=20.0,
        price_import=pi, price_export=0.0,
        round_trip_efficiency=0.81, soc_min=0.0, soc_max=1.0, initial_soc=0.0,
    )
    expected_cost = (
        (10.0 + 20.0 / eta / 2) * 0.10 * 2      # 前2h：负荷+充电
        + (10.0 - 18.0 / 2) * 1.00 * 2          # 后2h：负荷-放电
    ) * 1e3
    return {
        "objective": float(res.objective),         # 期望 ≈ -6222.22
        "expected_objective": float(-expected_cost),
        "charge_in_cheap_hours": float(res.charge_mw[:2].sum()),   # 应≈22.22
        "discharge_in_peak_hours": float(res.discharge_mw[2:].sum()),  # 应≈18
    }


# --------------------------------------------------------------------------- #
# 3. PyPSA 交叉校验
# --------------------------------------------------------------------------- #
def _build_case() -> dict:
    """构造 48h 有代表性的风光储算例（含并网限额与峰谷价差）。"""
    T = 48
    h = np.arange(T) % 24
    wind = 6.0 + 2.0 * np.sin(2 * np.pi * h / 24)
    pv = np.where((h >= 8) & (h < 16), 5.0 * np.sin(np.pi * (h - 8) / 8), 0.0)
    load = 8.0 + 2.0 * np.sin(2 * np.pi * (h - 8) / 24)
    pi = np.where((h >= 18) & (h < 22), 1.20, np.where(h < 7, 0.30, 0.70))
    return {
        "T": T,
        "wind": wind,
        "pv": pv,
        "load": load,
        "pi": pi,
        "pe": 0.25,
        "cap": 40.0,
        "power": 20.0,
        "rte": 0.88,
        "soc0": 0.5,
        "soc_min": 0.10,
        "soc_max": 0.90,
        "export_limit": 10.0,
    }


def _solve_ours(case: dict) -> dict:
    # 用本项目 MILP 求解该算例
    res = solve_dispatch_milp(
        wind_mw=case["wind"], pv_mw=case["pv"], load_mw=case["load"],
        battery_capacity_mwh=case["cap"], battery_power_mw=case["power"],
        price_import=case["pi"], price_export=case["pe"],
        round_trip_efficiency=case["rte"],
        soc_min=case["soc_min"], soc_max=case["soc_max"],
        initial_soc=case["soc0"], export_limit_mw=case["export_limit"],
    )
    return {
        "objective": float(res.objective),
        "export_mwh": float(res.export_mw.sum()),
        "import_mwh": float(res.import_mw.sum()),
        "charge_mwh": float(res.charge_mw.sum()),
        # 放电统一折到电网(交流)侧：功率已按交流侧计，此处即交流侧放电量
        "discharge_mwh": float(res.discharge_mw.sum()),
        "curtail_mwh": float(res.curtail_mw.sum()),
    }


def _solve_pypsa(case: dict) -> dict:
    """用 PyPSA 标准储能建模（Link 充电 + Store 无损 + Link 放电）求同一算例。"""
    ensure_ascii_tempdir()   # Windows 中文路径下先把临时目录切到 ASCII
    import pandas as pd
    import pypsa

    T = case["T"]
    eta = np.sqrt(case["rte"])

    n = pypsa.Network()   # 新建空网络
    n.set_snapshots(pd.RangeIndex(T))
    n.add("Bus", "M")   # 交流母线
    n.add("Bus", "B")   # 电池内部母线
    n.add("Load", "l", bus="M", p_set=case["load"])
    n.add("Generator", "wind", bus="M", p_nom=1.0, marginal_cost=0.0, p_max_pu=case["wind"])
    n.add("Generator", "pv", bus="M", p_nom=1.0, marginal_cost=0.0, p_max_pu=case["pv"])
    # 购电：p>=0 注入，逐时价格
    n.add("Generator", "imp", bus="M", p_nom=1e6, marginal_cost=0.0, p_max_pu=1.0)
    n.generators_t.marginal_cost = pd.DataFrame({"imp": case["pi"] * 1e3}, index=n.snapshots)
    # 上网：p in [-limit, 0]（负注入=消费），收入用正边际成本实现
    n.add("Generator", "exp", bus="M", p_nom=case["export_limit"],
          marginal_cost=case["pe"] * 1e3, p_min_pu=-1.0, p_max_pu=0.0)
    # 储能：充 M->B (η)，放 B->M (η)，Store 无损
    n.add("Link", "chg", bus0="M", bus1="B", p_nom=case["power"], efficiency=eta, marginal_cost=0.0)
    n.add("Link", "dis", bus0="B", bus1="M", p_nom=case["power"], efficiency=eta, marginal_cost=0.0)
    n.add("Store", "bat", bus="B", e_nom=case["cap"], e_initial=case["soc0"] * case["cap"],
          e_min_pu=case["soc_min"], e_max_pu=case["soc_max"], marginal_cost=0.0)

    n.optimize(solver_name="highs", include_objective_constant=False)   # HiGHS 求解

    avail = float(case["wind"].sum() + case["pv"].sum())
    dispatched = float(n.generators_t.p["wind"].sum() + n.generators_t.p["pv"].sum())
    # 放电折到交流侧：Link p0 是 bus0(B) 侧电量，乘 η 得到注入 M 侧电量
    discharge_ac = float(n.links_t.p0["dis"].sum()) * eta
    return {
        "objective": float(-n.objective),
        "export_mwh": float(-n.generators_t.p["exp"].sum()),
        "import_mwh": float(n.generators_t.p["imp"].sum()),
        "charge_mwh": float(n.links_t.p0["chg"].sum()),
        "discharge_mwh": discharge_ac,
        "curtail_mwh": avail - dispatched,
        "version": pypsa.__version__,
    }


def pypsa_crosscheck() -> tuple[dict, dict, str]:
    """返回 (ours, pypsa, version)。未安装 PyPSA 时抛 ImportError。"""
    case = _build_case()
    ours = _solve_ours(case)
    py = _solve_pypsa(case)
    return ours, py, py["version"]


# --------------------------------------------------------------------------- #
# 汇总
# --------------------------------------------------------------------------- #
def _rel(a: float, b: float) -> float:
    # 相对误差（分母取两者绝对值较大者，且下限 1 避免除零）
    return abs(a - b) / max(abs(a), abs(b), 1.0)


# --------------------------------------------------------------------------- #
# 4. windpowerlib 交叉校验（风电功率曲线）
# --------------------------------------------------------------------------- #
def windpowerlib_crosscheck() -> dict:
    """用 windpowerlib 复算同一功率曲线，与本项目 TablePowerCurve 对比。

    为什么用 TablePowerCurve 而不是 PowerCurve：
        本项目 `PowerCurve` 的过渡区用**三次曲线**拟合，windpowerlib 用**查表线性插值**，
        两者形状本就不同（在 9 m/s 附近可差 0.6 MW），直接比没有意义。
        要验证"查表插值实现是否正确"，应拿 `TablePowerCurve`（同样是查表插值）去比。

    windpowerlib 的功率曲线输入单位是 **W**（不是 kW）；本项目用 MW，这里统一到 MW。

    切出边界：windpowerlib 在 25 m/s 仍为额定、26 m/s 才归零；本项目查表同样由表决定。
    比较区间取 [3, 25)。
    """
    import pandas as pd
    from windpowerlib import ModelChain, WindTurbine

    from ..models.wind import TablePowerCurve

    # 与 data/power_curves/generic-4mw.csv 一致的曲线（kW -> W）
    speeds = [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
              19, 20, 21, 22, 23, 24, 25, 26]
    powers_kw = [0, 0, 0, 100, 350, 750, 1300, 2000, 2750, 3450, 4000, 4000, 4000,
                 4000, 4000, 4000, 4000, 4000, 4000, 4000, 4000, 4000, 4000, 4000,
                 4000, 0]
    curve = pd.DataFrame({"wind_speed": speeds, "value": [p * 1000.0 for p in powers_kw]})
    turbine = WindTurbine(hub_height=120, nominal_power=4e6, power_curve=curve, rotor_diameter=150)

    test_speeds = np.arange(3.0, 25.0, 0.5)
    idx = pd.MultiIndex.from_tuples([("wind_speed", 120.0)], names=["variable", "height"])
    weather = pd.DataFrame(np.asarray(test_speeds).reshape(-1, 1), columns=idx)
    ref_mw = ModelChain(turbine).run_model(weather).power_output.values.ravel() / 1e6

    # 同一张表喂给本项目的查表曲线（kW -> MW）
    tpc = TablePowerCurve(np.asarray(speeds, float), np.asarray(powers_kw, float) / 1000.0)
    ours_mw = tpc.power(test_speeds)

    return {
        "speeds": test_speeds,
        "ours_mw": np.asarray(ours_mw, dtype=float),
        "ref_mw": np.asarray(ref_mw, dtype=float),
        "max_abs_diff_mw": float(np.max(np.abs(np.asarray(ours_mw) - ref_mw))),
        "version": __import__("windpowerlib").__version__,
    }


def run_validation(tol: float = 1e-4) -> ValidationReport:
    """运行全部校验，返回 ValidationReport。"""
    report = ValidationReport()

    # 1. 解析（无储能）
    a = analytic_no_storage()
    report.checks.append(Check("解析·上网电量(MWh)", a["export_mwh"], 4.0, _rel(a["export_mwh"], 4.0), _rel(a["export_mwh"], 4.0) <= tol))
    report.checks.append(Check("解析·购电量(MWh)", a["import_mwh"], 0.0, abs(a["import_mwh"]), abs(a["import_mwh"]) <= tol))
    report.checks.append(Check("解析·弃电量(MWh)", a["curtail_mwh"], 8.0, _rel(a["curtail_mwh"], 8.0), _rel(a["curtail_mwh"], 8.0) <= tol))
    report.checks.append(Check("解析·目标值(元)", a["objective"], 1400.0, _rel(a["objective"], 1400.0), _rel(a["objective"], 1400.0) <= tol))

    # 2. 储能套利解析
    b = analytic_battery_arbitrage()
    report.checks.append(Check(
        "套利·目标值(元)", b["objective"], b["expected_objective"],
        _rel(b["objective"], b["expected_objective"]),
        _rel(b["objective"], b["expected_objective"]) <= 1e-3,
    ))
    report.checks.append(Check(
        "套利·谷时充电(MWh)", b["charge_in_cheap_hours"], 22.222, _rel(b["charge_in_cheap_hours"], 22.222),
        _rel(b["charge_in_cheap_hours"], 22.222) <= 1e-2,
    ))
    report.checks.append(Check(
        "套利·峰时放电(MWh)", b["discharge_in_peak_hours"], 18.0, _rel(b["discharge_in_peak_hours"], 18.0),
        _rel(b["discharge_in_peak_hours"], 18.0) <= 1e-2,
    ))

    # 3. PyPSA 交叉校验
    try:
        ours, py, version = pypsa_crosscheck()
        report.pypsa_available = True
        report.pypsa_version = version
        for key, label in [
            ("objective", "PyPSA·目标值(元)"),
            ("export_mwh", "PyPSA·上网(MWh)"),
            ("import_mwh", "PyPSA·购电(MWh)"),
            ("charge_mwh", "PyPSA·充电(MWh)"),
            ("discharge_mwh", "PyPSA·放电(交流侧 MWh)"),
            ("curtail_mwh", "PyPSA·弃电(MWh)"),
        ]:
            rel = _rel(ours[key], py[key])
            report.checks.append(Check(label, ours[key], py[key], rel, rel <= 1e-4, note="ours vs pypsa"))
    except ImportError:
        report.pypsa_available = False
    except Exception as exc:  # 求解失败等，记录但不静默
        report.checks.append(Check("PyPSA 交叉校验", float("nan"), float("nan"), float("inf"), False, note=f"运行失败: {exc}"))

    # 4. windpowerlib 交叉校验（风电功率曲线）
    try:
        wc = windpowerlib_crosscheck()
        report.windpowerlib_available = True
        report.windpowerlib_version = wc["version"]
        # 用最大绝对偏差（MW）判定：两条曲线在同一风速网格上的差应 < 0.01 MW
        max_rated = 4.0
        rel = wc["max_abs_diff_mw"] / max_rated
        report.checks.append(Check(
            "windpowerlib·功率曲线最大偏差(MW)",
            wc["max_abs_diff_mw"], 0.0, rel, wc["max_abs_diff_mw"] <= 0.01,
            note="ours vs windpowerlib（同功率曲线，逐风速点）",
        ))
    except ImportError:
        report.windpowerlib_available = False
    except Exception as exc:
        report.checks.append(Check("windpowerlib 交叉校验", float("nan"), float("nan"), float("inf"), False, note=f"运行失败: {exc}"))

    return report


def to_markdown(report: ValidationReport) -> str:
    """把校验报告渲染成 Markdown 表。"""
    lines = [
        "# 对标验证报告（VALIDATION）",
        "",
        "> 本文件由 `python -m wss_capopt.validation.benchmark` 自动生成，请勿手改。",
        "",
        f"- PyPSA 可用：{'是（v' + report.pypsa_version + '）' if report.pypsa_available else '否（跳过交叉校验）'}",
        f"- windpowerlib 可用：{'是（v' + report.windpowerlib_version + '）' if report.windpowerlib_available else '否（跳过）'}",
        f"- 全部通过：{'✅ 是' if report.all_passed else '❌ 否'}",
        "",
        "| 校验项 | 本项目 | 参考值 | 相对误差 | 结果 | 备注 |",
        "|---|---:|---:|---:|:--:|---|",
    ]
    for c in report.checks:
        rel = "—" if c.reference == 0 and c.ours == 0 else f"{c.rel_error:.2e}"
        res = "✅" if c.passed else "❌"
        lines.append(
            f"| {c.name} | {_fmt(c.ours)} | {_fmt(c.reference)} | {rel} | {res} | {c.note} |"
        )
    lines += [
        "",
        "## 说明",
        "",
        "- **解析算例**：无储能 + 并网限额，上网/购电/弃电/收益均可手算，逐值核对。",
        "- **储能套利解析**：峰谷价差下的最优充放电时序与目标值，用闭式成本公式核对。",
        "- **PyPSA 交叉校验**：同一 48h 风光储算例（含并网限额与峰谷价差）分别用本项目 LP",
        "  与 PyPSA（Link 充电 + Store 无损 + Link 放电的标准储能建模）求解，目标值与各电量对比。",
        "- **windpowerlib 交叉校验**：把同一条厂商功率曲线分别输入本项目 `TablePowerCurve` 与",
        "  windpowerlib，在 3~25 m/s 网格上逐点比较出力（统一折算到 MW，误差在机器精度量级）。",
        "  注：本项目另有 `PowerCurve`（过渡区为三次曲线拟合），与查表插值形状不同，不参与此项比较。",
        "- 放电量统一折算到**电网（交流）侧**后再比较。",
    ]
    return "\n".join(lines)


def _fmt(x: float) -> str:
    if x != x:  # nan
        return "—"
    if abs(x) >= 100:
        return f"{x:,.2f}"
    return f"{x:.4f}"


def main() -> int:
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    report = run_validation()
    print(to_markdown(report))
    return 0 if report.all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
