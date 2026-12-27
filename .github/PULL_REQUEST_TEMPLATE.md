## 改动说明
<!-- 这个 PR 做了什么，为什么 -->

## 关联 Issue
<!-- 如 Fixes #123 -->

## 改动类型
- [ ] 新功能 feat
- [ ] 缺陷修复 fix
- [ ] 文档 docs
- [ ] 测试 test
- [ ] 构建/CI build/ci
- [ ] 其他

## 自查清单
- [ ] 本地 `.venv\Scripts\python.exe -m pytest -q` 全绿（`--cov-fail-under=75`）
- [ ] `ruff check src tests` 通过
- [ ] 若改公式/常数，已同步 `docs/FORMULAS.md` 与对应测试
- [ ] 未破坏单位契约（MW / MWh / 元/kWh）
- [ ] 计算层未新增 UI/网络 import；求解器不可用时仍显式报错
- [ ] 若涉及发版，已更新 `releases/<tag>.md` 与 CHANGELOG，并保证版本号一致
