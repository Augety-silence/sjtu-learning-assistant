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

## 继续审计：凭据、MCP 与 AI 终态

历史基线 a551636a916a5d2d8d216cb3649c9cb3c3e6c9d2 的 CI 已全部成功，包括 Windows 测试及双端未签名构建： https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47674128255 。本批源码提交 3489aa38f34ec5bd5f08ffb25afae34d4db19e06；后续维护文档提交不改变测试对应源码。

### 确认缺陷与回归

| 位置 | 触发与影响 | 修复与验证 |
| --- | --- | --- |
| local_credential_store.py | 第 1025 条凭据写入后，读取校验拒绝整个文件 | 写入复用读取校验；set/CAS 超限保留原密文，容量内更新兼容。对应测试新增 2 项 |
| version_profiles.py | cp1252 默认代码页下中文/emoji 快照写入失败 | 明确 UTF-8，验证实际写入与回读、源设置不变、重复准备幂等。对应测试新增 1 项 |
| credential_migration.py | 非 UTF-8 默认编码下中文失败报告写入失败 | 明确 UTF-8，验证 CLI 退出码与 JSON 回读。对应测试新增 1 项 |
| external_mcp.py | 重连覆盖工具取消勾选；发现期间关闭服务被重新启用 | 写回使用最新选择并检查关闭状态；兼容首次连接，配置变更仍拒绝。新增生命周期回归 6 项 |
| ai_tasks.py | 重复取消追加事件，晚到取消修改已提交终态标记 | 已取消或终结直接返回当前状态；覆盖 completed/error/cancelled 终态。新增回归 5 项 |

15 项新增回归在基线上为 11 failed、4 passed；修复后凭据/版本关联九个测试文件 152 passed、MCP 关联 86 passed、AI 任务/流缓冲/会话状态关联 37 passed。入口为 tests/test_local_credential_store.py、tests/test_version_profiles.py、tests/test_credential_migration.py、tests/test_external_mcp_lifecycle.py、tests/test_ai_tasks.py。

### Agent 责任及实际覆盖

- credentials_audit 唯一负责凭据存储、版本快照、迁移报告及三个对应测试文件；深入审阅 11 个模块、约 2100 行：credential_migration、local_credential_store、local_credential_access、version_profiles、version_bridge、unified_keychain、sensitive_config、campus_secret_store、ai_keychain、native_asr_keychain、credential_store。
- mcp_audit 唯一负责 external_mcp.py 和新增生命周期测试；深入覆盖 external_mcp 全文件、mcp_config_assistant 1–263、mcp_config_fields 全文件、mcp_config_self_test 全文件、web_search_mcp 全文件、mcp_packages 1–230。
- 主 Agent 唯一负责 AI 取消及测试、维护文档、共享 Git 索引、提交和同步，完成取消/事件链路核对与全量兼容验证。子 Agent 未切换分支、暂存、提交或推送，均已结束编辑。

以上为实际审阅范围，没有声明全仓库已深入审查。MCP timeout 配置契约仍待调用方核实，未列为缺陷或修改。

### 本机全量复验与边界

2026-12-07 固定主仓库后端全量 2734 passed、931 subtests passed、1 skipped，114.91 秒；保留既有 fork 弃用和合成重复 ZIP 条目两个警告。前端全量 104 文件、758 用例通过；本批未修改前端，不把历史构建结果归到本批提交。

Python 许可证、npm 186 个生产依赖、许可证回归 3 项、秘密模式扫描和 diff 检查通过。秘密模式扫描仍跳过八个非 UTF-8 文件。文档链接/版本在维护提交前复核。

第一次后端全量为 2733 passed、1 failed，隔离 HOME 使用 macOS /tmp 符号链接，归档安全检查按设计拒绝。改用真实路径 /private/tmp 后全量通过，没有削弱源码检查。

测试使用隔离 HOME、合成配置、null keyring、受控传输，只借用已有 Python 环境依赖，源码导入固定主仓库。未访问真实凭据、破坏登录、替换安装应用或清空用户数据。Windows 编码为 cp1252 模拟验证，未作 Windows 实机验收。

复验入口：固定主仓库 PYTHONPATH，TMPDIR=/private/tmp；使用 /Users/bytedance/Projects/sjtu-learning-assistant/.venv/bin/python 执行 /Users/bytedance/Projects/sjtu-ablation-2.1.5/backend_pytest_isolated_runner.py，参数 --isolated-home /private/tmp/sjtu-audit-20261207-full-home -q tests --tb=short。

### 定时接续和 CI

每天北京时间 02:00–08:00 的七个独立任务已启用，分别覆盖凭据/版本、MCP、校园 API/授权、AI 生命周期、Office、数据一致性、前端/跨平台/打包。任务下载指定 GitHub 分支到隔离云端目录，只读审计并输出中文飞书报告；每次记录完整 SHA、CI、覆盖和行为复现证据，至少启动两个审计 Agent。不接入本机主仓库，不自动修改或推送源码、不修改任务配置。

管理页： https://aime.bytedance.net/chat/scheduled-tasks?spaceId=b158bbcb-2b08-446e-9ff2-55acdeccb436 。模型要求写入参数，但页面没有独立模型项，未验证 GPT-6.1 Sol Max 强制绑定。

本工作分支 push 不自动触发现有 CI；本批未手动派发包含双端打包的工作流。上传后按完整 SHA 查询，没有新运行则记录未运行；不能借用基线成功。源码版本保持 2.1.4，不签发安装包或移动标签。

同步回读：源码与四份维护文档已上传，2026-12-07 01:48 北京时间本机、远端及 GitHub API 均为 d250d651c83a5d6d0245f7bd972a9e5980c7e6bd，工作区干净。已从 GitHub 下载该分支到隔离云端目录并确认相同 SHA；上述两个新 SHA 的 CI 查询均无运行记录。后续同步状态文档提交不改变源码。
