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


## 2026-12-14 体验网站修正

删除主导航底部及AI导航底部小网页菜单与onWebsite回调，水源流程改从现有浏览器进入。外层取消右侧介绍栏和等比缩放，使用纯白与中性灰；搜索高亮改蓝，任务和文件夹暖色改灰。保留13模块60入口、五条学习旅程与自定义路线。

最终HTML：`/Users/bytedance/Downloads/SJTU-学习体验工作台.html`；SHA256：`80c56d02f06cc8fe8a741ec27af4797de15587ab40accf851a1fc2f3b2ec727c`。应用资源由本机当前源码重新构建；课程、6件本机文件和水源三组载荷与原单文件逐字一致。

本机Node61项、两份生产React测试、直接file://原生Chrome1280×820与500px窄窗、24项外层交互、60首屏、2条水源及金融/媒体恢复链通过。Chrome viewport=null，仅使用隔离会话；安装App只读取窗口尺寸，不替换安装包。AI、提交、分享等仍为HTML内存模拟。版本2.1.4，不推送、不部署、不改真实账户数据。


## 2026-12-14 问卷普通填空、两行心理价位与条件显示

用户新要求替代MCxodtl6Voy6Q2xyVuGmGnkxyRf revision50的固定15题无跳转规则。沿用本机aime/1796044800-sso-210分支和2.1.4版本，问卷编号162695、填写链接https://wj.sjtu.edu.cn/q/gELS2zsN不变。修改前两次回读确认已发布且0答卷；经官方暂停收集、应用结构化保存与服务器回读后恢复发布，最终revision为ec8464df3b5056778780603f。

填空全部使用原生短填空和固定数字format，不再使用数字表格；生活费、在校天数、品牌杯数与均价分开。心理价位为单杯咖啡和学期卡费两行，各4项，24列原生布局；精简重复说明并固定标题换行。真实Chrome 1470×749中，同一行4输入框的Y分别一致，宽126—127，无溢出；平台xs=24的窄屏纵排代码已核对，未冒称手机实机验收。两道矩阵量表的8个回答行保留。共29原生控件、23行、35个回答字段；该数量不同于旧稿15个题组。

首题记录5个年龄层：17岁及以下、18—20岁、21—23岁、24—26岁、27岁及以上，均保留、不筛除。平台真实逻辑仅支持选择题，不支持直接比较数字填空；瑞幸近30天杯数采用0/1/2/3/4杯及以上互斥单选，4杯及以上再填写准确杯数并校验至少4。B采用题仅对0—3杯显示，B消费计划同时要求资格和选择是；A/C/D消费计划仅选是显示。其他品牌无消费时隐藏准确杯数和均价，瑞幸0杯时隐藏均价。9个条件题均服务器回读确认。C按原稿保留全员假设获券，未擅自套用B资格。分析时从分组与准确填空恢复数量，按资格和采用条件识别不适用，不能把隐藏字段或历史残值当有效消费量。

新增设计constraints：plain_inputs=true拒绝数字表格；conditional_questions列出全部条件题，缺少真实show_when拒绝保存。新增layout的完整、连续、不重叠网格校验及发布前回读门禁；short_text仅接受固定数字format，不开放任意正则或脚本。内置sjtu-questionnaire提示已要求逐题列出条件、覆盖边界和改答、禁止以文字填0替代跳转，不能通过删约束绕过校验。

旧对话缺失的本轮操作已改为独立应用执行回执，写入既有ai_task_events并在原会话展示；不创建用户消息、AI回复或假任务，不改变原任务结果。正式安装至/Applications/SJTU Learning Assistant.app并真实重启，原会话12条消息内容哈希、295任务完整记录哈希、326消息总数和6份配置文件哈希一致，数据库quick_check=ok。原会话已有6条真实回执，安装版截图确认可见；新模型请求0，测试答卷提交0。

验证：新增38项回归，初始17项中11失败/6通过；最终定向142通过，完整后端3251 passed、999 subtests passed、1 skipped、2既有warnings。新PyInstaller、严格签名验签、bundle/FFmpeg/Office/ZIP通过。沿用上一阶段已验证的278前端资源，本阶段无前端源码修改，未重复宣称跑过前端全量。真实填写页验证所有杯数分组、3/4杯边界、资格改答、A—D是/否、其他品牌条件与5个年龄层；最终预览为空、0答卷。既有其他体验界面工作区改动保留。本轮仅本机提交与安装，不push、不云部署。

证据：/private/tmp/sjtu-questionnaire-logic-20261214/，含design、field-map、presentation-red/green-final、backend-full、verification、mainline-installation、survey系列、browser-branch-verification、browser-final-layout、production-verification、restart-verification、preservation-final和production-restarted原生截图。上一阶段回执修复证据保留在/private/tmp/sjtu-production-history-20261214/。最终填写内容以survey-final为准；价格对齐修正后9处逻辑与首轮真实分支验收一致。
