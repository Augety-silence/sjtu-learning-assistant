# 开发指南

最新源码00950c4与唯一HTML保持不变。用户要求由主Agent逐项慢速操作验收；2026-12-10已实际取得local本机浏览器并校验HTML，但直接file访问仍被url_not_allowed拒绝，可读标签页仅about:blank。页面内手动执行0步、通过0流程，59入口/712配置步骤均未开始；不得用既有1,062项合成回归代替本次手动验收。具体阻塞和可继续方式见文末最新节。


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
