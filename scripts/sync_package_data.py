"""把仓库 data/ 下的样例数据同步进包内 src/wss_capopt/_data/.

为什么要同步
------------
pip 安装 wheel 后，仓库根的 `data/` 并不存在（只有 `src/wss_capopt/` 会被安装）。
因此凡是**运行时需要读取的样例数据**（功率曲线、负荷样例）必须随包携带。

约定
----
* 仓库根 `data/` 是**开发时的权威副本**（人工维护/下载）；
* `src/wss_capopt/_data/` 是**构建产物副本**，由本脚本生成，只随包分发；
* 代码读取顺序：包内 `_data/` 优先，找不到再回退仓库 `data/`（开发场景）。

用法
----
    python scripts/sync_package_data.py
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DATA = ROOT / "data"
PKG_DATA = ROOT / "src" / "wss_capopt" / "_data"

# 只同步运行时真正需要的子目录（weather/cache 是抓取缓存，体积大且非必要）
INCLUDE_DIRS = ["power_curves", "loads"]


def main() -> int:
    if not SRC_DATA.exists():
        print(f"缺少源数据目录：{SRC_DATA}")
        return 1

    if PKG_DATA.exists():
        shutil.rmtree(PKG_DATA)   # 每次重建，保证包内数据与仓库一致
    PKG_DATA.mkdir(parents=True)

    copied = 0
    for sub in INCLUDE_DIRS:
        s = SRC_DATA / sub
        if not s.exists():
            print(f"跳过（不存在）：{sub}")
            continue
        d = PKG_DATA / sub
        shutil.copytree(s, d)   # 递归复制该子目录
        n = len(list(d.rglob("*.*")))
        copied += n
        print(f"同步 {sub}: {n} 个文件")

    # 包内 _data 需要能被当作包数据找到：放一个 __init__.py 使其成为子包
    (PKG_DATA / "__init__.py").write_text(
        '"""内置样例数据（由 scripts/sync_package_data.py 生成，勿手改）。"""\n',
        encoding="utf-8",
    )
    print(f"完成：共 {copied} 个文件 -> {PKG_DATA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
