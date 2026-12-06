# 消融审查修复记录

修复起点：`c68cdf806106268326ef36811ae58cb473166529`；沿用 `aime/1796044800-sso-210`。本轮为 2.1.5 准备源码，版本字段保持 2.1.4，既有发行标签和安装包不改变。

上一轮扫描 986 个代码文件、224976 行，深入审查 153 个文件和重点区段，最终确认 13 项缺陷。扫描范围不等同全部代码已经逐条证明正确；本轮只修复已确认的问题，不批量删除模块、历史证据或用户数据。

## 修复对应表

| 项目 | 修复 | 回归入口 |
| --- | --- | --- |
| 官方个人资料查询卡住 | jAccount 嵌套事务复用外层文件锁，保留跨线程互斥与异常释放 | `tests/test_ablation_regressions.py`：嵌套、跨线程、有界子进程中的真实查询链路 |
| Office 恢复破坏单 system 约束 | 恢复提示作为 user 消息追加，不再插入第二条 system | `tests/test_office_workspace.py`：普通响应、SSE 流式响应，真实 DOCX 预览提议 |
| MCP 重复保存断开连接 | 统一规范化并比较本机解密配置，相同配置不重置工具与权限，真实变更要求重连 | `tests/test_mcp_config_assistant.py`：stdio、HTTP 别名、SSE 与本机密钥回读 |
| Dashboard 关闭后创建转写服务 | 在实例工厂锁内拒绝关闭后的创建 | `tests/test_ablation_regressions.py`：关闭后工厂零调用 |
| 关闭期间在途转写继续执行 | 取消检查纳入服务停止状态；分块、规整回调与最终结果写入前检查 | 同文件：控制回调、分块、规整和最终返回四种路径；保留停止前检查点 |
| Windows 大压缩音频依赖 macOS 转换器 | 非 macOS 使用既有 FFmpeg 定位器；macOS 保留 afconvert | 同文件：模拟冻结 Windows 包内 FFmpeg、缺失/失败/超时、macOS 分支 |
| 七个预览 fixture 使用旧样式 | 改用统一 `productionStyles` 入口 | 前端全量测试；对应 fixture 构建共享生产样式 |
| 独立构建缺 PDF 资源 | 插件在成功写出 bundle 后读取 Vite 实际 root/outDir，复制字体、cmaps 与 WASM；测试服务关闭或构建失败时不复制 | `scripts/build_mcp_config_fixture.mjs` 构建后比较资源目录；加入 CI |
| 浏览器状态轮询堆积 | 等待、取消和超时有界；底层未完成读取继续计入容量，最多两条 | `dashboard-web/src/test/campusBrowserLifecycle.test.tsx` |
| 原生挂载更新堆积 | 合并为最新 bounds；隐藏可越过一条卡住的可见更新，revision 保持递增 | 同文件：在途容量、位置合并、切离、卸载、模态遮盖 |
| AI 状态不响应时停止/移交失效 | 状态与取消等待有界，取消独立发送；消耗停止信号后继续读取终态；移交保留后台任务，不同事件游标不合并底层请求 | `dashboard-web/src/test/aiTaskReadLifecycle.test.ts`：卡住、恢复、停止、移交、延迟结果 |
| 未知许可证被放行 | 缺失、未知、UNLICENSED 与无法识别的声明拒绝，要求明确审核 | `scripts/check_licenses.test.mjs` 与真实生产依赖锁文件 |
| SPDX AND/OR 混淆 | 解析括号与 AND 优先级，OR 仅选择完整可用分支 | 同文件：允许/禁止组合、未知条件与畸形表达式 |

浏览器生命周期抽为一个 hook，与现有有界读取池复用。读取池在每个资源容量上限内区分请求游标，避免恢复新页面时复用不完整事件范围。MCP 规范化复用同一校验入口；未增加新的依赖或平行配置系统。

## 本机验证结果

2026-12-07 在 macOS、本机现有源码分支验证；测试使用隔离 HOME、合成凭据和假网络传输，不改用户业务配置。

- 后端全量 pytest：**2719 passed、931 subtests passed、1 skipped**。
- 前端全量 Vitest：**104 文件、758 用例通过**。
- 前端 lint、TypeScript 与生产构建、MCP 独立 fixture、bugfix-native 模式构建通过；7 个修改后的 fixture 均编译通过。
- 生产、原生预览、MCP 独立预览与 7 页面合并预览四个实际 outDir 的 PDF 字体、cmaps、WASM 文件清单与依赖源目录一致。
- 许可证回归 **3 项通过**；Python 许可证检查通过；npm **186 个生产依赖**检查通过。
- 文档链接/版本、秘密模式扫描与 `git diff --check` 通过。秘密扫描有 8 个非 UTF-8 文件未作文本扫描，不能据此声明所有二进制无秘密。

后端保留既有 fork 弃用和合成重复 ZIP 条目两个警告；前端构建保留较大 Office/PDF chunk 提示。它们没有改变为本轮修复的通过证据。

## 验收边界与后续

Windows 音频转换通过平台分支与冻结包路径模拟，尚未在 Windows 实机运行。原生预览仅完成构建，未以本轮新安装包验证 WebKit/Edge 的实际交互。官方 API 使用假传输验证锁和调用链，不声称重新取得真实用户授权；MCP 用合成发现结果验证保存语义，不声称所有第三方 MCP 服务均已连通。

发行 2.1.5 前应补 Windows 实机大音频转换、原生网页切离/停止/移交及更新安装验证；从最终精确提交生成双端包并核对源码与附件身份。当前修复不自动删除或移动旧版 2.1.4 标签，不替换用户已安装的主线测试包。

[开发入口](README.md) · [当前交接](../../PROJECT_HANDOFF.md) · [发行检查](releasing.md)
