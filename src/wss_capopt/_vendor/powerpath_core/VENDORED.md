# vendored powerpath-core 0.2.0

来源：`<工作区>/powerpath-core/src/powerpath_core`（MIT, fangyuan7577）。
随 wss-capopt 打包，作为 CI / 未安装本地 editable 时的回退内核。

- 优先使用外部 `powerpath_core`（本地 editable 安装）
- 缺失时 `economics/metrics.py` 回退到本副本
- 同步：把上游 `finance.py` / `units.py` / `__init__.py` / `LICENSE` 原样复制过来，**逐字节一致**，
  `tests/test_vendor_core.py` 校验两份逐值等价。
  - 唯一源 = `powerpath-core` v0.2.0（tag 所指提交）；**禁止在本仓单独改 vendor**。
