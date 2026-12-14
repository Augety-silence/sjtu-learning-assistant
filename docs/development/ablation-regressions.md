# 消融审查修复记录

## 2026-12-14 后台任务焦点恢复剩余验收（接续最新）

接续 HEAD `64bf8038f69f8c53f2f2cf3ff496f3e17b71f253`，起始工作区和索引干净，沿用 `aime/1796044800-sso-210` 与原 origin。版本保持 2.1.4。主负责人独占本轮仓库外验收脚本、回执及四份维护文档；产品源码未改，20 处生产/测试文件指纹仍与上一轮构建回执一致，没有重跑全量测试、打包或安装。

两项剩余验收通过：在非目标对话页面，任务于实际 macOS 失焦期间完成，系统 Toast 展示后自然到期；首次恢复测试窗口时重展未读提醒；重展自然到期后，再次切走并恢复不重复展示。使用上一轮生产 Web 构建的直接 file 页面、内存 Bridge 和独立可见 Chrome，任务提交 1 次、取消 0 次、新会话 0 次、页面 JavaScript 错误 0。此结果属于受控任务验收，不扩大为正常安装软件中的真实模型通知验收。

此前另建 CDP 连接关闭焦点仿真仍失败。本轮 v5 按测试进程 PID 激活 Chrome 和 Finder，系统前台已准确变化，但页面仍 hasFocus=true。发现 Playwright 自身页面连接启用默认焦点仿真，改为独立 Chrome + connectOverCDP(noDefaults:true) 的默认上下文后得到原生 blur/focus。v6 已观察失焦、通知及到期，等待中前台变为飞书，脚本因错误要求 Finder 持续前台而中止；保留失败回执。v7 按“测试 Chrome 非前台且 document.hasFocus=false”核对持续失焦，实际完整通过。本轮没有覆盖 document.hasFocus、改写 document.hidden 或派发人工 focus/visibility 事件。回执记录 2 次原生 blur 和 3 次原生 focus，全部 isTrusted=true；失焦时 document.hidden=false，按窗口失焦记录。

原始证据：`/private/tmp/sjtu-background-tasks-20261214/focus-continuation-20261214/`，含 `focus_acceptance_v5/v6/v7.cjs`、`focus_native.py`、各次 `browser.json`、`controlled-file-v7/focus-recovery.png` 与 `continuation-verification.json`。旧 v3/v4 未验回执保留；本节修订的是受控 Chrome 两项焦点验收范围，正常安装 App 的真实模型边界仍待。用户日常 Chrome 登录资料没有作为夹具使用。

结束核对：17 份真实配置与本轮开始基线一致；开始时一份 credentials-v1.bin 已与上一轮基线不同，未读取正文或推断原因，不能称为本轮修改。持久任务仍 295，数据库 quick_check=ok，安装版本 2.1.4。隔离测试浏览器已退出，限时防休眠作业已解除，未改永久节能设置。没有发送真实付费模型任务、修改/发布问卷、push 或云端部署。原问卷业务仍缺真实保存/发布回执，不能由界面恢复推断完成。

下一步边界：正常安装软件中真实模型在 OS 失焦期间完成后的通知重展、Windows 实机及真实触控仍未验。此前完整测试、安装、正常 App 返回及窄窗结论继续引用旧回执，不算作本轮新验证。

## 2026-12-14 后台对话保持与统一提醒（最新）

接续干净 HEAD cf6ae799382582d4cf1e16930d7bdd8b8c3b097f，沿用 aime/1796044800-sso-210 与原 origin，不回退他人修改。源码本地提交 c46b05082a7addee6c9275e7f2c47918f462f826，共20文件。交互 Agent 独占 AIChatView/会话快照及测试；界面 Agent 独占通知组件/hook/测试与 v2/features.css；后端 Agent 独占 ai_tasks、dashboard_service、agent_runtime/loop 及三处测试；主 Agent 独占 App/API/后台观察器、整合、Git、打包、真机和四份维护文档。版本保持2.1.4，没有推送、云端部署或新模型/问卷写请求。

录屏18.32秒可确认 App 内会话切换，不能据此判定内存耗尽或 OS 失焦。正常安装版原任务6bf6c3f9在14:30已 completed、保存114字回复，但原窗口仍显示正在执行。新 App 首次进入AI后保留生产 RetainedView 宿主，离开页面只脱离DOM；轮询和流式结果按会话持续保存。切回合并历史、正文和轨迹；API按task/session+sequence去重、游标最多128。读取恢复最多3次，之后明确状态未知、保留正文，可读取同一任务，不自动重发；确认最终历史归属原任务后清理旧stream和未知提示，未确认历史保留原内容。

复用系统Toast展示回复就绪、明确等待确认、失败和状态未知，点击准确返回会话。当前聊天正文可见时抑制；AI内部技能/MCP/工作区/任务全页隐藏聊天时仍通知。requestedSession和旧pending-session/revision两入口成功后退出配置页，失败保留原页并用系统Toast提示。未读/已见与缓存均有界，窗口恢复时合并重展。共享Toast移除3px彩色侧边条及各kind侧色，保留系统1px边框、图标、按钮和原语义，不新造错误框。

后端新任务记录PID、进程启动标记与nonce；只恢复可证明失活的owner，保护活进程/其他服务，正常关闭自有线程写取消终态且晚结果不能覆盖。legacy无owner不按年龄猜死，明确状态未知并保留手动停止。配置确认独立300秒期限，未确认提议超时拒绝。追问携带同会话旧附件摘要，成功相同附件读取在同轮复用；来源Word问卷不误路由Office输出。问卷没有真实save/publish核验回执时不能仅凭重复读取算完成，也不按最终文字猜needs_input。

最终前端165文件/1334测试，lint、tsc -b、Storybook类型、仓库外生产构建通过。先红后绿覆盖缓存最终历史、配置全页可见性和两个返回入口；先前一轮V2Layout原5秒超时，原样孤立14项及后续全量通过，未放宽断言/超时。CSS在Biome配置中排除，按生产构建和实际截图验收。后端完整3165 passed、999 subtests、1 skipped、2既有warnings，收集3166，126.781秒；首轮3项失败来自模拟平台下/var临时HOME别名，仅改仓库外runner为/private/tmp canonical HOME后全量通过。测试隔离HOME/Path.home、空keyring和外网，只允许本地HTTP夹具。

直接file：生产App+内存Bridge、隔离可见Chrome，7终态通过，含外页/另会话/内部技能页/真实680px窄窗、等待确认/failed/unavailable；零重发、取消、新会话与JS错误，提示四边1px同色。两项Chrome焦点恢复始终报告hasFocus=true，明确未验，不伪造事件；原整跑rc1与7终态专用绿色分别记录。HTTP本轮未另跑，不把内存夹具称作真实模型执行。

新PyInstaller实际重建后端与前端，严格签名、bundle/FFmpeg/Office、ZIP解包比对和隔离启动自检通过；已更新/Applications/SJTU Learning Assistant.app，正常PID44816，278前端文件和主程序与新包一致，17配置SHA未变，安装产生1个旧App备份已清理。真实Quartz点击工作台/AI返回、Finder切出后按PID确认App前台、960×673窗口并恢复1280×820；实际截图正文/输入区和完成状态可见，无正在执行控件。task结果assistant字符串354与持久消息整数354同会话、同trace且114字逐字一致。原生AXPress初次未确认、AX全文匹配未通过，未冒称AX全文成功，正文由真实截图与DB回读核证。任务总数295前后相同、数据库quick_check ok。11月21日legacy running行无session关联，未按年龄擅自删除。

证据在/private/tmp/sjtu-background-tasks-20261214：verification.json、backend-full.json、native-final.json、mainline-installation.json，以及controlled-file-v1/v2红绿、焦点未验和最终截图。当前原问卷回复仍只是准备保存，不能据此称问卷业务完成；没有重发真实付费模型或发布问卷。Windows/触控、真实模型在OS切走期间的终态通知仍待；本轮不改变之前Wiki覆盖范围或原HTML全模块验收结论。

## 2026-12-14 结果提示布局与本机更新

接续0015987515a671a491206b38a6b0026d75bfa721，起点工作区/索引干净，分支/origin保持。主Agent唯一修改AIChatView、ui-2.css及对应测试文案；交互/界面两Agent只读审阅，不覆盖其他工作。源码本地提交2c26d7c3034d11b6ae7dd39d8155a9930fb12e38，版本2.1.4不变。

截图里的默认按钮与段落字形错位、按钮过高。历史缺回复与完成异常两处共用紧凑状态行，文字与操作统一14px/22px，去段落默认间距，文字链接取消左右填充与大块底色，局部28px控制高度；自然换行并保留焦点与原操作。历史说明精简为“这条消息暂无回复。”。本轮View82项、lint、tsc -b和仓库外生产构建通过；布局扫描结果为空。未将此前1291项全量计为本轮重跑。

已更新正常/Applications安装版，严格签名、ZIP解包比对与隔离启动自检通过；278前端文件与构建一致，11配置SHA不变。真实安装窗口1280×820与960×673验证执行记录按钮，实际高度29px，点击可打开侧栏，完成后恢复常用窗口。第一次坐标点击落到另一已有运行会话，改用原生AXPress准确选择短历史；未发送新任务或停止已有任务。截图/回执在/private/tmp/sjtu-notice-align-20261214。临时安装副本与限时防休眠作业结束后清理；未推送或云端部署。本轮未另跑HTTP/直接file，Windows/触控仍待。

## 2026-12-14 长输入与缺失回复修复（当前）

接续干净 HEAD a19e245adc32279b270eac8b879365071bf61578，分支/origin保持。源码本地提交01217dfe07222bead0482afe934dbebda3d6f865与41e7285d44f0edb54ecb08534d8b7995c36396e5，版本保持2.1.4；未推送、未云端部署。交互Agent独占View/API及对应测试，界面Agent独占Markdown/Bubble及对应测试，主Agent独占Composer及其测试、整合、Git、安装和四份维护文档。所有协作者已冻结，不覆盖其他工作。

确认并修复：完成结果空/缺字段丢失已有流式内容；完成后会话列表刷新失败被视为发送失败；长草稿绕过textarea限制；语音状态遮蔽发送错误；Markdown无局部失败保护。4000 Unicode码点限制保留超限全文并阻止发送；长或深Markdown以可展开原文呈现，保留正文。异常完成仅读取原任务，保留已有正文/轨迹，不自动重发；有界持久化最多20组task/session ID，不存正文。新问题仍可发送。真机另发现历史仅有user消息，新增缺回复提示及执行记录入口，运行中或已有异常提示时不重复。

先做失败回归，再修复。最终前端160文件/1291项、lint、tsc -b、Storybook类型、仓库外生产构建、文档链接/版本、秘密模式、186生产依赖许可证与diff检查通过。初次类型检查发现新增附件夹具缺summary/tags，补齐后通过；未放宽断言/超时。后端未修改、未重建，不将旧后端/Node/HTML验收计为本轮结果。

复用当前后端，仅替换已验证前端；签名严格验证、ZIP解包逐字节核对和安装隔离启动自检通过。最终正常/Applications安装App的278个前端文件与构建一致。实际鼠标/键盘打开原历史，缺回复按钮可见并打开执行侧栏；真实粘贴4001字禁用发送，4000字复制回读长度一致且发送恢复，测试草稿已清空，未点击有效发送或执行问卷。第一轮另验历史快速切换及删一字恢复。11配置文件SHA不变，现有资料线/数据库保留；两次安装新产生的旧App副本均已自动清理。

回执：/private/tmp/sjtu-long-input-20261214/verification-final.json、native-final.json、full-test-final.log及install-final/mainline-installation.json。正常软件验收与合成回归分别记录；本轮未另跑HTTP/直接file。现场日志/当前内存样本不足以证明原始峰值内存耗尽，原始空结果上游成因仍未确定；修复不宣称恢复历史未保存的回答。Windows与触控未验。限时防休眠作业结束后移除，不永久修改节能设置。

## 2026-12-13 安装版引导与历史备份清理（当前）

用户本轮明确要求在 App 内使用引导、部署到本机并删除 App 历史备份，覆盖上一节“不替换安装版”的边界。接续实际 HEAD `9aefe10f55ba0f43327cdf771e6373b124221441`，分支/origin保持，起点工作区与索引为空。源码本地提交 `fb67d7a64e0d4ae23c1be25cb23a21d0d16a76a3`，版本保持 2.1.4；没有推送、云端部署或真实申请提交。

三个协作 Agent 实际工作：交互 Agent 独占 update_installer.py、install_mainline_macos.py、test_automatic_update.py；界面 Agent 独占仓库外 native_ax.py，提供真实安装版的 AX/Quartz 检查；知识库协作 Agent 只读盘点备份并写精确清单。主 Agent 管 Git、打包、原生验收、删除与现有维护文档。没有覆盖、回滚其他人的工作。

确认升级成功后无限保留 UUID 旧包的问题。新增清理函数只处理目标同目录、精确 UUID 名称且同 bundle 身份的旧 App；拒绝链接及无效身份。原子替换和失败恢复保持，成功启动/验证后才清理；清理失败单独记录，安装成功状态保持。Windows 行为保持。新增六项回归，首批五项基线 4 failed/1 passed，最终现有测试文件 27 passed/10 subtests passed。

完整后端最终 3092 passed、990 subtests passed、1 skipped、2 个既有警告。首轮 3091 passed/1 failed 是 HOME 隔离与用例清空环境变量导致路径比较差异；仅修正仓库外运行器的稳定 Path.home，原测试和产品源码未因此改动，两轮回执分别保留。前端本轮 lint、TypeScript/生产构建通过；此前 156 文件/1213 项为上轮完整结果，本轮没有重复计入。最终 PyInstaller 新构建、签名、包结构、FFmpeg、Office、许可证、秘密模式及 diff 检查通过。

已实际替换并启动 `/Applications/SJTU Learning Assistant.app`，最终正常实例 PID 22992。最终包的 278 个前端文件与实际安装逐字节一致。真实安装版 WKWebView 通过七步引导浏览、Canvas 配置取消续接、课程和本地目录返回、学校模型配置返回、AI 试用及自由探索；试用前后真实 AI 请求总数不变。真实 Shift+Tab/Space 完成末页并返回概览；实际最小窗口 960×673 的底部按钮可见，稍后/恢复/Esc 通过，恢复1280×820。完整七步先在本轮首包完成，最终包 UI 字节一致并另做真实打开/下一步/返回；最终窗口留在引导首页。没有用独立 fixture、HTTP 或 Chrome 替代安装版验收。

精确盘点 262 项历史备份，最终升级自动删除15项、手工删除248项，共263项（包括本次新恢复副本）；清单剩余0，错误0。删除逻辑内容32,702,663,257字节；连同七处本轮临时构建/恢复副本清理后，磁盘可用空间增加28,895,526,912字节。已清空旧 App 包、恢复快照、完成更新残留与仓库历史备份容器。2270个配置和学习文件SHA未变，根数据库和活动2.1资料线数据库quick_check均ok。所有版本资料线、登录、当前配置、课程原件与人工笔记保留；旧2.0资料线未误当备份删除。

回执在 `/private/tmp/sjtu-native-deploy-20261213/`：cleanup-final.json、native-verification.json、native-contact.jpg、backend-full-final.log，以及 final/verification.json、final/mainline-installation.json。构建和安装暂存副本已经清除，回执中路径用于追溯，不代表仍保留旧包。直接 file 和 HTTP 本轮未另跑，沿用上一轮独立结论；正常安装软件的新源码验收已完成。Windows、触控及用户本人最终窗口确认仍待。学校申请须本人提交/审批，正式 Canvas OAuth 仍待管理员登记与实现；Wiki此前217/345的覆盖结论不因安装或模型入口而变为全量完成。


## 2026-12-13 初始化引导与学校 AI 申请（本机最新）

接续本机 `9cf4fada89f7c77f468ff49d4290206307a4cc02`，沿用 `aime/1796044800-sso-210` 与原 origin；开始索引为空、工作区干净，不回退或覆盖原成果。本批源码本地提交 `2a1745bc0c599397c60c5399288a1e4b8cf72d75`，版本仍 2.1.4；不推送、不部署、不替换安装版，不改真实登录、配置或凭据。

首次使用引导共七步：欢迎、Canvas、课程与资料、资料目录、学校 AI、AI 试用、自由探索。明确两项凭据均未保存时自动打开；读取失败、凭据状态错误与未知状态不判新用户。每步可返回或稍后配置；仅保存非敏感界面进度。配置后从原步骤续接，完成后自由探索，也可手动重开。目录入口直接定位归档偏好。真实 file 另复现并修复同设置路由不重新消费连接请求的问题；明确进入配置/目录时重新挂载设置页，普通刷新保持原生命周期。AI 试用仅预填，由用户发送，保留原问题与附件；不自动启用 AI 归档、Wiki 或同步。

设置默认显示且第一项为“账户与连接”；学校模型卡始终提供“一键打开申请”、获批后一键连接及进度核对。申请使用官方 `https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start`；本人填写真实用途并提交，学校审批后才能导入本人获批密钥并验证连接。未查询到已批准申请可能仍审批或未匹配，不证明从未申请。调用学校模型需校园网/VPN。内嵌浏览失败可由用户主动打开系统浏览器或手填本人密钥，保持旧服务兼容。

Canvas 经交大托管官方 OAuth 与 Developer Keys 文档核证：多用户应用必须 OAuth；当前实现仅兼容个人测试/已有令牌，没有正式 Canvas OAuth。开发者需一次向学校管理员登记应用及回调/scopes，普通学生只登录授权。不把个人测试令牌生成包装成正式申请，不猜开发者自助申请 URL。学校模型 Key 与 Canvas 令牌互不替代。

交互 Agent 负责 AI 入口、引导组件与 App 行为回归，界面 Agent 负责设置、学校模型卡及共享模态焦点，主 Agent 负责 App 集成、一次定位、设置分类、仿真桥接、完整检查、HTML、维护与 Git。所有文件明确唯一负责人，worker 不操作索引或提交。先复现缺入口/优先顺序/配置定位与标题键盘缺陷，再补行为回归。共享模态焦点修复标题 Shift+Tab/Tab，保留嵌套锁和退出还焦点；移除登录态重复入口。外层窗口缩窄时原先误切邻页、换掉 App 引导，新增 resize 行为回归并锁定当前页定位；用户真实滚动仍可翻页。实际截图另确认窄窗复制段过高遮挡引导底部，压缩窄窗标题/留白后实际600×673视口全部按钮可见。最后只用既有样式工厂替换唯一inline函数，App与素材字节保持；未再构建/替换生产dist。

本轮合成检查全部通过：前端完整结果 `156 个测试文件、1213 项`，详细计数见本机 frontend-full.log；Node 完整素材/导出/纵向脚本57项通过（串行；原断言/超时不变），详见 node-gallery-serial.log。lint、TypeScript、Storybook 类型、仓库外生产构建、秘密模式、许可证、diff 均通过，前端源码指纹在检查前后一致。检查回执 `verification.json` 与日志在 `/private/tmp/sjtu-api-onboarding-20261213/`。文档链接和版本在维护提交前另核。

直接 file 使用用户此前授权的本机隔离可见 Chrome / Playwright、`viewport:null` 与实际窗口，按真实鼠标移动/按钮点击验收设置默认流程、完整七步、Canvas/目录/学校 AI 设置返回续接、官方申请进入 AI 右侧辅助窗口、未获批反馈、AI 仅预填、返回/稍后/完成、标题 Tab/Shift+Tab 和实际窄窗。共 17 项记录，截图经主 Agent 实际复查。HTML：`/Users/bytedance/Downloads/SJTU-交互功能体验-20261213-申请引导.html`，21163506 字节，SHA256 `d2cd5f790292fa7881a4cc2d419e1610b0a21e8123b2bacaa2187eb7136e2318`。保留 13 模块、60 入口、758 配置步骤、6 原文件/888514 字节、水源 2 主题/4 精选帖和中文课堂仿真动画；本轮没有重跑旧 13 模块/219 默认动作或全部 758 步。

本轮 HTTP 未另跑，正常安装软件、新源码 WebKit、Windows、触控与用户本人最终窗口确认仍待；合成测试与直接文件分别记账。实际官方申请页此前只读观察标题“‘致远一号’AI模型API申请（测试）”、34 input/1 iframe，未填写提交、未取得密钥；HTML中申请、模型验证与 AI 输出均仿真，不能当实际获批/连接成功。Canvas 开发者登记与真正 OAuth 实现为剩余阻塞。此前 Wiki 正式覆盖 217/345、128 待处理保持原结论，学校模型连接不代表 Wiki 全量建成。

2026-12-11 本机续轮：接续1fc9968，修复新文件首开吸附页尾、目录Escape/外点击关闭与焦点归还、极窄顶部导航溢出，以及演示按压中途取消后的残留点击。实际两子Agent独占文件，主Agent整合；新增11项回归，前端151文件/1109项、Node54项、lint/TypeScript/生产构建/Storybook类型/秘密/文档/diff通过。最终Downloads续版HTML直接file验收13模块/219默认动作、60入口首屏及手动专项，HTTP另13首屏；源码仅本地提交2408c23e46a7。未逐项验收全部758配置步骤；正常软件、新源码WebKit、Windows、触控和用户本人窗口确认仍待验。


2026-12-11完善白色纵向演示：按可见窗口等比居中、整页滑动定位，移除底部播放控件；云盘呈现本机文件分享、有效期、复制与管理；水源使用本机真实查询节选并保持AI摘要同主题；课堂彩条改为30秒中文仿真动画，字幕和整理结果同步三章。60入口/758配置步骤，本轮最终HTML直接file验证13默认模块共219步、60入口首屏、原生窗口与手动流程，HTTP另验13首屏；完整检查通过。仅本地源码提交3b19609187c7，未推送、部署或修改真实配置。正常安装软件、WebKit、Windows及用户本人最终窗口确认仍待验。

2026-12-10按用户最新要求借鉴Dela介绍方法，改为纯白背景、黑灰文字、两行中文收益标题和一句短说明；取消独立反馈页，设置展示AI模型/语音模型配置及黑白主题自然过渡；首屏开始体验、末尾重新体验。右侧唯一生产App保持1280×792本机比例，渐显与连续鼠标定位点击保留，删除装饰canvas及动画监听，改原生连续滚动。13模块、59入口、750配置步骤和6件12月9日本机原文件；本轮最终HTML直接file完整默认流程共207步、8专项、缩小窗口7次直接鼠标操作及HTTP13首屏通过，46项Node回归与全量前端/lint/TS/生产构建通过。源码本地提交90749aac1325，正常安装软件/WebKit/Windows与用户本人窗口确认仍待验。

历史消融批次修复起点：`c68cdf806106268326ef36811ae58cb473166529`；沿用 `aime/1796044800-sso-210`。本轮为 2.1.5 准备源码，版本字段保持 2.1.4，既有发行标签和安装包不改变。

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


## 定时审计结果的本机修复闭环（2026-12-07）

固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0；origin https://github.com/Augety-silence/sjtu-learning-assistant.git；分支 aime/1796044800-sso-210。起点 b09373077524de30484faae67643e5e220bce825。源码保持 2.1.4，用户追加授权本机实装；不移动发行标签或签发正式 Release。

取回六份定时报告的22条原确认记录，逐项复核后21条落到源码。04点报告的裸 IPv6 NO_PROXY 在项目本机 httpx0.28.1/Python3.12.15未复现，保留合法代理行为，补兼容回归。07点实际产物为模板，仍无本次审计报告；14条平台/真实环境假设不自动升级成确认缺陷。GPT-6.1 Sol Max强制绑定未确认。本批不调整定时任务。

| 记录 | 位置与触发/影响 | 本机处置及回归 |
| --- | --- | --- |
| 02-01 | local_credential_access：decrypt ACL变成任意应用读取 | 仅加入当前可信应用，保留原selector/可信应用/非decrypt授权，收紧旧全应用ACL；test_local_credential_access、test_native_asr_keychain |
| 02-02 | update_installer：错误版本Windows EXE先执行后校验 | PE版本验证前置；HEAD原函数注入独立进程证实旧实现先执行一次；test_automatic_update |
| 02-03 | local_credential_store/version_profiles/version_bridge：自定义祖先链接重定向写入 | 共用实际根边界校验，拒绝自定义symlink/junction，允许root拥有的macOS /tmp /var /etc别名；test_local_credential_store、test_version_profiles |
| 02-04 | portable_profile：profile写失败时凭据已提交、残留半成品 | 复用版本目录文件锁，完整暂存后发布并提交凭据；失败清理本批目录，保留已有目录/凭据；test_portable_profile |
| 02-05 | sensitive_config：跨scope、target、revoked引用不能回读 | seal校验作用域与生命周期，工具原文回读重新封入untrusted scope，已绑定值重输入生成新引用；test_sensitive_config |
| 02-06 | system_config_changes：拒绝一个提议作废另一共享引用 | 成功保存拒绝状态后，只在最后一个可执行提议放弃时forget；test_sensitive_config |
| 02-07 | credential_migration：枚举失败次数冒充账户数 | 总数未知时pending_entry_count=null，区分已知失败账户与失败服务；旧version1整数回执可读；test_credential_migration |
| 03-01 | external_mcp：timeout被接受但仍固定45秒 | 复用有限正数校验并传wait_for；默认45秒，保留301/3600/3600.5兼容，不新增无依据上限；test_external_mcp_lifecycle |
| 03-02 | external_mcp：等价手动导入清连接/权限/工具 | 复用规范化和本机解密配置作比较，等价保留整行及引用；真实变更重置、旧损坏配置可恢复；同上 |
| 03-03 | AIExternalMCP：Tavily既有工具名无测试按钮 | search/tavily_search/tavily-search同一条件；AIExternalMCPSearch.test.tsx |
| 04-01 | 校园HTTP：报告称裸::1导致默认初始化崩溃 | 本机合成环境下未复现；三服务默认构造成功，校园/IPv6 bypass与其他域合法代理路由均验证；test_campus_http_environment。未改代理策略；其他异常代理的云端根因仍待环境证据 |
| 05-01 | ai_runtime：scope退出返回None，调用抛TypeError | 恢复可调用默认/外层检查器，覆盖异常退出与嵌套；test_ai_runtime |
| 06-01 | office_preview：删嵌入对象仍留Content_Types Override | 清理实际被删除部件的Override，保留Default/普通部件/原件；test_office_preview |
| 06-02 | office_integrity：孤儿.rels被当完整关系 | 检查_rels目录及所属部件，三种真实库生成包均拒绝孤儿关系；test_office_documents |
| 06-03 | dashboard_service/MaterialsView：课程XLSX走文本而丢既有富预览 | 复用office_preview及SpreadsheetPreview；原件/云端/公式/双表/冻结行/有界读取/MD恢复；test_dashboard_spreadsheet_preview、test_material_tree、MaterialsView.test.tsx |
| 06-04 | office_documents：PPT schema公布未实现page_break | PPT参数只公布已实现类型/字段，Word分页保留；真实PPT生成及jsonschema回归；test_office_documents |
| 08-01 | campus_web：binding.close异常跳过浏览器释放 | 快照后逐个释放、独立处理错误，保证后续进程关闭；test_campus_web |
| 08-02 | campus_web_native_host：closing阻断terminate/kill | 强制路径确保complete，保留主线程调度与晚到释放；test_campus_web_dock |
| 08-03 | 四个fixture：样式入口与生产分叉 | PreviewNative/ScrollMotion/Refinement/v2VisualAudit复用productionStyles；联合Vite编译通过 |
| 08-04 | package_macos_zip：-O跳过关键assert | 显式异常保留平台/路径/解包摘要校验；正常及优化模式正反路径10项；test_package_macos_zip |
| 08-05 | build_macos_app/CI：unittest遗漏pytest用例 | 改用既有pytest入口；同一MCP测试unittest收集0而pytest收集及通过25 |
| 08-06 | chat-steering两入口分叉，旧入口根目录构建失败 | 保留旧入口并import规范脚本；两个cwd实际构建及语法通过，规范脚本未改 |

### Agent责任与证据

credentials_repair唯一修改9源码：credential_migration、local_credential_access、local_credential_store、portable_profile、sensitive_config、system_config_changes、update_installer、version_bridge、version_profiles；8测试：test_automatic_update、test_credential_migration、test_local_credential_access、test_local_credential_store、test_native_asr_keychain、test_portable_profile、test_sensitive_config、test_version_profiles。新增17项回归，改正3个原ACL宽权限断言。责任8组162 passed/10子测试；跨模块17组332 passed/7子测试。

backend_repair唯一修改7源码：external_mcp、ai_runtime、office_preview、office_integrity、office_documents、campus_web、campus_web_native_host；6测试：test_external_mcp_lifecycle、test_ai_runtime、test_office_preview、test_office_documents、test_campus_web、test_campus_web_dock。八类基线22 failed/43 passed，23组修复后322 passed/28子测试；去掉无契约依据的timeout上限后MCP四文件76 passed。

frontend_build_repair唯一修改两组件、四fixture、两个组件测试、ZIP脚本/测试、macOS构建、CI和旧chat-steering入口共13文件。ZIP基线4个-O场景错误放行，Tavily UI基线2失败，XLSX组件基线1失败，旧入口UNRESOLVED_ENTRY。修复后Python35项、前端四文件22项、tsc/Biome/四fixture/两个构建入口/脚本语法通过。

主Agent负责dashboard_service.py、test_material_tree.py及两个新测试test_dashboard_spreadsheet_preview.py、test_campus_http_environment.py；XLSX基线4失败/3通过，修复后八组103 passed/18子测试。主Agent还负责维护文档、整合、索引/提交/同步与本机安装。各Agent均核对固定仓库/分支/HEAD；没有子Agent操作共享Git索引或覆盖他人修改，已停止编辑。

### 本机统一验证

后端全量：2798 passed、931 subtests passed、1 skipped。

前端全量：105个文件、762项通过；lint、TypeScript和生产构建通过。

使用项目要求Python3.12.15、Node22.22.0/npm10.9.4，解释器只借既有依赖，PYTHONPATH固定主仓库。隔离HOME为/private/tmp/sjtu-iteration-full-home，null keyring、合成配置与受控传输，不访问真实密钥。首轮执行通道无返回且未产生日志，未记通过；恢复后实际复跑。

真实校园授权、Windows实机、复杂Office全场景和真实Keychain ACL仍未作完整验收；额外Security内存只读核对未返回并取消等待，不计通过。受控Native/Windows回归不冒充实机。秘密模式扫描跳过非UTF-8二进制的边界继续保留。

安装与上传由后续实际回执记录；构建成功不等于已安装，旧基线CI成功不能替代本批SHA。旧run47674128255已重新回读completed/success，起点b093730的workflow_runs为空。本分支push不自动触发CI，应对新SHA派发并记录实际状态。


### 本机实装完成与同步接续

源码完整提交 5b001f54f9a5669e5bc520ab04f9d8d555028eaa，统一后端2798项/931子测试/1跳过，前端105文件/762项通过；macOS构建再次执行隔离pytest及前端门禁。实际签名为ad-hoc，包/FFmpeg/Office/plist、冻结MCP发现调用/UTF-8/只读注解、真实WKWebView完整AppShell与桥接启动、ZIP解包树摘要均通过。

安装至 /Applications/SJTU Learning Assistant.app；旧应用正常退出1个，原包备份 /Applications/.SJTU Learning Assistant.app.backup-dd60338ce16b46d0ab4bd0a4785d3dd6；新应用启动确认、额外实例0，版本仍2.1.4。安装后实际树摘要与候选验证记录一致；ZIP SHA256 ce4c352f35e8ce5e0b782962db252d5f050c248e8ca47cdcf17d5d25a1bcf3a9。安装回执保留仓库外 /private/tmp/sjtu-iteration-20261207-install/mainline-installation.json，不纳入Git。已有版本配置保留，未替换用户配置。

安装前检查当前版本线与当前进程的AI请求/任务均0；旧根与当前版本线历史running记录保留，其中当前版本线记录最后更新11月21日，早于原应用12月6日启动且无新事件，不作真实在途任务。安装辅助阻止原安装器的SIGTERM/SIGKILL回退，本次仅正常退出。

GitHub推送与新SHA CI按后续实际回读记录。本批未签发正式Release、未移动标签；原生启动及受控测试不等同真实校园授权、Windows实机或所有Office复杂场景验收。


## 上一轮GitHub同步与CI最终接续（历史记录）

本机实装源码提交5b001f54f9a5669e5bc520ab04f9d8d555028eaa，实装维护提交f0dd088defaed92e026b890ad0f0b00d17616d51已正常推送，推送后本机与origin完整SHA一致，工作区当时干净。

本批CI：https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47773002133 。实际head_sha=f0dd088defaed92e026b890ad0f0b00d17616d51，源码与实装仍对应5b001f；后续本段维护不改变源码或测试对应关系。状态：最终 completed/success；七个任务全部通过：Python单元测试、Windows Python测试、前端、许可证、秘密扫描、macOS未签名构建和Windows安装包构建；未移动发行标签或签发正式Release。

当前维护段收尾后单独提交并同步；最新维护HEAD以git rev-parse HEAD和origin分支回读核对。本轮无额外源码待提交，21项修复/22条处置完整记录已落地。余下为04点异常代理原环境复核、14条真实平台/授权假设及07点未交付报告；不自动新增功能，不重建定时任务，不宣称所有场景实机验收。

## 接续审计与修复闭环（2026-12-07，本轮）

本轮起点为 efd06c4e566b6a7317fb7fd67b7466da970ca728；固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0，origin 为 https://github.com/Augety-silence/sjtu-learning-assistant.git，分支 aime/1796044800-sso-210。开始时本机与远端相同、工作区干净，保留历史基线之后的全部提交。源码保持 2.1.4；本轮没有安装、签发 Release、递增版本或移动标签。

实际启动三个子 Agent 并行审计，确认问题随即修改本机源码。共修复13类缺陷，新增25项后端及8项前端行为回归；没有用问题清单替代源码交付。

| 责任与位置 | 触发条件与影响 | 本机修复与行为验证 |
| --- | --- | --- |
| credentials_audit：portable_profile.py | 导入已发布配置但尚未提交凭据时，并发导出产生混合快照，恢复缺少新凭据 | 导出复用 profile_write_lock，在同一锁内快照配置和凭据；实际加密导出、恢复与并发控制回归 |
| 同上 | 导出 fsync 失败留下半成品，阻止同路径重试 | 仅清理本次新建输出，保留既有文件；失败后同路径重试及既有输出保留回归 |
| mcp_office_audit：office_integrity.py | UTF-16 DTD绕过ASCII扫描，内部实体被展开；超深XML校验与预览分叉 | 复用 media_features._xml_root 的编码感知DTD/实体及既有节点/深度限制；真实合成DOCX、BOM/LE/BE与深度回归 |
| 同上 | 合法UTF-16部件能校验但inspect固定UTF-8解码失败，阻断编辑 | 按BOM/字节签名读取，统一返回UTF-8声明，保留注释、命名空间和其他部件；真实inspect→edit→库回读 |
| mcp_office_audit：mcp_packages.py | Windows默认cp1252代码页读取UTF-8 manifest，中文文件名乱码、下载包定位失败 | 明确UTF-8；中文ZIP的record→target→complete→downloaded→read→extract完整回归 |
| mcp_office_audit：mcp_config_assistant.py | 旧凭据丢失或旧timeout无效时，应用内配置工具在统一导入前失败，无法恢复既有服务 | 无法读取旧值时允许完整新配置进入现有校验与import_config；本会话引用恢复，其他服务原样保留 |
| 主Agent：jaccount.py、official_campus_queries.py、campus_sso.py | 非JSON的401/403被误判为network/invalid_response，续期未执行；官方查询甚至返回旧缓存 | HTTP授权状态优先且保持既有有界续期，403不刷新；HTML拒绝、续期成功/再次拒绝、拒绝不返回旧缓存及云盘验证回归 |
| 主Agent：campus_sso.py | SOAP Body/Fault/Detail/Error/Code异常类型触发AttributeError或TypeError | 校验既有响应结构并返回固定invalid_response，不重复请求；五种畸形响应及正常认证重试回归 |
| frontend_audit：SchoolModelAPI.tsx | 初始旧idle晚到覆盖新checking，停止轮询与自动导入 | 操作修订阻止旧状态写回，受控Promise时序回归 |
| 同上 | 每秒轮询慢桥接，10秒内堆积11次读取 | 复用boundedReadPool，同资源底层最多2条；单轮询等待、超时恢复和卸载晚到回归 |
| 同上 | 父onChange变化触发重复初始化，旧回调被调用 | 最新回调ref保持读取生命周期稳定，重渲染与正确回调行为回归 |
| 同上 | ready之后import响应尚未完成，按钮解锁造成重复提交 | importPending覆盖实际导入生命周期；独立轮询确认终态即解除Busy，旧请求不能清新pending；慢导入、挂起请求恢复及Busy回归 |
| 同上 | poll已确认connected，旧importing响应仍覆盖终态；反向旧poll也可覆盖新导入结果 | 导入响应与状态读取互相按操作修订失效，双向晚到行为回归 |

### 审计覆盖和文件责任

credentials_audit完整审阅7模块1456行：portable_profile、version_profiles、version_bridge、local_credential_store、unified_keychain、sensitive_config、system_config_changes。唯一修改portable_profile.py和test_portable_profile.py，新增3项，基线2 failed/8 passed；关联8测试文件157 passed。

mcp_office_audit完整审阅9模块2445行：office_integrity、office_preview、office_documents、office_workspace、external_mcp、mcp_config_assistant、mcp_config_self_test、mcp_packages、ai_tasks；另核对media_features的XML安全解析区段。唯一修改上述3源码及test_office_documents、test_mcp_packages、test_mcp_config_assistant，新增10项均复现基线失败；关联12文件174 passed、6 subtests passed。

frontend_audit完整审阅SchoolModelAPI、OfficePreview、TokenUsageDashboard、useLocalPreviewSource、usePageDraft、useVideoPresentation、useChatSessionTasks、useChatMeasure和boundedReadPool；核对NativePreviewBody的Office key分发、JAccountConnections 80–155、CourseMarkdownSyncPanel 1–220、driveTransfers轮询/取消/释放区段。唯一修改SchoolModelAPI.tsx及同目录测试。前端累计新增8回归，首批基线4 failed/原4 passed，终态晚到另复现1 failed；初版组件10项及关联36项通过。整合时新增importPending在原导入Promise挂起、poll已connected时仍锁住Busy，两项新增回归在20b1cfb上2 failed/10 passed；补修在轮询终态解除Busy，以单个瞬时导入身份保护then/catch/finally，旧请求不能清新pending。最终组件12项、关联38项、Biome与TypeScript通过。

主Agent负责三个校园源码及新test_campus_auth_response_errors.py、维护文档、整合与共享Git操作。核对校园SSO、jAccount read/续期/回调及官方缓存调用链，并读取database、desktop_database、compilation_cache、video_slide_cache相关区段；后四者未形成新证据，不修改。新增12项基线全部失败；修后校园关联7文件93 passed、9 subtests passed。

每个文件只有一个修改负责人，子Agent没有checkout/reset/rebase/clean、暂存、提交或推送。三个子Agent均已停止编辑。没有把动态加载或搜索无引用当作删除依据，没有新增产品功能或平行系统。

### 本机统一验证及边界

固定主仓库后端全量：2823 passed、931 subtests passed、1 skipped，123.80秒。保留既有fork弃用与合成ZIP重复成员两项警告。

前端补修后全量105测试文件、770用例通过，31.42秒；全仓前端Biome（364文件）、TypeScript及生产构建通过（Vite 6.69秒），保留既有Office/PDF大chunk提示。Python许可证、npm186个生产依赖、SPDX回归3项、秘密模式扫描及git diff检查通过；秘密扫描仍跳过8个非UTF-8文件，不声称二进制全部无秘密。文档17份、本地链接144项、版本2.1.4检查通过。

测试使用Python3.12.15、Node22.22.0/npm10.9.4、隔离/private/tmp HOME、null keyring及受控传输；只借既有解释器依赖，cwd/PYTHONPATH固定主仓库。不读取真实密钥、不清空用户数据、不替换已安装应用。Windows代码页为模拟，不声称Windows实机、真实Keychain/校园授权或所有复杂Office场景已经验收。

### 云端、GitHub与接续

重新查询旧CI 47674128255及最新源码对应CI 47773002133，均completed/success，后者head_sha=f0dd088defaed92e026b890ad0f0b00d17616d51、源码对应5b001f54f9a5669e5bc520ab04f9d8d555028eaa；七项任务全部成功。不能借用旧CI证明本轮新源码。

通过本地浏览器读取Aime七个定时任务状态及06点/07点执行页；07点会话58c180d4-10b9-4469-b291-f2638ade9a60仍只有模板，没有实际审计报告，不把“任务完成”当审计证据。06点4557befa-bde7-418f-8879-d73f97475ecf属于已处置的历史批次。没有重建、修改或重跑这些定时任务。

云端只读下载起点精确SHA的7关键源码文件（凭据导出、Office完整性、MCP包、三个校园模块、SchoolModelAPI），逐个Git blob摘要与本机git ls-tree相同，没有克隆/替换主仓库或在镜像修改。云端无鉴权GitHub整树API返回403 rate limit exceeded，因此未把整树云端复核记为成功；GitHub身份和后续同步由本机正常Git及已授权GitHub连接核对。

本批提交、同步及新CI状态在后续回读段记录。剩余仅未证实的真实平台/授权/更新安装边界及07点报告缺口；这些不是待修的已确认代码缺陷。下一批继续审阅数据库迁移/并发导入、未深审前端生命周期和校园回调，先核对最新HEAD与本段覆盖，避免重复。


本批首个源码/维护提交20b1cfbab090618e379e76a9a46632613c21373b；其后补修仅改前端原两文件及现有维护记录。后端源码与2823/931结果保持对应，最终前端770项及构建覆盖补修。GitHub同步与新CI以最终回读记录为准。


同步及云端复核：最新源码ebd770bc7adace742168d2fdcb435d02ebf19635已正常push；本机、origin工作分支及GitHub提交API相同。云端按此完整SHA回读本批14源码/测试文件，Git blob逐个与本机git ls-tree相同。新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47857465388 ，head_sha相同，最终completed/success，七项全部成功；更新时间2026-12-07T16:10:25Z（北京时间12-08 00:10:25）。Linux 2820 passed/4 skipped/931子测试，Windows 2791 passed/33 skipped/929子测试，macOS构建内隔离pytest 2823 passed/1 skipped/931子测试，前端105文件/770项。双端冻结包WKWebView/EdgeChromium桥接及MCP发现/调用/UTF-8/只读注解通过，不请求真实校园网页。平台跳过数不同，如实区分。主Agent最终维护提交只改文档，不变更本次测试对应源码。CI监控中一度本机查询90秒超时、公开API403；本机基本Git复核与公开页面仍成功，随后有界单API恢复并取得上述最终结果，没有据查询失败判定CI失败或成功。


## 2026-12-08 续审第一批：数据一致性、MCP 与后台任务

固定主仓库与分支保持；起点 e39d685902bf6d1bab0382acb03edcf3c3700cf7 与远端一致、工作区干净，保留历史基线后全部提交。实际启动 data_audit、runtime_audit、showcase 三个 Agent；每个 Agent 先核对仓库、origin、分支、HEAD 和状态。主 Agent 独占索引、提交和推送。

| 负责人 / 缺陷位置 | 触发与影响 | 实际修复与回归 |
| --- | --- | --- |
| data_audit / video_slide_cache.py | 摘要含非法 UTF-8，slides_pdf 抛错而不再生成 | 有界二进制读取，损坏缓存按未命中重生成真实 PDF |
| data_audit / course_path_migration.py | 同步前连续 A→B→C，最终文件失去原知识稿和付费检查点登记 | 沿现有日志找最近登记路径；覆盖中间已同步、人工稿和坏日志循环 |
| data_audit / desktop_database.py | 两个真实 SQLite 导入同时通过空库判定 | BEGIN IMMEDIATE 覆盖空库、marker 判定及复制；后导入返回既有 NonEmptyDatabaseError |
| runtime_audit / web_search_mcp.py | 截断先于完整短语过滤，遗漏后续有效结果 | 先过滤再限数量；受控 RSS 实际命中回归 |
| 同上 | 单项畸形 IPv6 URL 中断检索 | 跳过坏 URL，保留其余有效条目 |
| 同上 | UTF-8/UTF-16 内部实体及超深 RSS 直接解析 | 复用现有编码感知 XML 安全解析器、节点深度及 2MB 上限 |
| runtime_audit / external_mcp.py | transport 类型、坏 IPv6/端口及工具元素绕过统一错误处理 | 使用现有 MCPClientError；失败保留服务与权限原字节 |
| runtime_audit / ai_runtime.py | 心跳线程启动失败遗留 360 秒在途预约 | 启动纳入 try/finally；只等待实际启动线程，预约进入失败终态 |

数据 Agent 完整审阅五模块原1196行及真实生成/同步/归档调用区段，六文件唯一修改；三批新增6用例、2子测试，基线2 failed/1 passed及1 failed，关联7文件102 passed/84子测试。运行 Agent 完整审阅六模块原1337行及dashboard任务恢复/搜索入口和XML解析区段，六文件唯一修改；两批新增13用例、3子测试，基线5 failed/6 passed及7 failed/30 passed，关联12文件187 passed/3子测试。未证实的 stream buffer、chat task state、database及compilation_cache保持原状；不能据此宣称全部代码深入审阅。

本机统一后端：2842 passed、936 subtests passed、1 skipped，129.63秒。首轮包装解释器缺PYTHONPATH导致149个收集错误，未算通过；固定cwd/PYTHONPATH到主仓库后实际复跑成功。Python3.12.15/pytest9.1.1仅借现有依赖，隔离/private/tmp HOME、null keyring及受控数据。既有fork弃用和合成ZIP重复成员警告保留；真实校园登录、用户Keychain、Windows及PostgreSQL实机、安装更新均未验收，没有替换已安装应用。

旧CI 47674128255和最新历史源码CI47857465388均重新查到completed/success，后者对应ebd770b；不能用于证明本批新SHA。产品展示Agent继续复用已有Storybook、生产App与@/ui；本批Git同步和后续展示验证以接续回执为准。


## 2026-12-08 续审第二批：现有产品展示

showcase唯一修改12前端源码、测试和Storybook配置文件，复用@/ui、ProductPreview、生产App和productionStyles，增加薄展示Story。确认版本过时、消息source_id忽略、AI立即终态无法停止/恢复及事件游标缺失；首批4回归全失败，修后关联21项通过。第二轮补五类目录搜索、原始源码预览/代码、真实App场景与宿主滚动；新增4 UI回归，关联共28项通过，目录滚动避免破坏生产hash。

主Agent全量前端107文件778项通过，60.92秒；Agent的Storybook类型、lint368文件、生产build9.88秒和Storybook build22.33秒通过。新增8项测试验证桥接状态及生产UI发送/停止/目录动作。storybook-static为忽略的构建产物，不提交依赖、日志和个人配置。

后端第一批ed2b4729db121fa1e2977da7fbde297371d29324已正常推送，本机与远端相同。两Agent交叉只读核对原配置、事务/回滚、迁移和缓存，未形成新增回归；独立关联68项/75子测试通过。公开部署、截图、新CI及精确SHA在后续记录；参考与源码职责映射见dashboard-web/src/ui/README.md，REA静态覆盖有限，不声称全站及所有桌面服务1:1验收。


第三轮发布复核：PreviewEnvironment退出固定history.replaceState(null)且delete原productPreview标记，破坏宿主状态。showcase唯一修改PreviewEnvironment和PreviewBridgeLifecycle测试，保存/还原原状态与标记；基线1 failed/4 passed，关联29项及全量107文件779项通过，55.27秒。后端保持ed2b472对应2842/936/1结果，无新后端修改。

展示部署47868541947对源码d050f2f已completed/success，公开HTTPS页面可访问。主Agent用本地浏览器实测组件计数0→1、搜索Dialog仅保留浮层、代码Tab显示本项目Button实现、弹窗Escape关闭及焦点恢复；两张合成数据实际截图写入docs/images并由README引用。d050f2f的21源码/测试/workflow云端Git blob与本机逐个相同。补修后新SHA、最终CI和部署回读在后续记录，不借旧结果证明新代码。

## 2026-12-08 第四轮：异常句柄与退出计时

|责任/位置|触发与影响|基线、修法及验证|
|---|---|---|
|data_audit：backup_service.py/open_controlled_file与_open_by_verified_path；tests/test_backup_controlled_file.py|文件已open后fstat失败，或fdopen失败，未交接的fd留存；流close失败也可能妨碍目录fd释放|强制fallback的3项注入回归在旧实现全失败；成功后才交接所有权、初始化失败关闭、目录清理置finally。补默认平台路径共5项；备份关联36 passed/2子测试，原2000文件三阶段完整通过（调用5.87秒）。|
|showcase：AIExecutionCard.tsx；AIExecutionCard.test.tsx与ProductShowcase.test.tsx|后台页暂停动画帧，退出节点可能长期保留，计时hook仍运行|新增退出存在状态回归基线1 failed/7 passed，running与useIsPresent联合控制两处hook；正常取消和视觉不变。关联5文件88项通过，全量107文件780项通过。|

整合本机全量：后端2847 passed/936 subtests passed/1 skipped（117.26秒）；前端780项（24.19秒）；lint、Storybook类型、生产/Storybook构建、文档与diff通过。截图使用同一真实生产App展示，组件搜索清空后前台截图；没有新增校园产品能力或平行组件系统。

runtime_audit只读对照CI：ed31b319/run47870144270在备份2000场景120秒诊断后Windows native crash，d050f2f/run47868545135同场景76.257秒通过，安装65包/runner/Python/pytest一致，相关源码与配置无diff。faulthandler_timeout只做诊断，不能称普通超时终止，也不能把独立句柄修复归因为native crash。原run尚未完成时单job重跑被GitHub403拒绝；同SHA与最终SHA验证继续记录。

最后补测：真实流关闭异常且调用方同时读取失败，旧ed31实现在隔离进程复现两个目录fd泄漏（1 failed）；修后原异常保留在异常链中，目录/文件fd全关闭且文件字节保持。新增1项，备份关联37 passed/2子测试；最终本机后端全量2848 passed/936 subtests passed/1 skipped（116.29秒），前端仍107文件780项。仅补tests/test_backup_controlled_file.py，生产源码与5efb72b一致。

最终GitHub验收：完整回归提交4ed94cd2e75898fd68bc86b90c75e3ee24d84207，CI run47875419278 attempt2 completed/success，七项全通过。Linux2845/4跳过/936子测试；Windows2816/33跳过/934子测试；macOS2848/1跳过/936子测试。六个受控文件回归与2000文件恢复在三端全通过，两端原生浏览器桥接和包内MCP/UTF-8/只读标注及artifact通过。Mac首轮为官方runner容量不足、未启动源码检查，同SHA单job重跑成功；未改超时或平台分支掩盖失败。ed31首次native crash同SHA重跑通过，未确认稳定根因，不归功于独立句柄修复。本机最终2848/936子测试、前端780；源码与公开部署5ef一致，最后维护提交只补文档和README直达链接。受控验证不外推真实业务和全部实机功能。


## 2026-12-08 水源社区新增接入与集成回归
起点685b8bed1f07b458e92e7644b7ea0923ce7f857e；新增任务授权覆盖旧仅修复记录。固定本机路径/origin/分支保持。实际两个子Agent分责直接修改主仓库，主Agent整合与共享Git；完整责任/真实证据见PROJECT_HANDOFF当前段。

|责任|行为与实现|回归与证据|
|---|---|---|
|shuiyuan_backend|四只读接口、实际水源授权、页内与主题流分页、隐藏/删除/去重/上限；共享RPC锁/总超时/取消、通用水源写动作拒绝、冻结包资源|首批19项基线全失败；最终模块23项、校园关联93项/22子测试；Node生产JS10项、实际WebKit受控9项|
|shuiyuan_frontend_ai|自然社区查询、工具授权/来源摘要/不可信正文；现有AI浏览器内社区阅读、官网与主题来源、搜索/回复续读；前端生命周期与认证晚到处理|首批AI5项失败，入口1失败/6通过；后补页内分页、过期会话、平台切换和结构化上下文预算|
|主Agent|AI loop社区来源范围，desktop四RPC/认证错误code保留，维护与整合|自然水源/水苑回归基线2失败/1通过；错误分类五项基线全失败，最终集成10项及相关62项通过|

生产transport真实local Chrome站点验证返回ok/authorized=true，包括latest/search、主题及offset20后续回复；页内limit3返回next_offset3。只记录统计与来源字段存在情况，不收集凭据或截图。WebKit合成fetch实际走生产CampusBrowser/NativeCampusProcess/EventPipe/Service.rpc与WKContentWorld，验证取消、pending清理、隐藏、shutdown；不能用此认定真实WebKit授权或全部社区内容已验收。AI模型流程使用受控模型，不记为真实付费模型调用。

统一最终验证/同步/新CI按后续完整SHA收尾段记录。现有课程、邮件、云盘、问卷、MCP、Office与AI全量回归保留；不提交临时证据、依赖、用户配置或构建产物。

本批最终Python2899项/936子测试/1跳过；新增51个后端行为用例（后端23、AI16、主Agent12），Node10及WebKit受控9检查。前端最终新增13项至793项；最终两次本机全量失败分别6超时和7失败（5超时/2断言），不是成功回执；第二轮失败5文件独立复核44项全过，完整记录及新SHA CI见PROJECT_HANDOFF。lint370、类型、生产构建与许可证/文档通过。秘密模式两处合成fixture改为运行时UUID后通过，未放宽scanner。匿名session404和topics403的真实分类依据已经补入生产JS并回归。

实机只读persistent Store复核实际跳转jAccount，production needs_login/authorized=false，构成官方登录阻塞；未读cache/Cookie或写配置，源实例始终hidden并已释放。前端两轮失败涉及全部8文件独立84项通过，本机full仍不记成功。完整证据及Git/CI接续见PROJECT_HANDOFF。

水源最终精确源码CI回执：3113f6bc56a48c04cb4fad63b467d0d4010d5669，run47976509601最终completed/success，七项全通过。Linux2896/4跳过/936子测试；Windows2867/33跳过/934子测试；macOS2899/1跳过/936子测试。前端job及macOS/Windows构建均108文件/793项全过，前端lint/类型/生产/Storybook/PDF以及两端包内原生前端/桥接/MCP UTF-8门禁成功。计数来自此run各job日志，没有套用旧基线。最后维护批次只更新四份现有文档，源码及CI对应3113；真实应用WebKit仍需官方jAccount登录后独立读取，不以CI、合成受控验证或Chrome已授权替代。本机两轮full失败和独立84项通过保留，不推断已解决其不稳定根因。

## 2026-12-08 水源自然复习问题与本机实机回归

用户原句“水源关于高数复习的建议”在未修源码中shuiyuan_intent/campus_intent均None，loop集成2 failed/2 passed；新增17意图回归9 failed/24 passed。去掉学科/检索动词门槛并保留导航/配置/直接写边界后关联85 passed；新增19项，本机完整2918 passed/936 subtests/1 skipped，124.36秒。三个文件唯一分责，原测试规模/超时/跳过不变；源码250fccdf4a3a3be8d0c44027d9917c44699e36a4已同步，新CI48007048072待最终回读。

实机启动、凭据层/真实设置投影、原生嵌入浏览器、真实模型调用分别验收。临时runner的默认模型断言与pywebview包装反射预检失败已纠正，生产源码没有因此修改；背景页面被正常隐藏后激活现有hook，生产原生embedded状态与官方jaccount host派生布尔证实。用户原句通过实际UI/deepseek-chat完成，真实trace全部3调用仅水源状态与官网打开，non_community_tool_count=0；回复准确说明登录并已打开，不宣称读取到论坛正文。现阶段WebKit needs_login/authorized=false，人工官方认证后须继续search/read/引用与结构化阅读分页；不以Chrome或模型completed替代。完整边界和下一步见PROJECT_HANDOFF本机验收段。


## 2026-12-08 正常应用真实查询与预算总结回归

用户要求正常软件验收，独立实例已关闭。正常软件首次真实搜索/读取已成功，但六轮预算耗尽仅返回“继续读取最后一部分内容。”，未完成总结。源码33cbcf7ae81ee02d41c7be9b1a5a24505226de58在水源读取scope预留末轮总结、禁末轮工具/续页并拒绝过程句，不增加预算，保留来源/未读范围。shuiyuan_backend唯一修改agent_runtime/loop.py及test_shuiyuan_agent_loop.py，新增11行为回归，基线6 failed/15 passed，修后关联184 passed/2 subtests。shuiyuan_frontend_ai唯一修改ShuiyuanPanel.tsx和其专属test，删除回复时间误标，新增回归修改前失败，组件11/关联8项通过。主Agent独占四文档、整合/完整验证/正常应用更新与所有Git。

本机最终2929 passed/936 subtests/1 skipped（126.85秒）、前端单worker108文件/794项（124.41秒），原规模与单项上限保持；lint370/TypeScript/生产构建/许可证/秘密模式/diff通过，8个既有非UTF-8文件未作文本秘密扫描。后端首轮2928 passed/1 failed为仓库外runner的隔离HOME在清空环境前后不一致；仅固定测试进程Path.home()到同一隔离目录，未改生产或测试源码，完整复跑成功。前端历史失败及独立84项通过保留，不据新成功解释旧不稳定根因。

从精确33cbcf7构建并更新正常 /Applications/SJTU Learning Assistant.app，版本2.1.4、bundle ID io.github.sjtu-learning-assistant、PID73926；旧包正常Quit后备份，无强杀/配置/登录存储替换。签名/bundle、FFmpeg7.1.3、Office及隔离原生启动门禁通过；构建/安装回执仓库外，无正式Release/标签变动。

正常应用真实deepseek-chat原句“水源关于高数复习的建议”，任务c7075d1a-b1b5-4a7c-8a70-4dafe4e81201，6模型调用，任务/trace completed。首个状态rejected/error保留，后续connected/authorized=true；两搜索20/7项、三读取各20条累计60回复，全为水源工具。最终862字、1主题原链接，标题/作者/时间/未读范围齐全，有复习建议且unfinished_progress=false。正常登录已复用，无人工登录阻塞；不将旧独立实例needs_login外推正常App。

P1同一正常应用实机显示20条话题、续页后24条去重话题及原链接，Broker两批20/10和游标正常；最新PID73926社区阅读显示主题详情及原始主题/回复按钮。未读取凭据/截图官方登录区域或向社区写入；统计证据留 /private/tmp/sjtu-shuiyuan-normal，不提交帖子正文/作者值。新CI48019019068对应33cbcf7，最终状态/Git维护身份见PROJECT_HANDOFF；旧250fccd七项成功不归到本批。Windows水源/纯媒体/其他业务实机边界保持，正常Mac水源授权与P0已实际完成。

最新P1正常窗口08:40:21Z：来源入口20→26全部enabled，读取更多可用；主题详情1个原始主题/15个原始回复入口可用，窗口保持列表。AX仅统计数量，未读取ID，不能据此单独证明去重；去重仍对应生产Broker和受控回归。全过程AI idle/草稿空，没有新AI任务、凭据读取或官方WebArea遍历。

## 2026-12-08 水源独立重构、统一侧栏与生命周期回归

源码5ed8700f67968c6e19ca6a4f7843b70ea37dcb75，起点b109dfb；用户授权独立重构与正常软件验收。主Agent唯一修改8个侧栏/宽度/浏览器文件及7个测试，前端Agent唯一修改社区组件/CSS/Hook及2测试，后端Agent唯一修改水源Python/JS及2测试；只读复核Agent发现3项由主Agent修。详细文件责任、有限Dela来源对照与Git身份见PROJECT_HANDOFF当前节。

后端先补10项Python/2项Node行为回归，旧实现9 failed/24 passed、Node1 failed/11 passed；集中游标校验/统一envelope/畸形来源过滤后关联118 passed/22子测试、Node12/12 passed。保留page100/offset10000与单次limit、去重/截断、四个只读工具及共享请求取消/超时/限流。

前端社区新增15项行为用例，其中首批5项旧实现失败；矛盾认证文案先失败再修。组件18+Hook8共26项通过。统一侧栏旧双入口回归失败；隐藏WebView旧心跳5秒3→8，修后停止；后台取消/恢复新授权epoch、profile隔离、滚动和意图保留实际回归。只读复核3项先复现后修：消息入口切tab、Portal越过隐藏面板、fallback/缩窗越界。消息fixture最初错误使用新建会话，改既有getAiChatSession后受控恢复主Agent单回调确认旧版本失败，finally恢复原字节；最后拖动边界回归先因pending RAF未取消失败，修后通过。关联91项、最后resize/侧栏9项成功；没有因fixture或回归修改测试超时/跳过。

本机最终Python2939 passed/936 subtests/1 skipped（131.53秒），隔离HOME/null keyring/稳定Path.home；最终前端110文件/817项（100.33秒）、Biome374文件、TypeScript/生产构建（14.65秒）通过。前一次813项结果与旧本机full失败记录分别保留，不归作最终817项；秘密模式/许可证/diff通过，8个既有非UTF-8文件未文本扫描。既有课程/邮件/云盘/问卷/MCP/Office/AI全量契约保留。

精确源码构建与正常应用安装独立于模拟测试：PyInstaller28.46秒，签名/bundle/FFmpeg/Office/ZIP通过；正常Quit/备份/原子更新后PID96302，版本2.1.4，无强杀或独立实例，配置/登录保留；主程序/index/transport及76前端资源与候选包一致。正常窗口真实读取、视觉和新CI48030053210以PROJECT_HANDOFF收尾回执记录；前轮真实deepseek-chat原句/60回复/862字仍只对应33cbcf7。本批不重复付费AI请求，不发送社区内容，不扩展Windows/媒体/全部其他业务实机验收。

## 2026-12-08 实际截图：双层输入框、原文参数与分享图标

源码2795f4b749f44102ad7f7346044ef0e273c432e8，本批16文件唯一分责：主Agent12、frontend3、backend仅test_shuiyuan1；只读review枚举9带框搜索/地址和11视觉位。详情见PROJECT_HANDOFF当前节。

前端来源跳转旧1 failed/8 passed、修后9 passed；后端新增4项受控真实Bridge→Service导航/extra参数拒绝，关联77 passed/22子测试。修正open-with-url为navigate，保留无URL登录open及原参数白名单，不动认证层。实际旧WebKit CSS复现community/address/MCP内1px/7px；共享default从0,5,1降为0,2,1，保留同优先级preflight之后的普通padding，8类复合内零边框/零radius/transparent，外单框focus填色/边色。11图标改ArrowUpRight且CSS14px，非只改被global18px覆盖的size。

本机最后2943 passed/936 subtests/1 skipped（281.19秒）；前端110文件818项（107.56秒）、Biome374、TS/生产构建（16.52秒）及Storybook类型通过。Mac CLI源CSS/生产built CSS独立通过，普通input/textarea/select及正文/档案单字段保持。首个built命令exit2是主Agent cwd错误，正确dashboard-web cwd重跑同CLI成功；旧focus证据的非raw JS反斜线问题已纠正，旧报告只能证明normal border/radius。无窗口focus()false，CSS聚焦等特异性模拟不记为物理焦点；正常App原生焦点回执已在下节独立记录。

精确源码PyInstaller30.39秒、签名/bundle/FFmpeg/Office/ZIP通过；正常Quit更新PID8821、版本2.1.4、旧包备份、无强杀/独立实例、登录配置保留，76资源/主程序/index/transport与候选一致。最终正常来源加载/焦点/视觉及精确CI48036036793在交接收尾回读；旧5ed CI48030053210全七success仅对应首批。无真实社区写/付费AI新调用，不扩大Windows水源/全部其他业务实机结论。


### 正常软件实际回执、视觉与Windows PDF回归

正常App精确2795f4b/PID8821水源服务器connected/authorized=true：话题20+10=30、回复20+20=40个唯一ID，两种跨页重叠均0；38/40条正文存在，空正文未伪造。正常UI列表20→27、首主题15回复/16来源，切页签/原文返回/回列表后保留。实际点击原始主题从不匹配目标状态导航到官方host/topic/post（允许canonical slug），phase loaded、embedded/visible、参数弹窗0。499px/319px正常搜索真实原生focus同PID/同元素；不借无窗口focus模拟证明实机。五图fresh reviewer disposition=ship，无material fixes；documenter唯一维护DESIGN.md三段，front matter/PRODUCT未改，旧漂移保留。

旧CI48036036793/head2795f4b completed/failure，Windows job147372935719为1 failed/2910 passed/33 skipped/934 subtests，App skipped；Mac App及新增生产CSS gate成功。唯一失败为PDF完整bytes的CreationDate/ModDate跨秒，没有native crash，失败后续断言未执行。backend唯一修改tests/test_video_slide_cache.py，控制PdfImagePlugin局部time：前4次00秒、后2次01秒稳定复现旧测试1 failed/2 deselected；修后1 passed/2 deselected及关联14 passed/5 subtests。保留完整bytes、页数/缓存不重render/下载次数/checksum断言，不patch全局时钟、不改生产或timeout/skip。

测试提交b42f7b3b93835e61f9448c538a184eab6038e1d4只改变该测试，生产与已安装App2795f4b一致；最终新CI48039235293严格按该完整headSha验收，七job结果及最终维护HEAD见PROJECT_HANDOFF当前节。无需再次安装或重复已通过本机全量。真实只读回执/五图留仓库外，不发布内容或凭据；本批无新付费AI查询、社区写入、Release/标签移动，Windows水源/媒体理解/其他业务实机边界不扩大。


用户最后要求先保证本机基线、暂停云端，CI监控单元已停止，无后续GitHub请求或任务取消/重跑；最终维护提交只留本机。暂停前run48039235293仅5jobs success（Linux2940/4skip/936subtests、Windows2911/33skip/934subtests、前端110/818及licenses/secret-scan），Mac queued、WindowsApp安装Inno Setup阶段，最终Mac CSS gate与双端打包未知，不能称全部成功。本机重新五项核对及正常PID8821/版本2.1.4确认；候选包2795f4b的三个主文件与76 assets重新SHA256比较0差异，b42和生产差异仅PDF测试。此前完整本机回归与实机结果继续作为基线，未重复计数或扩展验收，最终本机维护HEAD/未推送状态见PROJECT_HANDOFF。


## 2026-12-08 本机下一轮多Agent消融闭环

基线655bfffbf9c66b4c50c684e5579cdfdc2db0e2bc，固定仓库/origin/原分支不变；主Agent和三个worker实际五项Git检查、初始工作区干净。源码7acbc167867bcdffcaeb0172954ef70f3c65a17c仅本地提交11源码/测试文件，新增22回归（13 Python/9前端）。详细唯一文件责任、只读实际范围与维护HEAD见PROJECT_HANDOFF当前节；子Agent不操作共享Git。

|确认边界|基线/修复与消融|责任|
|---|---|---|
|水源RPC完成同时取消仍发布结果/标记授权；畸形role/category抛TypeError|7基线failed→7passed；关联102passed/Node12；进程内分别去掉三守卫后3/2/2failed|local_ablation_shuiyuan仅shuiyuan.py、test_shuiyuan.py|
|跨账户旧导航、同账户连续导航及旧挂载失败/隐藏超时污染当前面板|首4failed/16passed；连续导航序号前2failed/23passed；最终关联5文件45passed、新9项；综合移除守卫7failed/18passed、只去序号2failed/23passed，源码SHA不变|local_ablation_frontend仅AIBrowserPanel、useCampusBrowserBridge及两专属测试|
|模型或首工具耗尽整轮时间后仍执行后续工具|2基线failed→修后通过；移除工具边界2failed/11deselected；剩余tool消息与rejected/timeout/0ms轨迹齐全，已完成结果保留，原预算不变|local_ablation_runtime仅loop.py、test_agent_interruption_repair.py|
|动态目录可重新显示失败来源的候选|已有执行守卫实际阻止重试，2正常passed；不记录失败来源的运行时消融2failed/10deselected。该候选收回，不改目录/权限，不计新缺陷|runtime另唯一test_tool_definition_budget.py|
|退役Canvas.close抛异常跳过其他自有客户端清理|2基线failed/11deselected、后续close0次；修后Desktop/assignment22passed；独立只读复核通过，保留借用对象所有权、首Canvas异常及原Pan finally|主Agent仅desktop_learning_service.py、test_desktop_learning_service.py|

消融采用独立进程AST/patch及仓库外Vitest transform，仅改变测试进程中的行为，没有临时回退共享源码或复制仓库；隔离HOME、稳定Path.home/null keyring、假clock/transport。前端最初owner误吞当前平台打开失败已补保留反馈回归并修正；runtime预先import消融出现anyio assertrewrite警告作为runner现象保留，不改timeout/skip。

本轮完整后端2956passed/936subtests/1skipped（137.06秒，runner138.83秒），前端110文件827项（runner172.35秒）、Biome374、TS+build20.72秒、Storybook类型7.65秒、同仓库dist CSS WebKit3.41秒均通过。无窗口focus()false/等特异性模拟仍与实机严格区分。Python/npm186生产依赖许可证、许可证3行为回归、秘密扫描/diff通过，8非UTF8文件未文本扫描；最终维护文档链接/版本另查。

完整回执/private/tmp/sjtu-local-ablation-20261208/target-dd4f73ffde8740e3bb7c5adb7d2ff669/result.json及frontend-bc5709bde9264158b319c51962a09066/result.json；前端消融另在/private/tmp/sjtu-local-ablation-655bfff-frontend，所有日志/合成配置/截图不进Git。主Agent额外只读Office工作区/预览和campus_web导航/下载/退出片段，未确认新缺陷；不宣称全仓每行审查或全业务实机完成。

正常App仍2.1.4/PID8821、实际安装2795f4b，本轮新源码7acbc16尚未实装，旧真实授权/来源点击/焦点/付费AI不套用于新源码。单个在途工具继续依赖原自身timeout，工具边界阻止后续执行；无正常App操作、真实写/付费请求/登录配置更改。按用户上轮要求无云端/CI/fetch/push，源码及四维护文档仅本机提交；最终工作区与维护HEAD由主Agent本机回读定位，版本和标签不变。

## 2026-12-09 全页面交互与动效本机验收

起点 `f388e4d94ac4abc0c645ca288c224b3002f4bb4f`；源码提交 `a5b41f358f1cabacd7ff6b9ec9f76ac74ece7331`。固定主仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。每个 Agent 实际五项 Git 核对，保留已有工作；共享索引、提交和文档由主 Agent 管理。维护 HEAD 为本节所在提交，完整身份由收尾 `git rev-parse HEAD` 回读定位。

|场景|修复与验证|
|---|---|
|错误通知长驻、鼠标反复延长、堆叠遮挡|统一有限默认时长与最大4条，鼠标累计宽限，焦点条目保留；生产计时器/更新/退场回归及Chrome自然消失通过。|
|MCP配置异步正文或折叠导致窗口跳动|既有稳定外框默认启用，真实组件回归；WebKit受控原位移约157/146px，Chrome修后同视口标题与外框0位移。|
|旧仿真空白或误点通过|仅Gallery可写Bridge并退出恢复；读取精确控件、值、正文及状态；两种知识条目标题分开回归。|
|7个旧窄屏夹具14次溢出|启用生产样式标记/共享样式、修盒模型和视频16:9填充、matrix响应式与显式桌面对照；两尺寸76次重新检查通过。|
|单HTML URL及资产遗漏|绝对URL对象hash保留query/srcdoc；所有StringLiteral经AST定位、仅命中资源才重写；实际Vite裸视频资源执行回归，移除新守卫的进程内消融失败。|
|嵌入文档路由及资源释放|离线同源Blob文档，切页/重播/卸载释放；嵌套页面对应Blob与hash回归；本机Blob权限合成试验、最终逐页读取通过。|
|媒体只有容器而未显示|PDF非白像素和视频readyState/duration/currentTime断言；PDF依赖Window和Worker映射及字体/CMap真实读取。|

最终冻结源码：前端 114 文件/868 项全部通过；lint 386 文件、TypeScript与生产构建、Storybook类型、exporter 6 项及diff检查通过。全量/静态检查源码指纹 `550c4085e087ef6ec08e7e19e88fe067a307afafd04115778e43b9812c93ac79`，日志位于 `/private/tmp/sjtu-ui-final-20261209/blob-final-summary.json`；构建使用隔离 HOME、空 envDir 与仓库外 outDir。111/854、112/862、112/863和113/865等中间结果分别保留，不归作最后新增代码结果。Python及其测试本批未改，未重跑后端；上一轮2956/936/1仅作为接续基线。

真实本机 Chrome：源码入口38/38和两种窄窗76/76对应离线Blob承载改造前，生产App/组件此后未变；最终Blob版单HTML另有38/38及390×600、768×500共76/76全部通过，严格对应06cfb6f产物。临时Vite停止后端口connect_ex=61，PDF、视频、AI对话与水源社区四条关键流程全部步骤再次通过，外部资源请求为0。主栏受控PointerEvent拖到左右、宽度340边界、取消恢复与cursor/userSelect清理均实际通过。 各页检查真实控件、输入回读、选中/展开/正文、错误和视口；PDF要求非白Canvas，视频要求实际加载并推进时间。媒体、社区与AI内容均为明确标注的自编合成数据，AI回复不调用真实模型。

唯一最终交互文件：`/Users/bytedance/Downloads/SJTU-页面交互与动效验收-20261209.html`，20454311字节，SHA256 `06cfb6fbdc260740ee59d3101870355c6bddde930bbee68e08194cef72fb590e`；与工作区交付文件逐字节一致。包含11完整产品页、3反馈状态及24旧专项入口；可逐页自动演示或直接点击、输入、暂停及重播。434内嵌资源逐字节审计，动态JS/CSS、视频、PDF字体/CMap与Worker资源均在HTML内。源码及170个内嵌文本资源秘密模式扫描通过，仓库8个非UTF-8文件和264个内嵌二进制资源未作文本秘密扫描。

本机file://自动导航明确返回url_not_allowed；没有更换浏览器引擎或绕过入口。最终验收使用同一单HTML原样本机加载，并在停止服务后完成关键流程，不将其记作file://直接自动导航成功。最终文件仍按用户指定HTML格式交付，位于下载目录。

正常安装应用仍为2.1.4、此前2795f4b生产基线，本轮没有实装新源码或更改登录配置；旧正常软件水源授权/付费模型验收不套用于本批。此轮属于macOS Chrome合成交互及受控DOM事件验收，不扩展到Windows、真实触屏、全部原生WebView或复杂Office实机。Office夹具展示自编笔记的实际差异，未声称复杂DOCX/PPTX全量渲染。遵循用户暂停云端要求，无fetch、push、GitHub/CI请求或部署；本批提交仅留本机，没有对应新CI。临时Vite已停止，浏览器会话已归还；收尾工作区以本机Git核对为准。后续实装和云端同步按用户新任务接续，版本与发行标签保持。


## 2026-12-09 单 HTML 显示纠错与宿主验收

用户截图“没有显示”已复现。旧 `06cfb6fb…` 文件包含完整 CSS，但宿主缺少 `data-ui-release="2"`，规则不命中，Gallery 为默认字体和 block 布局。此前 38/76 逐页记录主要检查子 iframe，未验证外层计算样式，不能证明整个交付文件显示正确；旧失败样本和旧测试结果保留。增加真实 Vite 模块执行与 scoped CSS 回归，避免单靠固定矩形 mock 或 iframe onLoad 验收。首次宿主修复 `30ff170c…` 的 38 页复验又发现 5 个旧独立组件页从未启用样式标记；仅在 exporter pageGuard 补全每个离线文档的初始化，保留可见内容和嵌套启动检查。

本批源码提交 `f807b0d1c3084f59bce8356b604cb0106a2c868f`；接续维护基线 `1b6224a8d77049fcf71d87afc9c558535c0bc3ab`。固定主仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。两个 Agent 均重新执行五项 Git 核对；`ui_html_gallery` 唯一修改 `ProductGallery.tsx`、`ProductGallery.css`、`ProductGalleryHost.test.tsx`、两份 `build_product_gallery` 脚本；`ui_notification_audit` 只读复核。主 Agent 负责本机 Chrome、整合、五份维护文档和本地提交；共享索引和提交未交给子 Agent。

已修复宿主/全部离线页面样式初始化、空白加载误判、切页取消后的晚到状态，以及宿主模块错误/缺根/超时和子页失败的可见反馈。错误保留来源和重播入口；成功页不被启动超时覆盖。未扩充校园业务功能或引入其他项目代码。

本机前端完整 **115 文件/875 项**、lint **387 文件**、TypeScript/生产构建、Storybook 类型通过，对应前端 SHA `848fcdfae492682fdfd98c202ac4ffe14bbc3c809620555334343a3428be9f43`。完整复验后仅两 exporter 文件变化，逐文件核对前端保持一致；最后 exporter **10/10**、diff 和秘密扫描通过，组合源码指纹 `c2500d43a6e31886d91a869c7d6d7ba7d9ed0d23181fedc1f6ae5720a0bd554a`。回执位于 `/private/tmp/sjtu-ui-host-final-20261209/summary.json`、`exporter-final-summary.json`、`source-exporter-final.json`。构建在隔离 HOME/空 envDir/仓库外 outDir，Python源码未改，未重跑后端，旧868和2956/936/1不归本轮。

最终 `49a58802…` 单 HTML 全新加载后，本机 Chrome **38/38**入口、**390×600 与768×500共76/76**子视口通过；每次同时验证宿主标记、grid、padding、系统字体、根横向边界与实际 iframe 可见面积。另实际缩放 Chrome 宿主至 `[[768, 623], [500, 623]]`，两种宿主视口均有可见内容且无根水平溢出。缺离线文档立即失败、空白文档超时失败、恢复原文档重播三项受控验证通过。停止临时服务后 PDF、视频、AI、水源社区四流程再次通过，外部资源请求为0。新真实回执 `/private/tmp/sjtu-ui-host-final-20261209/browser-final-summary.json`；不是旧产物的内存补丁结果。

唯一更新交付文件 `/Users/bytedance/Downloads/SJTU-页面交互与动效验收-20261209.html`，**20,460,893字节**，SHA256 `49a588024e53c0867a780f5bc75c2c07e2dbb4a206bd9ae0f833107e9a9c05e5`，与工作区文件逐字节一致。434内嵌资源；170文本资源秘密模式检查无命中，264二进制及仓库8个既有非UTF-8文件未作文本扫描。所有AI与校园内容为已标记的项目自编合成数据，无真实模型或社区写操作。

本机浏览器自动 file:// 导航仍是先前 `url_not_allowed` 边界，没有绕过；本次验证使用最终单 HTML 原样本机 HTTP 加载，停止服务后完成离线流程，不称作真实 file:// 自动导航验收。正常安装应用仍为2.1.4/此前2795f4b生产基线，本轮不替换应用、不改登录或真实配置。暂停云端要求保持：无fetch/push/GitHub/CI请求或部署，没有新CI；远端最新身份未重新联网核对。临时服务已停止、浏览器会话已归还；源码与维护均只在本机提交。维护 HEAD 为本节所在提交，精确身份由最终 `git rev-parse HEAD` 回读定位；工作区最终无未提交变更。


## 2026-12-09 file 来源白屏修复与云端状态核对

用户再次截图复现内部业务页白屏，实际打开 `/Users/bytedance/Downloads/deliverables_SJTU-页面交互与动效验收.html`，SHA与49a58802交付文件完全一致，不能归因于用户打开旧文件。旧文件外层样式已正确，问题链仍依赖父子同源：Blob子页访问top内嵌资源、父页读取contentDocument以及仿真祖先识别。前轮HTTP38/76通过不覆盖直接file打开，前轮“显示修复”只能代表已验证的HTTP路径，不能证明file可用。旧失败样本保留于仓库外。

源码 `4be61c6e2b5c113ae2212d593c4435517002a5e2`，起点维护 `e67058f7eea5675da4220353ac74bf7ea5a0f6f8`。固定路径 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。`ui_html_gallery`唯一负责ProductGallery.tsx/css、ProductGalleryHost.test.tsx和两份exporter；`ui_notification_audit`只读完整验证；主Agent独占浏览器、云端读取、文档、索引和提交。每个Agent重新执行五项Git核对，未覆盖其他工作。

file宿主及嵌套页面改用继承宿主来源的srcdoc；HTTP保留已验证Blob生命周期。嵌套hash在模块前保留；file同页重播取消旧轮询，来源SecurityError与snapshot异常被捕获；加载、错误和重试按钮直接显示于预览区域。新增4前端行为回归，exporter覆盖本地嵌套srcdoc/hash及受控来源访问。没有引入Dela源码或新登录系统。

新完整前端115文件/879项、lint387、TypeScript/生产构建、Storybook类型、exporter11/11、diff与秘密扫描全部通过，前后源码稳定SHA `6fb7bbd18fc4862d1ed2dd97bb9eedf725671334b7d613286152412b5f0a45fa`。回执 `/private/tmp/sjtu-ui-file-final-20261209/summary.json`、`source-final.json`。旧875不算本轮file行为结果；Python未改、未重跑。构建使用隔离HOME/空envDir/仓库外输出，没有替换正常App或触碰登录配置。

新单HTML在本机Chrome HTTP原样加载后38入口、390×600和768×500共76子视口全部通过，服务停止后已加载页面状态与来源边界见 `/private/tmp/sjtu-ui-file-final-20261209/browser-final-evidence.json`。停止服务后已加载页面仍ready；后台hidden状态的空白文档复验采样未显示超时提示，未计通过，四流程重播因页面hidden未完成。超时行为仅保留合成回归通过，后台真实时序原因未继续确认。这些只证明HTTP回归及已加载资源，不证明真实file来源。直接file和about:srcdoc的自动检查受本机访问范围限制；一次机制对照也被about:srcdoc权限拒绝，没有绕过或换浏览器引擎。真实file直接验收仍待用户刷新原文件页确认，不能把HTML已更新、合成测试或HTTP通过记为用户验收成功。

最终HTML20,463,199字节，SHA256 `c5d4edd10383800d88a73048e414ee32b11ed320f4ac8282b77636fdadbe3b85`，同时更新截图中的`deliverables_`文件与下载目录`SJTU-页面交互与动效验收-20261209.html`，与工作区文件一致。434内嵌资源，170文本资源秘密模式无命中；264二进制和8个既有非UTF8文件未作文本扫描。全部AI/校园内容均为明确标注的合成数据，无真实模型或社区写操作。

用户本轮允许处理云端挂起任务，主Agent已在本机登录态下逐项打开七个指定定时审计的执行记录：2026-12-09 02:00:49、03:02:02、04:00:26、05:01:27、06:00:58、07:00:09、08:01:47均为“任务完成”；12月7日的“任务关闭”是历史记录。07点会话有最终报告并结束，页尾“正在等待下一步指令”不代表仍在执行。没有发现这七项当前挂起，没有删除、暂停、恢复或重复创建它们。平台CLI的trigger列表为空不代表这七个定时任务不存在，实际状态以上述执行记录为准。

另核对旧GitHub run48039235293，SHA仍b42f7b3：已completed/failure，6jobs success，macos-app completed/cancelled且steps为空；Windows App已成功，旧“Mac queued/Windows in_progress”记录仅是暂停前历史状态。未重跑旧CI，不将该CI归到本轮源码；本轮无fetch/push、新CI、安装或部署。云端读取回执留仓库外，任务状态核对不等于报告全部结论已复核。正常软件仍2.1.4及此前2795f4b安装基线。临时服务已停止、会话收尾归还；源码与维护只在本机提交，维护HEAD由最终git回读定位，最终未提交变更为0。


## 2026-12-09 本机节选与交互闭环回归

源码 `980c12af357315ab2db69ff023d4ac7d146114b7`，固定仓库/分支、初始干净，实际启动interaction和interface两个子Agent。唯一范围及三方Git/协作边界见PROJECT_HANDOFF当前节；只有主Agent暂存/提交。新增26项前端行为回归，完整118文件/905项；lint394、TS/生产构建、Storybook类型、exporter12/12和秘密/diff门禁通过，前后源码指纹86aec7b50df421186844ab678df14a84b3e1bbba169a98d9c0be49c5bfe20f6b一致。

|真实先失败候选|处置与结果|
|---|---|
|空输入/空回读/disabled观察/取消高亮/消失条件/异常监听|首批6项基线全部失败，修后通过。|
|社区原文没有可见仿真反馈和可恢复导航|3项基线失败，内存来源预览/关闭/前进后退及安全域名验证修后通过。|
|操作前后输出与重复输入反馈|2项基线失败；有界真实before/after字段及changed=false回读通过。|
|本机资料进入课程后无法继续原课件流程|先失败找不到秋季入口，新增生产面包屑返回根目录；最终真实PDF绘制流程通过。|
|节选作业字符串ID变NaN/提交能力误报true|两次分别先失败，隔离数值ID正确读取自己详情，can_submit=false通过。|
|通知双击/退场重复重试|旧回调3次，基线1failed；每revision一次、退场禁用、新revision可重试及长正文键盘读取通过。|
|预览缩放仍占原宽度|真实Chrome stage1140/client与scroll1280先复现，显式缩放外框修后scroll=client，最终38页无stage水平滚动。|

其余新增用例包括本机节选/模板兼容、真实AI停止再问与社区返回空结果等正向回归，不把26项全部算作缺陷。宿主图标换新后的旧文本定位、exporter提取边界/旧CSS常量失败均保留，修测试语义和真实样式断言后通过。

最终同一HTML SHA `11bd6fef600b0740f4f992ff84e8b814eedbf925f63804c71511fdf96b777400`，20,535,677字节、438内嵌资源；实际本机Chrome HTTP38/38入口、183/183步骤、76/76两种内嵌窄视口通过。原HTTP37/38的资料返回失败已修后复核；后台native host超时不计通过。缺文档/空白10秒超时在stage可见并重试恢复，快速暂停/切换不回写旧结果，原生Tab焦点可见；全原生键盘未扩大结论。停止临时服务端口18764=61后，390×600的PDF、视频、AI、社区四流程41/41通过。

直接文件独立记录：用户本机file自动入口url_not_allowed，已系统打开新HTML但未确认用户窗口。两次附件file://首屏静态显示宿主及内部App，无观察到白屏，控制台错误空；零网络请求导致资源核验inconclusive，不称完整直接文件交互通过。正常App只读回读仍2.1.4/PID8821/原2795f4b，新源码未实装。

本机真实节选（统计及8课程/8作业/12文件/4公告标题时间状态）仅在仓库外JSON和唯一交互附件；无正文/个人账号/凭据进入Git。Python未改未重跑，旧后端计数不归本批。无fetch/push、云端任务、CI、部署、版本递增、安装或登录配置变更；维护仅四既有文档，最终HEAD由Git回读定位。回执位于/private/tmp/sjtu-interaction-rich-20261209，两个子Agent基线日志另外保留。


## 2026-12-09 连续定位与搜索导航回归

主源码6042436、最终 `f3cd2873fda81d3490ddd5c4e2ebc65430101709`，最初58c1577干净。唯一责任见PROJECT_HANDOFF本节，只有主Agent暂存/提交。最终123文件/933项（新增28项）、lint403、TS/生产构建/Storybook、exporter12及秘密/文档/diff通过，源码前后 `9caa1fa841bd81ba87fe706f0a50b2cb31cf78d4749acc9f4f21e2c9cab27c3c`；前次932/171ba18e结果单独保留。

|先复现或明确缺口|修改与验证|
|---|---|
|旧指针直接出现在目标、定位回调未等结束|新5项定位基线4失败/1通过；await定位、取消/超时和隐藏禁用移除校验通过。真实移动54中间位置，点击中心吻合，平均16.62ms。|
|输入一次完成，取消后可能继续写入|有界Unicode逐字输入；取消保留已输入草稿且停止后续写入，减少动效一次完成。|
|目录只有过滤，无法上下项跳页|独立9项验证循环、数量/高亮、查询重置、快速点击与IME；实际Enter/Shift+Enter/Tab/空格完成入口切换。|
|正文演示只回读关键词，没有定位结果|新增生产正文回归先失败，补1/36→下一个→2/36及当前mark改变；仅正文内定位，不作PDF跨页证明。|
|Preview三连点击都返回索引1，等待搜索/扫描可用旧count|新增竞态5项旧4失败/1通过，修后全过；数值游标和等待反馈/禁用保留原onActive契约。|
|OS打开文件后旧HTTP后台定位超时，第二轮5流程只返回10步|保留失败；新增visibility暂停回归及实际Chrome最小化验证，hidden立即取消、暂停文案、动画0、无晚到点击；恢复后能重置。|
|窄窗脚本将矩阵嵌套工具栏高度等同外层高度|两次原断言失败，改为外层真实高度/内部可见范围，最终76/76通过；不是生产溢出缺陷。|
|超时脚本立即读到上一轮缺页alert|首次elapsed0不计通过；等待真实超时文字后约10.1秒，恢复重播通过。|

最终同一HTML `bf816935ad15411fbbcd7eec81677565a1801de0cf9e54d8f2706cde39029fb1`，20,558,497字节、439资源，本机HTTP38/187、76内嵌窄窗、2真实宿主通过；缺页/空白超时恢复、取消及原生目录键盘通过。服务退出connect_ex=61后5流程50步通过，外部资源0。最终file两次静态首屏可见、控制台空但资源inconclusive；本机自动file入口url_not_allowed，用户窗口完整交互待验。186可UTF8资源秘密模式无命中，253非UTF8资源未文本扫描。

完整回执留 `/private/tmp/sjtu-motion-navigation-final-20261209`。本机节选仅私有JSON/HTML、保留原采集时间；正常App仍2.1.4/PID8821/旧2795f4b基线，新源码未安装。没有push/fetch/云端任务/CI/部署/版本递增/真实配置或登录修改。Mac Cmd+A未确认，不以本轮目录键盘扩展为所有平台/触屏/完整原生软件验收。

## 2026-12-09 全功能系统迭代与本机原文件展示（最新接续）

起点6a4809b，源码 **ff2a23c3691ec51f83dd59a39394e21043c21180**，57源码/测试文件仅本机提交。三个实际子Agent按唯一范围协作，主Agent独占索引/提交，冻结后接管整合与四文档；详细责任见PROJECT_HANDOFF最新节。保留旧源码和历史验证，不回滚共享文件。

|先失败或具体缺口|实现与有意义回归|
|---|---|
|完整播放器只click使Radix页签没有切换，新增workflow流程失败|真实pointer/mouse事件序列；主GalleryProductClosures覆盖生产App日程、作业、邮件、备份、归档、知识和ICS完整操作，9条闭环加入口验证通过。|
|新分类没有进入目录|实际场景动态分类，宿主验证所有58入口可见；58/425计数由场景模块实际求值。|
|AI只有对话，缺作品/确认/导出|真实Markdown与OOXML DOCX字节、CRC/SHA/大小，docx-preview解析正文；5条AI/设置/MCP完整流程通过，另结构验证。生成仿真标记、补充/停止/会话隔离与附件保留另有回归。|
|日程缺完整创建编辑删除，原confirm难以取消测试|隔离日程request_id幂等/revision/时间校验；Schedule删除、Backup、ASR均受控确认，实际点击取消/确认/失败重试及卸载清理回归。|
|作业/邮件无明确回执，真实元数据不可伪造提交|独立合成作业42文本/网址/本机文件确认、重复提交、回执和详情回读；真实缓存作业can_submit=false。邮件草稿/修改/确认/仿真发送与附件取消，preview字段明确隔离结果。|
|设置操作看不到保存回读，真实配置不能改|20字段内存保存/查询、凭据flag、工作区/归档/AI/ASR/MCP/技能明确仿真检查；缺ZIP失败保留旧技能。|
|没有实际本机资料/下载和知识引用|六件实际资源重读SHA，无资源错误；reader优先、真实正文/分页/附件选择/取消/导出及缺失文件失败，卸载结束Promise/释放URL。|
|归档、知识、媒体与教学入口只有有限夹具|内存归档恢复/备份/知识整理/媒体取消重试和结果，资料移动恢复、评分评语/CSV、ICS预览导入取消/去重/过期回读。|
|首次最终全量5旧测试仍使用window.confirm|改为点击真实受控确认窗口，不削弱业务断言；针对45项修后通过，最终全量全过。|
|两新测试的长合成秘密字串触发扫描|只拆合成字串，保持扫描规则，首次失败留first-verification，修后扫描通过。|

最终全量**139文件/1,025项**（134.67秒）、lint**432文件**、TypeScript、生产构建、Storybook、exporter**18项**、秘密/文档/diff通过。相对123/933接续测试基线增加92项，但新增不全部等同已复现缺陷。14条新完整流程在生产App组件的合成DOM环境操作，不是425步骤真实浏览器全部通过。DOCX的srcdoc/下载API有jsdom适配，不称真实Office全量验收。源码指纹 `5b78595144294a4e1bafb64194ad16d3f0bbe5e7a90550a8afaa48297f18e828` before/after/提交前相同。回执、首次失败、各阶段日志位于 `/private/tmp/sjtu-system-iteration-20261209`；Python未改未重跑。

最终唯一HTML22,119,486字节、SHA `f155b331e888b6c8fae69120b809742f5e54d852bca5e67432c24b8855b5c742`、58场景/425配置步骤、438资源/六本机原文件。两次附件file首屏静态内容可见、控制台空，无观察到重叠/横向溢出，但verification_status=inconclusive/no_network_requests_observed，不能证明直接file交互完成。本机local获取多次probe_failed；收尾列表available=true也未改变随后获取失败。已open最终文件，用户窗口/全部file流程/窄窗/键盘/流畅动画仍待验。本轮HTTP未做；旧38/187、76窄窗、16.62ms移动采样不计本批。正常安装仍2.1.4/PID8821，未安装新源码。无fetch/push、云端任务、部署、版本/真实配置登录修改，水源只读。

## 2026-12-09 文档搜索完整流程与云盘入口校准（最新接续）

起点7d5f3bd干净，源码 **1426c31d9eea4db3f051f21afe077135b81624d6**，主Agent独占12源码/测试文件与全部索引/提交，两名实际子Agent只读核查云盘/文档（具体责任见PROJECT_HANDOFF）。新增13检查、移除1条虚构入口完整流程，最终140文件/1,037项，针对7文件65项通过。

|先复现的问题或具体缺口|实现与回归|
|---|---|
|截图只有两云盘tab，上轮多了档案tab|精确两tab+切同步再返回保持文件夹/选择；移除新增入口和依赖的恢复场景，保留已有组件实现。|
|六件原文件没有搜索/下一项演示|五种可读格式原文关键词、前后匹配、空结果/清除/再次搜索/关闭；图片无OCR/单一匹配/缺正文有边界断言。|
|Excel没有搜索框|复用生产搜索栏，单元格/公式逐字匹配、跨工作表实际目标和scrollIntoView、回绕/原式/快速点击/Esc/换文件回归。|
|预览刚挂载立即输入被初始化覆盖|两条生产Markdown/Excel完整流程先失败，DOM显示输入被清空；首次挂载跳过重复reset，只在真正换文档时重置，修后流程与全量通过。|

baseline.log原8失败保留；后续h3实际为h2、选中文件名重复、DOM复用mark身份的检查失配均改成真实标题/checkbox/位置/滚动证据，未放宽业务断言。格式器从错误根目录命中嵌套配置，改cwd未改配置；helper return换行错误修正后再检查。中间失败留first-targeted/resource-heading-first/search-initialization-first/navigation-debug等日志，不混作最终通过。最终源码前后/提交前SHA `97ac832d9ee77c4462286e34a04139a258b1efeabc9593abc4e00ac367f9e841`；lint434、TS/生产构建/Storybook、exporter18、秘密/文档/diff全过，Python未改未重跑，回执 `/private/tmp/sjtu-document-navigation-20261209`。

最终唯一HTML57场景/487配置步骤、439资源/六原文件、22,056,873字节、SHA `8b0fd8b74460508554e7abf0a985bab084109fc47bdd50a2413369bbbf20aa81`，两端一致。两次附件file静态首屏可见、控制台空，但inconclusive/no_network_requests_observed；本机获取local仍probe_failed，已系统打开新文件但用户窗口内搜索跨页/全部流程/窄窗键盘动效未确认。PDF已读Properties前两页、PPT原ZIP宏观经济学第2→3张为配置依据，不记真实用户浏览器跨页通过。HTTP本轮未做，旧38/187/76或动画采样不计本批；安装版本只读仍2.1.4，未替换。无fetch/push/云端业务任务/部署/版本或真实配置登录修改，AI与校园写操作仍隔离仿真。

## 2026-12-09 增量成果、正文搜索与AI统一网页侧栏（最新接续）

源码 **4b17e76385b244484a5512c6c189980a02b8e51d**，30个源码/测试文件仅本机提交，固定仓库/分支/origin保持。两名实际子Agent只读核查文档导航与AI侧栏；主Agent独占修改、整合、HTML、四文档及Git索引/提交，保留他人工作。

自动演示突出增量：添加/调整日程后保留，工作区选择后保留，媒体生成字幕讲义并回读；不自动点击删除或取消授权。新增生产日历连接流程，点击后一次加入8门本机课程名称，重复连接去重；日期、时段和地点明确演示编排，只保存在HTML内存。既有AI仿真对话/作品预览导出、作业提交回执、配置保存回读及邮件草稿等闭环继续保持，真实校园/邮件/社区与配置不写入。

九组旧文档流程补关键词、首处/下一个/上一个、空结果/清除/恢复和关闭重开；金融SUM定位D4。原六件资源沿用真实正文。移除自动点击粘滞矩形，保留连续鼠标与波纹。左侧网页站点与校园网页卡片统一进入AI侧栏；水源阅读、原文浏览器、返回社区共用顶部切换并保留关键词，窄窗关闭左导航和退场遮罩；12px滑入与渐显支持减少动态效果。云盘继续保持安装已有两个页签。

最终143文件/1,056项、lint438、TypeScript、空envDir/仓库外生产构建、Storybook类型、exporter18和秘密/文档/diff通过；源码指纹 `f2f5873e7eef824923639796962646bd5bde7895818161e8f78072c08ab99480` 前后及提交前一致。针对增量3项/系统7项及新增文档、网页、宿主回归通过。日志与失败留 `/private/tmp/sjtu-search-visible-20261209`，完整责任及复现过程见PROJECT_HANDOFF最新节。

唯一HTML **59场景/700配置步骤/440内嵌资源**，22,079,207字节，SHA `a7d436b0b79b97d2ec7fb530afdeeee7067d566e15d29f50fb96deab66ff6dd5`，本机下载与交付附件一致。六件本机原文件888,514字节，导出逐件重读无资源错误；8课程/8作业/12文件/4公告保留原采集时间，缺正文不伪造。原始私有资料/数据清单/HTML均在仓库外，不进入Git。

验收分层：以上是合成DOM与构建结果，不是700步用户浏览器全通过。本机HTTP尝试无GET且eval超时，未通过；local会话file导航被url_not_allowed拒绝，系统打开返回0仍未获得文件窗口完整确认。直接file、真实窄窗/键盘/动效性能和新源码原生软件待验；不引用旧HTTP/静态首屏作为本批通过。安装未替换，2.1.4未递增；不推送/部署/改真实配置登录，水源只读。


|先复现或具体缺口|实现与有意义回归|
|---|---|
|旧资源入口打开后没有关键词演示|九组旧流程配置守卫及生产知识阅读器输入/上下匹配/空结果/清除/关闭重开；金融SUM定位D4。|
|点击目标残留区域矩形|宿主先失败复现，删除highlight状态及矩形DOM/CSS，保留鼠标与波纹。|
|水源仍在独立网页页、窄窗导航挡住侧栏|统一网页请求与AI侧栏，实际生产集成检查overview入口、阅读/原文/返回、左导航关闭，保留会话与关键词。|
|日程自动删除成果、连接没有课程增量|取消自动删除，关闭详情保留安排；生产连接前后、一次新增8课程、重复连接去重与演示时段来源回归。|
|工作区取消授权与媒体取消偏离增量收益|自动保留资料工作区、生成字幕讲义并回读；全场景配置禁止自动点击删除/取消授权。|

自动配置守卫只覆盖计划动作；实际DOM流程回归和本机浏览器验收分别记账。原始HTTP失败保留于工作区tmp_search_visible/browser-evidence，不用新结论覆盖失败。

## 2026-12-09 日程时间定位与同步/手动来源区分（最新接续）

源码 **00950c4afc2e8ed9e7b62d8cadb9d7fdc1c9f5f1**，11文件仅本机提交；主Agent独占修改/HTML/文档/索引，两个实际只读子Agent审计时间网格和来源，责任与失败记录见PROJECT_HANDOFF最新节。保留原日历两项回归并追加跨年，新增ScheduleVisibility独立文件。

截图首屏00–07点空白已先复现：凌晨/深夜改默认08点，当前周期优先实际安排前30分钟；异步首批连接定位一次，轮询与时针不夺走手动滚动，保存/编辑主动定位。完整年份日期范围、可见24小时时间轴/当前范围及定位按钮已补。日/周/月/全天用蓝色同步、绿色手动格子及数量区分，过去态留颜色；两个冲突事件窄窗仍并排。

生产source/native/revision保持，可选origin只用于展示，演示保存/编辑/回读来源不丢；缺后端来源时历史系统事件回退同步，页面内已知新建/迁移及Windows事项按手动处理，不新增真实来源配置。当前周锚定8门本机课程名称，时段仍演示编排，连接去重；再人为输入10:15–10:45学习日程并保存回读，所有成果留在HTML内存。

最终144文件/1,062项、lint439、TypeScript、生产构建、Storybook、exporter18及门禁通过，源码指纹 `116ef7c350a9afe0adbb2a90c26883ac6468bc22fecd8f8d43957ac22aa5d803` 一致。HTML59入口/712配置步骤/440资源，22,094,258字节、SHA `77ead827ad6e7616dfcd0a3503c7233e6d386c7b14ff90e525ab716606ff9773`，两端一致；6件本机原文件无资源错误。配置与DOM通过不等于用户窗口全部通过，真实file视口/颜色/窄窗/键盘/流畅性和新源码原生软件仍待验；HTTP本轮未重做，不引用旧失败为成功。2.1.4不递增，未推送/部署/替换安装或改真实配置登录。


|先复现或明确缺口|实现与回归|
|---|---|
|午夜/深夜首屏scrollTop=0，时间范围只有aria说明|08点默认、实际时段定位、可见24小时与当前范围；首批异步数据/手动滚动/主动按钮/分钟刷新。|
|全部native格子颜色相同，过去态统一灰|显式origin及日/周/月/全天来源属性，蓝同步绿手动、过去保留色条；保存/编辑回读来源测试。|
|周末按未来4天分配课程跨到下一周|当前周周一锚，8课程同周且重复连接不重复；时间来源明确演示。|
|只有连接课程名观察，没有手动input对照|真实生产场景连接后输入标题及10:15–10:45，保存详情/关闭/蓝绿两个具体格子和数量反馈。|
|跨年周范围缺年份|ScheduleTimeline原两用例保留，再新增2026年12月28日–2027年1月3日及日视图完整年份回归。|

## 2026-12-10 本机逐步慢测前置阻塞（未执行页面内流程）

用户本轮明确要求由主Agent亲自逐步点击、输入，并放慢速度检查所有流程稳定性。开始回读HEAD `a1e121535557e01fc51f6913f960c6eb03882f58`、固定仓库/分支/origin和干净工作区；不委托自动播放器或重新跑单元测试代替手动验收。源码 **00950c4afc2e8ed9e7b62d8cadb9d7fdc1c9f5f1**、HTML **77ead827ad6e7616dfcd0a3503c7233e6d386c7b14ff90e525ab716606ff9773** 保持，本机Chrome可执行文件存在。

本机local会话available=true并实际acquire成功，系统open最终HTML返回0。受控tab回读仅about:blank；对当前真实tab的file导航返回 **url_not_allowed / browser URL is invalid**，页面读取仍为about:blank。因此 **页面内手动执行0步、通过0流程**；59入口/712配置步骤全部记not_started，只有打开文件这一前置环节阻塞，不把全部流程记业务失败。原始浏览器失败在工作区tmp_manual_20261210，逐入口状态在本机仓库外 `/private/tmp/sjtu-manual-20261210/manual-status.json`。未浏览或修改真实校园、社区、配置和登录。

当前没有安装Playwright/Puppeteer。若用户明确授权独立本机Chrome验收，可在临时目录准备浏览器测试依赖和隔离用户数据目录，使用本机Chrome读取同一最终HTML，由主Agent逐项操作并观察结果；普通动作间停留约2秒、加载按实际完成等待，先验日程连接/蓝绿来源与时间范围，再逐个资源搜索/跳转、AI作品、作业回执、配置回读、社区与其余入口；不点击自动演示，逐条记录正常路径、返回/关闭、重复与快速切换、键盘和窄窗。该方式尚未获明确指定、未安装或启动，不声称已完成。

本节仅维护四文档和前置状态，没有源码/HTML修改、没有新增浏览器通过结果、没有推送/部署/安装应用替换或版本递增。既有1,062项合成测试和构建仍只对应上批源码，不是这次慢速手动验收。

## 2026-12-10 主 Agent 本机逐页慢测完成与直接文件交付

本轮沿用唯一固定仓库、origin和 `aime/1796044800-sso-210`；开始HEAD为 `8e954bbd17713cf104396d707b29602707b6a0b1`，保留接续和他人已有工作。用户明确指定Playwright与本机隔离Chrome后，主Agent直接打开同一 `file://` HTML并逐项点击、输入、观察。旧受控浏览器入口 `url_not_allowed` 的前置失败和0步记录继续保留为历史；它们不再表示当前直接文件状态。

主Agent独占本轮24个源码/测试文件、HTML、四份维护文档和全部Git索引/提交。实际协作的文档交互审阅Agent、界面审阅Agent只读核对点击/搜索/返回、通知/侧栏/滚动/窄窗；界面Agent另独占仓库外专项脚本。均明确共享代码库，未覆盖或回滚他人工作，未操作Git或本机；主Agent负责本机浏览器逐项执行与修复。具体文件列表见仓库外 `source-commit.json` 和源码提交，不把临时脚本、资源内容或私有缓存提交进仓库。

### 实际增量和修复

- 单文件复用生产App、现有组件和已有夹具，59入口/713步骤；可手动操作、自动演示、暂停与重置，演示移动指针连续定位后点击，使用渐显和短暂波纹，播放器专项的暂停、重置后无运动或旧点击残留。没有将删除作为展示主流程，也未引入Dela源码或同用途框架。
- 本机缓存节选保留采集时间与范围：8课程、8作业、12资料、4公告，总量54/281/1186/1187仅为对应缓存统计；6件真实原文件共888,514字节内嵌HTML，其中5件文本资源可实际阅读与搜索，图片检查真实加载与关闭。日程课程名称来自本机，日期时段明确为演示编排，连接与写入在隔离内存；不冒称本机系统日历已经真实同步。
- 日程连接后8个蓝色同步课程格子与1个绿色手动格子同时进入网格；日期范围、当前可见时段明确显示。30分钟短格原两行超出高度，改紧凑排版；新增手动安排避开课程重叠。
- 真正390px宿主首轮复测揭示旧入口按钮位于长页下方：点击后父窗口向下滚动，但新阅读窗口固定在iframe顶部，搜索下一匹配的全局y为-225px，普通点击不可达。复用现有点击反馈观察，在新阅读窗口插入时仅一次将预览移入可见区域，正文更新与输入不重复定位，切页/卸载取消回调。新增回归基线1 failed/2 passed，修后相关3文件20项通过，390真实浏览器重新点击搜索下一处成功。
- Office窄窗先复现ResizeObserver循环与Word字体过小；回调合并下一帧、卸载取消，Word窄窗按可读宽度重新排版，搜索定位随尺寸变化重新进入视口。普通滚动不会反复拉回当前匹配。
- 本机PPT原文件真实29页；第三方库按ContentTypes错误顺序遇无几何占位符后吞异常，原仅渲染2页。现按真实OOXML关系顺序提供29页全文阅读，明确复杂图表/版式需下载原文件，字节不改、不猜版式。实际4处“宏观经济学”依次第2/3/3/27页；390窄窗第27页高亮仍可见，14px、scale1。图片预览没有OCR，PDF保留缩放阅读，边界如实显示。
- 媒体慢测先复现任务菜单提前消失；场景为对象却按字符串检查导致18秒窗口失效。新增时间推进回归基线1 failed/10 passed，修正为按场景id匹配后通过，18秒内可实际打开处理详情、随后回读新增字幕/讲义；讲义正文按生产可见片段核验；任务展示等待就绪后阅读原始字幕与新增提纲，不为重试而取消。媒体PDF凭证先被学业导出拦截，新增实际桥接回归基线1 failed/11 passed，按媒体持有的凭证优先交给媒体预览处理，未知凭证保留原错误反馈。最终相关4文件38项通过。
- 本机资料读取初始化去重，避免重复目录；视频全行播放控件使用实际ARIA定位。AI导航已展开时直接继续，屏幕外/未展开仍须点击，取消不能继续。作品卡生成实际DOCX正文、预览、确认、再开及保存；下载后验证非空OOXML和正文中的仿真标记/三个阶段。
- 移除知识结果夹具里只有选中样式、没有对应面板的“我的文件/本地同步”错误云盘入口；正式云盘仍复用生产我的文件/本地同步。MCP导入按钮失败已证明是宿主预览区未进入浏览器视口。进一步实际目录输入AI找到17项但下一个页面仍在窗口下方；目录专项在fece阶段8步后又复现同页重开落在窗口下方：旧布尔load状态不足以区分初始blank文档。ProductGallery改为已完成加载的Document身份与当前iframe文档、App内容就绪共同核验，每次选择保留独立请求对象，两帧后可取消地定位预览区域；旧文档load与旧rAF不消费新请求，跨来源错误继续在预览区显示。宿主正向时序回归和原有跨来源回归均保留，相关4文件38项通过，并清除上一场景错误；首次打开保留本机资源展示，频繁导航即时就位、内部页面渐显，不移动目录焦点与内部阅读位置。目录与自动演示指定场景共用定位；快速切换仅最后一页继续，无需手动滚动或强制点击，MCP业务实现不改。

### 四类验证分别记录

|类别|本轮实际证据|结论范围|
|---|---|---|
|合成回归与构建|146文件、1,074项通过；Biome442文件、TypeScript、生产构建、Storybook类型、导出器18项、秘密/文档/diff检查通过；源码指纹 `f41524a5679abc9c4964cdf7337bcdfc7e962b0cb94376fee2f1e4105c385897`|不替代真实窗口。新Office等共享前端变化已完成全量。后端本轮未改，不把历史pytest说成新测试。|
|本机HTTP|相同HTML在临时127.0.0.1端口，59入口就绪后首屏有内容、无页面异常|仅首屏检查，非713步交互验收；服务已关闭，无部署。|
|本机直接文件|分阶段累计59入口/713步骤逐项操作通过；普通步骤约2秒、点击前悬停约0.5秒、加载等实际绘制/正文/结果；不用Gallery自动演示代替逐页操作|每入口JSON保留操作前后、错误与窄窗记录，搜索步骤另检查实际几何；阶段SHA按实际记录保留。阶段分布：27b233a0986d：8个入口；27c30c2d37ef：1个入口；781d8ec84b7e：4个入口；db52fbb61269：10个入口；e595b5e83b6c：16个入口；earlier-phas：18个入口；fece1490a0d6：2个入口。早期无SHA日志明确标记未记录，不改成当前SHA；受改动影响范围最新复验。|
|正常已安装软件|未替换 `/Applications/SJTU Learning Assistant.app`、未改真实配置/登录、未执行真实提交或社区写入|新源码的正常App/WebKit和Windows实机、用户本人窗口确认待验，既有安装历史证据不归到本轮新源码。|

六件原文件全部在预览仍打开时将嵌入预览切390，5件文本资源搜索、下一匹配与关闭仍可操作，图片检查加载与关闭；PPT补到第27页再检查，图片确认真实加载。8项严格专项分别覆盖Enter/ShiftEnter/Escape、加载/空结果、AI停止后7秒冻结及新增助手输出、15次侧栏快速切换唯一终态与关闭晚到、媒体取消21秒后回读及重试、连续通知实际最新4条与时长/自然关闭、播放器连续指针与暂停/重置/减少动效、390宿主阅读几何。最终直接file首屏慢扫59入口通过（每页停留2秒，点击前悬停0.5秒），另有HTTP59首屏检查；两者单独记账，不把首屏检查算进713步。严格专项、六件原文件复验和宿主目录导航均记录最终HTML的同一SHA。另有宿主目录导航专项连续两次通过，每次动态校验实际17项AI匹配的下一个/上一个、Enter/ShiftEnter、空结果恢复与连续两次切换，预览完整进入1000px高浏览器视口；水源侧栏保持打开时也切390并阅读/返回。自动演示仅用于播放器专项。首轮严格专项的社区空结果提示实际为“本次查询未命中可见话题”，脚本原关键词漏掉该提示；390宿主搜索的ARIA标签同时命中容器和输入框，改用实际searchbox角色定位，均保留原失败并在完整专项复跑后通过。首轮指针rAF统计为 `{"count": 20, "median": 16.60000000000582, "p95": 18.69999999999709, "max": 183.3000000000029}`，其中曾出现183.3ms采样间隔，未观察到与运动重叠的长任务；没有因此宣称所有帧均流畅。最终指针rAF统计为 `{"count": 31, "median": 16.69999999999709, "p95": 18, "max": 18.60000000000582}`，运动重叠长任务告警为 `False`，这是本机测试样本，不声称所有硬件帧率或真实触控已验。

真实慢测中保留失败与修后证据：Word窄窗新断言在未修源码上失败（scale0.35294而非1），修后针对23项和完整检查通过；作品初轮下载被sandbox阻止，追加allow-downloads后实际6932字节DOCX保存成功；另一次旧阶段出现sandbox脚本阻止控制台信息，完整新版复跑记录实际阶段且未再出现，不据此放宽Office禁脚本隔离。MCP旧hover失败、宿主滚动后成功；假云盘页签旧点击内容完全相同，新夹具已移除并复验知识搜索与阅读。仓库外留有失败JSON、prior与追踪记录，不能只保留最后通过。

### 交付与接续

源码提交 **2ceb108d9342d9760fe22b08b4d0fc49fcc9610d**；包含本节的维护提交由最终 `git rev-parse HEAD` 回读定位，不在本节自引用猜SHA。版本保持2.1.4，未push、fetch、部署、处理云端任务、替换安装App或变更真实账户配置。

最终HTML：本机Downloads中的 `SJTU-本机交互演示-20261209.html` 与工作区交付副本字节一致，**22104958字节 / SHA256 `d96c62b035945238626d53f70948da7f0f99ee9721b2204f942ddf18860fd92f`**，440件内嵌资源、6件原文件、无资源缺失。只交付这一个HTML。AI输出、作品确认、日程创建/连接、作业提交、配置保存、邮件发送均明确在隔离仿真，水源只读；没有将仿真回执冒称真实校园操作成功。

完整回执在仓库外 `/private/tmp/sjtu-manual-browser-20261210/`：`manual-manifest.json`、每入口 `*-manual.json`、桌面/窄窗截图、`resource-open.json`、`special.json`、`http-smoke.json`、`file-smoke.json`、`gallery-navigation.json`及旧失败baseline；完整验证及导出在 `/private/tmp/sjtu-manual-final-20261210/`。复跑入口为对应 `manual_flow.cjs <入口ID>`、`resource_open.cjs`、`special.cjs` 与 `verify_export.py`，不能把预配置步骤数单独当实际通过。正常软件新源码验收涉及更新安装，按本轮“不替换已安装应用”要求继续保留待验项，保持本轮本机约束。

## 2026-12-10 纵向滚动与等比功能演示

用户要求“从上往下翻，每翻到一页刷出对应模块动画，等比例缩小嵌入HTML”。主Agent唯一负责上述七个源码/测试文件、HTML、四份现有维护文档及Git；两位协作Agent仅只读检查控制契约与加载/焦点/几何，未调用本机或操作源码/Git。沿用固定仓库、origin、分支，保留既有全部工作。

- 14屏依次展示概览、日程、课程资料、本机原文件、知识库、作业、消息、云盘、媒体、AI作品、网页/水源、MCP、设置与细节。59入口唯一归属，每模块可选择其他流程；仍是713个原配置步骤，不等于本轮已执行713步。AI与写操作保持隔离仿真，水源只读。
- 保持资源runtime在顶层，复用同一生产Gallery及唯一App iframe；预览root仅改变宿主位置，不搬动DOM、复制App或嵌套完整HTML。桌面850×598左右，1280×900等比；手机先整体缩小，放大后实际使用390生产断点，支持正文搜索/下一匹配/收起。
- IntersectionObserver仲裁当前模块并留边界余量，原生滚动不改wheel；离开/后台暂停指针与媒体，新激活取消旧回调。首次进入渐显、再次进入按当前手动偏好打开，重播明确恢复初始状态。普通目录仍自动定位，滚动宿主通过select的reveal:false关闭自动定位与新dialog拉回，防止页面抢滚。
- 真实慢测先复现模块渐显translateY令绝对定位预览偏12px，改为opacity渐显后逐屏几何复验。加载期手动/放大曾取消唯一就绪回调，新增两项行为回归先失败再修；保留manualRequested意图、当前Document身份与ready共同门禁，加载阶段统一inert，确认就绪才开放。展开背景inert、关闭归还按钮焦点，输入不被自动点击覆盖。
- AI作品后翻页曾被组件自身的scrollIntoView带回上一屏；先记录本机导航失败与新增两层回归失败，再修复演示realm内的滚动与聚焦范围。播放器包含内部容器选项，离线pageGuard将组件自主滚动限制在最近容器，普通Gallery与正常App不启用该适配。顶部目录即时定位，滚轮仍为原生滚动。不可见下载锚点原被计入鼠标目标，修正专项只检查实际可见控件，属于核验脚本修正。
- 390像素窄窗放大后，原文件阅读框的“下一个”按钮曾位于视口上方y=-20，点击后仍停在1/36；复现与截图保留。展开时根据可用宽高设置App高度，新阅读dialog出现后只复位预览内部滚动；修后按钮y约120，点击变为2/36、Enter变为3/36，最终窄窗专项再次通过。桌面搜索初次核验读到隐藏PDF计数，改为读取当前dialog中的计数，属于核验脚本修正。
- 真实缓存沿用12月9日采集的8课程/8作业/12资料/4公告节选，不冒充本轮实时全量；6件原文件888,514字节保留原SHA及内容。无新真实配置、日历或作业写入，无版本递增，无fetch/push、云端任务、部署或安装应用替换。

验证分账：14个默认动画流程在阶段HTML `6996935b42d56f60abe6addd27a315a763b0f0a620c4d31432c797760744dbb1` 直接file执行共270步通过，包含结果、缩放指针热点、预览几何与外层滚动不被抢走；14个默认流程与最终专项均记录实际HTML身份，早期失败保留独立阶段。最终HTML `94ffb1afb9de5d2dd392c9de039db766cf2109e99228289bc5ba8bf078336310` 完成14个file首屏、5项专项及14个HTTP首屏；专项包括快速切换与暂停、文档Enter/ShiftEnter/Escape及重播、真正390宿主放大为390App后搜索下一个、减少动效和流程切换、加载/放大手动门禁。2500ms就绪延迟专项属于浏览器内注入边界，非真实网络耗时。源码全量前端146文件/1,076项、lint442文件、TypeScript、生产构建、Storybook类型、导出器18项及滚动11项、文档/秘密/diff检查通过；窗口检查不代替正常安装软件。首版跨realm断言与宿主假时钟rAF等待错误已修，属于测试脚本修正，未计为产品缺陷。

播放器专项动效采样与原始长任务记录保留在阶段JSON，帧统计仅表示本机采样，不声称所有硬件/触控流畅：`{"intervals": 1368, "median": 16.69999999999709, "p95": 18.5, "max": 18.70000000001164, "recordedLongTasks": 0}`。首轮几何失败及加载意图基线未删除。完整回执在仓库外 `/private/tmp/sjtu-scroll-20261210/`，含scroll-primary.json、scroll-verification.json、scroll-geometry-baseline.json、manual-intent-baseline.log与verification-final.json。新源码正常App/WebKit、Windows实机、触控及用户本人窗口确认仍待验。

源码提交 `e45da0d6340dd58a1d13aaef417089f3c1863d95`；本节维护提交由最终HEAD回读。唯一交付HTML `SJTU-纵向功能演示.html`，22140341字节，SHA256 `94ffb1afb9de5d2dd392c9de039db766cf2109e99228289bc5ba8bf078336310`；本机Downloads与工作区交付副本核验字节一致。只交付HTML，不部署。

## 2026-12-10 参考风格、窗口比例与展示流程精简

主Agent维护固定仓库与分支，起点d47f0bd5a0b2，初始工作区干净；独占Git、实际PC源码同步、HTML、浏览器与四份维护文档。实际启动三个Agent：avenia_rea唯一负责参考证据及独立样式/测试，scroll_content唯一负责模块文案与步骤计划/测试，window_audit只读检查截图/比例/流程。主Agent独占其余九个源码/测试文件。全部协作者知道共享代码库，不覆盖他人工作，未操作PC/Git；只用临时指定源码快照，不另建产品框架。

- REA实际静态Evidence `ev_77c42a3116abc8a59c14e1681ecbb8996d17e7853993955cc7d873983ff9fab5`、摘要 `ev_21fd19fc474df54f5584ad49f6fff684d9af630398c64d862d0d4880fc460c2e`：公开HTML＋5个模块、47,343 AST节点；主模块语义分析1GB堆耗尽，图覆盖partial，不声称全站逆向或静态证据证明触发。主Agent本机隔离可见Chrome另打开https://avenia.io/观察首页/滚动/窄窗，确认奶油色、黑色大字、字符纹理与柔和渐变。中文标题与纹理独立实现，离屏/后台暂停、减少动态效果；未复制参考站实现或另建业务框架。
- 用户截图内容区域2560×1584，比例1.616；实际App窗口采用1280×792，并同步root/stage/extent/viewport/iframe，标题栏单独处理。渐显只改变透明度与字符模糊，不移动预览几何；目录与流程弹层按需打开，弹层不改变居中布局。外侧只显示功能标题、一句中文和必要操作；课程与原件内容仍在实际App里。复查发现更新记录误选首个summary，覆盖“更多流程”为计数，截图后改为明确的记录summary并补行为断言，最终浏览器复验通过。
- AI网页菜单默认收起，快捷入口图标/文字同行；选择后收纳入口、网页/水源进入同一AI右侧。自动完成时保留右侧阅读窗口，原文/返回/回复分页仍可用。计划按索引执行，重复/倒序/越界计划在执行前失败，旧run无计划仍执行原流程；只裁剪自动计划，不删除原入口或手动操作。原713配置步骤保留，新增两个展开AI网页菜单的步骤，合计715；默认正文搜索仅materials与knowledge，各一次关键词→下一匹配，其余模块展示阅读/提交回执/同步/作品结果。
- 真实资源沿用12月9日采集的8课程、8作业、12资料、4公告节选，6件本机原文件888,514字节，未冒称本轮实时全量。AI与写操作仍仿真、水源只读；保持课程、邮件、云盘、问卷、MCP、Office与AI架构和真实配置/登录边界，版本2.1.4。

先复现：用户截图证明旧比例1.422与网页竖排；新增三项行为回归在旧源码3 failed/19 passed，确认选定计划仍执行全部步骤、无效计划仍点击、网页默认展开。最初两次测试夹具缺独立Document/matchMedia已修，单独保留测试脚本失败，不算产品缺陷。修后针对两文件22项通过。浏览器截图另捕获流程菜单标题覆盖；更改选择器后滚动11项与最终实际菜单/弹层复验通过。

验证分账：阶段HTML `095b9b31870685a8054e5ef32c2354839ec32aae7f5e19a50fe6f53a4cc57581` 的14个完整默认流程直接file共190步通过，自动正文搜索字段只来自materials/knowledge；阶段6专项、HTTP14首屏与指针落点/外层滚动通过。随后只调整web计划保留侧栏和修复菜单标题；最终HTML `a0263322c881923643ab6aa5a9e14a4580d1c8da205692f7a9853576326cec23` 完成14个file首屏、7专项与HTTP14首屏，网页最终25步完整执行且侧栏可见/入口收纳。最终没有重新执行全部188个裁剪默认步骤，也未声称59/715本轮全部重跑。桌面与390截图一批复查；真正390App搜索下一个为2/36、键盘Enter/ShiftEnter/Escape/放大收起、快速切換与暂停、减少动态效果、2500ms注入就绪边界、窗口与弹层几何通过。注入就绪延迟是合成边界，不是网络测量。帧采样p95约17.6ms，0个记录长任务，不代表全部硬件流畅。

最终全量前端： Test Files  146 passed (146);       Tests  1079 passed (1079)；Node导出/滚动/文案/样式：# pass 46; # fail 0。lint、TypeScript、生产构建、Storybook类型、秘密/文档/diff检查通过，源码验证前后指纹相同。回执在仓库外 `/private/tmp/sjtu-avenia-20261210/`，包括scroll-primary.json、scroll-retain-stage.json、scroll-verification.json、baseline-behavior.log、verification-final.json、avenia-runtime.json及桌面/390截图。完整REA静态记录在任务临时reference目录，未提交大证据/日志。正常安装软件、新源码WebKit、Windows实机、触控与用户本人窗口确认仍待验；不以旧安装证据替代。

源码提交 `de5c25077309ff67f9a4aef02265a9585862006f`；维护提交由最终HEAD回读。唯一交付HTML，22151258字节，SHA256 `a0263322c881923643ab6aa5a9e14a4580d1c8da205692f7a9853576326cec23`，本机Downloads与工作区副本按相同SHA核验。仅本机，不推送/部署/版本递增/替换已安装应用，不改真实配置或登录。

## 2026-12-10 Dela介绍方法与白色演示验收

固定仓库/分支/origin复核一致，起点1e740f793f8d，工作区干净。继续读取AGENT、交接、路线、开发README与本记录。主Agent独占六项既有scroll展示源码/测试、productGalleryPlayback及其行为回归、整合、PC同步、浏览器、四份维护文档及Git；实际协作dela_intro只负责reference证据、avenia_rea只负责style草稿/测试、scroll_content只负责content草稿/测试。前三位协作者只修改指定临时草稿，不操作PC/Git；所有人共用环境、责任互斥，不覆盖他人工作；追加实际启动settings_models拥有systemGalleryScenes与GallerySystemScenes两文件，theme_transition拥有主题实现/CSS/测试三文件，主Agent独占播放器两文件；总计13项源码/测试。所有协作者冻结后才统一验证。未复制Dela实现或另建同用途框架。

Dela公开页面介绍路径：明确品牌/受众 → 收益型标题及短说明 → 对应产品窗口中的输入/点击/结果 → 再次行动。REA对公开HTML及两个选定JS完整记录3文件551642字节、37877 AST节点、0解析失败，Evidence `ev_d071848580f765b63c37866bb891acc1fc9bdc639d83b95ecab8c080dbc0cde6`。三文件容器图complete，语义图unknown；其他脚本/样式未纳入，网站覆盖partial。静态观察包括渐显、连续鼠标定位/点击时序、减少动态效果与清计时器声明，不能据此声称全部运行行为。主Agent另在本机可见隔离Chrome实际打开https://dela.changyo.me/，观察首页/滚动与390窄窗，无pageerror。保留旧截断记录，不冒充全站逆向。

展示与配置动效整合：白色背景、黑灰文字，13屏两行短中文标题和一句说明；首屏“上海交通大学/学习助手”及“开始体验”，末尾“重新体验”；删除旧装饰canvas与其循环/鼠标监听。应用组件与真实资源内容仍由生产App/原夹具提供，1280×792等比嵌入；窗口渐显只改变透明度，标题渐显保留，快速切换/离屏/后台停止、减少动态效果和浮层几何继承。移除独立details反馈展示页，剩余旧入口在最后settings更多流程保留，59入口唯一归属完整；其他12模块顺序和文档搜索计划不变。settings默认system-settings-ai改为43步AI/语音配置和黑白主题流程，配置值仅当前HTML内存。自动正文搜索仍仅materials第一次、knowledge第三次；水源保留AI右侧窗口，网页入口收纳；作业、日程连接/添加、AI作品、云盘与设置既有增量流程保留。6件原文件888514字节及8课程/8作业/12资料/4公告是12月9日节选，不冒称本轮实时全量。AI和写操作仿真、水源只读，不写真实配置或登录。

复现和行为回归：用户明确反馈现有配色；在原始mount函数快照上运行新增两行标题/体验入口测试，1 failed，实际br数量0而期待1；新实现相关46项Node测试通过，新增JSDOM检查首屏身份、显式换行、开始入口、无canvas及末尾导航。content模块归属/文档策略12/12、样式白色/灰阶/比例/浮层/减少动态效果及原生滚动4/4，合成证据独立记录。第一次实际file浏览器验收发现页尾CTA被最后模块吸附拉回屏外，30秒点击超时；保留scroll-footer-baseline.json/browser-footer-baseline.log。为footer增加独立end吸附点并补回归，最终改为原生连续滚动，并完整重跑通过。第二次白色阶段前13模块共176步通过，但最后旧details页从11986滚至12368.5，保留scroll-last-module-baseline.json；用户随后要求去掉反馈页。删除独立页并取消CSS吸附，最终settings长流程与主题切换的外层位置稳定。

最终HTML `d62d42d8e2bbd7fad72be096ee0a2cac631d22e546e8a2c268c0c4165ceb7fe4` 本轮直接file逐页完整执行13个默认计划，共207步；首轮13模块完整通过，专项初版立即读取重新进入设置页的ready状态而失败，改为等待真实完成。随后缩小预览内Locator自动滚动导致切至mcp及Frame detached；专项改走产品放大入口、等待关闭动画结束后手动切换主题。保留scroll-complete-defaults.json及scroll-manual-autoscroll-stage.json；同一SHA续测materials/knowledge、设置完整43步、8专项与HTTP13首屏，不将验收脚本时序/自动滚动失败计为产品修复。随后另以本机可见Chrome直接打开相同SHA，在缩小嵌入窗口里只使用page.mouse连续16步移动到控件中心再点击，逐次等待600ms；7次直接鼠标操作包括关闭模型窗口/外观/深色/浅色/返回模型/打开配置/再次关闭，确认控件中心在预览内、外层滚动稳定、qwen仍保留、无pageerror，inline-settings-verification.json通过。此路径补齐手动确认，不使用Locator自动滚动作为通过证据。记录鼠标落入目标、点击时移动已结束、外层滚动未被内部聚焦/滚动抢走、单一实例、窗口1280×792比例及位置。8个专项：模型保存回读与放大模式真实颜色中间帧、白色/标题/首尾CTA、流程浮层几何、快速滚动与暂停、手动文档Enter/ShiftEnter/Escape及重播、390宿主/390生产App搜索与放大收起、减少动态效果/流程选择、2500ms注入就绪延迟下手动意图/焦点归还。注入延迟是合成边界，不是实际网络测量。HTTP另执行13首屏，不替代直接file。未声称全部59入口/750配置步骤本轮逐项重跑。桌面及390截图由主Agent一批复查；帧采样p95约18.7ms，长任务0项，为本机该轮测量，不代表所有硬件。

配置行为基线：原settings场景完成后仍是旧AI模型、旧接口及语音密钥未保存，1failed/6skipped；新43步测试逐项执行生产App并回读设置，关联3文件22passed。原播放器向SELECT使用INPUT setter导致TypeError，4failed/13passed；修复选项原生setter、单次赋值、禁用/缺失项反馈及取消守卫后17/17。主题原立即切换基线5failed/2passed，修后7/7，关联27/27；300ms只过渡受控surface的background/color/border，减少动态效果立即更新、首调用无动画、快速反向及卸载清理。真实浏览器记录深/浅中间颜色帧，不只断言CSS声明。App既有异步读取保存主题可能先显示系统主题，本轮未改App初始化，此点保留正常软件待验。

全量前端： Test Files  147 passed (147);       Tests  1090 passed (1090)；Node：# pass 46; # fail 0。lint、TypeScript、生产构建、Storybook类型、秘密、文档和diff检查通过，源码验证前后指纹一致。未改后端；共享前端播放器与主题变化已跑前端全量，后端上轮证据没有称为本轮重跑。验收回执与截图在仓库外 `/private/tmp/sjtu-dela-20261210/`，包含scroll-verification.json、verification-final.json、baseline.log、targeted.log、export/export-receipt.json、dela-runtime.json、inline-settings-verification.json及desktop/390/深浅主题截图。正常安装软件、新源码WebKit、Windows实机、触控及用户本人窗口确认仍待验；不以HTTP/合成/旧安装证据替代。

源码提交 `90749aac1325203b832cea358d0e602539fc4585`；维护提交由最终HEAD回读。唯一新白色HTML：22168388字节、SHA256 `d62d42d8e2bbd7fad72be096ee0a2cac631d22e546e8a2c268c0c4165ceb7fe4`；本机Downloads与工作区副本相同SHA。仅本机，无推送/部署/版本递增/替换已安装应用，无真实配置/登录修改。

补充最终保存路径验收：本机可见隔离Chrome直接打开Downloads/SJTU-白色功能体验-20261210.html（非HTTP），初始overview预览已有428字可见正文；materials真实课程资料打开、PDF绘制、关键词和下一处等18步完整通过，无pageerror。downloads-verification.json所载SHA256与最终交付文件相同：`d62d42d8e2bbd7fad72be096ee0a2cac631d22e546e8a2c268c0c4165ceb7fe4`。不以HTTP或缓存代替直接文件证据；用户本人窗口确认及正常安装软件仍待验。


## 2026-12-11 窗口定位、云盘分享与真实水源节选

2026-12-11完善白色纵向演示：按可见窗口等比居中、整页滑动定位，移除底部播放控件；云盘呈现本机文件分享、有效期、复制与管理；水源使用本机真实查询节选并保持AI摘要同主题；课堂彩条改为30秒中文仿真动画，字幕和整理结果同步三章。60入口/758配置步骤，本轮最终HTML直接file验证13默认模块共219步、60入口首屏、原生窗口与手动流程，HTTP另验13首屏；完整检查通过。仅本地源码提交3b19609187c7，未推送、部署或修改真实配置。正常安装软件、WebKit、Windows及用户本人最终窗口确认仍待验。

起点HEAD 9435a4b4c111763df6ef75b56eaf7c0606eb4048，固定仓库、origin、aime/1796044800-sso-210分支复核；开始工作区干净，继续读取AGENT.md、PROJECT_HANDOFF.md、STUDENT_PRODUCT_ROADMAP.md、开发README及本记录。主Agent独占8项既有scroll源码/测试与exporter源码/测试、整合、浏览器、维护及Git；cloud_share独占drivePreview、workflowGalleryScenes、新增GalleryCloudShare测试；shuiyuan_real独占communityPreview、systemGalleryScenes、readProductData及新增GalleryShuiyuanReal测试；scroll_geometry_audit只读复查。初始实际启动3位子Agent，cloud_share/shuiyuan_real负责交互，scroll_geometry_audit负责界面定位，修改前分配唯一负责人；共用代码库，未覆盖他人工作，Git索引/提交只由主Agent操作。视频追加实际启动classroom_video，独占临时生成器/视频/帧；cloud_share独占fixtures、galleryWorkflowPreview、新增GalleryClassroomVideo测试和既有GalleryWorkflowPreview测试的相关期望。主Agent接管已冻结workflowGalleryScenes一处媒体观察文案，并负责MP4原路径替换及新增可复现生成器、MP4容器测试。总计24项源码/测试/素材，责任互斥。

窗口本体居中而非“窗口+播放控制条”整体居中；删除重播、暂停、亲自操作、放大、流程选择及底部进度/记录UI，保留内部取消与快照契约。页眉统一72px/窄窗60px，取消重复scroll-margin偏移；桌面完整屏与独立完整页尾使用原生mandatory吸附，锚点平滑、减少动态效果即时定位，窄窗和短窗正常滚动。页码、上下箭头、下一功能与功能目录保留，900px继续左右布局，≤760px上下排列。补window resize对齐并清理监听；连续翻页按导航目标递进，目标到位前不激活沿途模块，用户滚轮/触摸打断时释放目标；footer显式启用上一页。动效仍为渐显、连续指针定位和短点击反馈，应用保持1280×792比例，频繁操作可接管自动流程。预览内失败文字与重新打开保留。

用户新截图明确显示右侧底部裁切；早期Playwright模拟1440×1000的几何通过不能证明native可见窗口。截图与源代码复核显示页面约1000CSS px而实际可见约750CSS px；改用本机隔离可见Chrome、viewport:null和屏幕可用范围内的原生窗口尺寸。native第一次复现proximity滚轮停半屏，calendar.top=-227而页眉72，保留browser-native-proximity.json；改mandatory并将滚轮距离按实际页高计算，最终重新验证。最终尺寸证据：[{"width": 1430, "height": 661, "error": -0.00390625, "native": true}, {"width": 900, "height": 613, "error": -0.5, "native": true}, {"width": 500, "height": 723, "error": 121.671875, "native": true}, {"width": 1430, "height": 723, "error": -0.5, "native": true}]。默认桌面窗口中心误差<2px，应用与slot对齐误差<2px、定位顶端与页眉误差<2px，无横向溢出。窄窗记录实际native尺寸，不把请求窗口大小当作真实viewport，不声称所有手机实机通过。

云盘workflow-cloud-share保留20个配置步骤，生产App读取6件本机资源的真实文件名/大小/时间作为演示列表。选择文件、创建30天有效期及SJTU2026提取码、权限、生成链接、管理分享及回读；所有云盘写入仅HTML内存，链接example.invalid并明确仿真。自动播放计划16步，停在分享管理结果，不自动触发系统剪贴板或关闭结果窗口；手动复制由真实鼠标点击验证“已复制”。第一次自动合成复制未观察到成功，保留clipboard-baseline.json；真实点击成功，不能据合成测试clipboard stub声称本机复制通过。34项关联合成测试通过，最终真实HTML另验。

水源本机已有登录浏览器只读取得API 200，采集2026-12-11T03:09:29.390Z，查询“高数复习”，前2命中，主题264946“请教高数复习方法😿”精选1/30楼，主题225954精选1/2楼，共4条。264946总83楼仅作为真实元数据，不声称已嵌入83楼全量。未知主题有明确失败、关键词空结果与范围提示；原文跳转对应请求topic_id，左侧AI摘要引用同主题并标AI仿真，其他AI会话保留。7项关联合成行为测试与TypeScript通过。自动web计划25步末态为最新列表，第15步主动返回列表；早期手动脚本错误期待末态#30而失败，不算产品状态丢失。最终手动重新选择264946、读取第30楼，原文与页签切换、线代搜索、未知关键词空结果分别验收。

课堂仿真视频：原player-fixture.mp4为960×540、24fps、8秒的饱和彩条/棋盘/时间码测试图，保存旧帧和素材元数据，新增容器行为回归在旧文件上1项失败（8秒而预期30秒）。独立PIL/ffmpeg生成1280×720、30fps、900帧、30秒、H264/yuv420p无音轨白色课堂动画，共630820字节，SHA dcde11b18dac3839515e56dd11864fc640b99a3576f497254ef8fa1d0c20ffd4；全片实际解码通过，未安装重型绘图库或复制竞品实现。三章为问题建模、对偶视角、复习线索，柔和渐显、连续寻优/间隙收敛，清晰中文和全程课堂仿真标记；两份本机材料以真实名称关联，概念图不是原文逐字引用。仍由生产播放器播放，原素材路径替换，课程标题/30秒时长/大小、字幕/学习段落/整理讲义仅对visual-video-1同步为三章，其他录像保留原内容与路由。相关新增3项基线失败，24项针对测试及最终4项课堂一致性测试通过，MP4独立解析验证帧数/时长/尺寸/编码。最终默认媒体流程曾因新字幕使用‘课堂仿真’而旧场景仍查找‘仿真字幕’失败，保留browser-classroom-observation-baseline.json；追加生产字幕组件行为回归后同步两个媒体场景期望，删除媒体场景重复关键词搜索，同步既有GalleryLegacyDocumentSearch覆盖要求，关闭PDF返回字幕首章并验证实际视频播放状态；实测还发现未先唤醒控制条时对播放按钮的脚本查找失败，控制条实际存在但播放时会隐藏，删除多余点击步骤，保留video-playing真实状态检查，默认末态保留课堂动画。主Agent复查3张代表帧；最终file真实播放器打开、播放推进、暂停、字幕0/10/20秒实际点击定位、自定义控制条移入显示、实际鼠标暂停与控制按钮键盘播放/暂停、3/13/23秒解码采样及实际画面像素检查通过，直接对video宿主focus后Space未暂停的验收失败单独保留browser-native-keyboard-baseline.json；源码核实video的controls=false，播放控制由V2VideoControls提供，播放时隐藏而鼠标移动唤醒，字幕按钮焦点会被全局快捷键guard忽略。改为真实移动鼠标显示控制条、实际点击暂停，再对控制按钮按Space复测播放和暂停，不用DOM媒体方法兜底。视频可见窗口回执 {"width": 1280, "height": 720, "duration": 30, "paused": false, "quality": {"total": 186, "dropped": 2}, "controls": {"type": "V2VideoControls", "nativeEnabled": false, "visibleOnPointerMove": "true"}, "keyboardPaused": true, "chapterClicks": [{"t": 10, "actual": 10.755251}, {"t": 20, "actual": 20.756095}, {"t": 0, "actual": 0.754601}], "chapterDelta": 8.89821244855967, "frames": [{"t": 3, "white": 0.9481095679012346, "ink": 0.029513888888888888}, {"t": 13, "white": 0.9500385802469136, "ink": 0.03279320987654321}, {"t": 23, "white": 0.9500385802469136, "ink": 0.03452932098765432}]}。这些是本机单轮样本，不代表所有硬件或真实教学视频。

本轮保留12月9日的8课程/8作业/12资料/4公告节选和6件本机原文件888514字节；仅水源新增实时只读查询。课程/资料搜索、日程双向连接仿真与人工添加的颜色区分、作业提交、邮件仿真、AI对话及Office作品、MCP配置、语音与AI模型配置和黑白主题过渡继承既有生产组件，未另建同用途框架、未复制参考站实现。

证据分账：新控件删除与定位要求在原源码上2项基线失败；最终Node ['# pass 49', '# fail 0']。前端全量 ['   ✓ 来源跳转与再次提问 > 实际 AI 页面生成、停止、再次提问全流程可见且全部步骤通过  2388ms', '   ✓ 真实产品组件库 > 真实 AI 输入与发送流程通过任务快照显示演示回复  1891ms', '   ✓ 学校模型API > 一键获取通过检查再导入，不要求复制密钥  2148ms', ' Test Files  151 passed (151)', '      Tests  1103 passed (1103)', 'stderr | src/test/ProductGalleryInteractionRound.test.ts > 来源跳转与再次提问 > 实际 AI 页面生成、停止、再次提问全流程可见且全部步骤通过']；lint ['Checked 447 files in 180ms. No fixes applied.']、TypeScript、独立empty-env生产构建、Storybook类型、秘密检查、文档检查及diff检查均通过，验证前后源码指纹一致。最后HTML SHA256 8edf162acba1c260c3fe9a7aa0ec53e193261116aaa420a87118643faa6ebc6b，21078956字节。直接file原生可见浏览器完整一轮逐页13模块默认共219步，同SHA分次补完手动流程，60入口全部首屏真实内容就绪；手动滚轮/键盘、连续翻页、页尾往返、窗口改高度、云盘复制与管理、真实水源检索单独通过；HTTP另13首屏。未声称全部758配置步骤逐项在浏览器重跑。键盘首轮把焦点设到不可聚焦body而失败，保留browser-keyboard-baseline.json/png；没有把该验收假设当作产品回滚理由，改用实际可聚焦顶部翻页按钮并记录焦点，再用PageDown等到真实定位完成。截图由主Agent复查，回执与截图位于仓库外/private/tmp/sjtu-scroll-20261211。AIME浏览器入口返回file URL invalid，本轮直接file使用用户此前明确授权的本机隔离可见Chrome；没有静默改用云端。

正常安装软件、新源码WebKit、Windows实机、触控及用户本人最终窗口确认仍待验；不以合成、HTTP、模拟viewport或旧安装证据替代。源码提交3b19609187c795d9eb669715966f2039942f127f；维护提交由最终HEAD回读。唯一新HTML本机Downloads和workspace交付副本相同SHA。未推送、部署、递增版本、替换已安装应用、改真实配置或登录，未向真实社区/云盘/邮箱写入。


## 2026-12-11 本机网页接续与直接文件验收

固定仓库、origin与aime/1796044800-sso-210分支重新核对一致，起点1fc9968f8b77e48c1ad119b302dc86a5c5156967，工作区与索引干净，未重置旧提交。主Agent和实际启动的interaction/interface两子Agent读取AGENT与四份交接/维护文档，共用本机代码库；Git索引/提交仅主Agent操作。interaction独占productGalleryPlayback.ts和GalleryPlaybackMotion.test.ts；interface独占scroll_style源码/测试，冻结后交主Agent补初始化吸附边界。主Agent独占scroll源码/测试、HTML、浏览器、现有维护文档与Git；其他生产组件只读审查，没有覆盖或回滚他人工作。

复现先于修复。旧交付HTML SHA 8edf162acba1c260c3fe9a7aa0ec53e193261116aaa420a87118643faa6ebc6b，在全新本机隔离可见Chrome直接file首开时，内容尚未完整插入便被mandatory吸附至页尾，所有模块waiting、active=null；独立实测Escape及目录外鼠标点击后open仍true。主Agent新增目录两行为测试旧实现2 failed/14 passed，修后加入卸载清理和延迟API初始化边界共17 passed。改为完整模块创建后启用html.story-ready吸附，保留窄/短窗自由滚动；目录Escape关闭后焦点归还summary，外点击关闭、内部链接正常定位，卸载移除监听。最终同路径新HTML首开概览与可见生产App已独立通过，不以手动先导航掩盖首开问题。

interaction在旧生产播放器复现6项失败：pointerdown/pointerup/mouseup取消后仍派发后续事件，mousedown移除/aria-disabled/隐藏目标仍报告passed。修后每个按压阶段检查取消及目标状态，避免对旧控件继续点击；播放/指针/点击/Blob关联4文件33项与生产AI/水源/配置/MCP/确认等5文件32项通过。interface的独立headless合成样式宿主复现320px目录右边界330.23px（溢出10.23px）与280px溢出50.23px；仅<=360px紧凑两行品牌/边距/间距，保留双36px按钮、页码和全部目录。旧结构3 passed/1 failed，修后4 passed；280至1430共9宽合成几何零溢出。通知与辅助侧栏既有2文件24项通过，未确认新增缺陷，不改它们。合成极窄几何不冒充原生Chrome（最小实际窗口约500px）、手机或触控。

冻结源码指纹75551876bba95e329a0fd448354229faa8bb0278612d63efbda0dba1d6c1a05a前后相同。前端全量151文件/1109项、Node导出及素材54项、lint447文件、TypeScript、独立空envDir生产构建、Storybook类型、秘密模式、文档与diff检查全部通过。总新增11项行为/边界回归（6前端、5Node），并非11个独立缺陷。Python未修改，未重跑后端，不借上轮后端结果作为本轮验证。

最终本机可见隔离Chrome、viewport:null，直接打开Downloads续版文件，逐页完成13个默认模块共219动作，60入口分别等待真实正文就绪；没有逐项运行全部758配置步骤。初始首屏/窗口等比居中、实际原生尺寸、鼠标/可聚焦顶部按钮键盘翻页、连续翻页、页尾返回、目录Escape/外点击与焦点归还、真实鼠标接管取消且旧步骤不再增长、水源节选检索/分页/返回、云盘真实鼠标复制和分享回读均通过，截图另行复查。HTTP13首屏单独记账，不能替代直接file。生产自定义视频控件先真实移入唤醒，再鼠标暂停和对实际按钮Space播放/暂停；0/10/20秒字幕实际点击定位，3/13/23秒画面仅作解码取样诊断，不用媒体方法兜底冒称手动通过。具体几何/视频/手动回执见本轮browser.json。

13模块/60入口/758配置步骤、白色简洁两行中文、1280×792生产App等比嵌入、渐显/连续鼠标/短点击反馈及既有增量流程保持；没有新建同用途框架或恢复外层多余按钮。PDF自动搜索只在第一次/第三次文档展示，媒体阅读后返回课堂仿真；AI作品与写操作明确仿真，水源仍为2026-12-11T03:09:29.390Z采集的2主题4精选帖子，264946总83楼不代表全量已嵌入。6原文件888514字节及12月9日本机课程/作业/资料/公告节选继续使用，未改真实配置、登录、已安装软件或2.1.4版本，无真实社区/云盘/邮件/日程写入，无push/fetch/部署/CI任务。

源码提交2408c23e46a743454cce7a492e535ffcc4b0d079；维护提交以本节所在HEAD及final-commits.json回读为准。唯一最终文件/Users/bytedance/Downloads/SJTU-交互功能体验-20261211-续版.html，21080131字节，SHA256 81e80481edfdf94b8c76efd9c67702e8dc139209a7722f48d542e4cd6614eb2c；旧HTML保留。工作区交付副本按相同SHA核验。本轮证据/private/tmp/sjtu-continuation-20261211/，子Agent证据/private/tmp/sjtu-interaction-20261211-round2/和/private/tmp/sjtu-interface-20261211/。正常安装软件、新源码WebKit、Windows实机、触控及用户本人最终窗口确认仍待验，不用本轮file/HTTP/合成测试替代。

## 2026-12-14 窗口对齐、七步引导与本机 Canvas 登录验收

接续 `601a8ae0b8368b7be0764ea0c7ea1c2fb6d34cfd`，沿用原 origin 和 `aime/1796044800-sso-210`，保留工作区与协作修改。源码提交为 `fa36026`、`74faff2`、`6950278`；`db6f548` 仅更新 Wiki 测试夹具及跨日回归，安装版运行时代码对应 `6950278`。版本仍为 2.1.4，只在本机提交和安装。

本轮处理了背景和内容层次、按钮 variant、32–36px 控件、表单与按钮左边界、窄窗页尾、可见键盘焦点、七步顺序、内置网页登录返回、取消与迟到回调、共享服务初始化竞态、演示优先级和播放采样等具体问题。学校 AI 位于第4步，语音位于第5步；七步为工作区、Canvas、课程资料、学校 AI、语音、AI试用、自由探索。配置、返回、稍后与恢复保留步骤和草稿，AI试用只预填输入。

Canvas使用本机登录进入课程首页，先复用当前WKWebView会话，再通过官方 GET `/login/session_token` 转换原生端已保存Token，并由同源只读 `/api/v1/users/self/profile` 验证。清理跳转query/fragment后才返回signed_in。账户设置保留 `/profile/settings` 的额外认证，未绕过 `require_password_session`。票据不进入renderer、日志或配置。真机成功验证为会话复用；Token兜底有行为回归和既有只读valid证明，未清登录态强行测试。此兼容方案不代表管理员登记的正式多用户OAuth。

最终前端157文件/1260项、Node57项通过；lint、TypeScript、生产构建、Storybook类型通过。Canvas/桥接定向104项/67子测试通过。Wiki五文件131项/56子测试通过。最终完整后端：3148项和999子测试通过、1跳过、2警告，退出码0；警告来自多线程fork弃用及归档校验用例的重复许可证条目，对应测试均通过。旧失败日志保留；日历首次全量超时定位到播放中的重复样式读取，保留完整审计接口，内部只采样所需文字和对话框并先筛选候选；新增5项回归，原步骤和15秒阈值未改，独立流程约0.92秒通过，观察样式读取641→1、点击1289→6。系统路径模拟仅在隔离运行器适配，未放宽生产路径策略；Wiki夹具改为本地日期并补审校版本，增加UTC跨日回归，未放宽模型预算和人工修改保护。

正常软件：已编译、签名和严格验签，结构、FFmpeg、Office及ZIP回读等9项通过，安装至 `/Applications/SJTU Learning Assistant.app`。本机Canvas真实点击登录signed_in/reused、内置显示、同源probe成功且无query。Canvas、学校AI、语音的进入/返回；七步逐页、AI试用返回恢复、第7步键盘完成、重开、稍后、Esc恢复全部通过。实际1280×820及960×673窗口已检查，配置JSON/锁文件结束哈希：11份均与基线一致；仅输出哈希，不输出配置内容。

直接文件：本机隔离可见Chrome、实际窗口、viewport:null，HTML SHA固定后检查。13个默认模块、214个动作、真实可聚焦按钮PageDown，以及生产App手动七步、Canvas/学校AI/语音配置返回和最终进入探索全部通过，页面JavaScript错误0。HTTP本轮未另计入；直接文件、正常软件与合成测试分别记录。750配置步骤未逐项全部执行。

HTML：`/Users/bytedance/Downloads/SJTU-交互功能体验-20261214.html`，21170717字节，SHA256 `807be9ab50f74548966d2be5a8487f9c2178818b6c1007ba480463cb1fa39ce4`；13模块、60入口、750配置步骤，学校AI/语音连接优先。保留6件原文件888514字节与课程8/作业8/资料12/公告4。水源仍为2主题4精选帖，采集时间2026-12-11T03:09:29.390Z；主题264946共83楼不代表已取得全量。课堂视频和AI输出明确仿真。

清理：18个已重新核验身份、inode/mtime和文件量的App/ZIP暂存副本已清理，逻辑普通文件量2167869354字节；执行前后可用磁盘增加2144579584字节，后者为观察量，不视作独占释放量。保留当前安装App、学习文件、配置、脚本和验收证据；此前263个历史备份及约28.9GB属于上一轮，不重复计入本轮。本机执行期间采用限时caffeinate防休眠和息屏，完成后解除，未改永久节能设置。

证据：`/private/tmp/sjtu-ui-native-20261214/release-next/`（安装/四组真机回执与截图），`/private/tmp/sjtu-ui-gallery-home-20261214/direct-file/`（最新版直接文件），`/private/tmp/sjtu-ui-home-final-20261214/`（前端与最终后端）。交付包含当前差异源码、四维护文档、source.patch、HTML和精简验收。

边界：Windows实机、触控、用户本人最终窗口确认仍待；学校申请需本人提交和审批。Wiki实际覆盖仍为217/345、128待处理，本轮UI和测试修正不等于全量Wiki建成。未推送、部署、递增版本、提交学校申请、生成新持久Token或自动发送付费AI请求。


## 2026-12-14 咖啡问卷任务优先接续

接续起点 443a82205be9397b24ee128756ac3b99d63f9224，固定本机仓库和 aime/1796044800-sso-210 分支；保留上一轮校园意图及附件恢复测试两处未提交修改。版本仍为2.1.4，不推送、不部署。用户最新目标为先把问卷任务跑通。

源码：短追问继承同任务的Word来源与咖啡主题，阻止跨无关目标继承，提示沿用已创建编号；保存计划记录平台总行数，回读与revision包含row_count，布局不一致不可发布；题目和选项在模型边界归一为纯文本，已有ID与条件引用保留。标题、说明或选项含【本轮卡费】/【本轮杯价】时，返回publish_blockers并阻止release。publish_ready只覆盖基础布局和占位符检查，不代表原稿高级规则完整实现。

真实问卷162695：同一Word原件展开71个控件已保存，saved=true、verified=true、layout_valid=true，全部题目ID保持；四套固定方案说明补回各自Q14，重复矩阵填空下划线与误附章节说明已清理。最新revision a70b78a6e03bdfacbc96aa46（再次修改前重新读取）。安装App的原生网页会话核对B01题干/是否、校区选项及Q14D标题为纯文本；公开、未发布、0答卷。发布操作在本机被三轮价格占位符门禁拦截，服务器问卷revision和答卷数未变。静态正文读取排除input/textarea，不能把正文缺题干记作界面空白；曾试作题目富文本，已完整撤回并在最终安装版重新保存纯文本。刷新曾回登录页，打开官方列表后原会话恢复；未读取或填写凭据。

验证分账：最终定向185项、2子测试通过；最终完整后端3178 passed、999 subtests passed、1 skipped、2既有warnings，无失败（收集3179）。本轮新增13个回归用例。最终PyInstaller重新构建、源码指纹不变、签名及严格验签、bundle/FFmpeg/Office/ZIP检查通过；已替换/Applications/SJTU Learning Assistant.app，既有资料线保留。生产前端沿用上轮已验278文件，未因后端改动重跑前端全量。真实服务器保存、编辑输入框与发布拦截不是新的模型端到端任务：本轮付费模型请求0、答卷提交0。数据/配置保护以preservation-final.json为准：任务总数仍295，数据库quick_check=ok；与上一轮基线比较，16/17文件哈希一致，唯一差异为加密凭据缓存。未读取凭据明文，不把会话恢复后缓存变化称为17份配置完全不变。

尚未整体跑通：Q11—Q13三轮仍含占位符，不能发放。原稿要求从九组合抽取三个不同组合并绑定每轮A/B及六个价格字段；Q01瑞幸数字<4决定B组与定向选项；Q08/Q09非递减，Q16不超过同方案Q15，不采用自动0、均价不适用自动空。现平台编辑器与填写器只提供选择题条件，未找到这些数字/随机/赋值能力。B组、均价及联动现在只是选填或文字说明，不能视为实现；71控件不等于原表71数据列完整实现。保持未发布，不得擅自固定三轮价格或改变原研究设计。下一步需用户确定保留设计换实现平台，或接受交大平台简化方案；Windows、触控和真实模型新任务仍未验。

证据：/private/tmp/sjtu-questionnaire-162695-20261214/，最终构建位于final-build/；重点questionnaire-final-verification.json、survey-final.json、editor-final.json、publish-blocked-final.json、regressions-final.log、final-build/backend-full.json、final-build/mainline-installation.json。旧阶段日志保留，不能作为最终源码验收。代码交付为独立sjtu-questionnaire-delivery，不覆盖旧后台任务接续包。

## 2026-12-14 15题无跳转咖啡问卷完成

接续本机 `fd4f140e38ffcaf35883dce3a017531b54e9ff2b`，沿用 `aime/1796044800-sso-210`、原 origin 与2.1.4版本。用户提供的新依据为飞书文档 `MCxodtl6Voy6Q2xyVuGmGnkxyRf` revision 50《上海高校咖啡消费与校园学期卡调研问卷（15题·无跳转版）》。该稿明确取消三轮随机价格、条件隐藏和自动跳题，取代上一轮71控件草稿；旧稿仍有价格占位符的阻塞不再适用于新稿。修改前重新回读162695，未发布、0答卷，旧稿完整备份后沿用同编号。

新增原生复合题型：numeric_fields映射平台表格8，固定单行、2—20个数字字段；matrix_single_choice映射矩阵单选10，每行从choices单选，无默认选择。字段只接受非负整数、非负金额、整百金额、0—120整数四种固定format，不开放任意regex或脚本。摘要回读字段、矩阵行列，重复字段或未知配置拒绝整体重写；保留既有dataIndex和行列value，已有答卷结构保护不变；占位符门禁扩展到数字字段和矩阵行。

真实162695：保存、独立回读、发布均由新安装App的原生问卷通道完成，saved/verified/published=true，公开、布局有效、15题32个回答字段。题1/2/3/6/7为单行数字表格，题4/5为矩阵单选，题8/10/12/14单选，题9/11/13/15数字；第6题8金额同题，第10题“不适用”留在同页，所有显示条件为空，杯数不设48/2/1上限。制作者说明不进入受访者正文。填写：https://wj.sjtu.edu.cn/q/gELS2zsN；编辑：https://wj.sjtu.edu.cn/questionnaire/edit/162695。最终revision与答卷数以仓库外survey-final.json为准，再次修改先read；已发布问卷仍保留原结构保护。

实际填写页分别在安装App和本机Chrome读取。Chrome逐项确认15个题名、20个数字输入、49个单选按钮、两组矩阵及8金额；5个表格添加行按钮均禁用。实际填写2500、120及总杯数100，选择B不适用后第11题仍显示。未点击Submit、未提交测试答卷；数字规则有固定正则回归和平台原生提交校验代码依据，未将现场提交校验称为已验收。验收脚本首版题名行首正则返回空，随后按准确题名逐项确认；Reset会先弹确认框，明确点击OK后20输入全空、49单选未选。阶段证据保留，不计作产品缺陷。

验证：新增25项用例，旧实现14失败/11通过；修后定向57通过。完整后端3203 passed、999 subtests passed、1 skipped、2既有warnings，无失败，约254.307秒。新PyInstaller、源码指纹不变、严格签名与验签、bundle/FFmpeg/Office/ZIP检查通过，安装至/Applications/SJTU Learning Assistant.app；278前端文件沿用已验构建，未冒称重跑前端全量。初次启动脚本误同步等待防休眠，构建未开始便取消；最终以caffeinate包裹真实构建通过，限时辅助进程已结束。

资料线2.1保留：本轮安装前后12份JSON/锁文件哈希一致，任务295、消息326、消息附件7，数据库quick_check=ok。本轮新模型请求0、答卷提交0；不把本轮12份检查与上一轮16/17份缓存比较混记，不修改原任务历史冒称模型端到端已完成。仅本机提交和安装，无push或代码云部署。

分析边界：非采用者0只占位，B不适用整组排除；采用者优惠杯数按总杯数与权益上限较小值估算，是假设充分使用，非实测核销，原利润需重算。C的120天总杯数不能确定前30天实际用券次数，估算仅作上限；第3题无消费的均价0分析转不适用。本版不采集方案后竞品杯数与期满消费，不能直接估计竞品转入杯数。

证据：/private/tmp/sjtu-questionnaire-15-20261214/，含source-document/source-reference/design、survey-before/save/after-save/publish/final、native-fill-final、browser系列、compound-red/green、backend-full、verification、mainline-installation及preservation-final。上一轮证据和交付包均保留。后续可继续其他项目迭代；真实模型新任务、Windows和触控仍未验。
