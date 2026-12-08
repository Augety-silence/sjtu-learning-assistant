# 开发指南

当前水源社区新增接入按P0 AI查询读取/引用总结、P1应用内阅读交付，具体责任、真实授权证据与精确SHA验证见[最新交接](../../PROJECT_HANDOFF.md)及[接入回归记录](ablation-regressions.md)。沿用固定本机主仓库和原工作分支；版本2.1.4；按用户后续要求已更新正常应用并复用既有登录，无正式发行。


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
