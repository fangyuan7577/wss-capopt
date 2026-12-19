"""SAM 对标接口（占位实现，待 SAM 输出到位后补全）.

**当前状态：未实现。** 本模块只保留接口与数据结构，调用 ``compare`` 会抛
``NotImplementedError``，并提示缺少哪些外部输入。

为什么是占位而不是空文件
------------------------
- 保留稳定的调用签名（``cli`` / CI / 文档都指向它），SAM 结果到位后只需填实现；
- 明确"未实现"，避免仓库里出现"看着能用其实返回假数据"的模块（见 AGENTS.md 四.6）。

对标范围（已与用户确认）
------------------------
只做 **固定容量 + 规则策略** 的**单场景**对比：
    同一组容量、同一气象/负荷/电价 → 比年发电量 / 弃电率 / LCOE / NPV / IRR。
**不对** MPC / 两阶段随机做 SAM 对标（SAM 无等价实现，硬比无意义）。

使用方式（SAM 结果到位后）
--------------------------
    python -m wss_capopt.validation.sam_compare \
        --inputs docs/sam/inputs_x.csv --outputs docs/sam/outputs_x.csv

输入/输出字段定义见 ``docs/SAM_BENCHMARK.md`` 与 ``docs/sam/*_template.csv``。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ComparisonRow:
    """单个指标的三方对比行。"""

    metric: str
    unit: str
    sam_value: float
    ours_value: float
    abs_diff: float
    rel_diff: float
    verdict: str          # "ok" / "warn" / "fail"


@dataclass
class SamCompareResult:
    """对标结果。"""

    case_name: str
    rows: list[ComparisonRow] = field(default_factory=list)

    @property
    def all_ok(self) -> bool:
        return all(r.verdict != "fail" for r in self.rows)

    def to_markdown(self) -> str:
        lines = [
            f"# SAM 对标报告：{self.case_name}",
            "",
            "| 指标 | 单位 | SAM | 本项目 | 绝对差 | 相对差 | 结论 |",
            "|---|---|---:|---:|---:|---:|:--:|",
        ]
        for r in self.rows:
            lines.append(
                f"| {r.metric} | {r.unit} | {r.sam_value:,.4f} | {r.ours_value:,.4f} "
                f"| {r.abs_diff:,.4f} | {r.rel_diff*100:.2f}% | {r.verdict} |"
            )
        return "\n".join(lines)


# 判定阈值（与 docs/SAM_BENCHMARK.md「判定标准」一致）
DEFAULT_THRESHOLDS = {
    "annual_gen_mwh": 0.03,      # 3%
    "curtailment_rate": 0.03,    # 3 个百分点（按绝对值）
    "lcoe": 0.05,                # 5%
    "npv": 0.50,                 # 定性一致即可，放宽到 50%
    "irr": 0.50,
}


def compare(inputs_csv: str | Path, outputs_csv: str | Path) -> SamCompareResult:
    """执行 SAM 对标（**尚未实现**）。

    实现步骤（待补）：
        1) 读 inputs_csv，校验 SAM 与我方两侧参数完全一致（不一致直接报错，不允许带病对比）
        2) 读 outputs_csv 的 SAM 与 ours 两行
        3) 按 DEFAULT_THRESHOLDS 逐指标判定
        4) 返回 SamCompareResult

    Raises
    ------
    NotImplementedError
        永远抛出——本模块是接口占位，需要 SAM 的实际输出与字段确认后才能实现。
    """
    raise NotImplementedError(
        "SAM 对标尚未实现。需要先补齐两份外部输入：\n"
        f"  1) 输入参数：{inputs_csv}（参照 docs/sam/inputs_template.csv）\n"
        f"  2) SAM 输出：{outputs_csv}（参照 docs/sam/outputs_template.csv）\n"
        "字段清单见 docs/SAM_BENCHMARK.md。\n"
        "在此之前，请先跑内部自洽校验：python -m wss_capopt.validation.self_check"
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="sam_compare", description="SAM 对标（占位，未实现）")
    p.add_argument("--inputs", required=True, help="输入参数 CSV（docs/sam/inputs_template.csv 格式）")
    p.add_argument("--outputs", required=True, help="输出结果 CSV（docs/sam/outputs_template.csv 格式）")
    args = p.parse_args(argv)
    try:
        result = compare(args.inputs, args.outputs)
    except NotImplementedError as exc:
        print(f"[未实现] {exc}")
        return 2
    print(result.to_markdown())
    return 0 if result.all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
