"""显式单位换算（供各仓适配层调用；内核本身不做换算）。"""
from __future__ import annotations


def mw_to_kw(mw: float) -> float:
    """兆瓦 → 千瓦（×1000）。"""
    return float(mw) * 1000.0


def kw_to_mw(kw: float) -> float:
    """千瓦 → 兆瓦（÷1000）。"""
    return float(kw) / 1000.0


def mwh_to_kwh(mwh: float) -> float:
    """兆瓦时 → 千瓦时（×1000）。"""
    return float(mwh) * 1000.0


def kwh_to_mwh(kwh: float) -> float:
    """千瓦时 → 兆瓦时（÷1000）。"""
    return float(kwh) / 1000.0
