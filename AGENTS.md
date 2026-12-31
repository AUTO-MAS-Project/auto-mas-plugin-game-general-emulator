# 贡献约定

普通 PR 改动 `src/general_emulator_adapter/` 时，新增恰好一条 [changelog.d 碎片](changelog.d/README.md)，不直接改版本号、根更新日志或已有碎片。纯文档、测试及 CI 不需要碎片；无用户可见变化的源码调整可由维护者标记 `skip-changelog`。

只有标记 `release` 的发版 PR 才提升版本号，并用 `python scripts/changelog.py collect` 收录目标分支已有碎片。标签只控制日志校验，不触发发布。

使用 AI 时按实际任务和 [PR 模板](.github/pull_request_template.md) 填写：模型和强度相同可合并，换模型、换强度或独立审查另起一行，按模板区分「未显示」和「自动（未显示）」，不猜测。提交者须理解改动并核对结果。
