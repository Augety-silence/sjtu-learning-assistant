# SJTU Learning Assistant · Agent 接手指南（2.1.0）

> GitHub发行改为v2.1.1：v2.1.0候选历史扫描发现12个误报，已逐项核验为源码SHA256与合成测试文本，新增精确指纹排除，未关闭扫描。保留原标签，新的2.1.1版本使用原生Windows/Mac构建和完整发行验收。

> 2026-12-02 用户已授权将本轮代码及Windows/Mac包上传GitHub。发行使用同一不可变v2.1.0提交，在Windows和Mac原生runner构建；保留Windows应用内本地日历，未接入微软账号同步。Mac新增已签名应用ZIP解包一致性校验；既有原生发行验收保持。

> 2026-12-02 分享永久有效修复：用户截图复现“长期有效＋预览/下载/保存全开＋空提取码”HTTP400，服务端错误为ShareExpireTimeInvalid。旧实现用100年后的日期模拟永久有效；已改用原生isPermanent标记和正常日期，明确canModify=false，并以服务器列表回读的永久标记更新结果，不再仅根据用户请求声称永久有效。91项相关后端测试、16组文件/文件夹×有效期×保存权限的真实创建/权限/永久标记/取消回读，以及永久分享带提取码通过，临时资源已清理。构建、安装状态与证据见docs/verification/share-permanent-20261202；仍保持2.1.0、本机凭据文件和原学习配置。

> 2026-12-02 最新接续：交大云盘原生分享已实现并安装到本机正式应用2.1.0。文件菜单、选中工具栏支持文件/文件夹/多项分享；有效期、提取码、预览/下载/保存权限和“我的分享”分页管理/取消已接入。88后端、27前端、生产构建及冻结WKWebView启动通过；真实文件、文件夹、不同兄弟项的多项分享均完成创建、提取码回读、分享页HTTP200和取消回读，临时云盘资源已清理。父目录与其子项同时选择会提前拒绝。71,282保护文件零变化，设置、AI及9条本机凭据保留，未访问系统钥匙串。证据：docs/verification/drive-sharing-20261202。Windows真机和窄窗口视觉验收尚未完成。Jaide本机已安装Canvas、AI转录、问卷；官方市场推荐下一步教务课表/考试、图书馆座位/借阅、第二课堂、宿舍电费。本轮仅规划插件接入，未安装新插件；市场包下载需登录，未验证候选插件执行。优先复用已有服务与jAccount会话，按现有架构重写适配，不直接复制插件代码、运行时或凭据。

> 2026-12-02 最新接续：用户取消 Gmail/Outlook 云端日历配置，回到本机/系统日程。云端 OAuth 适配、模型工具、浮层和本轮专用演示/测试代码已移除；保留本机凭据文件和已有回归测试。Jaide 1.0.5 安装包静态分析确认本地待办、空闲时段查找、工作流调度、通知中心和插件能力；内部 Electron IPC 不能直接跨应用调用，尚未接入新功能。验证与安装结果以 docs/verification/local-focus-20261202 为准。

> 2026-12-02 最新接续：用户明确要求仿照飞书的账号接入方式，让学习助手直接连接 Gmail 账号的 Google 日历。Google OAuth、服务器读取/创建/编辑/删除、界面和综合助手接点已写入 Mac 主仓库；需要应用自己的 Google 桌面 OAuth 配置及首次账号授权，未真实同步账号。浏览器隐藏错误和4秒租约恢复已修复，免重复密码策略已迁移本应用6条凭据，真实配置读取得到9条条目。最后真实语言偏好为zh，AI开启，Canvas原路径设置false，安装时须按实际状态保留。最后前端补充检查期间本机离线，本轮没有打包、安装或提交；不要称已修复安装版。后续先复验完整前端及原生挂载，再可回退安装。详见 docs/verification/google-browser-credentials-20261202/README.md。

飞书交接指南：https://bytedance.my.larkoffice.com/docx/KfuadLFRSoNoCEx3KZhmrIrky8c

本地运行版2.1.0。最新完成 Windows 应用内个人日程、录像候选地址恢复与 Canvas 原路径整理，并重新安装 Mac。193 原件内容不变，180 文件移动、87 知识稿及 1 门课程 Wiki 联动，AI 已恢复，回复语言 en 保留。Windows 尚未真机验收，具体录像播放仍待编号与授权链路验证。最新证据见 docs/verification/platform-calendar-video-canvas-20261202/README.md；已有语言实测见 docs/verification/reply-language-20261202/。

核对日期：2026-12-02（Asia/Shanghai）。使用者：接续开发和本地验收的agent。转手完成条件：能定位正确仓库、知道当前功能与未完成事项、完成一次只读检查并按用户新目标继续迭代。


## 接手位置

| 对象 | 位置 |
| --- | --- |
| Mac主仓库 | /Users/bytedance/Projects/sjtu-sso-2.1.0 |
| 工作分支 | aime/1796044800-sso-210 |
| 本轮修改前代码基线 | 7395aac8b612bdf59799255a687f23b9ecbf6c8e |
| 已安装应用 | /Applications/SJTU Learning Assistant.app |
| 已验证Python | /Users/bytedance/Projects/sjtu-ui-2.0.0/.venv/bin/python（3.12.15） |
| Node / npm | v22.22.0 / 10.9.4 |
| 本机数据位置 | /Users/bytedance/Library/Application Support/SJTU Learning Assistant |
| 最近可回退应用 | /Users/bytedance/Applications/SJTU App Backups/before-2.1.0-20261202-151551/SJTU Learning Assistant.app |
| 上轮完整源码交付 | /workspace/ws1/sjtu-learning-assistant-configuration-access-2.1.0 |

Mac仓库是版本迭代的主工作树。沙箱源码目录是上一轮的完整交付副本，不应凭相似目录名选择更旧的2.0.x项目。新的agent如未继承沙箱附件，可继续使用Mac仓库；凭据和学习资料留在本机。

交接前Git仅有原有未跟踪目录web-reliability-evidence/。保留该目录；不要用git clean、reset --hard或强制覆盖清理。分支已有本地功能提交，当前不push、不创建或移动Release标签。


## 当前已验证状态

- 综合助手：设置查询会先读取真实配置；应用指南路由保留已授权的配置查询与提议。资料库助手不额外获得配置写权限。
- 配置范围：现有模型/API、语音来源、界面与对话偏好、自动下载/分类归档、Canvas跳过课程、浏览器full/confirm。修改先生成具体差异卡片，确认后保存并续接；放弃后结束同一任务。
- 当前语音输入：交大转录。上传后按任务ID查询originalText，回填草稿，不自动发送；不调用失败的AI优化接口。旧自定义语音配置仍保留给切回和独立课堂录播转写。
- 浏览器：同一原生会话嵌入AI右侧栏，支持调宽、滚动和任意HTTP/HTTPS网址输入。配置入口返回对话；后台访问不抢占画面，不弹出额外浏览器。
- 问卷：新建与整份编辑优先结构化API，支持选择影响显示的条件逻辑；保存后服务器回读。公开问卷用普通填空收集姓名/手机/学工号，要求校内登录的问卷才用个人信息自动填充控件。
- 粘贴崩溃：已定位WebKit paste:替换后的递归调用引发原生SIGABRT，改为键盘事件接管文件粘贴。真实Command+V和逻辑问卷160371的API创建/回读已通过，未发布、零答卷。

| 验收 | 结果 | 记录 |
| --- | --- | --- |
| 最终配置相关Python | Mac与沙箱41项、21子测试通过 | docs/verification/configuration-tool-access-20261202/checks.json |
| 配置卡前端 | 17项通过；生产构建通过 | 同目录README.md与checks.json |
| 真实安装版查询 | 完成；正确返回交大语音；设置不变 | 同目录installed-application.json / query |
| 真实提议放弃续接 | 完成；已放弃、未保存、无再次确认 | 同目录installed-application.json / proposal |
| 最终安装 | 签名与冻结自检通过；71,046保护文件零变化 | 同目录installed-application.json / build、install |

这些结果来自对应轮次验收，不代表最新完整全量测试全部通过。首次配置提议放弃后仍要求确认的失败证据保留在installed-application.json；运行时已修复，并重新安装实测通过。


## 持续保留的产品要求

- 能通过系统配置或业务API完成的任务，优先使用确定性接口；不要让模型绕去找网页按钮。
- 问卷不因标题输入或点击发出就宣称成功。保存、发布和答卷提交是不同状态；默认只保存草稿。只有用户明确要求发布且服务器结果核实，才能称为已发放。
- 页面导航失败时要使用实际支持的打开URL、返回或重新定位能力，不让用户反复手动输入同一信息。平台登录是否有效必须由真实响应判断。
- Canvas保留现有业务态与凭据模式；不把单一jAccount登录替换所有平台凭据。网页登录仍受服务器过期和二次认证限制，不能承诺永不过期。
- 完全访问仅按产品现有授权范围执行；浏览器full不自动扩大到本地资料删除或跨会话附件访问。模型只看到当前会话的附件。
- 录音动画保持渐隐渐显，不横向抖动或上下压缩；AI和语音来源使用左右切换，浮层固定顶部和外框高度，内容内部滚动。
- 浏览器不要把桌面网页强压成窄布局；保留合理网页宽度和横向滚动。模型默认自动，附加入口并入加号；按钮和选择框按共享样式保持尺寸一致。
- 保持原有课程资料、字幕、人工稿、密钥、付费响应及任务检查点。参考插件可借鉴协议与行为，按项目结构重写，不复制整套实现。
- 当前继续本地版本迭代和验收，不上传GitHub。版本号调整需与用户的新迭代范围一致，不能覆盖既有正式标签。


## 代码与证据入口

技术栈为Python业务/持久化、React 19 + TypeScript + Vite界面、pywebview与macOS WKWebView原生桥接。以下是接续修改的定位入口，具体调用关系应以当前源码为准。

| 功能 | 主要文件 |
| --- | --- |
| AI分流、权限与续接 | sjtu_learning_assistant/agent_runtime/loop.py<br>sensitive_config.py、system_config_changes.py、dashboard_service.py |
| 能力说明与预设 | AGENT.md、agent_presets/<br>sjtu_learning_assistant/app_guide.py |
| 配置卡与共享类型 | dashboard-web/src/components/AIConfigChangeCard.tsx<br>dashboard-web/src/lib/types.ts |
| 交大语音与输入 | sjtu_learning_assistant/sjtu_transcription.py<br>speech_input.py、transcript_pipeline.py |
| 致远模型连接 | sjtu_learning_assistant/school_model_api.py<br>school_model_protocol.py |
| 问卷API与逻辑 | sjtu_learning_assistant/campus_questionnaire.py<br>campus_questionnaire_transport.js、campus_survey_logic.py、campus_survey_text.py |
| 网页宿主与会话 | sjtu_learning_assistant/campus_web_macos.py<br>campus_web_native_host.py、campus_web_session.py、campus_web_automation.py |
| Canvas同步与恢复 | sjtu_learning_assistant/canvas_client.py<br>canvas_sync.py、canvas_resource_access.py |
| 原生文件粘贴 | sjtu_learning_assistant/native_file_paste.py |
| 构建与安装 | packaging/desktop.spec<br>scripts/deploy_ui_2_local.py、scripts/build_macos_app.sh、scripts/build_macos_dmg.sh |

表中Python短文件名均相对于sjtu_learning_assistant/。验收证据优先读取最新轮次，旧README中的“待认证”“未完成”可能已被后续记录更新。

- 配置权限：docs/verification/configuration-tool-access-20261202/。
- 语音来源误报：docs/verification/speech-config-reporting-20261202/；交大语音集成：docs/verification/sjtu-speech-input-20261202/。
- 普通文本粘贴崩溃：docs/verification/paste-crash-20261202/verification.json。
- 任意URL、文件粘贴与AI问卷API：docs/verification/file-paste-open-web-2.1.0/；逻辑编译：docs/verification/campus-browser-logic-2.1.0/。
- 历史答卷警告与身份字段：docs/verification/campus-web-execution-2.1.0/identity-fields/。


## 下一位agent启动步骤

按步骤读取并执行。启动检查只读，不需要重装应用或重新申请密钥。

```bash
cd /Users/bytedance/Projects/sjtu-sso-2.1.0
git status --short
git branch --show-current
git log -5 --oneline
git merge-base --is-ancestor 999c0040bf1f121a3413b441929c54fe648251f9 HEAD
```

成功条件：当前分支为上述工作分支；运行代码基线是HEAD祖先。交接后的HEAD可能是只修改文档的新提交，这是预期行为。若出现其他修改，先保留并读差异，再决定如何接续。

- 读取根目录PROJECT_HANDOFF.md、AGENT.md，以及STUDENT_PRODUCT_ROADMAP.md的最新交接入口和对应功能段落。
- 读取本次所改功能的最新验收README及JSON；区分源码测试、安装版真实模型、服务器回读、用户实际操作。
- 确认新agent能访问Mac环境后，再操作已安装应用。仅有沙箱源码时可开发和离线测试，不能宣称已在真机部署。
- 用应用内综合助手问“请查当前语音来源、主题、字号、自动下载和网页访问权限”，确认读到实际配置且不再声称无权限。
- 根据用户新的版本目标选择任务；先复现所选问题，记录错误和受影响范围，再做针对性修改。


## 验证与本地部署

以下命令使用已验证的Mac解释器。前端有变更时必须重新构建；后端有变更时必须重新打包，不能把源码修改当作安装版已更新。

```bash
cd /Users/bytedance/Projects/sjtu-sso-2.1.0
TASK_PY=/Users/bytedance/Projects/sjtu-ui-2.0.0/.venv/bin/python
"$TASK_PY" -m pytest tests/test_configuration_tool_access.py tests/test_config_confirmation_continuation.py tests/test_app_guide.py tests/test_speech_config_reporting.py -q
npm --prefix dashboard-web run test -- src/components/AIConfigChangeCard.test.tsx
npm --prefix dashboard-web run build
git diff --check
```

这些是配置相关的最小回归。其他功能需增加对应测试和实际验收。不要为了通过本轮测试而放宽无关旧断言。全量构建脚本会重装依赖和重跑较大范围检查，不应在每次小改后重复运行。

可复现的隔离打包流程如下。必须已有验证过的dist/ffmpeg；若不存在，使用项目FFmpeg构建与验包流程，不从系统随意拷贝二进制。

```bash
TASK_STAGE="$(mktemp -d /tmp/sjtu-agent-build.XXXXXX)"
export SJTU_FFMPEG_STAGE="$PWD/dist/ffmpeg"
"$TASK_PY" scripts/verify_ffmpeg.py --stage "$SJTU_FFMPEG_STAGE"
"$TASK_PY" -m PyInstaller --noconfirm --workpath "$TASK_STAGE/build" --distpath "$TASK_STAGE/dist" packaging/desktop.spec
TASK_BUNDLE="$TASK_STAGE/dist/SJTU Learning Assistant.app"
xattr -cr "$TASK_BUNDLE"
TASK_SIGN_IDENTITY='SJTU Learning Assistant Local Development'
if ! security find-identity -v -p codesigning | grep -Fq "$TASK_SIGN_IDENTITY"; then
  TASK_SIGN_IDENTITY=-
fi
codesign --force --deep --sign "$TASK_SIGN_IDENTITY" "$TASK_BUNDLE"
codesign --verify --deep --strict "$TASK_BUNDLE"
"$TASK_PY" scripts/verify_macos_bundle.py "$TASK_BUNDLE"
"$TASK_PY" scripts/verify_ffmpeg.py --bundle "$TASK_BUNDLE"
"$TASK_PY" scripts/verify_office_bundle.py "$TASK_BUNDLE"
```

保留既有签名身份，减少系统权限重新授权。可使用独立SJTU_APP_SUPPORT_DIR执行冻结自检；测试目录不要指向用户真实资料库。需要DMG时，设置SJTU_DIST_DIR为本次含.app的dist目录，并运行scripts/build_macos_dmg.sh；仅打包，不上传。

安装前停止新增AI请求，确认在途/排队均为0，且没有正在执行的AI任务或同步作业。每轮生成全新的部署状态文件；不要复用installed=true的旧状态。

```bash
TASK_STATE="/tmp/sjtu-agent-install-$(date +%Y%m%d-%H%M%S).json"
"$TASK_PY" scripts/deploy_ui_2_local.py pause --state "$TASK_STATE"
"$TASK_PY" scripts/deploy_ui_2_local.py status --state "$TASK_STATE"
```

确认空闲后执行安装；无论安装成功或失败，都在清理步骤中恢复原AI开关。不要用kill -9绕过正常退出，不手动替换或清空数据库、webview会话和凭据。

```bash
"$TASK_PY" scripts/deploy_ui_2_local.py install --state "$TASK_STATE" --bundle "$TASK_BUNDLE"
"$TASK_PY" scripts/deploy_ui_2_local.py resume --state "$TASK_STATE"
"$TASK_PY" scripts/deploy_ui_2_local.py status --state "$TASK_STATE"
```

自动化实现应将resume放入finally，防止install异常后AI留在暂停状态。安装脚本会保存旧应用、数据库一致性副本、配置与webview，并在安装校验失败时自动回退。成功后核对版本、签名、前端资源、资料保护结果和原AI启用状态，再做应用内验收。

成功安装后需要回退时，先核实最近备份路径和版本，再用同一pause/status/install/resume流程、全新state文件，将--bundle指向备份.app。不得顺带恢复旧数据库或覆盖新增资料；版本兼容有疑问时先停止安装并核对迁移。


## 真实AI验收方法

项目已提供固定场景脚本scripts/verify_configuration_access_macos.py。它会验证本轮专用会话，不读取其他会话附件；真实设置查询只读，配置提议只放弃固定显示设置。每次用新的输出文件名。

```bash
TASK_QUERY="/tmp/sjtu-agent-query-$(date +%Y%m%d-%H%M%S).json"
"$TASK_PY" scripts/verify_configuration_access_macos.py query_start --output "$TASK_QUERY"
"$TASK_PY" scripts/verify_configuration_access_macos.py status --output "$TASK_QUERY"
TASK_PROPOSAL="/tmp/sjtu-agent-proposal-$(date +%Y%m%d-%H%M%S).json"
"$TASK_PY" scripts/verify_configuration_access_macos.py proposal_start --output "$TASK_PROPOSAL"
"$TASK_PY" scripts/verify_configuration_access_macos.py status --output "$TASK_PROPOSAL"
```

等待相应任务完成或出现pending配置卡后再进入下一步；status可间隔检查，不重复start。配置卡出现后仅放弃本轮测试提议：

```bash
"$TASK_PY" scripts/verify_configuration_access_macos.py reject --output "$TASK_PROPOSAL"
"$TASK_PY" scripts/verify_configuration_access_macos.py status --output "$TASK_PROPOSAL"
```

通过条件：任务completed，configuration_queried为true；提议测试proposal_generated为true、decision为rejected；settings_unchanged为true；最终文字明确已放弃/未修改，不能再次要求确认同一提议。工具运行记录中最初pending不等同最终结果，必须核对decision和最终回复。


## 待接续事项

- 配置输出脱敏：普通文字仍出现被误遮蔽的[masked_config_…]引用。需要定位误匹配，保留真正凭据的隐藏与会话隔离，增加反例并在真实问答复测。
- 通用网页导航：用户曾报告教学信息服务网个人课表查询卡在全校课程页。需确认任意URL打开、返回历史与点击入口真正暴露给综合助手，并用实际个人课表任务验收；不能仅以网址栏人工可用替代AI能力。
- 逻辑问卷：160371已有6题公开草稿和5种服务器条件求值路径。填写端逐项点击、发布和真实答卷提交未在该轮验证。finish_on编译为后续题排除显示条件，模型曾误称服务器自动调整，需加强语义说明。
- Canvas朋友第三门课程同步失败：该个案未在本轮配置权限修复中重新验收。先核对历史调试包sjtu-learning-assistant-debug-20261201_222340.zip及原修复记录，定位具体课程ID、HTTP/分页/文件权限错误；不要凭其他课程成功认定已解决，也不要默认重建所有凭据。
- 语音：合成短音频的上传、按ID查询、草稿回填和来源显示已验收；硬件麦克风、长录音、真实课程准确率仍需实测。原文可用即返回，不重新引入失败的AI优化链路。
- 会话退出再进入：用户曾反馈进行中的对话/绘画关闭后消失且点击无响应。需先核对当前会话状态、异步任务与草稿恢复，再真实复现；本轮配置修复没有覆盖此个案。
- 已知旧测试：tests/test_agent_interruption_repair.py中的test_calendar_error_near_last_round_can_repair_then_write和test_early_supplement_also_reserves_bounded_action_recovery在改动前版本也失败。扩大检查遇到过启动替身缺少evaluate_js；应独立处理，不能把旧失败悄悄算成通过。
- Windows真机、跨平台共享登录、所有站点跨重启同步与所有业务写入并未统一完成验收。按用户的新目标安排，不承诺所有bug已解决。

上述待办由下一位agent接续判断优先级。用户最新指定的新目标优先；未获明确发布、发送或付费上传指示时，不为了验收而向外发放问卷、邮件或整库音频。


## 复制给下一位agent

切换后发送下面这段即可。若新agent无法访问Mac，应先恢复该设备连接，或用已交付源码开展离线工作。

```text
接手SJTU Learning Assistant的版本迭代。主仓库是Mac上的/Users/bytedance/Projects/sjtu-sso-2.1.0，分支aime/1796044800-sso-210，运行代码基线999c0040bf1f121a3413b441929c54fe648251f9，已安装2.1.0。先读取根目录PROJECT_HANDOFF.md、AGENT.md和STUDENT_PRODUCT_ROADMAP.md的最新交接入口，再核对Git状态与对应验收记录；交接后HEAD可能多一个纯文档提交。
保留原有web-reliability-evidence/、资料、会话、凭据和付费检查点。继续本地开发、必要的Mac测试与可回退部署，不push、不上传GitHub、不移动Release标签。能用系统配置/API完成的任务优先用确定性接口；浏览器保持同一AI右侧栏，不弹额外窗口。Canvas保留现有业务态。
上轮已实测修复综合助手配置权限与放弃后重复确认；当前语音输入为交大转录，课堂录播仍保留独立配置。问卷默认保存草稿，发布与填写端逻辑需分别核验；模型只读当前会话附件。
先完成一次只读接手检查，说明现状和待办，再按我接下来的新版本目标执行。每次改动必须区分源码测试、实际安装应用验收和服务器最终结果，不能把临时打包脚本或旧测试通过当作当前版本全部通过。
```


## 2026-12-02 最新接续事项

Windows 日程的本机后端与 UI/AI 共享已开发；Windows runner 构建和真机启用、旧事件迁移、AI 写后回读待完成。Windows 没有 Outlook 同步或系统提醒。播放器已传递全部候选并有限恢复，具体学校录像仍需编号及现有凭据主动授权后定位。Canvas 原路径与知识稿同步已经实际完成，无需重复整理。当前 AI 开启、语言 en、organize_by_category=false；保留这些真实偏好。扩大全量的一项既有字段集合断言失败见最新 checks.json，不修改断言掩盖。


## 2026-12-02 日历账户与凭据迁移续接

日程首页只保留统一日历账户入口；Gmail/Google 与 Outlook 在浮层中连接与同步。统一 calendar_account 提供两个 provider 的日程操作，Google 旧工具名称保留兼容。已加入长名称与错误信息的宽度约束。

本机凭据默认改为加密配置文件。旧钥匙串迁移默认只读且禁止系统交互，不修改旧 ACL；迁移未通过时安装脚本在替换前停止。当前 macOS 拒绝旧凭据读取，本机连接随后离线；整合应用尚未安装，真实云端账号尚未授权。

独立后端 37 项通过、1 项 Mac 路径测试跳过；前端 Hook/浮层 9 项通过；静态视觉无溢出。Mac 完整构建、最终原生复验和安装待续接。当前实际语言 zh，安装不得强制改为 en。


## 2026-12-02 旧凭据迁移及正式安装完成

旧钥匙串的签名限制已通过显式一次读取迁移解决；9 条真实配置复制到本机加密文件并回读校验，原钥匙串保留。配置和完成记录在同一文件锁中提交，冲突和取消均不覆盖原值。迁移完成后的检查、启动及更新不访问系统钥匙串。

Mac 回归 61 项通过，其中新增迁移测试 28 项；前端生产构建通过。正式应用已备份并替换为 2.1.0，新签名下禁止钥匙串和密码弹窗仍可读取 9 条真实配置；原生浏览器 18 项检查通过。安装核对 71282 个学习与配置文件，变化为 0；AI 保持开启，语言保持 zh，设置哈希不变。

真实 Gmail/Outlook 账户同步仍未验收。证据：/tmp/sjtu-credential-migration-final-report-20261202.json。旧应用备份：/Users/bytedance/Applications/SJTU App Backups/before-2.1.0-20261202-201518。


## 2026-12-02 旧凭据迁移及正式安装完成

旧钥匙串的签名限制已通过显式一次读取迁移解决；9 条真实配置复制到本机加密文件并回读校验，原钥匙串保留。配置和完成记录在同一文件锁中提交，冲突和取消均不覆盖原值。迁移完成后的检查、启动及更新不访问系统钥匙串。

Mac 回归 62 项通过，其中新增迁移测试 29 项；前端生产构建通过。正式应用已备份并替换为 2.1.0，新签名下禁止钥匙串和密码弹窗仍可读取 9 条真实配置；原生浏览器 18 项检查通过。安装核对 71282 个学习与配置文件，变化为 0；AI 保持开启，语言保持 zh，设置哈希不变。

真实 Gmail/Outlook 账户同步仍未验收。证据：/tmp/sjtu-credential-migration-final-report-serialized-20261202.json。旧应用备份：/Users/bytedance/Applications/SJTU App Backups/before-2.1.0-20261202-202606。


最终迁移与安装记录已同步到 docs/verification/credential-migration-20261202/final-report.json。共享写入锁修复及 62 项 Mac 回归通过，正式安装完成；原钥匙串保留，真实配置读取不再依赖旧签名。
