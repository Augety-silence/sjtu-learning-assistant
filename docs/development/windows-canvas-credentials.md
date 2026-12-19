# Windows Canvas 同步凭据诊断（2026-12-19）

用户提供的调试包来自 Windows 11、冻结版 2.1.5。四次同步的数据库与设置阶段均成功，随后在 `canvas/credentials` 阶段以 `CanvasCheckError` 失败，分别耗时 47、47、31、47 毫秒，获取条目数均为 0，没有 HTTP 客户端或请求阶段记录。界面报告 Canvas 已配置，表示主进程发现了保存状态，不能证明后台进程读到了同一凭据。

本轮源码为 2.1.7。可以确认的缺陷是：普通冻结启动通过 `version_bridge.bootstrap` 安装共享本地凭据后端，而 `--background-sync` 原先跳过这一步。后台进程仅继承环境变量，无法继承主进程的后端对象；Windows 因而可能回退到 WinVault，读取不到主进程保存在共享本地配置中的 Token。这个缺陷与调试包现象一致，但调试包没有实际执行文件指纹和后台凭据后端信息，不能将它认定为旧版失败的唯一原因。

已修复 `version_bridge.runtime_entry`：冻结后台同步在导入业务模块前沿用 `SJTU_VERSION_ROOT` 初始化共享后端；只继承当前版本目录时恢复共享根，避免再次嵌套版本目录。后台不触发交互式旧凭据迁移，也不通过进程参数、环境变量或诊断文件传递真实 Token。普通界面与其他辅助入口保留原契约。

Canvas 本地凭据异常增加三个固定诊断码：`canvas_credentials_missing`、`canvas_credential_store_unavailable`、`canvas_dependency_unavailable`。同步阶段日志和调试包只导出白名单码，保留 HTTP 状态码，丢弃异常正文、未知码和凭据内容。旧包的脱敏日志没有足够信息，新增诊断码不会补造旧日志中缺失的事实。

验证使用两个全新解释器及临时合成凭据，确认主进程保存与后台读取一致、Windows WinVault 回退被禁止、版本目录不嵌套；11 项新增测试通过。诊断和 Canvas/邮件相关回归 47 项及 12 子测试通过。原始测试隔离失败、修正后的定向结果分别保留，没有把不同轮次当成一轮全量成功。

本轮未生成或安装新的 Windows 执行文件，也未验证用户的真实 Canvas 账户；当前连接的 Mac 设备没有作为 Windows 实机证据。Windows 上需使用包含此源码修复的构建后，再验证连接和同步；重新保存 Token 可能无法解决后台读取不同凭据库的问题。原诊断包保留，实际验收及边界见 `evidence/windows-canvas-credentials/verification.json`。

后续需补同一源码 Windows 冻结包及实际账户的保存、连接、同步回读。源代码修复可独立回退这四个模块与两份新增测试；不需要删除学习数据或现有凭据。
