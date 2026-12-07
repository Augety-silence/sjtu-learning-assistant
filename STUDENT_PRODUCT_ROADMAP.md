# 当前产品路线

当前源码版本2.1.4，修复为2.1.5准备。本轮仅优化和修复已有代码，完成验证、维护文档及GitHub同步；不新增功能、不替换已安装应用、不签发正式Release或移动标签。历史发行和数据保留，失败重试不递增版本。

## 当前能力

课程与资料同步、消息聚合、云盘归档/分享、校园基础 API 查询、问卷工作流、本机日程、MCP 接入，以及可编辑 Office 生成与预览已在代码中接入。实际可用范围受账号权限、服务器会话、平台和测试场景约束，见[当前发行说明](docs/releases/v2.1.4.md)。

## 本轮完成范围

更正 Python 与前端版本为 2.1.4，重新构建双端并从精确提交归档源码。建立文档中心、用户指南、开发/架构/发行索引，归档历史日志与旧交接，避免首页持续叠加旧“最新版本”声明。

当前追加开发为 2.1.5 准备：用户已确认修复消融审查发现的 13 项缺陷，覆盖官方查询嵌套锁、Office 恢复消息、MCP 配置幂等、转写关闭生命周期、Windows 音频转换、浏览器请求限流、AI 任务停止/移交、预览样式/PDF 资源以及许可证门禁。已补回归用例并通过本机全量测试，见[修复与验收记录](docs/development/ablation-regressions.md)。源码版本仍为 **2.1.4**，本轮未签发 2.1.5、未替换已安装应用。

继续审计完成凭据容量、中文快照/报告编码、MCP 权限与关闭状态保护、AI 取消幂等。源码提交 3489aa38f34ec5bd5f08ffb25afae34d4db19e06；新增 15 项回归，本机后端 2734 项、931 子测试和前端 758 项通过，实际覆盖与边界见 docs/development/ablation-regressions.md。

用户另启用每天北京时间 02:00–08:00 七个独立云端只读审计任务，下载指定 GitHub 分支并返回结果；模型强制绑定未验证，见 PROJECT_HANDOFF.md。

## 下一步

- 从修复后的精确提交准备 2.1.5；发行前补 Windows 实机大音频转换、原生浏览器交互与安装更新验证。源码测试通过不能替代安装包验收。

- 在另一台设备验证旧凭据迁移、2.0/2.1 版本线切换和安装更新。
- 持续验证复杂 Office 模型参数修复与完整金融场景；保留既有失败证据，不将标准模式单场景成功表述为全部场景通过。
- 按用户优先级验证校园业务和问卷完整生产流程，来源查询优先官方 API；需要登录时复用应用支持的官方认证。
- 新文档按用途写入维护目录，旧记录保留对应版本、提交和验收边界。

不清空课程原件、人工稿、付费检查点或密钥；不将某一站点网页登录成功等同全部 API 授权。历史计划不是当前任务自动执行授权。

[开发交接](PROJECT_HANDOFF.md) · [文档中心](docs/README.md) · [历史路线全文](docs/archive/development/STUDENT_PRODUCT_ROADMAP-before-2.1.4.md)


## 本机追加迭代

六份定时报告的22条记录已逐项复核，21项修复已有实现，校园HTTP裸IPv6本机未复现并补合法代理兼容测试。三Agent并行完成凭据/版本、MCP/AI/Office/浏览器和前端/打包责任，覆盖及回归见 docs/development/ablation-regressions.md。后端 2798 passed、931 subtests passed、1 skipped；前端 105个文件、762项通过；lint、TypeScript和生产构建通过。本机安装与上传按实际回执更新，版本仍2.1.4。


本机追加迭代已从源码提交 5b001f54f9a5669e5bc520ab04f9d8d555028eaa 构建并实装至 /Applications/SJTU Learning Assistant.app；原生界面/桥接、冻结MCP/Office/FFmpeg及ZIP回读通过，旧包备份且既有配置保留。源码版本仍2.1.4，安装回执及同步/CI接续见PROJECT_HANDOFF。


本轮续审起点efd06c4，三个子Agent已完成凭据/MCP/Office/前端与主Agent校园链路13类修复，新增25后端及8前端行为回归。后端全量2823 passed、931 subtests passed、1 skipped；前端105文件/770项、lint、TypeScript及生产构建通过；源码ebd770bc7adace742168d2fdcb435d02ebf19635已同步，新CI47857465388七项全部成功，完整记录见docs/development/ablation-regressions.md与PROJECT_HANDOFF.md。既有能力与接口保持，版本仍2.1.4。本轮没有安装或发行。


## 2026-12-08 已有实现续审

三个Agent实际并行，数据一致性/MCP/后台任务五批修复已落地，新增19行为用例/5子测试，本机后端2842 passed/936子测试/1 skipped。产品展示沿用现有Storybook、@/ui和生产App；只完善已有功能演示，不新增校园业务能力。完整责任和证据见ablation-regressions.md最新段，提交与CI按实际SHA记录。
