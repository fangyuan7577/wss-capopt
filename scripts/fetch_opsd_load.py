"""从 OPSD 下载真实逐时负荷，抽取指定年份 DE/FR 落地为样例 CSV.

用法：
    .venv\\Scripts\\python.exe scripts\\fetch_opsd_load.py [年份]

OPSD 数据集较大（~130MB），本脚本流式解析，只保留目标年份的目标列。
默认年份 2019（数据集最新版覆盖到 2020-09，2019 为完整自然年）。
产物：data/loads/opsd_<年份>_DE_FR.csv（已入库，供 offline 使用）。
"""
from __future__ import annotations

import csv
import io
import os
import sys
import urllib.request

URL = "https://data.open-power-system-data.org/time_series/latest/time_series_60min_singleindex.csv"
WANT = [
    "utc_timestamp",
    "DE_load_actual_entsoe_transparency",
    "FR_load_actual_entsoe_transparency",
]


def main(year: str = "2019") -> int:
    # 项目根目录（本脚本在 scripts/ 下，上跳两级）
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(here, "data", "loads", f"opsd_{year}_DE_FR.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)

    print(f"下载 OPSD（流式解析，仅取 {year} 年 DE/FR 负荷）...")
    # 流式读取远端 CSV，避免把 130MB 全读进内存
    req = urllib.request.Request(URL, headers={"User-Agent": "wss-capopt"})
    resp = urllib.request.urlopen(req, timeout=300)
    text = io.TextIOWrapper(resp, encoding="utf-8", newline="")
    reader = csv.reader(text)
    header = next(reader)
    idx = {c: i for i, c in enumerate(header)}   # 列名 -> 列号
    missing = [w for w in WANT if w not in idx]
    if missing:
        print(f"数据集缺少列：{missing}")
        return 1
    cols = [idx[w] for w in WANT]

    rows = []
    for row in reader:
        # 只保留目标年份、UTC 时间戳结尾为 Z 的行
        ts = row[cols[0]]
        if ts.startswith(f"{year}-") and ts.endswith("Z"):
            rows.append([row[c] for c in cols])
    resp.close()

    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        # 输出列名统一成平台使用的 DE_load_mw / FR_load_mw
        f.write("utc_timestamp,DE_load_mw,FR_load_mw\n")
        for r in rows:
            f.write(",".join(r) + "\n")
    print(f"写入 {out}：{len(rows)} 行，{os.path.getsize(out)//1024} KB")
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "2019"))
