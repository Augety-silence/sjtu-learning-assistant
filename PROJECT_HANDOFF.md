# 当前开发与发行交接

当前任务是继续修复与审计已有代码，为2.1.5准备，源码版本保持2.1.4。本轮完成本机源码修复、验证及GitHub同步，不自动替换已安装应用、签发正式Release或移动标签；历史计划及上一轮安装授权仅提供背景。

## 2026-12-08 当前接续

起点e39d685，本机与远端一致且干净。三个Agent实际并行，后端五批修复已落地12源码/测试文件，新增19用例和5子测试。后端全量2842 passed/936子测试/1 skipped，129.63秒；缺陷证据、唯一文件责任与边界见ablation-regressions.md最新段。产品展示正在复用现有Storybook与生产App完成交互和组件目录；没有换仓库、版本或安装包。后续提交、前端验证及新CI以实际回执更新。

## 2026-12-07 接续（历史记录）

最新源码及已同步GitHub提交：ebd770bc7adace742168d2fdcb435d02ebf19635。对应新CI为47857465388，最终completed/success，七项全部成功；北京时间2026-12-08 00:10:25最终回读。

起点 efd06c4e566b6a7317fb7fd67b7466da970ca728，本机、远端工作分支一致且工作区干净。唯一主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0、origin https://github.com/Augety-silence/sjtu-learning-assistant.git、分支 aime/1796044800-sso-210均保持。本轮授权仅修复/优化已有代码、验证、维护文档、提交同步；不自动安装、发行、移动标签，源码保持2.1.4。

实际启动credentials_audit、mcp_office_audit、frontend_audit三个子Agent。分别唯一修改portable_profile及测试；office_integrity/mcp_packages/mcp_config_assistant及测试；SchoolModelAPI及测试。主Agent负责三个校园源码、新校园响应测试、整合及维护文档/共享Git。全部子Agent已停止编辑，没有覆盖他人工作。

本轮13类修复、25后端+8前端新增行为回归，位置/触发/影响/复现/修法/覆盖详见docs/development/ablation-regressions.md最新闭环段。后端全量2823 passed、931 subtests passed、1 skipped；前端补修后全量105文件/770项，lint、TypeScript和生产构建通过；许可证、秘密模式、文档及diff检查通过。源码ebd770b已同步，本轮新CI七项全部成功；最新维护HEAD依收尾Git回读。旧CI 47674128255和47773002133已重新查到七项全部成功。

云端起点7源码的blob与本机一致；同步后按ebd770b完整SHA回读本批14源码/测试，blob逐个与本机git ls-tree相同；无鉴权整树API403限流不算成功。已读Aime定时任务页面：07点仍是模板而无报告，06点是已修历史批次；没有更改定时任务。没有声明全部1512个跟踪文件已逐行审查。

本批明确负责14个源码/测试文件和4个既有维护文档；源码/测试均已提交上传，源码与四份维护文档由主Agent完成最终提交及同步，最新维护HEAD以git rev-parse HEAD及远端回读为准；维护不改测试对应源码。不得把下方上一轮安装授权延伸成本轮安装动作。尚未证实的真实校园授权、Windows实机/默认编码、复杂Office全场景、升级安装和07点报告缺口保持原验收边界；下一批从本段新覆盖继续。


## 上一轮固定仓库与提交（历史记录）

- 唯一本机主仓库：/Users/bytedance/Projects/sjtu-sso-2.1.0，目录名保持不变。
- origin：https://github.com/Augety-silence/sjtu-learning-assistant.git
- 沿用分支：aime/1796044800-sso-210。
- 历史基线：a551636a916a5d2d8d216cb3649c9cb3c3e6c9d2；开始与收尾未发现并发新增提交。
- 最新源码提交：3489aa38f34ec5bd5f08ffb25afae34d4db19e06，五个源码文件和五个测试文件。随后维护提交不改变测试对应源码；最新维护提交以 git rev-parse HEAD 与远端分支回读核对。
- 本批代码已提交，收尾文档由主 Agent 单独提交并正常推送。仅主 Agent 操作共享索引、分支、提交和推送；禁止覆盖其他 Agent 变更。

## 本批结果与覆盖

credentials_audit 唯一负责凭据容量、快照和报告 UTF-8 及三个测试文件，深入 11 个模块约 2100 行；mcp_audit 唯一负责工具发现的权限/关闭状态与新增测试，覆盖六个模块记录区段；主 Agent 负责 AI 重复/晚到取消和测试并完成整合。子 Agent 均已结束编辑。具体范围、触发条件和复现证据在 docs/development/ablation-regressions.md。

新增 15 项回归，基线 11 项失败。修复后本机后端 2734 passed、931 subtests passed、1 skipped；前端 104 文件、758 用例通过。许可证和秘密模式检查通过，文档和 diff 在维护提交前复核。隔离 HOME 用 macOS 真实路径 /private/tmp，避免 /tmp 符号链接触发归档安全校验。测试不等同 Windows 实机、登录和安装更新验收。

## GitHub 与 CI

基线 CI 已全部成功，包括 Windows 测试和双端未签名构建： https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47674128255 。本工作分支 push 不自动触发 CI，本批未派发包含双端打包的工作流。新提交按完整 SHA 查询，没有新运行记为未运行，不能借用基线成功。

GitHub 同步已成功：本机、远端与 GitHub 提交 API 均回读 d250d651c83a5d6d0245f7bd972a9e5980c7e6bd，工作区干净。该提交仅增加维护文档，源码仍对应 3489aa38f34ec5bd5f08ffb25afae34d4db19e06 的测试。本次 CI 查询覆盖这两个完整 SHA，均无运行记录。随后同步状态文档提交仍不改源码，最新 HEAD 以 Git 回读核对。

正常 git push origin aime/1796044800-sso-210 同步，推送前核对远端，有并发提交正常合并保留双方工作。不强推、不 reset、不更换主仓库。

## 七个独立定时审计

用户调整为下载 GitHub 代码只读审计。每天北京时间 02:00–08:00 各一个独立启用任务，下载上述分支到隔离云端目录，记录完整 SHA，至少启动两个审计 Agent，读取接续资料、检查 CI 并输出中文飞书报告。不接入本机主仓库，不自动修改或推送代码、不配置其他任务。

| 时间 | 范围 | 任务 ID |
| --- | --- | --- |
| 02:00 | 凭据与版本兼容 | 2ec79d4c-9ac4-419a-af78-cd2e2a702e23 |
| 03:00 | MCP 连接与权限 | 4713d202-c27b-4cae-b50a-9a91ba2490e2 |
| 04:00 | 校园 API 与授权 | fb2d43d7-43ec-4186-85c6-c35216252002 |
| 05:00 | AI 恢复、取消与超时 | 965727c2-d1d9-48ec-aaac-44055ac9981e |
| 06:00 | Office 生成与预览 | 81fd099d-38f3-4957-9a20-95335b09926b |
| 07:00 | 数据与文件一致性 | b06d406a-de72-40f8-8836-2ce8f6051450 |
| 08:00 | 前端、跨平台与打包 | 22925e62-e686-4fe9-b530-5432c49c9497 |

管理页： https://aime.bytedance.net/chat/scheduled-tasks?spaceId=b158bbcb-2b08-446e-9ff2-55acdeccb436 。模板 ID 为 db3b6204-26f2-4f8b-b6eb-f9e4e3436c99。GPT-6.1 Sol Max 要求已写入参数，但页面没有独立模型项，未验证强制绑定。接续时不重复创建任务。

## 下一批与未确认项

MCP timeout 契约待核实，未列为缺陷。继续覆盖校园 API/回调、Office、数据库/缓存/文件一致性、前端原生交互与冻结包分支；先核对既有修复和实际 SHA，有新证据才修改。定时范围仅为只读审计，本机修复沿用原授权和固定目录。

保留复杂金融表、Windows 大音频、校园真实授权和安装更新的实机验收边界；2.0/2.1 版本线保留各自数据而不实时合并，见 docs/user-guide/version-migration.md。秘密模式扫描跳过八个非 UTF-8 文件，未证明全部二进制无秘密。

## 开始接续

1. 核对 git rev-parse --show-toplevel、git remote get-url origin、git branch --show-current、git rev-parse HEAD、git status --short 及远端，保留新增工作。
2. 阅读 AGENT.md、STUDENT_PRODUCT_ROADMAP.md、本交接、docs/development/README.md 和 docs/development/ablation-regressions.md。
3. 每个文件唯一修改负责人；子 Agent 不操作共享 Git 索引。实验使用隔离目录和合成数据。
4. 先针对测试，再按共享核心逻辑全量，维护现有文档，正常提交同步并核对 SHA 和 CI。

历史发行背景见 docs/releases/v2.1.4.md；发行起点 249b053d17f4e53dcdfb06f734723928ce08b231，原 13 项消融修复起点 c68cdf806106268326ef36811ae58cb473166529，均不代替当前源码 HEAD。旧交接保留在 docs/archive/development/PROJECT_HANDOFF-before-2.1.4.md。


## 上一轮追加修复与接续（历史记录）

21项本机修复、22条逐项处置和三个Agent责任见 docs/development/ablation-regressions.md 最新闭环段。起点及开始远端为 b09373077524de30484faae67643e5e220bce825，当前提交收尾后按本机和远端SHA回读记录。

后端 2798 passed、931 subtests passed、1 skipped；前端 105个文件、762项通过；lint、TypeScript和生产构建通过。三个Agent已停止编辑；主Agent完成整合后提交本批责任源码/测试/维护文档。安装回执与GitHub同步状态随后追加，不把正在执行记为完成。用户数据/密钥/登录保留。


### 本机实装完成与同步接续

源码完整提交 5b001f54f9a5669e5bc520ab04f9d8d555028eaa，统一后端2798项/931子测试/1跳过，前端105文件/762项通过；macOS构建再次执行隔离pytest及前端门禁。实际签名为ad-hoc，包/FFmpeg/Office/plist、冻结MCP发现调用/UTF-8/只读注解、真实WKWebView完整AppShell与桥接启动、ZIP解包树摘要均通过。

安装至 /Applications/SJTU Learning Assistant.app；旧应用正常退出1个，原包备份 /Applications/.SJTU Learning Assistant.app.backup-dd60338ce16b46d0ab4bd0a4785d3dd6；新应用启动确认、额外实例0，版本仍2.1.4。安装后实际树摘要与候选验证记录一致；ZIP SHA256 ce4c352f35e8ce5e0b782962db252d5f050c248e8ca47cdcf17d5d25a1bcf3a9。安装回执保留仓库外 /private/tmp/sjtu-iteration-20261207-install/mainline-installation.json，不纳入Git。已有版本配置保留，未替换用户配置。

安装前检查当前版本线与当前进程的AI请求/任务均0；旧根与当前版本线历史running记录保留，其中当前版本线记录最后更新11月21日，早于原应用12月6日启动且无新事件，不作真实在途任务。安装辅助阻止原安装器的SIGTERM/SIGKILL回退，本次仅正常退出。

GitHub推送与新SHA CI按后续实际回读记录。本批未签发正式Release、未移动标签；原生启动及受控测试不等同真实校园授权、Windows实机或所有Office复杂场景验收。


## 上一轮GitHub同步与CI最终接续（历史记录）

本机实装源码提交5b001f54f9a5669e5bc520ab04f9d8d555028eaa，实装维护提交f0dd088defaed92e026b890ad0f0b00d17616d51已正常推送，推送后本机与origin完整SHA一致，工作区当时干净。

本批CI：https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47773002133 。实际head_sha=f0dd088defaed92e026b890ad0f0b00d17616d51，源码与实装仍对应5b001f；后续本段维护不改变源码或测试对应关系。状态：最终 completed/success；七个任务全部通过：Python单元测试、Windows Python测试、前端、许可证、秘密扫描、macOS未签名构建和Windows安装包构建；未移动发行标签或签发正式Release。

当前维护段收尾后单独提交并同步；最新维护HEAD以git rev-parse HEAD和origin分支回读核对。本轮无额外源码待提交，21项修复/22条处置完整记录已落地。余下为04点异常代理原环境复核、14条真实平台/授权假设及07点未交付报告；不自动新增功能，不重建定时任务，不宣称所有场景实机验收。


本批首个提交20b1cfbab090618e379e76a9a46632613c21373b后，整合补修school_model_import请求挂起而poll已connected仍永久Busy，以及旧finally影响新pending；补修基线2 failed/10 passed，修后组件12项/关联38项、前端全量105文件/770项、lint/TypeScript/生产构建通过。后端未再修改，仍2823 passed/931子测试/1跳过。全部Agent再次停止编辑；后续补提交、同步、新CI回读由主Agent记录。


## 本轮最终同步与CI

最新源码提交ebd770bc7adace742168d2fdcb435d02ebf19635（首个修复20b1cfb及前端整合补修），本机、origin工作分支与GitHub提交API已一致回读，推送后工作区干净。后端2823 passed/931子测试/1跳过，前端105文件/770项、lint/TypeScript/生产构建通过；源文件与本机测试对应，无未提交源码。

新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47857465388 ，已确认head_sha=ebd770bc7adace742168d2fdcb435d02ebf19635，最终completed/success，七个job全部成功，回读更新时间2026-12-07T16:10:25Z（北京时间12-08 00:10:25）。Linux 2820 passed/4 skipped/931子测试，Windows 2791 passed/33 skipped/929子测试，macOS构建内隔离pytest 2823 passed/1 skipped/931子测试，前端105文件/770项。双端冻结包WKWebView/EdgeChromium桥接及MCP发现/调用/UTF-8/只读注解通过，无真实网页请求。维护文档由主Agent最终提交同步，所有Agent已停止编辑和监控。源码版本2.1.4，未替换应用或移动发行标签。


收尾检查：固定仓库及分支保持，推送前远端ebd770b与本机相同，无并发提交；云端最终14个源码/测试blob与本机一致。最新维护提交仅修改现有文档，源码/测试与CI完整SHA ebd770bc7adace742168d2fdcb435d02ebf19635相同。正常push后核对本机、origin及GitHub API，未提交变更以最终git status为准。下一批先核对最新HEAD、此处覆盖和已有回归；未证实的真实校园授权、用户Windows实机、复杂Office/升级安装以及07点缺报告继续保留，不当已确认缺陷。


## 2026-12-08 展示与整合接续

后端ed2b4729db121fa1e2977da7fbde297371d29324已正常推送，本机与origin一致。showcase已停止编辑，完成12前端文件和8新增回归；全量107文件778项、Storybook类型、lint和双构建通过。主Agent接续README实截图片、Storybook的Pages发布、新CI最终状态和云端blob核对。此段只记录已回读结果。固定主仓库/分支保持，无安装、递增版本或Release。

## 2026-12-08 第四轮资源生命周期补修

接续时固定主仓库、origin与aime/1796044800-sso-210保持，本机/远端一致（本轮起点详见Git核对记录）。三个实际子Agent继续分责：data_audit唯一修改backup_service及新回归；showcase唯一修改AIExecutionCard及专属/展示测试；runtime_audit只读核对Windows CI与依赖。共享Git与维护文档由主Agent负责，未覆盖协作工作。

确认并补修：受控备份文件在fstat验证或fdopen初始化失败时漏描述符，现仅成功构造后交接所有权，初始化失败释放，流关闭失败仍清理目录fd；后台标签页动画暂停时退出中的AI执行节点持续计时，现按useIsPresent停止计时。分别新增5个后端和1个前端行为用例，基线均复现失败。

最新本机后端2847 passed/936 subtests passed/1 skipped（117.26秒），前端107文件/780用例通过（24.19秒），lint、Storybook类型、生产与Storybook构建、文档链接/版本及diff检查通过。构建保留既有大chunk提示；后端有fork及合成ZIP重复条目警告。没有读取真实密钥或改变用户资料、安装包、登录会话和版本2.1.4。组件截图搜索恢复为空、预览模式正常。

CI待收尾：ed31b319的run 47870144270，Windows pytest在2000文件备份场景120秒诊断后native access violation；Python/前端/许可证/秘密扫描已成功，macOS当时queued，Windows构建skipped。前一源码d050f2f的run 47868545135 Windows pytest成功，该场景约76.257秒，65个安装包及runner/Python/pytest与失败run一致；两SHA的备份源码、测试及CI/requirements无差异。异常句柄泄漏修复有独立复现，但尚无证据解释native crash，不延超时/缩测试或跳过。GitHub在旧run仍运行时拒绝重跑单job（403），最终源码和同SHA重跑按后续回执记录，不能将待运行记为成功。

### 第四轮同步回执与最后补测

生产源码5efb72b5dbca2489bb9e1b74d2f32b9c1a84a98e已正常推送，本机、origin及GitHub API回读一致，1522个cloud blob与本机提交匹配。Pages run47873763952已completed/success；公开普通入口正常渲染且无可见No Preview，README两张图片加载成功（概览1600×754，组件2940×1386）。真实界面来自生产App，服务数据仍为内存演示，真实登录/校园写入/下载/模型调用在桌面端执行。

d050f2f的run47868545135已七项全部success。ed31b319的run47870144270原Windows失败保留；为允许同SHA重跑取消了已被最新源码替代的queued macOS工作，然后重跑Windows单job。该run的macOS cancelled不算成功，同SHAWindows和最新源码CI以最终回执为准。

关闭异常追加1个真实fd回归，旧实现复现两个目录句柄泄漏；最终本机2848 passed/936 subtests passed/1 skipped（116.29秒）。前端仍107文件780项，生产源码不变；待提交仅测试和维护文档。新CI须对应含完整回归的提交，所有子Agent源码/测试编辑已停止。

## 2026-12-08 本轮最终验收与交接

源码/完整回归提交：4ed94cd2e75898fd68bc86b90c75e3ee24d84207。固定主仓库、origin和aime/1796044800-sso-210保持。本轮五个修复/测试提交已推送，新增25个后端行为用例、5个子测试及10个前端用例；三个Agent实际分责并多轮修复，均已停止编辑和CI监控。相对5efb72b，4ed仅补关闭异常回归和维护文档，生产源码/前端/脚本/依赖/CI完全相同。

本机最终：后端2848 passed、936 subtests passed、1 skipped（116.29秒）；前端107文件、780用例通过；lint、Storybook类型、生产与Storybook构建、文档链接/版本、diff和秘密模式检查通过。秘密模式检查跳过8个非UTF-8文件，未声明全部二进制无秘密。最终测试提交1522个GitHub cloud blob与本机提交完全匹配。

最终CI：https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47875419278 ，head_sha=4ed94cd2e75898fd68bc86b90c75e3ee24d84207，attempt 2，completed/success，七个job全部success。Linux 2845 passed/4 skipped/936子测试（156.17秒）；Windows 2816 passed/33 skipped/934子测试（706.58秒）；macOS构建前2848 passed/1 skipped/936子测试（216.60秒）。三端6个受控文件回归和2000文件恢复场景均实际通过。Windows最终2000场景约93.294秒，未延长诊断时间、缩规模或跳过测试。

Mac首轮未获得runner，排队15分钟后取消，官方check明确说明hosted runner获取失败与macOS arm64容量限制；该轮整体failure不算源码验证成功。其余六项成功后仅重跑同SHA Mac单job，实际获得macos-15 runner，构建/原生前端/桥接/MCP发现与调用/UTF-8/只读标注/artifact全部通过。Windows相同包内gate与产物上传也通过。两端gate使用受控数据且无真实网页请求，不代表全部真实校园、模型、Office复杂场景或用户安装更新验收。

生产源码5efb72b的run47873769885也七项全部success。ed31b319原Windows native access violation在同SHA重跑未复现（2810通过/33跳过/934子测试；2000场景约73.719秒）；该单job成功与原run后续过时打包取消分别记录。根因未确认，不能归功于随后句柄修复；原失败证据保留，已确认句柄和计时器缺陷均有独立基线失败、源码修复与行为回归闭环。

公开展示部署run47873763952对应5efb72b，completed/success；与最终回归提交的生产代码相同。普通入口、消息详情、PDF实际Canvas/CMap、AI发送/停止/输入恢复、组件搜索、真实源码Tab、Dialog Escape与焦点恢复已通过本机Chrome复核。README两张真实截图已在GitHub加载，默认链接改为直接产品展示页。Dela展示组织参考与静态分析边界保留在组件契约记录，未声称全站源码/服务端或所有交互1:1恢复。

本轮没有安装或替换已安装应用、移动发行标签、清理用户数据或读取真实密钥，源码版本仍2.1.4。最后维护提交仅README与现有四份维护文档，源码/测试及CI对应上述4ed完整SHA；最终维护HEAD与远端以收尾Git回读为准。下一轮先阅读最新交接并五项核对，保留其他人的新增工作，不重复修已闭环场景。
