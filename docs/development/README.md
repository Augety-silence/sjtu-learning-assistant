# 开发指南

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

## 2026-12-14 长输入与回复恢复

完成4000码点输入边界、超限全文保留、发送错误优先显示、长/深Markdown原文与局部错误边界；异常完成保留stream及原task，列表刷新失败不恢复成待发送请求，避免重复执行。历史仅有用户消息时显示可操作的执行记录入口，正常新问题继续发送。源码01217df、41e7285已本地提交，2.1.4安装版已更新。

最终前端160文件/1291项、lint、TypeScript、Storybook类型及生产构建通过；正常安装版真实键鼠验收缺回复入口、4001禁用/4000恢复。278前端文件与构建一致，11配置SHA保持。未发送真实AI/问卷请求，未推送/云端部署。原始峰值内存根因未证实；后端与旧HTML/HTTP结果不重复计数。下一步需在获授权真实新请求中采集原task事件与上游完成字段，核对原始缺回复原因；Windows/触控仍待。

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


使用 Python 3.12、Node 22.22.0 与 npm 10.9.4。主程序为 Python/pywebview，前端为 React 19、TypeScript 和 Vite。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm --prefix dashboard-web ci --no-audit --no-fund
python -m pytest -q tests
npm --prefix dashboard-web run test
npm --prefix dashboard-web run lint
npm --prefix dashboard-web run build
python scripts/check_docs.py
python scripts/check_licenses.py
node scripts/check_licenses.mjs
node --test scripts/check_licenses.test.mjs
node scripts/build_mcp_config_fixture.mjs
python scripts/scan_secrets.py
git diff --check
```

Windows 另安装 `requirements-windows.txt`，虚拟环境解释器位于 `.venv/Scripts/python.exe`。前端依赖固定在官方 npm registry；不批量替换锁文件中的依赖版本。

模块定位见[架构索引](architecture.md)，正式发行见[发行检查](releasing.md)，参与约定见[贡献指南](../../CONTRIBUTING.md)。视觉和页面功能规范见 [DESIGN](DESIGN.md) 与 [PRODUCT](PRODUCT.md)。

当前开发接续见 [PROJECT_HANDOFF](../../PROJECT_HANDOFF.md)。旧实验、日期日志和过时的开发授权在[历史档案](../archive/README.md)；它们不覆盖当前用户要求。

当前已确认的审查缺陷、回归测试入口与验收边界见[消融审查修复记录](ablation-regressions.md)。

macOS 隔离 HOME 使用真实路径 /private/tmp，/tmp 符号链接会触发归档安全校验。本批源码提交 3489aa38f34ec5bd5f08ffb25afae34d4db19e06，回归、Agent 责任和定时只读审计安排见 ablation-regressions.md 与根目录 PROJECT_HANDOFF.md。本工作分支 push 不自动触发 CI，须按完整 SHA 记录实际状态。


本机追加迭代已修复21项已有实现缺陷，22条处置/Agent责任/实装与同步接续见上述修复记录和PROJECT_HANDOFF。统一结果：后端 2798 passed、931 subtests passed、1 skipped；前端 105个文件、762项通过；lint、TypeScript和生产构建通过。源码保持2.1.4，按精确提交区分本次构建，正式发行独立处理。


本机追加迭代已从源码提交 5b001f54f9a5669e5bc520ab04f9d8d555028eaa 构建并实装至 /Applications/SJTU Learning Assistant.app；原生界面/桥接、冻结MCP/Office/FFmpeg及ZIP回读通过，旧包备份且既有配置保留。源码版本仍2.1.4，安装回执及同步/CI接续见PROJECT_HANDOFF。


最新续审从efd06c4开始，三个子Agent及主Agent完成13类既有缺陷修复、25后端和8前端新增回归；责任/实际覆盖/验证/云端与GitHub身份见ablation-regressions.md最新闭环段。后端全量2823 passed、931 subtests passed、1 skipped；前端105文件/770项、lint、TypeScript和生产构建通过；许可证、秘密模式和文档检查通过，源码ebd770bc7adace742168d2fdcb435d02ebf19635已同步，新CI47857465388七项全部成功；平台跳过数/冻结包验证和最终维护提交见交接。本轮仅源码交付，安装和正式发行独立，源码仍2.1.4。


2026-12-08三Agent继续分批审计与现有产品展示：后端19新增行为测试/5子测试，2842 passed/936子测试/1 skipped；前端新增9项，107文件779项通过。Storybook已有组件和生产App直接用于公开交互展示，README含真实截图；类型/lint/生产及Storybook构建通过。宿主释放补修、来源证据与精确SHA CI/Pages关系见ablation-regressions.md、PROJECT_HANDOFF.md及dashboard-web/src/ui/README.md。

2026-12-08第四轮资源补修：异常备份句柄所有权及后台退出AI计时已修，新增5后端/1前端行为回归；本机2847项/936子测试与前端107文件780项通过，双构建/类型/lint通过。Windows native crash尚未归因，CI以交接中的精确SHA与实际回执为准。

关闭异常回归补齐后最终本机后端2848项/936子测试/1跳过；生产源码5efb72b不变，完整新增6后端/1前端用例。最新提交/Pages/CI的实际对应关系见PROJECT_HANDOFF。

本轮最终源码/完整回归4ed94cd，CI47875419278七项全部success；本机2848后端/936子测试、780前端，两端受控原生桥接及包内MCP/UTF-8验证通过。README含真实截图与直接产品展示入口，完整SHA/平台跳过/容量重跑/真实业务边界见PROJECT_HANDOFF最终验收段。

水源针对回归：pytest tests/test_shuiyuan.py tests/test_shuiyuan_ai_tools.py tests/test_shuiyuan_agent_loop.py；Node执行node --test tests/shuiyuan_transport.cjs。macOS受控原生复核用已有Python依赖执行sjtu_learning_assistant/shuiyuan_native_self_test.py中的run，隔离合成会话不等于真实水源授权。前端运行ShuiyuanPanel/AIBrowserPanel/CampusWebView及校园生命周期回归，再完成全量、lint和生产/Storybook类型构建门禁。

水源已同步源码3113f6bc56a48c04cb4fad63b467d0d4010d5669，[新CI47976509601](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47976509601)最终completed/success，七项全部成功；CI前端108文件/793项、macOS后端2899项/936子测试通过。最终维护提交仅现有四份维护文档，源码和本次CI仍对应3113f6b；维护HEAD按本机与GitHub回读定位。本机两轮前端full失败保留，独立84项通过及CI全量通过是分别取得的证据。真实应用WebKit生产RPC仍返回needs_login/authorized=false，需官方jAccount认证后独立验收；本机Chrome成功读取不替代它。

原句本机验收：新源码250fccdf4a3a3be8d0c44027d9917c44699e36a4修复无检索动词的水源来源识别，17意图及2集成回归、关联85与全量2918后端/936子测试通过。实际原生生产UI+deepseek-chat原句任务只用水源状态/官方打开；WebKit官方jAccount已嵌入但仍needs_login，正文/P1分页须独立授权后验收。当前已装2.1.4包内没有新工具，不自动替换。新CI48007048072对应250fccd，最后维护回执及仓库外实验生命周期见PROJECT_HANDOFF。


正常软件验收最新源码33cbcf7ae81ee02d41c7be9b1a5a24505226de58：水源scope在原六轮预算内保留最后一轮总结，防止仅返回续读过程句；ShuiyuanPanel删除回复时间误标。新增11后端/1前端行为回归，本机完整2929 passed/936子测试/1 skipped、前端108文件/794项、lint370/TypeScript/生产构建通过。隔离runner首轮HOME失败与修正完整复跑分别记录，未为此修改生产或测试源码。

已在 /Applications/SJTU Learning Assistant.app 正常软件验收，保留配置/登录、版本2.1.4，实装33cbcf7。真实deepseek-chat原句已authorized=true并搜索/读取60条回复，862字总结保留主题链接/标题/作者/时间/未读范围；右侧社区主题详情可见，独立实例登录结论已由正常应用证据接替。新CI48019019068对应精确源码，最终Git/CI和P1回执见[当前交接](../../PROJECT_HANDOFF.md)，不借旧CI证明新源码。

最新正常窗口P1回读：列表来源入口从20增至26，全部可用，“读取更多话题”仍可用；AX只验证界面计数，ID去重依据分别记录。正常窗口保留在列表，未再发起模型任务。

## 水源独立重构与统一辅助侧栏（2026-12-08）

首批重构源码5ed8700f67968c6e19ca6a4f7843b70ea37dcb75（现由2795f4b生产源码接续）：AI浏览器与执行轨迹共用一个辅助侧栏，顶部切换并提供社区阅读；共享WebKit/认证/只读工具不变，提取有界读取Hook、集中分页/来源校验，恢复时重新验证授权。社区排版统一按钮、中文日期、列表/正文层级与来源入口；本轮未引入Dela源码或依赖，有限来源对照及唯一文件责任见[交接](../../PROJECT_HANDOFF.md)。

本机最终Python2939项/936子测试/1跳过，前端110文件/817项、Biome374文件、TypeScript与生产构建通过。正常App从精确源码构建更新，配置登录保留、无强杀/独立实例，版本仍2.1.4。新CI run48030053210对应5ed8700；真实正常窗口、视觉与CI最终回执以交接当前节为准，旧run48019019068七项成功仅对应33cbcf7。[行为回归](ablation-regressions.md)分别记录模拟/构建/实机结果。

## 用户截图反馈修复（2026-12-08）

当前源码2795f4b749f44102ad7f7346044ef0e273c432e8：共享复合搜索/地址框的内层边框、圆角及聚焦填色已修，普通表单/单字段保留；社区来源使用既有campus_web_navigate，11个来源/外部打开/分享视觉位统一14px箭头。正常应用从精确提交更新，PID8821/版本2.1.4；登录/配置保留，实际验收及来源/CI边界见[交接](../../PROJECT_HANDOFF.md)。

本机2943 Python/936子测试/1跳过、前端110文件818项、lint/类型/生产构建通过。新增Mac无窗口WebKit行为回归：从固定仓库dashboard-web目录执行现有PyObjC解释器的 scripts/check-input-cascade.py --built，读取同仓库dist/index样式，检查8类复合/独立输入和箭头；焦点采用等特异性selector模拟，不能代替正常App原生焦点。该命令已加入现有macos-app CI，run48036036793对应2795f4b；旧5ed run48030053210七项成功不借用于新代码。


正常App2795f4b/PID8821实机已完成connected/authorized=true、Broker两页去重、列表/主题切换状态保留、原文实际loaded无参数弹窗及499px/319px真实原生搜索焦点；五图独立视觉复核ship。该实际焦点证据与无窗口CSS模拟分开记录，前轮付费AI结果仍仅归33cbcf7。

旧2795f4b/run48036036793 Windows PDF测试因元数据跨秒失败已保留；仅tests/test_video_slide_cache.py局部固定PDF测试时钟，受控旧测试先失败、修后专项及关联通过。测试修复b42f7b3b93835e61f9448c538a184eab6038e1d4生产无变化，正常App仍精确2795f4b；最终CI48039235293/七job/维护同步身份见[当前交接](../../PROJECT_HANDOFF.md)。DESIGN现有组件小节已同步单侧栏、单层输入及14px箭头，旧历史漂移未扩改。


最新接续以本机为准：用户要求暂停云端，CI监控已停止，后续不fetch/push，最终五维护文档仅本地提交。正常App仍PID8821/2.1.4，重新哈希确认主程序/index/transport及76 assets与2795f4b候选包一致，b42仅测试变化。暂停前CI5success、双端打包最终未知；本机完整测试/构建/真实授权与UI验收已完成，详见[本机基线交接](../../PROJECT_HANDOFF.md)。


## 本机下一轮消融（2026-12-08）

源码7acbc167867bcdffcaeb0172954ef70f3c65a17c仅本地提交，基于655bfff，三个worker与主Agent新增22项行为回归、修复水源取消/畸形数据、浏览器晚到、AI批次超时及异常客户端清理。既有动态目录执行守卫已验证有效，不计作修复；运行时AST/patch及Vitest transform移除防护能检出预期失败，未回退共享源码。详情见[当前交接](../../PROJECT_HANDOFF.md)和[消融回归](ablation-regressions.md)。

本轮完整pytest2956项/936子测试/1跳过；前端110文件827项、Biome374、TS/生产构建、Storybook类型、实际built CSS WebKit通过。仍从dashboard-web正确cwd执行scripts/check-input-cascade.py --built；无窗口focus模拟不能代替真实键盘焦点。环境使用本机既有Python及Node22.22.0/npm10.9.4、隔离HOME与合成传输，测试/回执留/private/tmp。

正常软件保持2795f4b的2.1.4/PID8821已验收安装基线，新源码尚未实装；用户暂停云端指示继续有效，本轮无CI/fetch/push。源代码与最终维护HEAD只在本机，版本2.1.4，未发行/移动标签或改变用户配置。

## 2026-12-09 全页面交互与动效本机验收

起点 `f388e4d94ac4abc0c645ca288c224b3002f4bb4f`；源码提交 `a5b41f358f1cabacd7ff6b9ec9f76ac74ece7331`。固定主仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。每个 Agent 实际五项 Git 核对，保留已有工作；共享索引、提交和文档由主 Agent 管理。维护 HEAD 为本节所在提交，完整身份由收尾 `git rev-parse HEAD` 回读定位。

在固定仓库用现有Node依赖构建单HTML：

```sh
node scripts/build_product_gallery.mjs /private/tmp/sjtu-ui-gallery-local
node --test scripts/build_product_gallery.test.mjs
npm --prefix dashboard-web test -- src/test/ProductGallery.test.ts src/test/GalleryViewportFixture.test.ts src/test/ScrollMotionGallery.test.ts src/test/ProductPreview.test.tsx --maxWorkers=1
```

开发入口为 `/tests/fixtures/product-gallery.html`；目录包含38个生产/状态/旧专项入口。导出器拒绝仓库及整个子树作为输出目录，使用空envDir保留真实配置与生产dist。所有资源内嵌，Blob文档和Worker仅读取合成资源；未知操作或外部读取明确失败。测试按真实结果判定，PDF必须绘制、视频必须播放，不以文字存在或容器存在代替成功。

最终冻结源码：前端 114 文件/868 项全部通过；lint 386 文件、TypeScript与生产构建、Storybook类型、exporter 6 项及diff检查通过。全量/静态检查源码指纹 `550c4085e087ef6ec08e7e19e88fe067a307afafd04115778e43b9812c93ac79`，日志位于 `/private/tmp/sjtu-ui-final-20261209/blob-final-summary.json`；构建使用隔离 HOME、空 envDir 与仓库外 outDir。111/854、112/862、112/863和113/865等中间结果分别保留，不归作最后新增代码结果。Python及其测试本批未改，未重跑后端；上一轮2956/936/1仅作为接续基线。

真实本机 Chrome：源码入口38/38和两种窄窗76/76对应离线Blob承载改造前，生产App/组件此后未变；最终Blob版单HTML另有38/38及390×600、768×500共76/76全部通过，严格对应06cfb6f产物。临时Vite停止后端口connect_ex=61，PDF、视频、AI对话与水源社区四条关键流程全部步骤再次通过，外部资源请求为0。主栏受控PointerEvent拖到左右、宽度340边界、取消恢复与cursor/userSelect清理均实际通过。 各页检查真实控件、输入回读、选中/展开/正文、错误和视口；PDF要求非白Canvas，视频要求实际加载并推进时间。媒体、社区与AI内容均为明确标注的自编合成数据，AI回复不调用真实模型。

唯一最终交互文件：`/Users/bytedance/Downloads/SJTU-页面交互与动效验收-20261209.html`，20454311字节，SHA256 `06cfb6fbdc260740ee59d3101870355c6bddde930bbee68e08194cef72fb590e`；与工作区交付文件逐字节一致。包含11完整产品页、3反馈状态及24旧专项入口；可逐页自动演示或直接点击、输入、暂停及重播。434内嵌资源逐字节审计，动态JS/CSS、视频、PDF字体/CMap与Worker资源均在HTML内。源码及170个内嵌文本资源秘密模式扫描通过，仓库8个非UTF-8文件和264个内嵌二进制资源未作文本秘密扫描。

正常安装应用仍为2.1.4、此前2795f4b生产基线，本轮没有实装新源码或更改登录配置；旧正常软件水源授权/付费模型验收不套用于本批。此轮属于macOS Chrome合成交互及受控DOM事件验收，不扩展到Windows、真实触屏、全部原生WebView或复杂Office实机。Office夹具展示自编笔记的实际差异，未声称复杂DOCX/PPTX全量渲染。遵循用户暂停云端要求，无fetch、push、GitHub/CI请求或部署；本批提交仅留本机，没有对应新CI。临时Vite已停止，浏览器会话已归还；收尾工作区以本机Git核对为准。后续实装和云端同步按用户新任务接续，版本与发行标签保持。


### 2026-12-09 HTML 显示纠错

源码 `f807b0d1c3084f59bce8356b604cb0106a2c868f` 修复交付宿主及旧独立组件页缺少样式标记、空白加载误判和可见错误反馈。旧06cfb6fb外层漏验已明确更正；最终49a58802单HTML在本机Chrome全新加载，38入口、76窄子视口、2窄宿主、3失败/恢复和停服务4流程全部通过。115文件/875项、lint387、TS/生产构建/Storybook通过；之后仅两exporter变化，前端指纹保持，最后exporter10/10通过。更新下载目录同名HTML，20,460,893字节，完整SHA与责任/证据见PROJECT_HANDOFF及ablation-regressions最新节。仍仅本地提交，暂停云端；版本2.1.4、正常App/真实登录保持，合成演示不代替真实校园授权验收。


### 2026-12-09 本地文件来源修复

源码 `4be61c6e2b5c113ae2212d593c4435517002a5e2` 修复用户实际49a58802文件的内部白屏：file主/嵌套页使用srcdoc继承来源，HTTP保留Blob；来源异常与加载/重试在预览区可见。新115文件/879项、lint387、TS/生产构建/Storybook和exporter11项通过，HTTP38入口/76窄视口回归通过；**真实file仍待用户刷新原文件确认**，不以HTTP或合成测试替代。截图中的下载文件已直接更新，最终SHA c5d4edd10383800d88a73048e414ee32b11ed320f4ac8282b77636fdadbe3b85。七个今日云端审计均已完成，无当前挂起；旧GitHub CI6成功/Mac取消，未重跑或推送。本批仅本机提交，正常App/版本/登录保持，责任及边界详见PROJECT_HANDOFF与ablation-regressions最新节。


## 本机真实节选交互HTML（2026-12-09）

源码 `980c12af357315ab2db69ff023d4ac7d146114b7`。沿用生产App与现有夹具；私有元数据JSON留仓库外，导出时可显式传入，仅允许课程/作业/文件/公告节选。无该参数的普通预览继续使用自编合成数据。

```sh
node scripts/build_product_gallery.mjs /private/tmp/sjtu-interaction-rich-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json
node --test scripts/build_product_gallery.test.mjs
npm --prefix dashboard-web test -- src/test/ProductGalleryInteractionRound.test.ts src/test/LocalExcerptPreview.test.tsx src/test/GalleryClickEffects.test.ts src/test/Toast.test.tsx src/test/ProductGalleryHost.test.tsx --maxWorkers=1
```

节选必须用已授权本机缓存的只读字段生成，不输出正文/账号/凭据，不将私有JSON/HTML/构建输出提交Git。字段契约见 `dashboard-web/src/ui/product/localExcerptPreview.ts`。节选作业使用隔离数值ID并禁止提交；缺正文/文件只展示已读取元数据。

完整前端118文件/905项、lint394、TypeScript/生产构建、Storybook类型、exporter12和秘密/文档/diff门禁通过。生产构建使用空envDir和仓库外outDir，保留真实配置/生产dist；Python未改未重跑。最终文件/源码指纹/失败基线见交接。

最终HTTP38入口/183步骤、76内嵌窄视口通过；停止服务后四流程41步骤通过。附件file首屏两次静态可见，但自动资源核验inconclusive，本机file自动入口url_not_allowed；用户窗口/全直接文件交互与新源码原生安装仍待验，不能以HTTP或静态图像代替。


## 连续鼠标与关键词导航（2026-12-09）

主实现6042436，最终源码 `f3cd2873fda81d3490ddd5c4e2ebc65430101709`。GalleryResults拆出结果展示；galleryPointerMotion使用WAAPI transform连续定位，可取消并释放监听/动画，visibilitychange在后台暂停；不逐帧更新React。GallerySearch模型用gallerySearchModel.ts避免macOS大小写同名文件冲突。目录过滤和上下项共享匹配模型；正文导航沿用生产ContentSearch/PreviewSearchToolbar，等待匹配或扫描时显示反馈并禁用旧导航。

```sh
npm --prefix dashboard-web test -- src/test/GalleryPointerMotion.test.ts src/test/GalleryPlaybackMotion.test.ts src/test/GallerySearch.test.tsx src/test/GallerySearchScenes.test.ts src/test/SearchNavigationRace.test.tsx --maxWorkers=1
node scripts/build_product_gallery.mjs /private/tmp/sjtu-motion-navigation-final-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json
node --test scripts/build_product_gallery.test.mjs
```

最终全量123文件/933项、lint403、TypeScript、空envDir/仓库外outDir生产构建、Storybook和exporter12通过，源码指纹 `9caa1fa841bd81ba87fe706f0a50b2cb31cf78d4749acc9f4f21e2c9cab27c3c`。完整本机回执见 `/private/tmp/sjtu-motion-navigation-final-20261209`。私有JSON和导出目录保持仓库外，不提交Git；正常dist/env/登录保持。

浏览器必须分开记录HTTP、停止服务重播、直接文件和正常软件。最终HTTP38/187、76窄视口、2窄宿主、目录原生键盘、生命周期/真实后台暂停通过，停服务后5流程50步通过；最终SHA `bf816935ad15411fbbcd7eec81677565a1801de0cf9e54d8f2706cde39029fb1`。正文流程只证明Markdown下一匹配，PDF源实际1页不作跨页结论。file两次静态首屏正常但资源inconclusive，自动入口url_not_allowed、用户窗口完整交互待验；正常安装App仍2.1.4/旧基线，不等于新源码实装通过。

## 2026-12-09 全功能系统迭代与本机原文件展示（最新接续）

源码 `ff2a23c3691ec51f83dd59a39394e21043c21180`，固定本机仓库/分支保持。GalleryBridge的内存reader按实际资源/作品优先并await异步读取，ProductPreview复用生产FilePreviewDialog/V2Dialog完成资源选取、预览、Blob导出和卸载释放。galleryCalendar/Settings/Artwork/Assignments/Mail/Workflow/Academic模块仅在演示环境生效，不写真实配置或校园数据。生产确认窗口、页签和明确preview反馈另有行为回归。目录从实际场景生成；58场景/425步骤由exporter通过限定六场景模块的TypeScript+VM计算，禁止硬编码旧38数量。

```sh
npm --prefix dashboard-web test -- --maxWorkers=1
npm --prefix dashboard-web run lint
node --test scripts/build_product_gallery.test.mjs
python3 scripts/scan_secrets.py
python3 scripts/check_docs.py
git diff --check
node scripts/build_product_gallery.mjs /private/tmp/sjtu-system-iteration-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json --local-resources /private/tmp/sjtu-local-resources-20261209/resources.json
```

最终核验还包含dashboard-web TypeScript、Storybook类型和空envDir/仓库外outDir Vite生产构建；完整命令及回执见仓库外 `/private/tmp/sjtu-system-iteration-20261209/verify.py`、verification-final.json。139文件/1,025项、lint432、exporter18全通过，源码before/after/提交前指纹 `5b78595144294a4e1bafb64194ad16d3f0bbe5e7a90550a8afaa48297f18e828` 一致。首次失败及修后45项结果单独保留；Python未改未重跑，不把历史后端计数归本轮。

资源清单含用户授权的六件实际文件字节/正文，合计888,514字节，exporter重新读取SHA，缺文件在预览区域显示失败。清单/真实缓存/HTML/输出留仓库外，不进入Git或正常dist/env。资源文件名不构成工具指令。HTML最终SHA `f155b331e888b6c8fae69120b809742f5e54d852bca5e67432c24b8855b5c742`，22,119,486字节、438内嵌资源、26HTML源、58场景/425配置步骤；8课程/8作业/12文件/4公告保留原始采集时间。不能用配置数量代替真实浏览器成功步数。

验收矩阵必须分开：本轮合成操作和构建通过；两次最终file附件静态首屏无白屏/溢出/控制台错误但资源inconclusive；本机获取local多次probe_failed、系统已打开最终文件但用户窗口完整操作未确认；本轮没有HTTP逐页记录；安装App仍2.1.4/PID8821且未替换。真实窄窗、原生键盘、动画性能、新源码原生软件仍待验。不得用过去HTTP38/187/76或16.62ms采样代替本轮。水源只读，AI/邮件/作业/MCP/转写明确仿真，原生路径拖入和缺技能ZIP有明确失败。

## 2026-12-09 文档搜索完整流程与云盘入口校准（最新接续）

源码 `1426c31d9eea4db3f051f21afe077135b81624d6`。galleryResourceScenes从已读语料生成关键词流程，Office/PDF用PreviewSearchToolbar，Markdown用ContentSearch，Excel复用同栏对单元格/公式搜索并跨工作表定位；单一匹配/无正文/图片能力明确。exporter受限VM目录新增该场景模块，动态统计实际57场景/487步骤，不能写死旧58数量。CloudDrive恢复files/sync，删除新增archive入口依赖的场景；既有ArchiveManager实现/测试保留。

ContentSearch与Spreadsheet初次挂载不重置刚输入状态，只有实际换文档才重置；完整资源快速操作先失败后修复。Excel导航验证实际目标单元格/工作表和scrollIntoView，公式/连续点击/清除/无结果/换文件/键盘均回归。Office链接策略未改变，不把搜索定位称作外链跳转；PDF目标页配置来自原文，完整真实用户视口待验。

```sh
npm --prefix dashboard-web test -- src/test/GalleryDocumentNavigation.test.tsx src/test/SpreadsheetPreview.test.tsx src/test/CloudDriveView.test.tsx src/test/GalleryProductClosures.test.tsx src/test/GalleryWorkflowScenes.test.ts src/test/ContentSearch.test.tsx src/test/SearchNavigationRace.test.tsx --maxWorkers=1
node scripts/build_product_gallery.mjs /private/tmp/sjtu-document-navigation-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json --local-resources /private/tmp/sjtu-local-resources-20261209/resources.json
```

完整140文件/1,037项、lint434、TS/空envDir仓库外生产构建/Storybook、exporter18及门禁通过；完整命令/日志见仓库外verify.py、verification-final.json。源码指纹 `97ac832d9ee77c4462286e34a04139a258b1efeabc9593abc4e00ac367f9e841` 前后一致。私有资源不进Git/生产dist/env，六件888,514字节逐件重读无错误。最终HTML22,056,873字节、SHA `8b0fd8b74460508554e7abf0a985bab084109fc47bdd50a2413369bbbf20aa81`，本机下载与附件一致。合成行为、HTTP、直接文件和正常软件分别记账：本轮HTTP未做，静态首屏两次inconclusive，local probe_failed、用户file搜索跨页/窄窗键盘动效待验；安装仍2.1.4，未实装。无推送/部署/版本/登录配置修改，水源只读，仿真标记保持。

## 2026-12-09 增量成果、正文搜索与AI统一网页侧栏（最新接续）

源码 **4b17e76385b244484a5512c6c189980a02b8e51d**，30个源码/测试文件仅本机提交，固定仓库/分支/origin保持。两名实际子Agent只读核查文档导航与AI侧栏；主Agent独占修改、整合、HTML、四文档及Git索引/提交，保留他人工作。

自动演示突出增量：添加/调整日程后保留，工作区选择后保留，媒体生成字幕讲义并回读；不自动点击删除或取消授权。新增生产日历连接流程，点击后一次加入8门本机课程名称，重复连接去重；日期、时段和地点明确演示编排，只保存在HTML内存。既有AI仿真对话/作品预览导出、作业提交回执、配置保存回读及邮件草稿等闭环继续保持，真实校园/邮件/社区与配置不写入。

九组旧文档流程补关键词、首处/下一个/上一个、空结果/清除/恢复和关闭重开；金融SUM定位D4。原六件资源沿用真实正文。移除自动点击粘滞矩形，保留连续鼠标与波纹。左侧网页站点与校园网页卡片统一进入AI侧栏；水源阅读、原文浏览器、返回社区共用顶部切换并保留关键词，窄窗关闭左导航和退场遮罩；12px滑入与渐显支持减少动态效果。云盘继续保持安装已有两个页签。

最终143文件/1,056项、lint438、TypeScript、空envDir/仓库外生产构建、Storybook类型、exporter18和秘密/文档/diff通过；源码指纹 `f2f5873e7eef824923639796962646bd5bde7895818161e8f78072c08ab99480` 前后及提交前一致。针对增量3项/系统7项及新增文档、网页、宿主回归通过。日志与失败留 `/private/tmp/sjtu-search-visible-20261209`，完整责任及复现过程见PROJECT_HANDOFF最新节。

唯一HTML **59场景/700配置步骤/440内嵌资源**，22,079,207字节，SHA `a7d436b0b79b97d2ec7fb530afdeeee7067d566e15d29f50fb96deab66ff6dd5`，本机下载与交付附件一致。六件本机原文件888,514字节，导出逐件重读无资源错误；8课程/8作业/12文件/4公告保留原采集时间，缺正文不伪造。原始私有资料/数据清单/HTML均在仓库外，不进入Git。

验收分层：以上是合成DOM与构建结果，不是700步用户浏览器全通过。本机HTTP尝试无GET且eval超时，未通过；local会话file导航被url_not_allowed拒绝，系统打开返回0仍未获得文件窗口完整确认。直接file、真实窄窗/键盘/动效性能和新源码原生软件待验；不引用旧HTTP/静态首屏作为本批通过。安装未替换，2.1.4未递增；不推送/部署/改真实配置登录，水源只读。


重新导出（数据清单仅在当前本机）：

```sh
npm --prefix dashboard-web test -- --maxWorkers=2
npm --prefix dashboard-web run lint
node --test scripts/build_product_gallery.test.mjs
python3 scripts/scan_secrets.py
python3 scripts/check_docs.py
git diff --check
node scripts/build_product_gallery.mjs /private/tmp/sjtu-search-visible-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json --local-resources /private/tmp/sjtu-local-resources-20261209/resources.json
```

完整TypeScript、Storybook类型与空envDir生产构建命令保留于同目录verify.py。GalleryFrameSource携带场景id，仅新增日程连接场景初始断开；默认既有场景仍连接。网页交接使用aiWebsiteNavigation的白名单、排队和一次消费；生产及预览均复用原统一侧栏。新增回归文件为GalleryCalendarIncrement、GalleryLegacyDocumentSearch、GalleryAIWebsiteNavigation，宿主矩形及旧Office环境回归随同维护。

## 2026-12-09 日程时间定位与同步/手动来源区分（最新接续）

源码 **00950c4afc2e8ed9e7b62d8cadb9d7fdc1c9f5f1**，11文件仅本机提交；主Agent独占修改/HTML/文档/索引，两个实际只读子Agent审计时间网格和来源，责任与失败记录见PROJECT_HANDOFF最新节。保留原日历两项回归并追加跨年，新增ScheduleVisibility独立文件。

截图首屏00–07点空白已先复现：凌晨/深夜改默认08点，当前周期优先实际安排前30分钟；异步首批连接定位一次，轮询与时针不夺走手动滚动，保存/编辑主动定位。完整年份日期范围、可见24小时时间轴/当前范围及定位按钮已补。日/周/月/全天用蓝色同步、绿色手动格子及数量区分，过去态留颜色；两个冲突事件窄窗仍并排。

生产source/native/revision保持，可选origin只用于展示，演示保存/编辑/回读来源不丢；缺后端来源时历史系统事件回退同步，页面内已知新建/迁移及Windows事项按手动处理，不新增真实来源配置。当前周锚定8门本机课程名称，时段仍演示编排，连接去重；再人为输入10:15–10:45学习日程并保存回读，所有成果留在HTML内存。

最终144文件/1,062项、lint439、TypeScript、生产构建、Storybook、exporter18及门禁通过，源码指纹 `116ef7c350a9afe0adbb2a90c26883ac6468bc22fecd8f8d43957ac22aa5d803` 一致。HTML59入口/712配置步骤/440资源，22,094,258字节、SHA `77ead827ad6e7616dfcd0a3503c7233e6d386c7b14ff90e525ab716606ff9773`，两端一致；6件本机原文件无资源错误。配置与DOM通过不等于用户窗口全部通过，真实file视口/颜色/窄窗/键盘/流畅性和新源码原生软件仍待验；HTTP本轮未重做，不引用旧失败为成功。2.1.4不递增，未推送/部署/替换安装或改真实配置登录。


```sh
npm --prefix dashboard-web test -- src/test/ScheduleVisibility.test.tsx src/test/ScheduleTimeline.test.tsx src/test/CalendarFollowup.test.tsx src/test/GalleryCalendarIncrement.test.tsx src/test/NativeCalendar.test.tsx src/test/GalleryProductClosures.test.tsx --maxWorkers=2
node scripts/build_product_gallery.mjs /private/tmp/sjtu-calendar-visibility-20261209/export --local-excerpts /private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json --local-resources /private/tmp/sjtu-local-resources-20261209/resources.json
```

ScheduleGrid的period/content/manual状态限制初始内容定位，不用每次events更新拉回；focusEvent独立响应显式保存结果，日月切换复用统一source属性。NativeCalendar保留原字段，origin不进入保存参数。完整检查命令和日志见仓库外verify.py，不将私有资源/HTML写入源码或正常dist/env。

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

## 2026-12-14 窗口对齐、七步引导与本机 Canvas 登录验收

本轮沿用现有项目与aime/1796044800-sso-210，当前安装版运行时6950278，测试夹具db6f548；完整修改与边界见../../PROJECT_HANDOFF.md和ablation-regressions.md。

验证通过：前端157文件1260项；后端3148项、999子测试、1跳过、2测试警告；Node导出/素材57项；lint、TypeScript、生产构建和Storybook类型。后端HOME/SJTU_APP_SUPPORT_DIR隔离，原断言与超时保持。日志位于/private/tmp/sjtu-ui-home-final-20261214/，最终后端为backend-full-release.log及.json，旧失败日志保留。

正常软件证据位于/private/tmp/sjtu-ui-native-20261214/release-next/，编译、签名、严格验签、FFmpeg/Office/归档校验通过，已安装/Applications/SJTU Learning Assistant.app。Canvas本机真实会话复用成功；学校AI、语音与七步、稍后恢复、键盘完成及窄窗通过。

直接file证据位于/private/tmp/sjtu-ui-gallery-home-20261214/direct-file/，13默认模块214动作、手动七步及连接返回通过；实际可见Chrome、viewport:null，非HTTP或正常软件替代。最新Downloads HTML为21170717字节，SHA256 807be9ab50f74548966d2be5a8487f9c2178818b6c1007ba480463cb1fa39ce4；13模块60入口750步骤，未逐项跑完750。

18个核验临时App/ZIP副本已清理；当前App和证据保留，11份配置/锁文件哈希一致。维护后运行check_docs.py、scan_secrets.py、双端许可证检查和git diff --check。版本2.1.4不递增，无push/部署。Windows、触控、本人最终窗口确认仍待；Wiki217/345、128待处理。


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
