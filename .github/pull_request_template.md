## 改动说明

<!-- 这个 PR 解决什么问题？为什么用这种方式？ -->

## 类型

- [ ] feat：新功能
- [ ] fix：缺陷修复
- [ ] refactor：重构（不改行为）
- [ ] docs：文档
- [ ] build / ci：构建与流水线
- [ ] test：测试

## 验证方式

<!-- 怎么证明它是好的？列出命令与手工验证步骤 -->

```bash
cargo fmt --all -- --check
cargo clippy --all-targets -- -D warnings
cargo test --all-targets
```

手工验证（涉及真实按键注入时必填）：Windows 版本 + 目标程序 + 输入内容

## 检查清单

- [ ] 已运行 `cargo fmt --all` 与 `cargo clippy --all-targets -- -D warnings`
- [ ] 已运行 `cargo test --all-targets`，全部通过
- [ ] 新增行为有对应测试
- [ ] 用户可见的改动已在 `CHANGELOG.md` 的 `[Unreleased]` 中记录
- [ ] 相关文档已更新
- [ ] 未提交 `target/`、`.tmp/` 等本地产物

## 关联 Issue

<!-- Closes #123 -->
