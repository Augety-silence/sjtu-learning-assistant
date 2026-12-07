# SJTU Learning Assistant

面向上海交通大学学生的本地桌面学习助手，集中管理 Canvas 课程、消息、作业、资料、交大云盘和 AI 学习工作流。

当前发行版本为 **2.1.4**。此前 `v2.0.3-build-20261206` 的版本编号有误，本次重新构建双端包，并提供与安装包对应的源码；实际发行状态以 GitHub 为准。

[下载最新正式版](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) · [2.1.4 发行说明](docs/releases/v2.1.4.md) · [文档中心](docs/README.md)

## 产品展示与组件库

[打开交互展示](https://augety.top/sjtu-learning-assistant/iframe.html?id=%E4%BA%A7%E5%93%81%E5%B1%95%E7%A4%BA-%E4%BA%A7%E5%93%81%E4%B8%8E%E7%BB%84%E4%BB%B6--showcase&viewMode=story) · [组件实现与契约](dashboard-web/src/ui/README.md)

展示直接使用桌面应用的生产页面、导航、组件和主题。可以操作课程资料、视频、日程、消息、云盘及 AI 演示，查看五类组件的预览与真实源码。全部 51 条 Story 共用已有实现，展示数据保存在内存中。

![学习助手概览：真实生产页面，合成课程数据](docs/images/overview.png)

![组件库：搜索、控件状态与真实源码切换](docs/images/components.png)

截图来自已发布展示页。真实登录、系统权限、文件操作及模型请求在桌面应用执行；网页演示不作为校园服务实机验收。

## 开始使用

1. 下载 Apple Silicon Mac 的 DMG，或 Windows 10/11 x64 的安装器；Windows 也可选择便携 ZIP。
2. 安装并打开应用，在设置中完成所需的校园连接和 AI 模型配置。
3. 点击“立即同步”，再查看概览、消息、作业和课程资料。

普通用户不需要安装 Python 或配置数据库。详细步骤、旧版本配置迁移与首次启动问题见[使用指南](docs/user-guide/README.md)。Intel Mac 暂无直接安装包。

## 当前功能

- 课程与任务：Canvas 课程、公告、作业、截止事项及历史资料同步。
- 消息与云盘：邮件正文、图片、附件、本地归档，以及交大云盘文件和分享管理。
- 知识库与录播：课程讲义、Markdown、全文检索、字幕和课件同步阅读。
- 综合 AI：校园基础查询、学习问答、问卷工作流、配置辅助、内置技能与外部 MCP。
- 可编辑文档：生成和预览 Word、Excel、PPT；Excel 支持公式、图表和金融格式。
- 本机日程：macOS 系统日历与 Windows 本机日程；Windows 尚未接入 Outlook 同步或系统提醒。

权限、登录状态及上游服务会影响可用功能；已完成的工程验证与待验证范围见发行说明。密钥在本机保存，模型请求仅按所选服务和权限发送。

## 下载与源码

正式发行包含 macOS DMG/ZIP、Windows 安装器/便携 ZIP，以及 `SJTU-Learning-Assistant-2.1.4-source.zip`。源码附件从发行标签的精确提交生成，不包含本机配置、凭据、课程资料或构建缓存。

源码开发见[开发指南](docs/development/README.md)，仓库结构见[架构索引](docs/development/architecture.md)。当前说明、历史发行和测试证据分别在 `docs/user-guide/`、`docs/releases/`、`docs/verification/`；历史工作日志归入 `docs/archive/`。

## 参与与反馈

[贡献指南](CONTRIBUTING.md) · [安全政策](SECURITY.md) · [许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md) · [问题反馈](https://github.com/Augety-silence/sjtu-learning-assistant/issues)

开发接续读取 [PROJECT_HANDOFF.md](PROJECT_HANDOFF.md) 与 [STUDENT_PRODUCT_ROADMAP.md](STUDENT_PRODUCT_ROADMAP.md)。历史记录保留其当时的版本和验收结果，不作为当前版本已通过的证明。
