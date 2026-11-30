# SJTU Learning Assistant 文件能力开发计划

本目录保留文件身份、归档恢复、预览与学习任务的开发目标。具体功能状态以当前源码、测试和 `STUDENT_PRODUCT_ROADMAP.md` 为准。

## 目录

- `prompts/00-current-capability-consolidation.md`：现有能力与工程基线
- `prompts/01-p0-reliability.md`：归档、恢复与任务可靠性
- `prompts/02-p1-file-experience.md`：文件身份、预览与 AI 文件上下文
- `prompts/03-p2-study-task.md`：学习任务与课程上下文
- `SUPPORT_GAPS.md`：模型、API、前端与测试支持缺口

## 实现约束

沿用 Python、pywebview、React 及现有组件样式。预览共用 `NativePreviewBody`，按 `nativePreview.ts` 的内容类型分发，异步资源由 `useLocalPreviewSource.ts` 管理。后台服务负责进度持久化、失败恢复、路径校验和权限检查。

新增依赖时核对实际许可证和来源，更新 `THIRD_PARTY_NOTICES.md` 并运行现有许可证检查；发布包携带所用依赖的完整许可。
