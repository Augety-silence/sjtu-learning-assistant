# SJTU Learning Assistant

> 最新接续（2026-11-29，知识库MCP与播放器）：课程知识库已作为 MCP 服务列表末项，点击浮层配置，独立 stdio 仅提供5个知识只读工具。自动字幕改回画面内部；播放默认隐藏控件，鼠标停留3秒渐隐，上下键调音量，音量按钮缩小。主工作台与AI共享设置控件、侧栏15px字号与技能图标，账户与MCP图标区分。632前端测试、66相关后端及61子测试、Biome、生产构建、WKWebView合成交互和冻结知识MCP真实样本检索通过。2.0.1已在Mac可回退安装；277个前端文件及主二进制一致，70,281个保护文件安装期间无变化，AI已恢复。Windows真机和硬件三指未验收。本批仅本地提交与安装。证据：docs/releases/v2.0.1-player-idle-evidence.json。

> 最新接续（2026-11-29，工作台收敛）：邮件正文高亮定位与外链确认、全局资源策略和 MCP 入口、移除旧界面与资料项目、单标题与无描边说明、侧栏停靠调宽、连续全屏播放及独立字幕区已完成。本批 2.0.1 已在 Mac 可回退安装并重新启动，AI 已恢复，在途和排队均为 0。624 项前端测试、113 项本机后端及 93 子测试、Biome 与生产构建通过；签名、FFmpeg、Office、功能知识树、冻结包和安装后启动通过。277 个前端文件及主程序与构建包一致，70,281 个学习保护文件在安装期间核对无变化。 原生界面使用合成事件；Windows 真机和真实三指硬件手势未验证，未发送真实测试邮件。本批仅本地提交与安装，不推送 GitHub或修改既有 Release。 证据见 docs/releases/v2.0.1-workspace-refinement-evidence.json。

> 最新接续（2026-11-29，滚动、加载与外观预览）：同步浮层统一单层滚动；AI状态使用Lucide圆弧与完成/异常素材，修复共享加载样式未应用到2.0的构建范围；视频接入与播放器准备显示动态圆弧，四种现有风格提供预览缩略图。711前端测试、Lint、生产构建和Mac原生11组通过，减少动态效果以CSS规则模拟。已完成2.0.1本地可回退安装，280前端文件和主二进制一致，70033保护文件零变化，AI恢复。Windows未真机验证，本批不推送GitHub。证据：docs/releases/v2.0.1-scroll-motion-evidence.json。

> 历史本地补丁 2.0.2（2026-11-28）曾部署：在线追问隔离旧邮件、完整姓名相关性过滤、同源空结果停止与短回复。模型仍为 deepseek-chat，Bing 本轮仍无有效人物匹配。见 [本机修复和验收](docs/releases/v2.0.2-search-quality.md)。

> 2.0.0（2026-11-28）：完整界面迭代、外部 Skill／MCP、Mac 原生日历、播放器与悬浮文件预览。Windows 日程和安装兼容范围见 [发行说明](docs/releases/v2.0.0.md)，正式包状态以 GitHub Release 为准。

一个面向上海交通大学学习场景的本地桌面助手，把 **Canvas 课程、交大邮箱、作业截止时间、课程资料、交大云盘和 AI 学习助手** 集中到一个应用里。

**不需要安装 Python，不需要配置数据库，也不需要打开终端。** 下载与你电脑匹配的安装包，安装后在应用“设置”中填写账号信息即可使用。

[下载最新正式版](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest)

## 2.0.0

按审阅 HTML 重建完整 React + TypeScript 界面与独立 CSS，保留真实接口。综合助手与资料库助手、外部 Skill ZIP 原结构导入、多技能选择、标准 MCP 客户端、Mac EventKit 日历、文件悬浮预览已接入。Windows 支持本机个人日程和手动 ICS 导出；系统日历双向同步尚未接入。DuckDuckGo 搜索仍可能受上游反爬限制。完整能力与安装依赖见 [2.0.0 发行说明](docs/releases/v2.0.0.md)。

## v1.8.28 公开发行说明

完整功能版已加入 Windows 本地资源映射启动修复，并保留 Aime 工具输出、当前学期 Markdown 与云盘续传功能。公开附件仅 DMG、Windows 安装器 EXE 与便携 ZIP，详情见 [发行说明](docs/releases/v1.8.28.md)。

## 主要功能

- 学习概览：集中查看近期截止事项、未读消息和课程状态。
- Canvas 同步：同步课程、公告、作业、课程资料和模块。
- 邮件聚合：查看交大邮箱正文、图片和附件；正文搜索高亮并定位，外部图片开关位于总设置，外链悬浮显示实际网址并在确认后打开。
- 作业中心：按状态查看作业，并快速打开 Canvas 原页面。
- 资料归档：自动下载本学期资料，按课程和类别整理到本地。
- 云盘备份：在“云盘备份”页面手动把课程资料和邮件附件备份到交大云盘。
- 课程知识库：集中浏览自动生成的课程资料，支持目录、正文检索与悬浮预览；自动同步配置与搜索工具栏同排。
- 自动课件 Markdown：在“知识库”开启后，从已下载 Canvas 课件生成对应完整主题讲义；启动补扫、下载后增量更新，支持阅读、全文复制与 AI 检索，不设每日总调用额度。详见 [完整讲义说明](docs/knowledge-study-v3.md)。
- 历史课程：点击“立即同步”自动补齐往期课程资料目录，在“课程资料”下方按学期／课程文件夹浏览，顶部仅搜索。历史原件按需下载，不改变当前待办与通知范围；知识库与 AI/MCP 支持同一学期／课程过滤。详见 [使用与验收说明](docs/course-history.md)。
- AI Chat：综合助手与资料库助手提供学习问答和检索；技能与 MCP 在 AI 配置浮层管理，总设置也提供 MCP 服务入口。
- 独立语音识别与录播 Markdown：在设置中保存自己的硅基流动 API Key，默认 XingChenAGI/XingChenASR-V3.2-Ultra；明确授权后批量处理没有可用字幕原文的课程录播，提取音轨、按限制切分并断点生成完整 MD。保留原件、付费响应和人工修改，不覆盖聊天配置。使用说明见 docs/release-1.8.19.md。
- 本地提醒：在新公告、新作业、新文件或临近截止时发送系统通知。

## 三步开始使用

1. 从 [Releases 页面](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) 下载最新版。
2. 安装并打开应用。
3. 进入左侧 **“设置”**，至少配置 Canvas，然后点击右上角 **“立即同步”**。

第一次同步可能需要几分钟。同步完成后，概览、截止事项、消息和课程资料会自动出现。

## 下载哪个文件

| 你的电脑 | 推荐下载 | 说明 |
| --- | --- | --- |
| Mac（Apple 芯片） | `SJTU-Learning-Assistant-*-macOS-arm64.dmg` | 适用于 Apple Silicon Mac |
| Windows 10/11 64 位 | `SJTU-Learning-Assistant-*-Windows-x64-Setup.exe` | 推荐，大多数用户选择这个 |
| Windows 免安装使用 | `SJTU-Learning-Assistant-*-Windows-x64-portable.zip` | 解压后直接运行 |

文件名中的 `*` 是版本号。普通用户不需要下载 `.sha256` 文件。当前没有面向 Intel 芯片 Mac 的直接安装包。

## macOS 安装

1. 下载以 `macOS-arm64.dmg` 结尾的文件。
2. 双击打开 DMG。
3. 把 **SJTU Learning Assistant** 拖到 **Applications（应用程序）** 文件夹。
4. 在“应用程序”中打开 SJTU Learning Assistant。

### 如果 macOS 阻止第一次打开

当前安装包未经过 Apple 公证，首次打开可能出现安全提示。请按下面操作：

1. 在“应用程序”中找到 SJTU Learning Assistant。
2. 按住 `Control` 点击或右键点击应用，选择 **“打开”**。
3. 如果仍被阻止，进入 **系统设置 → 隐私与安全性**，点击 **“仍要打开”**。

不需要运行任何终端命令。

## Windows 安装

### 推荐：安装器

1. 下载以 `Windows-x64-Setup.exe` 结尾的文件。
2. 双击安装器，按提示完成安装。
3. 从开始菜单或桌面快捷方式打开应用。

如果 Windows SmartScreen 显示提示，可点击 **“更多信息” → “仍要运行”**。

### 免安装版

下载以 `Windows-x64-portable.zip` 结尾的文件，完整解压到固定文件夹，再双击其中的 `SJTU Learning Assistant.exe`。不要直接在压缩包里运行。

## 第一次配置

打开应用后，进入 **设置 → 连接配置**。四项连接可以分别配置，不需要一次全部完成。

### 1. Canvas（推荐首先配置）

Canvas 是课程、公告、作业和资料同步的来源。你需要准备 **Canvas Access Token**：

1. 登录 [上海交大 Canvas](https://oc.sjtu.edu.cn)。
2. 进入 **账户 → 设置**。
3. 找到 **已批准的集成**，创建新的访问令牌。
4. 复制生成的 Token。
5. 回到应用，在 **设置 → Canvas → 修改配置** 中粘贴并保存。

Token 通常只完整显示一次。不要发给其他人，也不要粘贴到聊天或公开网页中。

### 2. 交大邮箱（可选）

配置后可在“消息”中查看邮件正文、图片和附件。你需要准备：

- 完整的交大邮箱地址，例如 `name@sjtu.edu.cn`。
- 可用于邮箱客户端登录的密码；若启用了独立客户端密码，请使用客户端密码。

在 **设置 → 交大邮箱 → 修改配置** 中填写并保存。

### 3. 交大云盘（可选）

配置后，可在独立的 **“云盘备份”** 页面手动把已归档资料和邮件附件备份到交大云盘。你需要准备 **交大云盘 UserToken**，并在 **设置 → 交大云盘 → 修改配置** 中粘贴保存。

没有 UserToken 时可以先跳过，不影响 Canvas、邮箱和本地资料功能。应用设置页右上角提供了更详细的“配置指南”。

### 4. AI 模型（可选）

配置后可使用 AI Chat 和 AI 资料分类。你需要准备 AI 服务提供商的 API Key，以及对应的 Base URL 和模型名称。

在 **设置 → AI 模型 → 修改配置** 中填写并保存，然后点击 **“测试连接”**。未配置 AI 时，其他功能仍可正常使用，资料整理会自动采用规则分类。

### 5. 资料归档目录

在 **设置 → 归档偏好** 中可选择资料目录。默认使用“文档”中的 `SJTU Study` 文件夹。如果不确定，保持默认设置即可。

## 完成配置后的第一次同步

1. 回到应用主界面。
2. 点击右上角 **“立即同步”**。
3. 等待右上角提示同步完成。
4. 检查 **概览、截止事项、消息、作业中心、课程资料**。

同步在后台执行，期间可以继续使用应用。首次资料较多时，请保持网络连接。

## 隐私与安全

- 学习数据默认保存在你的电脑上，不要求自行部署数据库。
- Canvas Token、邮箱密码、云盘 Token 和 AI API Key 保存在系统安全存储中：macOS 使用 Keychain，Windows 使用凭据管理器。
- 已保存的密码和 Token 不会在应用界面中回显。
- 使用 AI 功能时，请求会发送到你配置的 AI 服务；不需要 AI 时可以不配置或关闭。
- 应用不会绕过学校系统权限，能看到的内容取决于你的账号权限。

## 常见问题

### 安装后页面是空的

通常是还没有完成同步。请先配置 Canvas，再点击右上角“立即同步”。

### Canvas 显示未配置

请确认粘贴的是 Canvas Access Token，不是统一身份认证密码，并删除 Token 前后的多余空格。

### 邮箱同步失败

确认邮箱地址完整、密码可用于邮箱客户端登录。如果启用了额外安全验证，请使用客户端密码。

### AI Chat 无法使用

在“设置 → AI 模型”中检查 API Key、Base URL 和模型名称，并点击“测试连接”。Canvas 和邮件功能不依赖 AI。

### 资料保存在哪里

默认在“文档”目录下的 `SJTU Study` 文件夹，可在“设置 → 归档偏好”中更改。

### 如何更新

打开 [Releases 页面](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) 下载最新版。macOS 用新应用替换旧应用；Windows 运行新安装器覆盖安装。正常更新不会主动删除本地数据、已归档资料或系统凭据。

## 获取帮助

请在 [GitHub Issues](https://github.com/Augety-silence/sjtu-learning-assistant/issues) 提交问题，并附上操作系统、应用版本、复现步骤和错误截图。截图前请遮住 Token、密码、API Key、邮箱地址等个人信息。

## 项目目标与发布方式

项目目标是把 Canvas 课程、交大邮箱、作业、资料归档和 AI 学习辅助集中到一个本地优先的桌面应用中，在不暴露凭据的前提下提供稳定的同步、检索、提醒和学习工作台体验。

后续功能迭代固定分为两个阶段：

1. **macOS 本机验证与原型确认**：先在 macOS 完成功能、交互和视觉验证。
2. **Windows 同步推进与跨平台确认**：原型确认后同步适配 Windows，并验证两个平台的行为和发布包。

GitHub 上的版本均按 **正式 Release** 发布并标记为 Latest，不使用 Pre-release。每个正式版本统一提供 macOS 与 Windows 安装包及 SHA-256 校验文件。

## 面向开发者

普通用户不需要阅读或执行本节内容。

- `dashboard-web/`：React + Vite 桌面界面。
- `sjtu_learning_assistant/`：Python 数据、同步、归档、通知和桌面桥接逻辑。
- `packaging/`：macOS 与 Windows 打包配置。
- `scripts/`：测试、检查和发布脚本。
- `tests/`：自动化回归测试。

参与开发前，请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md) 和 [AGENT.md](AGENT.md)。

Agent接续与改进规划：[改进图谱与日志](docs/improvement-map/README.md) · [作业默认全部实施规格（待实现）](docs/improvement-map/assignments-default-all.md)。图谱区分已验证事实、用户明确需求、工程建议与实验假设。许可证及第三方依赖声明见 [LICENSE](LICENSE) 和 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。


本地补丁 2.0.1（2026-11-28）：修复会话停止、执行中补充、日历参数纠正与循环输出；本机部署和真实验收记录见 [修复记录](docs/releases/v2.0.1-chat-interruption.md)。GitHub 正式发行仍为 v2.0.0。
