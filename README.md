# 2026-12-19 Windows Canvas 临时验证版已发布（2.1.6）

用户授权 GitHub 临时打包与上传。候选 8e8be23b69959e414281cbb01b2344242c8970c8 的 Windows 作业 50472441315 成功，预发布下载页：https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/windows-canvas-sync-50472441315-1。162 项 Windows 定向检查和 12 子测试通过、5 项跳过；前端 1496 项通过。真实 EXE、共享凭据、普通启动、校园浏览器及两次 Setup 安装/配置与数据保留门禁通过。安装器和便携包均已实际下载，SHA256 与 sidecar、GitHub digest 一致，便携 EXE 与原生安装验收摘要一致。

这是以已公开 2.1.6 为基础、仅增加四个同步凭据模块与定向测试的独立临时版；本地完整 2.1.7 校园设施改动未纳入 Windows 构建。用户真实账户尚未测试，不能认定其同步已恢复。新截图的“自动同步运行中”表示调度启用，“上次同步”取所有 SyncState 的最近成功时间，均不能证明本轮整体成功；当前包已按 operation_id 区分成功、部分完成与失败。额外发现附属 ASR 唤醒 I/O 可以覆盖终态，尚未证实用户命中，本次未修改；下一轮按新包同轮日志追踪。独立验收与待办见 evidence/windows-canvas-preview/verification.json。

下方保留此前源码修复与本地版本记录。

# 2026-12-19 Windows Canvas 后台同步凭据修复（源码）

用户提供的Windows2.1.5诊断包中，4次同步均在Canvas本地凭据读取阶段失败，尚未进入HTTP请求。当前2.1.7源码已补冻结后台同步的共享凭据初始化，以及缺失、不可读和依赖缺失的固定诊断码。11项新进程合成测试、47项诊断相关回归及12子测试通过；原始失败记录保留。Windows冻结安装版和真实账户尚未验证，不能宣称用户机器已恢复。细节见docs/development/windows-canvas-credentials.md与evidence/windows-canvas-credentials/verification.json。下一步需同源码Windows构建和实际连接/同步回读。

下方保留既有本机校园设施迭代及历史记录。

# 2026-12-19 监测按钮与请求限流修正（2.1.7本地）

最终候选307700fcaf8dc8d4f018aac36197438326b54911ac98a1544b0f44cb9b1f8033已安装到本机，主进程6480正常运行。前端20项、sandbox与本机后端各239项及22子测试通过；原生普通页及980×700侧栏功能通过，4幅合成任务截图已逐张复核。原来的提醒任务在正常启动后由误报缺资料转为限流等待重试，原日期、时间段与提醒模式保留；学习及跟踪数据库完整性检查通过。旧App和数据库备份保留，公开发行未改。

本轮修正创建、任务管理及删除确认按钮，区分主要、次要和危险操作；窄侧栏保持可辨识的按钮边界和两列排布，检查时间改为上海本地时间。图书馆请求频繁按可恢复限流处理，采用同源节流、分轮扫描、持久冷却和自动退避；界面显示等待重试及下次时间，立即检查不能跳过冷却。明确误归类的旧限流任务可恢复等待重试，用户主动暂停的任务保持暂停。

当前状态与最终安装证据见 [本轮验收](evidence/verification.json)。原始只读诊断区分真实任务错误、代码推断与未捕获的请求轨迹；没有把业务“请求频繁”推断为已捕获HTTP429。真实空位、预约成功及需用户补充的信息仍保留正常提醒。下一步按实际使用观察限流后的成功恢复，不通过立即检查反复请求官方接口。

下方保留上一轮及历史记录。

# 2.1.7 校园设施与全局侧栏迭代

本轮最终本机包为2.1.7，执行文件SHA256为4c993d5387bf18daf14ee82005d096357207601fe2297f097eb5b78324587346；已可逆安装并正常启动。前端21项、最终后端128项及22子测试通过。普通页和980窄侧栏的刷新同行、文字基线与精简说明由前端资源相同的前一安装候选功能回读确认；两次独立UI脚本未全部通过，原始结果保留。最终安装进程94965的默认图书馆座位已实时回读signed_in，同一进程较早的研讨空间回读也为signed_in，全程未重新扫码。详细范围见evidence/verification.json；旧版和学习数据库快照保留。

本轮后续修正：刷新与服务标签共用一行工具栏，统一控件和文字基线，删除重复说明。默认账户启动会私有复用整体校园SSO；图书馆按官方auth/address→authcenter授权链继续，只有auth/userInfo真实返回身份后才标记已登录。备用账户保持独立，网络预检失败可重试，迟到回调和重复探测受代际约束。真实安装及自动衔接结果见evidence/verification.json。

图书馆与会议室已增加自主查询、持续跟踪、空位提醒和一次性预授权预约。使用及运行边界见 [开发说明](docs/development/campus-facilities.md)，实际验收见 [本轮证据](evidence/verification.json)。默认在本机应用中运行，不需要JAIDE宿主。原项目说明保留如下。

本轮追加精简跟踪表单、中文日期选择与24小时制时间输入，以及由官方数据驱动的馆舍、区域和房间联动。校园浏览器侧栏改为全局入口，可在非AI页面使用，切换应用页面时保持当前网页；关闭侧栏隐藏原生网页，重新打开复用登录态。窄窗口按网页实际宽度缩放，必要时支持横向滚动。

本轮已在本机安装并正常启动2.1.7最终包。点击任意普通页面顶栏“浏览器”即可打开校园侧栏；跨页面、关闭重开、宽度调整、窄窗和登录控件可见性均在同包原生窗口通过验收。学习资料保留，旧应用及数据库已备份；完整结果见本轮证据，下方记录作为历史保留。

# SJTU Learning Assistant

面向上海交通大学学生的本地桌面学习助手，集中管理 Canvas 课程、消息、作业、资料、交大云盘和 AI 学习工作流。

本次发行版本为 2.1.6，归并最新应用改进与网站更新，提供 Windows x64、macOS arm64 安装包及对应源码。实际发行状态以 GitHub 为准。

[下载最新正式版](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) · [2.1.6 发行说明](docs/releases/v2.1.6.md) · [文档中心](docs/README.md)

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

正式发行包含 macOS DMG/ZIP、Windows 安装器/便携 ZIP，以及 `SJTU-Learning-Assistant-2.1.6-source.zip`。源码附件从发行标签的精确提交生成，不包含本机配置、凭据、课程资料或构建缓存。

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
