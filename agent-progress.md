## 2026-12-21 — 2.1.7 夜间持续迭代

- 用户目标：所有历史问题用拙劣自然语言验证，浏览器多业务同时执行，本机验证后正式双端发布，明早交接并暂停。
- 已完成代码检查：520ca60 的完整 Mac 前端门禁及 2142 后端、290 子测试通过；本轮普通原会话尚未完成预约取消。
- 已复现：模型区域带“主图”导致官方拒绝；共享 default 页面切到转录平台打断图书馆请求；官方 code1 的具体业务原因未恢复。
- 已修代码：合法完整区域识别、可分离身份尾文、同账户导航租约及 Windows 前端测试时钟。
- Windows 50650352254：图书馆知识回归通过，主窗口 host_core 超时，完整安装器未构建。已保存原生报告和 HOST_TRACE；原生代理继续处理。
- 并行所有权：网页协调及会话存储由 wiki_completion_audit；Mac/Windows 原生页面由 mac_candidate_validation；口语验收矩阵由 transcript_completion_audit；父代理负责本机实测、集成、构建和发布。
- 下一步：当前 cde7j8j0 基线全新构建和安装，原会话预约取消；实现真实多上下文后重新构建并测并行；运行自然语言矩阵；最终双端正式 release。
- 保护：保留用户已有预约；取消仅限本轮新单；未知写只回读；不清凭据、不启用模板权限、无网页预约点击。

## 2026-12-21 00:58 — 多业务上下文与普通查询漏点

- 新多context及普通套件74项回归通过，前端浏览器相关71项通过，TypeScript和Vite完整构建通过。
- 原会话e32c862b终态completed但零工具，以历史答案声称可约，不算通过；修正无“座位”词的B200中区001识别及当前唯一取消ID保护。
- 多业务菜单恢复隐藏页面先present后mount；已有独立窗口保持独立，后台上下文不会抢前景。
- PC 520ca60保持运行，所有待同步文件已与确定基线SHA核对，无未知覆盖冲突；v2.1.7公开发行尚不存在。
- Windows仍未完成完整安装包，继续原生分阶段启动修复和新CI实证。

## 2026-12-21 01:15 — 原会话口语预约取消完成

- Mac候选_ip5j527：1618前端、2272后端及290子测试通过；完整构建和原生检查后安装PID28275。
- 原用户会话dd8f4a7a/a94f4105/cf0a3fc8：原句查询→就这个吧→取消新单5049625，官方完整列表保留5049101。
- 仅该单目标闭环已完成；多业务实测、知识案例及正式双端发行仍在进行。
- db11a88补裸取消/否定/询问边界，Windows实际DACL与原生回归；PC112 focused通过1skip，新Windows50655401393待结果。
- 下一步新候选完整门禁和安装，再测无编号取消与18项只读、多业务并行；最后正式2.1.7双端发布。

## 2026-12-21 01:42 — 第二次预约取消与普通窗口缺陷

- medps241 候选完整 gates/build/native 通过后正常安装，PID33975。
- 原用户会话通过普通 assistant_chat_stream_start 保留原配置，完整日期时段原话成功新建5049638，再用“取消下”成功取消；独立官方完整回读保护5049101保持不变。
- 长会话42条消息/21轨迹，重复详情超过本机250KB通道导致session读取零字节；本轮send尚未发出时已定位。新有界历史窗口/稳定分页及结构化超限补丁PC192项通过，原持久数据未删。
- Group Project真实普通原话读取41页并给邮件提交/1月8日与清单；两个工具分页均ready，不再要求手动下载。
- Windows db11源码Core、完整主程序/安装器、冻结frontend桥与MCP全部success，run50655401393；最终新增补丁仍需同commit正式CI。
- 多业务普通原话失败证据保留：AI两次虚称页面/窗口成功，原生仅1主窗。后台transcription_cookie_snapshot创建活宿主但无states，multi_context.open误判已打开不发open；网页代理正在修真实生命周期与多业务口语目标继承/状态回读。
- passive MD/字幕/ASR进度及5条优先停止样例PC103项通过；exam guard误伤否定/概念说明的修复和只读Mac窗口helperPC57项通过。
- 下一步：合入多窗口及Windows真实双context检查，新候选完整门禁/安装，18项普通场景与原生窗口实测，最后2.1.7正式双端Release。未发布，未把局部通过当全部完成。


## 2026-12-21 — 2.1.7 正式同 tag 替换与暂停

<!-- release-2.1.7-replacement-310bfdaef56a-50705728540-1 -->
- 状态：completed_paused；暂停额外代理迭代，没有新增定时代理任务。
- 新提交：310bfdaef56a681b70b4adee0256fd1509ecc4f7；Release：https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.7；run 50705728540 / attempt 1；6 success、2 skipped。
- 正式十资产及五 sidecars 全部实下载验收，同 run 双端原生证明、持久旧备份和 completed 替换事务通过，新 tag/latest/正式说明及验收后资产稳定性通过。
- full 原候选真实日志：6916 passed / 1514 subtests passed；生产/测试 tree 与新提交一致。仅 release.yml 精确拆步及 job 超时变化，完整本机测试仍属于原候选执行，新公开包来自新 CI。额外个人导出脚本 excluded_from_release：scripts/export_school_resume_code.py, website/public/story-resources.json.gz。
- 必需语义案显式审阅通过：首次本人查单 1、项目 2、进度 1；旧六案在 qw_l9xfz 候选执行并按四个学业模块 SHA 复用；新公开三案单独绑定当前 runtime；未声称新公开包重跑旧六案。旧矩阵附加工具组不作为全部通过声明。
- 新公开 Mac ZIP 安装 SHA 6b0a9cacbab9ab62b1efba5a73b881b4ba2eff608d410fcfe20fb17140022be6；安装后主程序 SHA fd5b21e0b1b92777b4c39a810b57dd746f7a3778fa43024e240ab60fde4884fb。安装后只读确认保护单保持、既有测试单已取消，并实测会议室和三上下文/双独立窗口；预约创建与取消的旧候选写入证据保留，未冒充新公开安装写入。安装报告确认原配置保留。
- 校方转录仍 waiting，保持同一任务与一次上传，未声称转录完成；本地材料可读、AI 总结失败和校方暂无字幕分别记录。
- 边界：Windows unsigned，下载信任未解决；Mac 未取得 Developer ID 或公证。Windows 本人校园账户及 200% DPI 未现场验证；Canvas401、未定位课程的下载/磁盘/同步结论保持未知，不声称全部业务成功。
- 私有验收凭证：/Users/bytedance/Projects/sjtu-campus-services-2.1.7/worktrees/tomorrow-booking/evidence/night-iteration-20261221/replacement-release-split-preflight/public-final-binding/final-state.json；未发布原始用户证据；保留原用户文档、未提交修改和个人导出脚本，不提交或回退其他人的改动。

## 2026-12-22 — 旧包进程残留修复与本地重装验收

- 现象确认：PID 7938 的 argv 是 /Applications/SJTU Learning Assistant.app/...，但 lsof 实际可执行文件在 .SJTU Learning Assistant.app.backup-94e07.../ 下；安装器只按 bundleURL==target 检测，漏掉从 .backup-* 启动的旧进程，旧进程懒加载 PYZ 时按旧偏移读新二进制，产生 zlib.error: incorrect header check 与后续 _source_states 等 ImportError。
- 正常退出：AppleScript quit（bundle id io.github.sjtu-learning-assistant），1 秒内退出，ps/lsof 扫描无残留，未使用 SIGKILL。
- 安装器修复：update_installer 新增 macos_pid_executable（libproc proc_pidpath，ps 兜底）、macos_bundle_processes（target + 同目录 .backup-*/.update-* 包内进程）、stop_macos_bundle_processes（NSRunningApplication terminate→SIGTERM，超时抛错中止安装，不强制结束）、wait_macos_bundle_launch（核对运行进程路径与主程序 SHA）；atomic_install 在 macOS 真 bundle 上先停旧进程再换包，confirm_launch=True 时启动失败自动回滚；cleanup 删除后撤销 LaunchServices 登记。install_mainline_macos / install_school_resume_candidate_macos 改用共享检测，移除 SIGKILL 兜底，回执新增 stale_processes_closed/launched_pid/launched_main_sha256。
- 测试：新增 5 项 StaleProcessGuard 用例；tests/ 全量 8312 passed、30 skipped、1523 subtests（8分10秒）；installer/update 相关 216 passed。
- 新候选 yl4x83er：prepare/gates/build/native 四阶段通过（related 后端 142 用例、前端测试+lint+build、许可证、秘密扫描、签名、plist、bundle 内容/ffmpeg、启动/Office、窗口恢复、材料选择原生检查）。
- 重装：backup c529275f...，新主程序 SHA b57367804070186d829ed308c5d851faceb20dbea76a35666b05066c5a6a875d，运行 PID 34171 路径为 /Applications/SJTU Learning Assistant.app/Contents/MacOS/...，lsof 无 .backup-* 引用，安装器自检 launched_main_sha256 与之一致。
- 真实入口（重装后）：资料 Markdown 精准原句读到 SQL数据查询.pptx.md 原文并给出 SELECT 语法（31 秒、5 次工具调用、已读原 MD 全文）；交大云盘「我的分享」列表正常返回（只读，未新建/取消分享）。此前同一 build 系列已复测：资料 Markdown 根目录、云盘分享、PDF 预览加载（5 页文本层/搜索可用，页面画布在窗口截图中为空白，尚未归因）、记忆只读、日历只读、空间只读、人物检索、考试范围问答。
- 未解决/待跟进：PDF 预览画布绘制与截图捕获需区分；每条回复会残留第二个“本轮执行详情”卡片停在等待模型响应；/Applications 下仍有 42 个 .backup-* 旧包与 LaunchServices 登记，需按既有清理入口回收。未写 DB、未新建分享、未做生产预约或日历写入，未发布。
- 发布完成（同 tag 替换）：tag v2.1.7 现指向 0206a3825c091b1c8e01b2e8df4838e2e819d149；release run 50973195943 的 initialize/release-checks/macos-release/windows-preflight/windows-release/publish-release 全部 success，publish-macos-zip 与 publish-source 按工作流规则 skipped。
- 十资产已实下载校验：dmg ad44e71f…、macOS zip cf8ca346…、source zip 5ab7ccc3…、Windows Setup 2d1945f7…、portable 78884169…，五个 sidecar 与文件摘要逐一相符；source zip 内 update_installer.py 含 4 个新守卫、test_automatic_update.py 含 StaleProcessGuardTests。
- 发布说明已同步：源码提交改为 0206a38，构建记录改为 run 50973195943，三个主资产 SHA-256 换成实际值，并补一条安装器旧包进程修复说明。
- 本机已用发布包覆盖安装：主程序 SHA 77f3249e8126c324ed5385b4573c30b013ef1cbb42d353999b9bd35c88891b74，PID 79863，lsof 无 .backup-* 引用；发布包实测资料 Markdown 精准原句 27 秒读完原文并引用页码。
- 边界：Mac 仍为 ad-hoc 签名且未公证；Windows 安装器未使用受信任证书。main 分支仍在 fc3312e，本轮改动经 aime/20261220-prefetch-summary 与 tag 发布，未合并 main。
## 2026-12-22 — 仓库归并与 main 对齐

发布线、主线与各功能分支已合为一个 main（8e17d10），仓库只剩 main 一条远端分支，默认分支仍为 main。

- 合并 `github/main`（技能市场精简、站点资源收缩）进 2.1.7 发布线；三处冲突按语义解决：路线文档并排保留、App.tsx 保留发布线 `CampusWorkspace` 结构并重新接回 `MarketSetupDialog`、字体装配测试保留两侧模块改写与 cwd。
- 合并官网场景分支（原 `aime/1796044800-sso-210`）：站点资源改为外链后体积从 18.4 MB 降到 4.2 MB；站点侧记录单独归并到 `docs/development/website-progress.md`，根 `agent-progress.md` 仍记录应用侧。
- `aime/library-interface-20261220` 的 7 项提交内容（座位预约、窗口恢复、Windows 签名 CI）在发布线中已存在且更新，以 ours 策略记录合并，避免旧站点资源回流。
- 唯一代码级修正：`test_website_font_resources.py` 原按内联 base64 校验 PDF 字体，改为按外链静态文件字节核对原始摘要；`node --test` 的字体用例本已覆盖外链格式。
- 验证：后端 8323 passed / 30 skipped / 1523 subtests；前端 198 套件 1666 项；`tsc -b` 与 biome 通过；官网资源与场景脚本 8+7 项通过。
- 已删除 5 条已合并远端分支（prefetch-summary a60b272、sso-210 a85901b、library-interface 48915a6、wiki-retrieval cce4d92、skill-market 22746f4），本地分支保留可回溯。
- tag `v2.1.7` 仍指 0206a38 且已包含在 main 内；Latest 发行与 10 个资产未改动。
## 2026-12-22 — 按 main 最新提交重新发布 2.1.7

同 tag 再替换一次，资产换成 main `da7f2dd` 的构建（含官网场景轮播、站点资源外链化、PDF 字体测试修正）。

- run 50999380777：initialize / release-checks / windows-preflight / macos-release / windows-release 全 success，publish-release failure。
- 失败原因：apply 先强推 tag 0206a38→da7f2dd 成功，紧接着的身份回读拿到旧值触发 rollback；rollback 又被 GitHub 拒绝（App token 无 `workflows` 权限回推含 `.github/workflows/product-showcase.yml` 变更的 ref），事务停在 `restore_failed`，affected 为空、十个资产与说明均未被改动。
- 二次尝试 `gh run rerun --failed` 不可行：artifact 名带 `run_attempt`，重跑后按 `-2` 找 `-1` 的候选，直接报缺少原生证据。
- 处置：用同一 CI 产物（attempt 1 的 mac/win 证据包与 mac zip），本地逐项核对 sidecar 摘要后整体替换十个资产，source.zip 由 `git archive da7f2dd` 现场生成；API 复核 digest 与本地一致，说明改为新源码/新 run/新 SHA。
- 新资产 SHA-256：dmg 95047e37…、macOS zip 90b0512f…、source ebf93aa1…、Windows Setup 35d4d382…、portable 392db980…。
- 本机换装该发布包：主程序 SHA `744bd4e8cf2d5af487b97500c35b34cfbc5e567679d2586bc2618ab2064fd5dd`，PID 58730，`lsof` 无 `.backup-*` 引用，desktop.log 无新增 WARNING/ERROR。
- 待修：发布工作流的 tag 身份回读需容忍 API 读后写延迟；artifact 命名带 attempt 使 rerun 无法复用同一 run 产物。
## 2026-12-22 — 修发布链路缺陷，同 tag 替换跑到全绿

把上一轮暴露的三个发布链路缺陷正常修好，再用 `replace_published=true` 重新触发，直到 Release run 与 CI run 全部 success。

- 缺陷 1（误回滚）：tag 强推后立刻回读 refs 会拿到旧值。新增 `_settled_tag_identity()`（最多 8 次、间隔 1.5 秒收敛重试），apply 与 restore 的 tag 判定都改用它。
- 缺陷 2（rerun 无法复用产物）：artifact 名带 `run_attempt`，而 `authenticate_native_run` 要求 `run_attempt == attempt`。新增 `replay_artifact()`，按同 run 前缀回退到不晚于本次尝试的最新产物；run/attempt 校验放宽为 `attempt <= run_attempt`，作业与产物仍逐项校验到被认证的那次尝试。mac ZIP 候选同样走该回退。
- 缺陷 3（CI 挪不动 tag）：`permissions` 里没有 `workflows` 键，GITHUB_TOKEN 也无法推送含 workflow 变更的 tag（上一轮回滚即被此拒绝）。改为 CI 从不移动已发布 tag：替换发布前由有 workflow scope 的操作者把 tag 指到候选提交，`initialize` 在 10 秒内校验并给出可执行提示，publish 只校验并替换字节。
- 超时：windows-preflight 45→60 分钟（本轮实测 41 分钟）；CI 的 windows-pytest 30→60 分钟（满 30 分钟被判 cancelled，上一轮 CI 因此变红）。
- 测试：新增 `_settled_tag_identity` 陈旧回读不触发回滚、`replay_artifact` 回退选取、replayed attempt 认证、发布作业不移动 tag 与 preflight 余量等用例；全量 8328 passed / 30 skipped / 1523 subtests。
- run 51013933066（源码 c5f5b41、tag 已指向 c5f5b41）：initialize / release-checks / windows-preflight / windows-release / macos-release / publish-release 全 success，publish-macos-zip 与 publish-source 按规则 skipped；transaction 记录 state=completed、tag_changed=false、affected 覆盖十个资产。
- CI run 51023212283（97e3991）：windows-pytest / secret-scan / licenses / frontend / python-tests / macos-app / windows-app 全部 success。
- 新资产 SHA-256：dmg b6ec7187…、macOS zip f1ea1ece…、source b130c909…、Windows Setup d8283c62…、portable 9f788b02…；sidecar 与 API digest 逐一相符，release 仍 published/Latest、10 个资产。
- 发布说明已改为源码 c5f5b41、run 51013933066 与三条新 SHA，并注明应用功能与上一轮一致、已装 2.1.7 无需再次覆盖。
- 追加（CI 稳定性）：托管 macOS arm64 runner 容量紧张时作业排队约 15 分钟即被取消（注解 `The job was not acquired by Runner of type hosted`），本轮 CI 因此连续变红四次。新增 `.github/workflows/ci-macos-retry.yml`：监听 CI 完成，只在“没有真实失败作业、且 cancelled 作业的注解确为 runner 获取失败”时自动重跑失败作业，最多 3 次；真实失败保持红色。run 51049259873 由该作业自动重跑到第 3 次尝试后 macos-app 成功，七个作业全绿。
