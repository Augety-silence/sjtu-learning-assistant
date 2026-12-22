# 2026-12-20 GitHub Windows 正式签名接入

已接通 GitHub Release 的签名配置传递、专用 Windows runner 选择、构建前真实证书身份预检、主 EXE 与 Setup 的 SHA-256 签名/RFC3161 时间戳，以及原生验收后的只验签回读。报告必须使用同一固定发布者证书，并绑定最终安装器与 ZIP 内主程序字节；required 模式不能降级为 unsigned。

GitHub 分支 aime/library-interface-20261220，提交48915a6fdf2c642c96471d56e883b0493becdec2。Windows signing integration smoke run50572984904 已 completed/success，真实 Windows 40项和25子检查通过，含缺失证书、自签名证书拒绝、临时测试证书及私钥清理、实际 Authenticode 只读核对、GitHub 配置与下载报告一致性。Mac和沙箱相关146项及418子检查通过；4项Windows原生检查当时跳过，已由该真实Windows作业覆盖。原生日志保存至 evidence/windows-signing-20261220。

实际检查：GitHub仓库没有任何签名变量或秘密，self-hosted runner数量为0。没有申请、购买或签发证书，也没有产生正式签名安装包。下一步先由用户确定个人/组织发布身份并在CA完成核验，选择云HSM或合格设备，在专用Windows环境配置证书提供器及runner，最后设置required等公开身份变量并发起新候选。申请步骤见docs/windows-code-signing.md；费用与所在地受理资格按CA订单核实。

本机项目与干净发行worktree均已同步，既有r9公开包/标签及本机已安装软件未替换，用户数据和登录态未变。此次仅推送代码分支并进行Windows专项验证；SmartScreen信誉仍未测量，不承诺签名后立即消除下载提示。

下方保留此前记录。

# 2026-12-20 r9 图书馆实查与双端安装验收完成（2.1.7）

本次目标已完成：学习助手自身 AI 实际查到当天本人座位预约，身份、上海日期和完整分页核验通过。半小时目标预检未通过，已核验座位最短60分钟，未提交新建或取消请求，原预约不变；此结论仅限已核验座位。真实编号、座位、对话、工具时间与回执保存在本机 evidence/library-business-20261220。

r9（v2.1.7-library-interface-20261220-r9，发行提交1f8fa06dd719e598d9938c3f5067c469329622aa，run50528063509）全部8个作业成功，公开预发布7个资产。Linux5101项、Mac5106项、Windows5084项通过，对应子检查1483/1483/1490；前端189套件1594项通过。Windows真实4进程竞争和异常目录处理明确PASSED，双端原生启动与安装门禁通过。Windows主程序和Setup仍未签署受信任发布者证书，不能称SmartScreen信任已解决。

7个资产已实际下载逐一核对GitHub摘要，Mac及源码ZIP sidecar与DMG完整性通过；稳定latest仍为v2.1.6。Mac通过隔离自检与原子安装到/Applications/SJTU Learning Assistant.app，已安装二进制与确切候选一致，旧包保留，用户数据、凭据与后台同步未清理。

正式安装包冷启动后的首次AI查询成功，只有一次座位查询，实际答复包含准确座位、时段和编号。正式包隐藏窗口后重复启动退出0并恢复原窗口，正常重启后2条消息、1条完成轨迹和1条回执仍在。专属验收marker已删除并重启清除会话范围，正式窗口可见。

r8失败记录保留：Mac、Windows安装包和代码检查通过，但Windows全量唯一失败是异常目录已被拒绝却返回通用权限文案，5075项及1490子检查通过、48项跳过、1项失败；r8保持草稿。r9先lstat严格核验已有恢复请求，保留独占创建、有效标记合并和删除冲突1秒上界；Mac专项29项、扩展108项及84子检查通过，再经真实Windows全量核验。此前项目启动补测使用了不同数据目录环境，已沿用项目启动器环境复核成功，保留失败观察。

发布地址：https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.7-library-interface-20261220-r9

下方保留此前本机记录。

# 2026-12-20 Windows 并发启动请求修复接续（2.1.7）

r7（v2.1.7-library-interface-20261220-r7，提交8f4e0200273989bdd5d991c617104991bdd338e2，run50522891347）整体failure。Mac、Windows原生构建及release-checks成功；Windows全量5067项通过、43项跳过、1490个子检查，1项并发启动用例失败。三个发布作业跳过，r7保持草稿，不能称双端发布成功；稳定latest仍为v2.1.6。Mac5085项及1483个子检查、前端1594项通过。两端r6媒体复用及全部原生构建门禁通过，原证据分别保留。

失败为真实Windows并发竞态：多个重复启动进程替换同一show-window.json，os.replace遇到WinError5，导致重复实例退出报错。窗口消费者仅以请求文件存在作为唤回信号，无需替换共享文件。现已使用独占创建及已有待处理请求合并，仅对Windows删除中的短暂共享冲突有界重试，保留私有目录、生命周期锁、前台授权和异常目标拒绝。

补齐POSIX新标记被窗口立即消费的交错：仅刚独占创建的descriptor允许nlink=0，已有目标仍要求严格单链接、类型及权限。相关81项及61个子检查通过，覆盖真实4进程竞争、Windows错误恢复上限、异常目标、请求消费与窗口恢复；独立只读复核通过，r8真实双端原生验证仍必需。

图书馆业务仍已实查并留痕：现有本人预约及半小时预检记录保留，安装版认证完成后查询成功，补丁项目冷启动首次AI查询成功。没有新建或取消预约，现有预约没有改变。临时验收入口已删除并重启清除专属会话范围，项目窗口可见。后续使用独立r8候选，不移动r7或r6标签；双端发布及安装验收必须重新通过。


下方保留此前本机记录。

# 2026-12-20 安装版首轮图书馆查询认证竞态修复（2.1.7）

r6（v2.1.7-library-interface-20261220-r6，提交340891aca847c7ab7ae0c89f7051d07000f891df，run50518723453）8个作业全部成功，7个公开预发布资产已实际下载并逐个核对GitHub摘要；Mac DMG完整性通过，稳定latest仍为v2.1.6。Mac已通过隔离启动验证并原子安装至/Applications，旧包保留，正常退出项目GUI，没有替换用户数据或凭据，没有强杀后台任务。Windows全量5019项及1490个子检查、Mac5036项及1483个子检查、前端1594项通过；Windows受信任发布者签名仍未解决。

安装版首轮真实AI查询暴露自动SSO竞态：原生页面先报告loaded，自动认证随后完成，业务请求提前返回authentication；稍后同一安装实例已为signed_in，再次AI查询成功读取当天本人预约，完整分页、对话、工具时间和回执均保存。原失败轨迹保留，不能用第二次成功改写首轮失败。

LibraryService现在在只读查询前有界等待同一平台与账户的认证及加载完成，区分opening缺auth和旧loaded测试适配器。取消可中断等待；超时返回可重试的not_ready；用户切换平台或进入官方登录页时保留具体限制。authentication/not_ready只在同一会话重新核验已登录后最多再读一次，每次RPC独立协调，不占用跨等待的请求租约；预约及取消不重发。

补丁在本机项目冷启动后通过学习助手自身AI首次读取成功，仅一次座位查询，私人预约编号不进入发布代码。专门31项回归覆盖冷启动、刷新、取消、超时、备用账户、导航切换及只读恢复边界。下一候选包含此补丁，并可选择复用r6同配方已核验FFmpeg，完整原生及发布门禁保持。查询和10:00–10:30官方时长预检结果仍有效，未提交新建或取消请求。


下方保留此前本机记录。

# 2026-12-20 图书馆本人预约查询与半小时预约预检实机迭代（2.1.7）

已确认用户错误查询来自旧安装包调用图书馆空间预约工具，不能用其空结果推断座位系统不存在预约。通过本机项目学习助手自身 AI 的 campus_library_query，从 libseat 座位系统查到当天本人预约；身份、日期、完整分页和审核通过待生效状态均已独立核验，与用户截图一致。真实编号、座位、对话、轨迹时间与回执保存在本机项目 evidence/library-business-20261220，不随代码发布。

按用户明确的 2026-12-20 10:00–10:30 进行精确座位可约性预检。官网返回该座位最短 60 分钟、最长 960 分钟、开放 08:00–22:30；30 分钟低于最短时长，因此未生成或提交预约，没有新建/取消请求，也没有修改现有预约。此结论限于已核验座位和官方规则，不能宣称全馆所有座位均无空位。独立回读同样核实规则与不可约原因。

本次修复明确座位预约的工具范围，避免误用 libspace；本人查询使用上海日期，完整空结果与读取失败分开。area 精确切区，page 只遍历同一区域；未查询目标区域不能说没有空位，已授权的必要只读补查继续执行。可约性结果保留官方时长、开放窗口及具体不可约原因，不放宽官网写入规则。业务答复控制在两至三句，技术核验信息留在本地轨迹，不主动替换明确时段。

新增独立且严格限定的产品 AI 业务验收入口，支持查询、预检、具体预约卡片确认及安全回执；不启用旧问卷验收权限、不修改整体登录态或访问模式。固定场景拒绝 DOM、错误设施工具、取消、换日期、延长时段和换座重复写。未知写继续只回读，原有 full/confirm 契约保留。

此前 r3 双端作业与下载核验成功；r4 因发现 Mac 临时路径测试问题主动停止，修正后本机与开发环境相关启动回归均 125 项及 61 个子检查通过。r5 按用户“先完成真实业务再版本迭代”的最新目标停止，保留原生 Windows 窗口恢复成功证据。下一候选将包含本次实机问题修复，双端打包与发布状态以该候选真实门禁为准，不能把源码回归当作安装包已通过。

下方保留历史记录。

# 2026-12-20 本机启动冲突修复与双端发布接续（2.1.7）

已实机复现正式应用在创建窗口前退出：同一数据目录的项目测试版仍在后台运行，占用校内网页会话服务，正式版未处理“另一个应用实例正在管理网页会话”异常。正常退出项目版后，正式应用已恢复，确认主窗口可见；没有清除登录态、数据库或预约记录。故障日志及恢复证据保留在本机项目 evidence/startup-recovery-20261220。

新增在浏览器、数据库和服务初始化前进行单实例协调。重复启动向已有实例请求恢复窗口并正常结束；使用操作系统生命周期锁，进程退出后释放，不删除活跃锁或网页 socket。原生窗口就绪后在 Mac/Windows UI 线程恢复隐藏或最小化窗口。旧测试版与新版混用时提供明确反馈，避免无提示退出。

此前 r3（v2.1.7-library-interface-20261220-r3，提交 370dd68686b4384eb781242d9e0a3de38eac790a，run 50511941800）8 个作业全部成功，已公开为预发布，7 个资产均上传并实际下载核验。Linux 4986 项、Mac 4991 项、Windows 4976 项 Python 回归通过；前端 189 套件、1594 项通过。Mac DMG 完整性、Mac/Windows/源码 ZIP 摘要和能力脚本已核验。稳定 latest 仍为 v2.1.6。Windows 主程序与 Setup 未签名；Mac 完整性检查不能替代 Developer ID 或公证。

r3 不包含本次启动修复。补丁本机与开发环境相关回归均为125项、61个子检查通过；Mac隔离实机验证隐藏窗口后重复启动可恢复窗口。r4（run 50515788874）因本机补测发现临时目录系统别名导致测试前置失败，已主动停止；仅修正测试目录为真实路径，生产逻辑不变。独立r5候选继续执行双端原生门禁，并保留原生窗口恢复证据；是否发布以该候选真实作业与资产验收为准。保持r3和旧运行证据不变。图书馆结构化新建及取消尚未实机验收，本轮不重复预约或取消其他记录。

下方保留历史记录。

# 2026-12-20 双端原生构建第三轮（2.1.7）

第二轮 v2.1.7-library-interface-20261220-r2 的 run 50509249259 以 failure 结束，未发布。Linux 全套检查通过：4985 项、31 项跳过、1481 个子检查；Mac 全套 4990 项、26 项跳过、1481 个子检查，app 与 DMG 已创建并验证，随后源码干净门禁失败。Windows 冻结包、普通与 Medium 启动、安装与备用目录恢复通过；Windows 全量预检为 4974 项通过、41 项跳过、1488 个子检查、1 项跨平台测试失败。稳定 latest 仍为 v2.1.6。

源码污染确定来自网站装配回归生成的 story-resources.json.gz，现只忽略这一明确生成产物；未审阅源码及已追踪图标修改仍被严格门禁拒绝。Mac 发行构建使用已提交图标，并移除工作流中重复的第二次全量 Python 测试，完整 Mac 测试仍由正式构建脚本执行。原生 MCP、Office、FFmpeg、签名与 DMG 检查保留，失败时输出工作区状态。

Windows 失败项为 Mac FFmpeg 归档复用单元测试误断言 POSIX 执行位。执行位仅在 POSIX 核验，归档内容、许可、配方与错误输入检查继续在所有平台执行；相对路径统一为 POSIX 表示。定向 123 项、401 个子检查与 Shell 语法、差异检查通过。

第三轮使用独立 v2.1.7-library-interface-20261220-r3 标签，不移动旧标签，不改写旧原生证据归属。最终是否可下载以该轮完整原生作业与文件摘要验收为准。运行日志与失败证据保留在本机项目 evidence/dual-package-20261220；产品 AI 对话、工具时间与回执已复查仍持久保存，本轮没有提交图书馆写请求。

下方保留历史记录。

# 2026-12-20 双端预发布与结构化接口接续（2.1.7）

图书馆查询、预约和取消继续只走固定能力接口，禁止网页 DOM 点击。补充未知新建请求的待审核恢复：完整本人查询读到唯一、日期时段座位一致的待审核记录时，确认已提交但未生效；不完整范围、其他账号或重复目标不能确认，也不重新提交。

新增工具留痕兼容既有注册器：没有可选时间接口时使用本机带时区时间，有效注入时钟保持原值。发布流程修正带后缀候选被误升级为 latest 的问题，临时标签保持预发布，稳定版不变。

前端全量 189 套件、1594 项通过，516 文件格式检查与生产构建通过。后端扩大回归得到 4966 项通过、30 项跳过，18 项失败均为旧工具注册器缺少时钟；修复后这 18 项全部复查通过，相关定向 197 项及 395 个子检查通过。原生 CI 将在同一不可变候选上执行双端全套门禁，不能把源码回归当作安装包已通过。

首轮候选 v2.1.7-library-interface-20261220 的 run 50508766428 因发现上述兼容问题主动取消；Windows 源码导航和 Cookie 往返步骤通过，未发布双端安装包。第二轮将使用独立 r2 标签，不移动原标签或覆盖稳定版。私有构建状态在本机项目 evidence/dual-package-20261220 留存，不随代码发布。

原预约已取消，测试目标的绝对日期仍为 2026-12-20 08:00–09:00；本轮不重复新建该预约、不取消其他记录。真实结构化新建及取消仍需新的明确测试目标。生产登录态、密钥与缓存不因开发验收改写。

下方保留历史记录。

# 2026-12-19 图书馆结构化能力与产品 AI 本地留痕（2.1.7）

本轮按用户要求将图书馆座位查询、预约和取消封装为结构化能力接口。产品综合助手注册查询、预约提议、取消提议三工具；设施流程移除网页控件读取、导航、点击和填写，后端同时拒绝通用及历史网页提议绕过。只查询的指令不开放预约和取消工具。macOS 与 Windows 共用固定同源请求通道，复用本机登录态，凭据不进入模型。

已在本机原项目的 `worktrees/tomorrow-booking` 运行 `desktop_app.py`，通过学习助手真实 AI 对话调用本人预约接口，按用户目标的日期与编号完成只读核验。身份、日期范围与分页完整性均已核实，先前已取消的目标当前不存在；本轮没有发送新建或取消请求，没有操作其他预约。重启应用后仍读到两条对话、两步带时间和调用身份的轨迹及一份应用回执。私有证据保存在运行目录的 `evidence/ai-library`，不随代码发布。此前网页预约与取消记录保留，不能用于证明本轮结构化写接口实机通过。

预约采用官网动态公钥及 RSA/AES 协议，取消使用内部 uuid；预检、本人换号保护、目标状态版本、持久去重和独立回读已实现。未知写结果只查询原目标，明确未提交的预检失败可恢复。待生效、待审核、审核通过、拒绝、结束按官网状态位区分，提交不等于生效。长只读核验指令误入系统配置流程的问题已修复。

验证：本机与开发环境后端 277 项、35 个子检查通过；前端 169 项及生产构建通过。随后精确查询指令与只读工具范围的定向 102 项、100 项及 2 个子检查通过；8 个前端文件定向格式检查通过。macOS 打包配置已加入新传输脚本，Windows 资源门禁同步增加必需脚本。正式安装包没有重新冻结、打包或替换，Windows 本轮不是实机安装验收。结构化新建和取消写请求尚未实机验证，不能由受控协议测试推定成功。

实现说明见 `docs/development/library-capabilities.md`。后续在用户指定且仍有效的精确目标上验证结构化写请求，不对已取消的目标重复提交，不取消其他预约。原开发目录中的其他修改保留。

下方保留历史记录。

# 2026-12-19 项目内取消预约验收

用户要求取消本轮 2026-12-20 08:00–09:00、LC2-E-004 的测试预约。已在同一项目版学习助手原生网页内核对记录、点击取消并确认一次；官网显示“删除成功”，重新查询个人预约列表后该记录消失，其他记录保留。本次与此前预约均为助手逐步驱动应用内网页执行；后台持续监测后自行预约尚未独立实机验收。私有取消回执位于项目 evidence/tomorrow-booking/cancellation-verification.json；不要根据下方历史成功记录重新预约。

下方保留此前阶段记录。

# 2026-12-19 项目内图书馆真实预约验收（2.1.7）

基于 cce4d920，在本机原项目内的 `worktrees/tomorrow-booking` 启动生产 `desktop_app.py`，复用已发布包的同基线前端和原生回调库。已通过学习助手自己的原生网页窗口，完成 2026-12-20 08:00–09:00、主馆二楼 C200 东区 LC2-E-004 的真实预约；官网回执成功，个人预约表逐项回读日期、时段、座位和“审核通过”。只提交一次，其他个人预约和已有监测任务保留。真实回执和源码指纹在本机该运行目录的 `evidence/tomorrow-booking/verification.json`，不随源码发布。

修复输入控件点击时缺少 focus，增加同一 WebView 的 `campus_web_open(mode="window")` 入口；Mac 片段导航完成核对保留请求、会话和导航代际门禁。官方用户信息核验成功后同步本机 sessionStorage，Mac / Windows 最多刷新一次让官网读取新状态，避免接口已登录而页面仍使用旧 token。凭据不进入结果；缺少服务器 token 或写入失败明确失败，旧数据保留。固定 DOM 读取补充安全 iframe / Element UI 几何信息，便于识别弹窗与截断。

验证：26 个 DOM 行为场景；打开窗口相关 48 项 Python 检查；登录和原生宿主相关 113 项检查通过。本机项目最终定向回归 161 项通过、2 项 DOM 测试因缺少本机依赖跳过；对应 DOM 场景已在开发环境验证。本机实测之后仅增加 iframe 诊断 URL 的 2048 字符上限，不改变预约行为。Mac 真实预约已完成；Windows 这轮属于实现和受控回归验证，尚未重新冻结、打包或安装验收。正式安装包仍为此前已发布版本。持续监测后的自动提交适配与官网加密 POST 尚需独立验证，不能由本次官网表单成功推定通过。预约生效后须在 30 分钟内刷卡入馆。

复核脚本 `scripts/verify_native_library_booking.py` 只通过运行中的学习助手执行状态、打开、导航、读取和一次性 ref 操作；不启动独立浏览器，不自动重试写请求。开发接续先从项目运行目录开始；原项目未提交开发内容保留。

下方保留此前阶段记录。

# 2026-12-19 独立网页窗口与界面简化（2.1.7候选）

保留问题清单的10项修复。临时表单与问卷可显式打开独立窗口、关闭后重开或回到侧栏，复用当前网页与登录态，保留草稿；官网用户点击的新页面保留原页面。独立Mac窗口已移除顶部整条自定义工具栏，网页铺满内容区。

前端187套件/1583项、完整lint与生产构建通过。Mac本机隔离原生18项全部通过，覆盖无工具栏、完整页面、同一WebView草稿、关闭重开、真实点击新页、opener、Cookie与退出。Windows新增原生自检已修正宿主注入脚本的用户激活干扰；旧运行未发布，最新同源码双端构建仍待确认。详细范围见docs/development/campus-window-preview.md。

下方保留历史记录。

# 2026-12-19 问题清单全量修复（2.1.7候选）

基于最新 main 合并后的完整 2.1.7，处理用户提供的 Windows 2.1.5 真机清单全部 10 项，保留图书馆监测与全局侧栏。Canvas 修复本地凭据跨进程缓存和客户端轮换，增加真实重新验证；邮箱保留换号保护并明确配置动作；同步附属编译失败不覆盖本轮终态，部分完成正确返回。

作业详情、720×480 小屏布局、原生浏览器坐标与裁剪、预检索课程查询保障、云盘缺凭据入口、知识库未生成/加载失败、资料空目录反馈、Windows 拖放有限恢复均已修改。前端 186 个套件/1575 项通过，完整 lint/生产构建通过；后端定向 175 项/25 子测试和原生相关 172 项/13 子测试通过。扩大回归首次因沙箱本地 HTTP 代理与旧 AST 测试依赖失败，已定位并重跑，不能把中断回归宣称为全量通过。

隔离云端浏览器已核对 720×480：无横向溢出；设置单列；主导航可滚动且设置按钮位于 y428–464 可见区；实际滚动已发生；合成页面无异常。Windows 控件的 1/1.5/2 比例验证属于合成输入，真实 200% 系统 DPI、本人 Canvas/邮箱账户、固定收益证券分析课件数据仍需用户现场回读。构建与发布状态以本轮 Windows Actions 和预发布页为准，不沿用此前 2.1.6 临时包的通过结果。

下方保留历史记录。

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

当前状态与最终安装证据见 本轮验收（本机记录，不随源码发布）。原始只读诊断区分真实任务错误、代码推断与未捕获的请求轨迹；没有把业务“请求频繁”推断为已捕获HTTP429。真实空位、预约成功及需用户补充的信息仍保留正常提醒。下一步按实际使用观察限流后的成功恢复，不通过立即检查反复请求官方接口。

下方保留上一轮及历史记录。

# 2026-12-19 校园设施持续监测迭代（2.1.7本地）

本轮最终本机包为2.1.7，执行文件SHA256为4c993d5387bf18daf14ee82005d096357207601fe2297f097eb5b78324587346；已可逆安装并正常启动。前端21项、最终后端128项及22子测试通过。普通页和980窄侧栏的刷新同行、文字基线与精简说明由前端资源相同的前一安装候选功能回读确认；两次独立UI脚本未全部通过，原始结果保留。最终安装进程94965的默认图书馆座位已实时回读signed_in，同一进程较早的研讨空间回读也为signed_in，全程未重新扫码。详细范围见evidence/verification.json；旧版和学习数据库快照保留。

本轮后续修正：刷新与服务标签共用一行工具栏，统一控件和文字基线，删除重复说明。默认账户启动会私有复用整体校园SSO；图书馆按官方auth/address→authcenter授权链继续，只有auth/userInfo真实返回身份后才标记已登录。备用账户保持独立，网络预检失败可重试，迟到回调和重复探测受代际约束。真实安装及自动衔接结果见evidence/verification.json。

追加界面迭代：跟踪表单保留服务、提醒或预约、中文日历、24小时制HH:mm起止时间、时长和官方位置选择，检查间隔及会议室补充资料收进“更多设置”。座位按馆舍→区域联动，研讨空间按馆舍→房间联动，会议室仅提供真实房间；保存官方ID，旧名称不匹配时保留显示并要求重新选择。查询失败、缺登录或位置列表未读全不能降为任意位置；会议室与研讨空间候选和下拉同限20页×50条，超限明确标记未读全。

校园浏览器侧栏由应用根节点持有，可从非AI页面打开，跨页面切换保留当前网页；关闭只隐藏原生表面，重开复用同一网页登录态。宿主持续上报实际DOM矩形、完整窗口viewport和显示续租；切换profile须隐藏旧profile。Mac和Windows均对认证页测实际宽度，窄栏缩放达到原生下限时保留横向滚动，离屏或零尺寸矩形隐藏。最终全局候选执行文件SHA256为866a8f23b9afd31d17b6797057edca15bf9bd7bb391fb0bd90a93279919aa76c；已完成同包原生跨页面、隐藏重开、调宽、窄窗和登录控件验收，并可逆安装到/Applications/SJTU Learning Assistant.app正常启动。旧应用和两份学习数据库已另行备份，安装后quick_check均为ok；最终事实见evidence/verification.json与evidence/installation-global-sidebar.json。

上一候选2.1.7已在本机完成构建、严格验签和原生8步验收，并正常替换/Applications/SJTU Learning Assistant.app启动。旧版2.1.5及学习数据库备份在/Users/bytedance/Projects/sjtu-app-backups/20261219-campus-217；原开发主线website同期新增改动全部保留，本轮未写该目录。前端1523项、新业务本机91项、兼容修复72项通过；完整边界及首次失败见evidence/verification.json，既有安装事实见evidence/installation-final.json；第一轮安装回执也保留。学校选座当前待登录，未创建真实预约。

用户明确要求自主查询、持续跟踪并在空位出现后提醒或提前授权自动预约。已开发独立查询适配、持久任务状态机、后台调度、通知与内嵌界面；座位和学生中心会议室支持预授权执行，研讨空间支持提醒。同范围创建幂等、未知提交仅回读、换号防护和账户清除撤销授权已加入回归。

本轮源于1b4a8a6，原官网未提交修改保留在另一工作目录。未推送或替换公开2.1.6发行；实际本机打包和安装状态以本轮evidence/verification.json为准。详情见docs/development/campus-facilities.md。下一步按用户提供的真实时间段完成登录后受控预约验收，并补研讨空间成员协议；不能把mock提交算真实预约成功。

下方保留历史记录。

# 2026-12-18 全量2.1.6同版本替换完成（最新）

正式发行源码/标签为 `0ee436852169123c49458e501b6d45d89e5f9f36`，[运行50274115429](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50274115429)、attempt1全部必需任务success。[公开Release](https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.6)包含Win Setup/portable、Mac DMG/ZIP、源码ZIP及5份摘要，共10资产。备份旧7资产后租约替换，transaction=completed、restored=false，tag精确新提交；稳定2.1.5仍a0d4a3c，main仍735f6d4未合并。工作分支正常推送，PC工作区干净；随后仅文档收尾，不移动已验标签。

Linux4495/27 skipped/1453子测试，Windows4484/38 skipped/1463子测试，Mac4498/24 skipped/1453子测试，前端177文件/1496项。文档19份/175链接/2.1.6、生产构建、许可证、当前和发行843提交历史秘密扫描通过；PC/沙箱合并可见846历史另通过。规则未扩大。

新Windows frozen normal clean、corrupt-cache及bootstrap实际主屏/bridge/正常关闭/回收通过；Inno编译及中文空格2次同版本安装、安装后启动、旧配置/学习/非程序文件保留通过。Medium三次初始和GUI为8192非elevated，source/parent/policy不变；未使用lease的false字段不能误判恢复失败。旧WebView2目录真实拒写后actual_userdata匹配可写fallback，history/learning/ACL restored与回收均true。运行库/FFmpeg/ASR/Office/MCP/凭据/本地日志均通过；CI合成账户不能代替朋友学校账户验证。

公开资产匿名下载全部10项，字节数/GitHub digest、4ZIP CRC、5sidecar、源码ZIP提交通过。公开Win主EXE为2c008c58a7508a0f46ed31fa11c8962a65109244cec0cfcce687c3a6d230b4c4，前端c70e85f27d0d59d801ce31c65d6ca73a11d1a7d827da300a79e03a3839c9a592，Mac主程序8745a96c496843b50607a7ea171930e8e4f9803490973a508beb9da16c755d54，与本轮原生报告一致。双端公开PYZ具备loop/knowledge_route/knowledge_evidence/knowledge_wiki/wiki_publication_import。

Mac公开ZIP/DMG另在用户电脑匿名下载，签名、CRC、只读DMG挂载/包树与原生一致；中文空格隔离安装后installed-clean、corrupt-update-cache、corrupt-settings三次AX WebArea/overview可读、退出0、进程/历史/损坏配置保留。未替换日常App或使用生产账户。没有追加Mac拒写数据根或公证验收，不能扩大实际范围。

本轮独立复验的失败留档：匿名GitHub API限流403后使用已认证回读的公开资产清单，资产仍匿名下载且独立git回读tag；Windows ZIP主EXE在根，首脚本只匹配带斜杠路径而漏检，精确根路径复核通过。Mac默认tempdir经/var别名解析为/private/var，私有验证器先以非规范app根比较而误报符号链接越界；114链接全部经规范路径检查在app内，固定规范tempdir后原verify_macos_zip成功。没有改产品或放宽链接边界。日志收集曾对skipped作业请求不存在日志404，改为只收执行过的任务；发布作业本身success。

原生/事务回执在PC `/private/tmp/sjtu-release-216-20261218-final/receipts`；Mac公开包复验在同根 `public-mac/verification.json`；独立匿名下载在沙箱 `/tmp/sjtu-public-216-0ee4368/verification.json`。完整数字见[发行说明](docs/releases/v2.1.6.md)。

同步能增量推进、复用已通过批次，但额度/来源变化/审校失败可阻塞，不承诺等待必然全库完成。生产实测有效覆盖3/345、1 completed/1 partial/9 pending；数据库partial2/59。原MD447项保留。新生产复杂跨文件题failed/300.033秒timeout仍未稳定闭环，简单SQL题completed但173.696秒。双端发行成功不改变这些已核边界。以下全部早期状态/旧版本/SHA只为历史。

# 2026-12-18 旧2.1.6发行记录（历史0de677e）

发行源码/标签固定为 `0de677e04217bd4a734a054296fbf6e6e0de9afa`，完整运行[50202618252](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50202618252)、attempt1全部8个作业success。Release486752485已公开，7资产均uploaded，独立匿名下载全部通过；稳定2.1.5保持，main仍735f6d4、尚未合并，工作分支已推送。文档收尾提交不移动公开标签、不替换发行资产。下面旧记录的“当前”“待验收”只指其当时，不是本轮最终状态。

Linux4460 passed/27 skipped/1453 subtests、前端177文件/1496项、Windows4449 passed/38 skipped/1463 subtests、Mac4463 passed/24 skipped/1453 subtests。19份文档/168本地链接、版本、生产构建、许可证、当前及840个历史提交秘密扫描通过。新TargetInfo测试两项固定指纹误报，仅按7c840cc完整提交/文件/规则/行377与443精确排除；其余规则保持。

Windows真正冻结EXE无参数normal clean、corrupt-cache及bootstrap全部成功，正文、真实bridge、正常退出、自有进程回收通过。Inno实际编译、中文空格路径2次同版本安装、安装后campus/bootstrap/normal启动通过，旧配置、资料和非程序文件保留。Medium三次实际启动成功，父权限/策略保持；controller_policy_lease_restored=false等未使用lease的默认值不代表恢复失败，original_policy_noop=true、policy_unchanged=true按真实范围解释。拒写旧WebView2目录fallback实际匹配可写目录，正文/bridge/历史/学习/真实ACL恢复和回收全部true。FFmpeg、ASR、Office、Wiki MCP、凭据、日志均通过。normal仍2fec0581…、canonical spec仍4083dfde…，旧URL mismatch本轮未复现，未宣称唯一根因确定。

本轮Windows同提交主EXE SHA256 `3d4b822cbd2b5f8ceb96896667bdfc62abaa68c38ddbe0414f2d94b030f59662`、前端 `c70e85f27d0d59d801ce31c65d6ca73a11d1a7d827da300a79e03a3839c9a592`；公开portable回读一致。Windows内部归档17186044569的SHA256 `f401068d70be88d68f49670de74396ee66d1e7be027e5885204afe2187aa57c7`，fallback17186034678的SHA256 `b6c2b83bf504957f82a8bb3b6a0a33714543b58ee8dba45e4ad6d3899028b0f5`，均核digest/CRC。实际归档有build路径前缀，collector按安全相对路径解析；失败的平铺假设只是私有收集器错误，不修改产品或门禁。完整JSON和logs在正确PC `final-0de677e-50202618252`。

Mac本轮自动冻结、签名、DMG/ZIP与原生检查通过，DMG仅一次创建。一次Actions大归档下载调用device_call_timeout、状态未知；只读恢复核对时native-artifact.zip不存在，未计作下载或启动通过，未重复该旧命令。随后在本机独立匿名下载公开Mac ZIP，80,665,667 bytes、SHA256 `d5bb5cef6e5f40878d23913cb028a1d9d33b4538ca11d15dce25479d6c41cceb`，CRC/签名通过。中文空格隔离安装副本的installed-clean、corrupt-update-cache、corrupt-settings三场景AX WebArea/overview均true，退出0、进程回收、合成历史和损坏配置保留；日常安装未替换，production_data_used=false。安装EXE SHA256 `00e252139873d7786bbb0afae7cd7ee0a5902e9de8885e16c91c24a4aecfadd4`。同一公开发行提交的本地回执在 `/private/tmp/sjtu-216-20261218/public-mac-0de677e-50202618252/ordinary/verification.json`。

独立沙箱匿名下载7公开资产，5个主包与2sidecar的字节数/摘要全部匹配GitHub metadata，4个ZIP CRC与2sidecar逐字节核验通过，Setup有有效MZ头，源码ZIP注释精确为0de677e完整SHA、2005成员。回执 `/tmp/sjtu-public-216-0de677e/verification.json`。资产完整数字见[2.1.6说明](docs/releases/v2.1.6.md)，发行链接为 https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.6 。

本地自动Wiki仍只验2025-2026 Spring/回归分析/89989和来源9fce4012b0707a95e2894c6098cd9e75；两次真实模型请求、10页面、cached/worker回收以及全新根缓存重建454字节核验通过，首轮无差异明细的失败回执保持。有效生产覆盖1/345、跨文件最终回答未闭环；447原MD/原件已核保留，两个共享状态文件的并发变化未归因或覆盖。Windows朋友机器的真实学校账户和凭据授权尚未实测。这些边界不因发行成功而扩大。

# 2026-12-18 本地封装通过，完整发行仍需新同轮回执（历史）

本记录时点，正确PC、沙箱和远端工作分支已同步至 `79fe712ae8ffbeca0802c98511852962202206f8`；main未合并。版本仍2.1.6，稳定2.1.5不动，草稿id486752485、资产为空，未公开标签仍绑定5119a99。后续诊断和DMG构建改动不覆盖该候选已有回执。

Mac本地原自动冻结脚本完整通过：前端177文件/1496项、Python4424 passed/24 skipped/1453 subtests，ad-hoc代码签名与资源、Office、FFmpeg、MCP Wiki地图→概念→原MD、凭据及本地日志导出均已核。原本地包应用提交为5119a99；隔离中文空格安装副本三次无参数启动覆盖clean、损坏更新缓存、损坏配置，AX WebArea/概览可读，正常退出0、进程回收、合成历史保留。没有替换日常/Applications安装。

本地包在 `/private/tmp/sjtu-216-20261218/local-package-5119a99/`。ZIP为81,390,267 bytes、SHA256 `a9541ff01de085b07ef010e09c9a8fdd6ae336769b480e35f283994bbe920787`。首次DMG为89,419,099 bytes、SHA256 `1bef55fd415609884b04f603bbdecad2dd11812559d878815b1ff93ed28f2c83`，后因本轮构建器复验已由验证后的新DMG替换，不能继续将首次摘要当作现有文件摘要。79fe712仅修改DMG构建：明确hdiutil Resource busy最多3次重试，每次120秒，其他失败立即拒绝，验证通过后原子替换；未卸载外部磁盘。双环境100项/390子测试通过，本机实际一次创建成功，新DMG SHA256 `54599f247c83a3296ab8beb655451b63433434397d531f56ea1c3ce19485d044`。只读挂载、plist/树摘要一致、包资源、FFmpeg和卸载全部通过，树摘要 `3d02889f914c47d60c2fe18388876bf129060d9007ca286023e20433151b5136`。新DMG里的应用仍为5119a99，不能以构建器79fe712伪称全新同提交冻结。

完整运行[50198412175](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50198412175)，attempt1/SHA5119a99，最终failure。release-checks与windows-preflight成功；Windows全量4410 passed/38 skipped/1463 subtests。Mac全量4424 passed/24 skipped/1453 subtests，冻结、Office及MCP通过，但hdiutil create Resource busy阻断DMG，没有本轮Mac上传。Windows真正冻结EXE及包内资源、ASR、Office、Wiki MCP、凭据、日志和校园WebView2通过；normal clean和corrupt-cache bootstrap通过，正式corrupt-cache失败于page/wrong_target、TargetInfo mismatch=url、initial_blank=false，未读到正文或bridge。自有进程回收。失败在便携ZIP及Inno之前，本轮Setup、Medium和fallback均未执行，不能拼接旧成功。内部Windows归档17182984264的digest/CRC通过，证据在 `final-5119a99-50198412175`。

随后只补被动TargetInfo分类，没有改变normal SHA `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b` 或canonical spec SHA `4083dfde71403f00bb4966cb3ce1870c096bdb6c11005e7c51e0c73a0cc00d94`、权限、请求次数及期限。33定向/196关联通过，旧定向31 failed/2 passed。独立instrumented诊断[50201439717](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50201439717)、SHA7c840cc实际三次启动均成功；三次TargetInfo均预期https、同源、路径/查询精确匹配，正文、真实bridge、正常退出与回收通过，trace dropped/failures=0。其中bootstrap渲染首次about:blank按原期限等待后通过。未复现先前URL mismatch，不能据此宣布其唯一根因解决。回调证据仍partial，第三次错PID过滤32项；成功门禁不证明完整回调记录。诊断不算Release proof。归档17183767322、SHA256 `469a1de2027cb552810c08457ce56695d53550202283e36a5f8a14f410931f01` 已核digest/CRC，回执在 `targetinfo-7c840cc-50201439717`。

最终新根复核447原MD/原件保留，但两个共享状态文件credentials-v1.bin与99_System/Course-Wiki.json变动；原日常App当时仍运行，无法仅据并发存在归因，未恢复或覆盖这两文件。不能宣称全部凭据/Wiki字节未变。生产有效覆盖仍1/345，真实自动编译只验回归分析一来源；下节为本地自动Wiki详细回执。

# 2026-12-18 本地自动编译验收与重新打包授权

用户在收敛后重新要求“本地自动编译：Mac 验收、Windows 原理测试，通过后再打包”。本轮恢复正确 PC 连接，工作区干净，已将 `87f0429111bcab0986bbb67c0c0c1b0cf12f68fe` 从沙箱同步到 `/Users/bytedance/Projects/sjtu-sso-2.1.0`，其他 worktree 保留。以下验收基于 87f0429；后续记录变更仅为文档，版本仍为2.1.6。

Mac 本地关联六文件178 passed/9 subtests。生产设置已开启自动编译与AI。真实后台验收使用原 `DashboardService.start_course_markdown_sync → CourseMarkdownSync → _rebuild_course_wiki`，在隔离副本中复用已就绪的原 MD，不重复生成课件总结。范围严格为2025-2026 Spring/回归分析/89989、`Question-7 课堂.pptx.md`、来源 `9fce4012b0707a95e2894c6098cd9e75`。DeepSeek生成146.151秒、Qwen独立审校10.934秒，两次真实请求；状态 running/wiki → completed，built=1、completed_courses=1、covered_sources=1、pending_sources=0，10页面经当前来源和审校证据核验。重启cached=1、零新增模型调用；自动worker已join回收。

首轮总体字节核对返回false，但私有夹具未保存逐文件差异，无法归因，原退出1回执保留，不能算资料保留通过。随后无API的同目录自动缓存复验454项字节全部保留；再在全新隔离根中复制已验证真实响应缓存，拦截所有HTTP，完整自动构建built=1、发布completed、重启cached=1、454项逐文件核对全部相同、changed_files为空、线程回收。后一完整复验没有新增HTTP或生产Wiki写入，不伪称第二次实时模型调用。私有回执在正确PC的 `local-auto-real-87f0429`、`local-auto-real-87f0429-recheck` 与 `mac-auto-related-87f0429.log`，均位于 `/private/tmp/sjtu-216-20261218/`。

Windows原理验证在Linux沙箱执行：18文件356 passed/6 skipped/100 subtests，非本机socket已禁止；6项独立探针通过，覆盖UTF-8 LF/CRLF、中文空格和长路径、Windows sharing violation有界重试、msvcrt取消解锁/句柄回收、盘符词法、Wiki换行变更失效。隔离秋/数据库2可读来源+1pending仅partial，原MD/PDF字节保留。5项Windows原生ACL/reparse/PowerShell与1项Mac目录专项跳过，不能当作EXE、CLR/WebView2或NTFS实机验收。证据在沙箱 `/tmp/sjtu-windows-principle-87f0429.*`。

上述本地验收已满足进入打包的本轮条件，接着执行Mac本地自动冻结与原有双端发行门禁。原50190985058的Windows fallback失败仍单独记录，未由原理测试消除；2.1.6仍为草稿，2.1.5保持。后续只有取得新同提交原生结果才更新发行结论。下节为收敛时的历史边界。

# 2026-12-18 2.1.6 收敛交接（历史）

用户已要求“收敛”。停止扩展功能、真实模型请求和新发行流水线，只保存当前修复与已核结果。版本保持 2.1.6，稳定 2.1.5 不动，main 仍为 `735f6d44181b1554add30e1a7484da5f864983b3`、尚未合并。最后已核远端工作分支 `aime/1797486194-wiki-retrieval` 与未公开 `v2.1.6` 标签均为 `2eb1448bfcea70a962822ebf71783f7ed42ec787`。Release id `486752485` 仍为草稿，已核资产仅一个 Mac DMG，不能称完整发行。

最后完整运行 [50190985058](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50190985058)，attempt 1、SHA `2eb1448`，已结束且整体 failure。Linux 4397 passed / 27 skipped / 1453 subtests；前端 177 文件 / 1496 项。当前秘密扫描及 835 commits 历史扫描通过。Windows 预检为 1 failed / 4385 passed / 38 skipped / 1463 subtests，唯一失败为配置确认拒绝后 SQLite `database is locked`。Windows 真冻结构建、无参数 normal 的 clean/corrupt-cache、真实 Setup 编译与安装后启动、Medium 均通过；独立拒写目录 fallback 仍为 `page/wrong_target`，没有正文或 bridge，ACL 恢复、历史与学习资料保留通过。不能把其默认 false 的目录字段认作实际路径证据，也不能把其他场景通过扩大为整个包通过。

收尾只修改三个代码/测试文件，另更新交接文档：

- `tests/test_config_confirmation_continuation.py` 对齐生产 SQLite 工厂的 WAL/foreign_keys/busy_timeout，并在 dispose 前有界等待本服务 worker。不是修改产品或仅增加超时。三个新回归在旧夹具全部失败；修复后本文件 8 passed，关联 146 passed / 66 subtests。
- fallback 成功消费器严格接纳 `target_info_initial_blank` bool；失败保留已验证目录布尔值、固定 TargetInfo 状态和固定 `failure_entry`，原 GateError 原样抛出。2 个完整成功红例与 3 个丢证红例转绿，关联 421 passed / 2 skipped / 384 subtests；两个 skipped 为 Windows 原生 ACL 项。
- 没有改变 normal SHA `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b`、canonical spec、权限、查询次数或期限。消费器缺口独立存在，不能解释本轮 `page/wrong_target`；现场究竟来自 listener、job、命令行、userdata 或 TargetInfo 仍未知。收尾修复尚无新同提交 Windows 验收。

最后只读盘点仍为 346 可导航文档、345 分组文档/11组，有效 Wiki 发布 1/345；当前 publication 为 1 completed / 10 pending，build 为 1 completed / 8 failed / 2 pending，另 10 组来源指纹不符。目录未截断，447 个原 MD/原件及生产 Wiki 清单前后字节一致。真实问答闭环只覆盖 2025-2026 Spring / 回归分析 / term27 / 89989，来源 `Question-7 课堂.pptx.md`（`9fce4012b0707a95e2894c6098cd9e75`）；两问各2模型轮，地图→概念→原 MD 1456字符→准确引用，追问 p.2，无关键词调用。项目采用 Wiki 导航、原 MD 核验和明确关键词降级，没有 embedding 向量 RAG。数据库两来源隔离构建与读取通过，跨文件最终回答仍未闭环。

最后仅重放一次原第4次模型请求：20消息/47719字符/4096 tokens，HTTP200、SSE183.613秒、DONE及JSON有效，未复现旧 stream_limit/response_format，但 finish_reason=tool_calls；按授权停止，没有新最终引用答案。已 close/dispose 且进程退出0；错误线程名称过滤不计回收证据。不再发起模型请求。

已核完整日志位于正确 PC 的 `/private/tmp/sjtu-216-20261218/final-2eb1448-50190985058/`，Windows 内部 JSON 归档已核 digest 与 CRC。收尾阶段本机连接连续超时；最后修复保存在沙箱同名工作分支及交付源码快照，未确认同步到 PC 或推送。Mac 最终作业回执另行按公开元数据核验；草稿 DMG 上传不等于 ZIP、双端发布或公开下载通过。下一接手者应先核对工程与源码快照，再做同提交 Windows 复验及完整发行，不移动现有标签、不递增版本。下方均为历史过程，以本节为最新边界。

# 2026-12-18 2.1.6 接续：571e119 原生回执与待验收修复（历史）

当前工作分支为 `aime/1797486194-wiki-retrieval`，已推送 `b6954872323e022b147df22e33d72c11c6a8ea4b`；该提交仅补齐测试中的真实未启动 Window，产品修复仍为 `571e119`。main 仍为 `735f6d44181b1554add30e1a7484da5f864983b3`，尚未合并。`v2.1.6` 标签仍指向 `571e119`，Release 为无资产草稿（id `486752485`）；稳定 2.1.5 未改。后续验收器源码修复与关联验证已完成并冻结，尚无已核最终候选 commit 或新 run，不预填身份，不递增版本。

完整运行 [50185979746](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50185979746)，attempt 1、SHA `571e119`，最终 `failure`，三个发布作业均 `skipped`。Linux 为 1 failed / 4373 passed / 27 skipped / 1417 subtests，Mac 为 1 failed / 4376 passed / 24 skipped / 1417 subtests，Windows 为 2 failed / 4361 passed / 38 skipped / 1427 subtests；失败均来自旧 `test_client_lifecycle` 测试替身缺少 `run_js`，不能把三端完整测试记为通过。补齐真实 Window 后，本地完整结果为 4373 passed / 28 skipped / 1417 subtests，309.79 秒，关联 92 项 / 59 子测试通过；这不替代新的三端 CI。当前秘密扫描通过，834 个历史提交扫描无命中，文档 19 份 / 164 个链接检查通过；最终候选仍须重验。

该轮 Windows 构建成功，以下均属于同一 `571e119` 冻结包的实际结果：

- 真冻结 EXE 无参数 `normal` 的 clean、corrupt-cache 两场景均读到主屏正文、真实 bridge，正常关窗退出 0，自有子进程回收。
- Inno Setup 实际编译用时 19.891 秒；中文空格安装路径完成首装及同版本覆盖（两次安装），安装后 `normal` 的两场景均通过，旧学习资料、配置及资源匹配保留。
- 包内 Office、MCP、credential、runtime_logs、campus 检查通过；独立拒写目录 fallback 恢复通过。原 `normal` 门禁指纹 `a521…` 与 canonical spec 指纹 `4083…` 保持。

唯一原生失败来自 Medium 流程：clean 与 corrupt-cache 的 bootstrap 已通过，第三次 corrupt-cache 停在 `page/wrong_target`，未读到正文或 bridge。三个 EXE 的实际 token 均为 8192、非管理员、非提升，主窗可见；未采到匹配 CLR 事件不证明所有故障均不存在。自有进程已回收，父权限和策略保持。不能由 `normal`、Setup 或 fallback 的通过扩大成整个 Windows 包通过，也不能把缺少页面结果当作 CLR 故障已复发的证据。

当前另已确证 `normal` 验证器的一条独立竞态：目录发现精确目标 URL 后，首次 `Target.getTargetInfo` 返回同 ID、同 `page` 类型的 `about:blank` 即报 `wrong_target`，仅调用一次且仍余 2999ms；原渲染期空白页等待未覆盖这个更早分支。最小源码修复与关联验证现已完成并冻结：在原 deadline 内等待首次同 ID/type 的空白过渡，严格 identity、type 和 foreign URL 失败条件保持，补固定布尔/枚举净化状态，不放宽正文、bridge 或总预算。Medium 只保存精确白名单；发行消费器严格校验新增布尔证据，缺字段、错误类型或 unknown 均拒绝。

最后关联验证为 349 passed / 384 subtests，10.02 秒，仅保留一条旧 ZIP warning；11 项定向用例已完成旧红新绿。真实本机 WebSocket/CDP 验证按空白→精确 TargetInfo→正文→bridge→正常关闭与自有进程回收完成；这是本机协议链路验证，尚待新候选同轮 Windows 原生验收。新 `normal` 文件完整 SHA256 为 `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b`，诊断 pin 已同步，canonical spec 未改；上方 `571e119` 原生回执中的 `a521…` 仍是该旧轮指纹。失败那轮的目录内容没有保存，不能断言该次 Medium 就是空白过渡，也不能声称朋友现场的唯一根因已解决。

原始完整日志在正确 PC 的 `/private/tmp/sjtu-216-20261218/final-571e119-50185979746/`；已核 Actions digest 和 CRC 的 Windows 内部归档在 `/private/tmp/sjtu-216-20261218/individual-571e119-50185979746-windows-release/`。`windows-campus-frozen-release` 归档 SHA256 为 `54c5cab59378e7e72d5d9b278cdbd53924446c912ad64b5515ae149c685f374a`。这些是内部回执，尚无 2.1.6 公开资产或独立公开下载结果。

447 个原 MD/原件、其他 worktree 和日常 Mac 安装保留。生产 Wiki 的已核覆盖仍仅 1/345，回归分析两问的实际来源读取通过；两份数据库来源的 Wiki 构建、独立审校与读取通过，跨文件最终模型回答仍 `failed`，不能扩大成全库问答成功。下一最终候选须同提交完成 Win/Mac 冻结、普通及 Medium 启动、安装与拒写/损坏缓存恢复、资料保留、当前和历史秘密检查，再核公开资产独立下载；源码推送、原生验收及 Release 成功分别确认。

下方全部为历史过程，旧“当前”“下一轮”“尚待”等仅指各自记录时点；最新状态以本节及后续新增的已核同轮回执为准。

# 2026-12-18 2.1.6 候选 16c7e24 的完整回执（历史）

本轮发行候选和未公开 `v2.1.6` 标签绑定 `16c7e247d80478260cae9f4cfe7cdf3e848889f3`，后续诊断沿用原工作分支，main 保持 `735f6d4`。完整运行 [50162470549](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50162470549)，attempt 1，最终 failure；三个发布作业全部 skipped，2.1.6 继续为草稿。

本轮通用检查全部成功：Linux 4243 passed / 27 skipped / 1416 subtests，前端 177 文件 / 1496 项，生产构建、文档、许可证、当前秘密扫描通过，825 个历史提交扫描无命中。Windows 预检全部成功，全量 4232 passed / 38 skipped / 1426 subtests，855.10 秒；源码校园宿主 15 项检查通过，UI 392/392、shutdown_completed=true。Mac 作业 runner_id=0，未取得 macos-26 runner 而 cancelled，没有本轮 Mac 构建或测试结果。

Windows 已冻结真实 EXE，随包 Office、MCP 和校园浏览器自检通过；MCP 实际完成合成地图→概念→原 MD 及越权拒绝。普通无参数 clean 场景首屏、正文、bridge 通过，关窗再次 `normal_close_failed`：message=1、Wait=0、active_processes=0、退出码读取成功但为 3762504530（0xE0434352），尚余 104406ms，自有进程已回收。Setup、Medium 和拒写目录恢复均未执行；不能称本候选 Windows 包通过或拼接旧轮成功。

本轮证明文件拖放改造尚未解决整个主窗关闭异常；具体 CLR 类型和栈仍未知。新增采集器返回 unsupported_context 的确证原因是 windows-release 未初始化自身开始时间，错误地只在 windows-preflight 设置；不同作业的 GITHUB_ENV 不共享，空 --since 在查询前失败。已补齐实际作业时间和五种上下文错误分类，缺上下文仍保留 PID/CLR 退出确证；独立冻结诊断已接入 always 采集、normal_report 包装解析及真正冻结目录保留，范围文件另行写入，不遮蔽已有诊断。关联 213 项、3 子测试通过，编译、YAML 和差异检查通过。独立诊断不作为正式 Release proof，尚待真实执行，tag 在取得证据期间保持。

该诊断块已推送 d11a6e9，独立运行 50167003944 取得 Windows runner，但在冻结前的 FFmpeg 复用失败：固定旧 ZIP 摘要 3452e595… 与同版本替换后的正式 2.1.5 包不符；原检查正确拒绝未知字节，不能删除摘要校验。实际官方 asset 893993652、公开 ZIP 和 sidecar 及 PC 匿名下载一致为 c8d6da5b28738adc21278b08d2d54970b04098ac8ec3bc458c02cebe1fe44f6d，82,188,515 字节；沙箱另一次匿名独立下载同 SHA、完整 CRC 通过，六个固定文件唯一且两份构建配方与当前源码逐字节一致。已最小更新核验后的固定摘要，继续保持原生 verify_ffmpeg；旧 pin 首次提交在 01:33:51Z，正式资产同版本替换在 04:32:36Z，此后 pin 未更新，构成确证时间线。该轮 CLR 采集已 query_completed=true、时间/平台有效，但 EXE 未生成或执行，normal 报告缺失，空事件不证明产品无故障。内部回执已核 Actions digest，位于 `/private/tmp/sjtu-216-20261218/clr-context-d11a6e9-50167003944/`。

固定归档修复已推送 97e013d，关联 216 项、3 子测试和当前/827 提交历史扫描通过。独立运行 50168122113 真实通过原生 FFmpeg、原 spec 全冻结及 Windows manifest，但正常启动门禁在原 110 秒内未匹配目标页面：trace 9.468 秒已匹配主窗、10 秒真实可见、29.015 秒 owned listener，target 一直 pending；最终 app_shell/bridge/real_readback 均 false，清理后 active=0。报告 stage=window 是循环中的原有错误位置，不代表主窗没有出现。CLR 查询完成、时间与平台有效、已知 PID=1，events=0；该轮没有进入正常关窗，不能证明之前 CLR 异常已解决。真正冻结目录与净化 JSON 已通过 Actions archive digest 验证，留存 `/private/tmp/sjtu-216-20261218/clr-context-97e013d-50168122113/`，archive SHA c31672522ba66a1b7d8233eeccb4cad7ef265dd9cb97ee6c690ebbf99c7cc57e。

当前只读复核未发现可确证的 URL 规范化错误：产品与门禁共享生成器及 index 字节 SHA，独立诊断已使用同一 CI 调试租约。已补充复用原 /json/list 响应的净化 target_catalog，区分空目录、about:blank、路径/构建标识/type 不匹配；不增加 HTTP 请求，不改变匹配、原正文/bridge要求和期限。244 项、3 子测试通过；真实本机 HTTP 验证每次只有一个原目录请求、滴流保持原期限，observer/parser/logger失败不改变结果。超过32条不扫描、精确匹配计数 null，8行输出截断有准确 omitted 计数，normal 原 SHA a521401a… 保持。此被动诊断尚待新 Windows 原生目录分类，不据此猜测或扩展产品修改。Windows 主窗 CLR 异常和此独立 target 超时分别记账。

该观测已推送 b833c40，独立运行 50170665874 最终 failure，原生 FFmpeg、全冻结及 manifest 通过。这轮实际目录为空→10.890秒 about:blank→11.406秒中间页→11.625秒精确 HTTPS/path/query 预期页，正文、bridge 和真实回读通过；没有规范化或截止时间放宽。正常关窗仍 0xE0434352，message=1、Wait=0、active=0、尚余98125ms。匹配本次 PID=824 的 .NET Runtime 1026 记录 System.NullReferenceException，已净化两帧 Python.Runtime.Invoke，另有1异常类型/7帧尚未识别，不能据此确定唯一函数。采集与句柄关闭成功。内部 archive 摘要6d551c98a7cbc399cda9abcbd28c5437ef19597eb6df485c7385eb4218c1b800 已核验，JSON在 `/private/tmp/sjtu-216-20261218/clr-context-b833c40-50170665874/`。本轮转场成功不解释上一轮独立 target 超时，也不替代完整 Release。

另已独立复现并最小修复两个 loader 缺口：旧非目标 completion 在目标 NavigationId 未捕获时推进 rendering，导致目标失败被忽略；同步 native report 阻塞时错误HTML尚未排队。现在 completion 必须匹配已捕获目标 ID，原有错误HTML daemon先排队再报告，关闭检查和线程启动失败独立保留。两红例旧源码失败，35项/18子测试及4文件105项/83子测试通过；真实生产 report 配合受控 MessageBox 验证阻塞时 HTML 已出现。未新增线程，30秒预算和严格正文/URL/bridge保持；已进入同步 MessageBox 的线程不可强制撤销，尚待新 Windows 原生验证，不宣称解决旧 CLR。

历史扫描 b833c40 的一条命中已核验为 target_catalog 脱敏断言中的固定十六进制序列，非凭据；只添加准确提交/文件/规则/行362的指纹例外，828提交复验无命中，没有放宽目录或通用规则。

精确 CLR 观测已补固定 vendor owner/method，区分 MethodBinder/MethodObject/MethodBinding/Dispatcher/Finalizer 与 Control.Hide/SetVisibleCore/Form/Application，以及固定 Reflection 异常；未知 owner/method 和动态泛型类只计数。未修改 desktop 主窗关闭或原正常门禁，normal SHA仍保持；关联255项/3子测试通过。与上述两 loader 修复联合10文件365项/110子测试通过、当前扫描和文档通过，尚待下一次真实冻结。整合初测旧DesktopStartup的7条用例被继承代理的InvalidURL抢先阻断；干净b833基线同环境也7失败（102通过），仅在测试子进程移除代理后当前110项/107子测试通过，确认外部测试环境影响。产品代理配置、trust_env及全部断言保持，原生CI使用其真实环境；两份对照日志在/workspace/ws1/startup-216-*-context.log，自己的临时基线worktree已移除。

bea3dfd 的独立运行 50173331407 仍为 failure：真实冻结、manifest和原生FFmpeg通过，11.125秒内到达精确HTTPS/path/query页面，正文、bridge及实际回读通过；正常关窗message=1、Wait=0、active=0，但退出仍为3762504530（0xE0434352），尚余98500ms。匹配PID=7440的1026事件确证System.NullReferenceException，已识别Python.Runtime.MethodBinder.Invoke、MethodObject.Invoke、MethodBinding.tp_call，另1异常类型与6帧未知。三帧仅证明Python进入managed绑定，不能据此确认NRE来自反射调用的方法、Dispatcher或最终卸载；没有Control/Hide/Finalizer确证帧。内部归档SHA256为0b5fcc2ca0b6201e1b96ee2333b6c315192e2e24f7d4bd54582c40094889a1b5，净化回执在/private/tmp/sjtu-216-20261218/clr-context-bea3dfd-50173331407/。本轮为release_proof=false，不替代完整发行，tag保持16c7e24。

下一独立instrumented诊断只在同目录临时spec增加runtime hook，canonical spec及normal原SHA保持。正常vendor模块exec后、事件订阅前包装4个固定关闭回调，不提前导入或改变CLR初始化；记录进入/返回/异常和固定Python帧，异常对象裸raise。固定32条/64KiB/8帧，按PID在原清理前读取最新8条，坏记录/错PID/截断分别计数，无hook明确unavailable。scope明确instrumented_frozen_diagnostic和release_proof=false，不进入普通产品。专项7文件279项/3子测试通过，编译/YAML/diff检查通过；尚待真实Windows取证。

58828f3 的独立instrumented运行50176555443已完成，仍为failure。当前PID=2592：on_closing进入/返回，on_close进入，hide进入/返回，clear_user_data进入/返回，最后on_close正常返回；10条记录无异常、无坏记录或错PID，保留最新8条故omitted=2和partial。本轮否证这4回调直接抛出Python可捕获异常的假设，不能据此修改它们或声称整个CLR生命周期正常。正文/真实bridge回读通过，关窗message=1、Wait=0、active=0，退出0xE0434352且剩83766ms；当前1026仍NRE及3层managed绑定入口。下一取证转向回调返回后的线程和调用。归档SHA256为4f527c0d6003d261171440b57b5b80c60c81c1bea78c6154e1a8e346a6731bb9，净化回执在/private/tmp/sjtu-216-20261218/callback-58828f3-50176555443/；830个历史提交扫描无命中，tag保持16c7e24，不能将instrumented包作为发行证明。

下一窄取证仅独立hook在on_closing启用3.12全线程trace，on_close返回后记录已确认managed调用前行/return/exception，限定JS桥回复→Window.evaluate_js→EdgeChrome.Invoke、Application.Run/Thread.Join、webview.start及desktop清理/drop关闭。两次固定线程帧快照、零新增观察线程；已有trace则保留并明确跳过，threading.excepthook转发原处理器。32条/64KiB保留最近记录，sequence及omitted同步，输出最新8条；100事件回归正确保留69-100、输出93-100、遗漏92。CLR只另识别InternalPythonnetException、InvalidAsynchronousStateException及3个固定类型转换方法，不保存原异常消息、类型参数、locals或路径。专项7文件284项/3子测试通过，编译/YAML/diff通过；全线程trace有调度扰动，仍为instrumented且release_proof=false，尚待本轮真实取证。

24eab87的独立运行50179652950仍为failure：clean已完成正常退出及空白SQLite核验；corrupt-cache正文和实际bridge通过，message=1、Wait=0、active=0，但退出0xE0434352且剩74077ms。两场景最新8条均main的desktop_app.run_desktop_app清理3815至3828行，最后3828 returned，证明该主函数正常返回后仍发生异常。当前PID=1520的1026精确识别InternalPythonnetException和NRE，帧为ReflectedClrType.GetOrCreate×2、Exceptions.SetError及3层managed绑定，unknown types=0/frames=3。28/32条固定记录均无坏记录或错PID，但最新8策略丢掉早期两次快照和非main调用，omitted=20/24，不能由缺少这些输出推断后台线程已结束。下一读取须优先保留快照和非main位置，仍保持有界净化，不能猜改主清理。归档SHA为fb4f5fb0f435205b7d5c9a6c93fbe1157e46f10d3f122b7355445cf2e807597d，回执/private/tmp/sjtu-216-20261218/exit-trace-24eab87-50179652950/；831历史提交无命中，tag保持，未成为正式发行证明。

下一最小reader仅调整输出优先级：context仍8条，优先2次快照及最近6条非main/异常位置，不足再补main。全部有效、PID匹配、严格序号的≤32条/64KiB记录在原Job清理前保存独立sidecar，监管目录回收前重校验并保留至artifact；不扩大runtime观察。固定原异常marker只识别准确的Failed to create Python type for System.ComponentModel.InvalidAsynchronousStateException字面，近似和动态type不匹配，不输出消息。专项7文件290项/3子测试通过，清理前sidecar存在另有定向验证，编译/YAML/diff通过；本轮尚待Windows执行，普通产品与原期限不变。

a1e64fc的独立运行50181973357仍在clean关窗failure，PID2664，正文/实际bridge通过，message=1、Wait=0、active=0，退出0xE0434352且余94827ms。完整净化sidecar已保存32条、遗漏4、坏记录与错PID均0：snapshot12中两条业务线程位于util._call:241，一条原生JS调用位于edgechromium.evaluate_js:126→Window.evaluate_js:483→util._call:250，STA为winforms.create:669。之后仍有非main的util250→Window483调用/489返回；主清理期间seq30-34又有一轮JS回复，最后main的desktop3828 returned。由此确证关闭阶段业务/JS回复仍活跃，不能把晚回的Window调用正常返回当全部native continuation结束。CLR仍InternalPythonnetException/NRE及6个已识别转换/绑定帧；准确InvalidAsynchronousStateException marker为not_observed，原异常类型未确定，不可反推无原异常。归档SHA7127e493f2b7a344fd4b5b86f2ab5b1c7b7d9bb35d4dc42e3841f5c04d6e3ff3，回执/private/tmp/sjtu-216-20261218/exit-evidence-a1e64fc-50181973357/；832历史扫描无命中，tag保持16c7e24。本轮开始仅Windows窗口级调用生命周期和有界Task路径修复，仍待源码/真实冻结验证，不宣称唯一朋友现场根因。

产品修复已冻结：WindowsWindowLifecycle在create_window后安装本窗口公开调用guard，同步before_show安装native.browser.evaluate_js适配器；保留原Window JSON/Promise/JS错误包装正文。接受FormClosing后拒新调用、唤醒在途，取消退出保持使用；UI BeginInvoke→有界Task状态轮询，不注册Python CLR continuation，fault/cancel不读Result，未ready的公开方法等待也可取消。main finally优先收回本窗口调用；已提交WebView2 Task没有取消API，不声称物理撤销。29项新行为回归与桌面关联共116项/77子测试通过，涵盖5并发、迟到回复、未ready取消、JS语义和失败恢复。直接执行当前5.4旧函数的红例确证无限semaphore、失败Result读取、释放前callback异常；原Window closed后仍进入GUI一次，新路径同场景通过。两处发行源码指纹与缺失新模块拒绝回归已补齐，发行关联107项/356子测试通过。编译/diff/当前扫描/文档通过；尚待独立审阅、真实未插桩冻结包及完整同轮Win/Mac验收，tag未动。

10个修改文件已独立并行审阅；两条P2均修复：Task先确认IsCompleted，再检查IsCanceled/IsFaulted，最后读成功Result，避免转态间隙误读；测试夹具嵌套finally保证close断言/flush失败仍发sentinel并join UI。两条原实现确定性红例分别误读失败Result和泄漏非daemon UI线程；4条补充回归绿，最后关联120项/77子测试通过，Task fault/cancel的Result读取数为0。发行证明和文档组无其他明确findings；原生冻结、同轮双端安装/恢复/公开下载仍待执行，未用源码测试宣称退出问题已原生解决。

同轮日志和 JSON 已在正确 PC 留存：`/private/tmp/sjtu-216-20261218/final-16c7e24-50162470549/`；各内部 artifact 的 Actions archive digest 与 CRC 已核验，原生失败回执在 `individual-16c7e24-50162470549-windows-release/`。稳定 2.1.5、其他 worktree、447 个原 MD/原件及日常 Mac 安装保留。下方“当前”仅为历史过程，以本节和后续新候选完整回执为准。

# 2026-12-18 2.1.6 原生关闭故障接续（历史）

工作分支已推送至170c242，main仍735f6d4，版本固定2.1.6、发行仍草稿。标签5d703ac完整运行50155324810最终failure：Linux4170 passed/27 skipped/1414 subtests、前端177文件/1496项、文档/许可证/当前扫描及822提交历史扫描成功；Mac冻结前后均4173 passed/24 skipped/1414 subtests，App/DMG原生门禁成功。Windows源码宿主在host_core原20秒失败，后续全量未执行；Windows冻结后clean主窗/正文/bridge已通过，但正常关闭CLR异常，未进入Setup/Medium/fallback，不得冒用旧轮原生结果作为本候选成功。

关闭诊断已取得确证：SendMessageTimeout返回1、Wait返回0、Job active_count=0、退出码读取成功，但主程序3762504530（0xE0434352）；尚余103780毫秒，说明本次不是期限不足、窗口消息发送失败或零时等待误判。真实回执位于/private/tmp/sjtu-216-20261218/native-5d703ac-run50155324810/windows-normal-startup.json。CLR异常类型和栈尚未取得，不能据退出码断言唯一模块。

源码宿主高权限检查两次失败（50155324810、50156304551），第三次170c242短程50158512093的旧高权限检查全部15项通过。新增Medium源码诊断真实token正确、父权限/策略保持、Job回收，但在TOKEN/FINAL回读阶段report_unavailable、退出2，尚无有效Medium页面结果。正在修复诊断器自己的安全bootstrap及Windows短名/真实目录身份核验，缺回执不能算通过，也不能据此归因产品目录权限。

代码审阅确证Windows file-drop初始化在关窗后仍可能继续、pywebview5.4每次同步JS调用的局部semaphore未被原窗口关闭信号解除。已实现仅供file-drop的UI BeginInvoke→ExecuteScriptAsync→有界Task状态轮询替代此路径，关闭拒绝新提交和late注册，fault/cancel先判断而不读Result；拒绝退出保留功能。关联89项/77子测试通过，实际新冻结包未验。已提交的ExecuteScriptAsync没有撤销API，不能据源码测试宣称全部CLR资源已释放或worker就是唯一故障根因。另已实现只读本job时段、精确应用1000/1026 CLR事件采集，不存原日志正文，不改变发布条件。完整诊断专项303项通过，文件固定后复验仍303项通过；整合前全量因旧指纹已加载而出现14项resources_changed，4206项通过，原失败日志保留，不计为最终完整成功。全部修复与诊断合并后需同版本完整双端验收。

稳定2.1.5、其他worktree、447原MD/原件、日常Mac安装保留。下面各阶段“当前”指当时历史过程；当前结论以本节及后续同轮结果为准。

# 2026-12-18 2.1.6 最终门禁接续（历史）

版本固定 2.1.6，工作分支 `aime/1797486194-wiki-retrieval`。产品与验收器候选 `021daeb520230324367f6cb07a0d4384a31fab0b` 已推送，main 未合并。正式 2.1.6 仍为草稿，稳定 2.1.5、其他 worktree、447 个原 MD/原件及日常 Mac 安装保留。下面历史过程的“本轮未推送”等描述仅对应当时阶段。

完整运行 [50149969160](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50149969160)，attempt 1、同 SHA：通用检查成功（Linux 4154 passed / 27 skipped / 1414 subtests，前端 177 文件 / 1496 项，文档与许可证检查、当前秘密检查及 821 提交历史扫描无命中）；Windows 全量 4144 passed / 37 skipped / 1424 subtests。Mac 实际获得 macos-26 ARM64 runner，冻结前后两轮分别 4157 passed / 24 skipped / 1414 subtests，279.26 秒与 242.92 秒，冻结 App 与 DMG 原生门禁成功。

该轮 Windows 冻结和 Setup 构建通过，新增 Medium 实验失败，整个运行保持 failure、发布跳过。真实六条 initial/gui 令牌回读均 Medium/非提升/非管理员；clean 首屏、桥接及正常退出通过，corrupt-cache 第三次启动已到 close，最终 `normal_close_failed`。消息失败与非零退出当前被合并，尚不能认定产品崩溃或验收器误判。拒写 WebView2 目录恢复独立通过。上一同源码运行 50143984419 的 Windows 全部门禁成功、Mac 未取得 runner；不得拼接两轮作为最终完整发行。

当前候选 Mac ZIP 已经按 Actions archive digest、内层 sidecar、CRC 及同源码 job 身份下载核验，SHA256 `50a96f18d6ce2b1d4e334905e358fdcafd9a3aa1beb2c01d361875220e071cda`。隔离中文空格路径原子安装、真实无参数首屏、损坏更新缓存及损坏设置恢复均通过：AXWebArea/概览可见，正常 Cmd-Q 退出0，主进程回收、合成历史保留，原安装未替换；红色关窗保持后台按既有产品行为验证。证据 `/private/tmp/sjtu-216-20261218/ordinary-final-021daeb-50149969160/verification.json`，此包尚未公开，不声称公开资产验收。

关闭诊断已补齐，专项323项通过、关联发行177项/388子测试通过：在原生调用点留存固定阶段、即时返回/Winerror、真实退出码和已完成 bootstrap/DOM/bridge；保留2秒消息、8秒排空、110秒总预算及退出0条件。下一候选仍须完整同轮双端验证。实际工作流公开资产契约为五个原包加 Mac ZIP/source ZIP 两份 sidecar，共7项；原生三包摘要另受公开 digest 和同轮内部 sidecar 核验。独立公开下载验证器已按当前代码校正，不沿用十资产假设。

# 2026-12-18 2.1.6 深度迭代（历史过程）

本轮整合提交 b6656e3 已推送工作分支；最终后端 4091 passed、28 skipped、1414 subtests，前端 177 文件/1493 项，构建、文档、许可证、当前秘密检查与 807 提交历史扫描通过。Mac 原生专项 76 passed、18 subtests；复用正式配置两次 deepseek-reasoner 首正文验证约 4.9/4.3 秒，Canvas 单次首批验证约 218 毫秒、1 门、仍有后续页，设置与凭据 SHA 保持。只读验证未同步课程资料。

首轮草稿原生 run 50112623664 绑定 b6656e3，尚不能作为最终发布结果。追加修复前端失败冷却原本仍等待四小时以及手动检查未重排计时器的问题，新增断网自动恢复、手动重排、服务端剩余冷却三项交互验证。继续同一 2.1.6 候选；以最终提交重新执行双端门禁，旧候选通过项不计为最终提交完整成功。

fb20867 的 run 50113440037 中 release-checks 成功；Mac 全量前端为 1495 passed/1 failed，失败在取消回执正文出现后立刻同步断言父组件按钮已恢复。父组件由异步 effect 接收状态，断言改用原有 waitFor 等待实际按钮 enabled，原条件、默认期限和重复请求断言不变；三文件 22 项与 lint 通过。该轮不能发布，最终提交重新绑定 tag 和双端流程。

本地 fb20867 另完成独立 PyInstaller/ad-hoc 签名、资源/FFmpeg/Office检查；隔离中文空格路径原子安装、无参数启动、损坏 updates/status.json、损坏 settings.json 三种情况均见真实 AXWebArea、概览/Canvas 和截图，正常 Cmd-Q 退出码0、自有主进程已回收、合成历史资料保留，损坏设置另存 .corrupt。证据 `/private/tmp/sjtu-216-20261218/ordinary-installed-v8/verification.json`。红色关窗为产品既有后台隐藏行为，初次验证器错误期待其直接退出，未当作产品缺陷；记录只代表本地冻结候选，不替代最终 CI 包。测试未替换 /Applications 安装，也未使用生产资料。更早 v1-v7 验证器失败回执保留。

用户确认 Windows Setup 安装正常，直接 EXE/便携方式启动存在现场问题。本轮沿用工作分支并行审阅同步通知、Canvas 已配置引导、AI 连通性和 Windows 启动。版本只升一次到 2.1.6；源码、原生验收、公开发布分别记录，失败不增加版本。所有其他 worktree 和生产资料保留。

# 历史开发与发行交接

## 2026-12-17 第二阶段 Wiki 检索接续（历史）

当前公开版本仍为 **2.1.5**，main 起点为 `735f6d44181b1554add30e1a7484da5f864983b3`。本轮工作分支 `aime/1797486194-wiki-retrieval`，正确本机工程 `/Users/bytedance/Projects/sjtu-sso-2.1.0`；原工作区干净，其他工作区保留。完整变更、来源范围、真实轨迹和剩余验收见 [第二阶段记录](docs/development/wiki-retrieval-stage2.md)。本节覆盖历史 217/345 的当前覆盖假设，不覆盖 v2.1.5 已完成发行的历史证据。

已确认原 main 真实问题仅预取 Wiki 目录，随后关键词检索并多次读取 MD，没有读取地图/概念。新链路强制课程范围→地图→概念→source_ids→原 MD，记录降级与指纹，避免目录完成假象；自动同步防止 Wiki 长期饥饿，状态按当前发布核验。生产 346 个文档、345 个 Wiki 分组文档；数据库 15 旧批次的 10 个 completed 均失效，实际恢复 0，不能冒用旧发布。447 个原 MD/原件字节保留。

源码与真实隔离验证、Mac 新冻结包和 Windows 原生验证分别记账；本轮没有推送、创建 PR 或替换 Release，也未替换已安装应用。最终全量3934 passed/28 skipped；回归分析真实两问均completed、各2轮，实际地图→概念→1456字符原MD，447原文件及生产Wiki清单保留。两份真实数据库来源隔离构建/独立审校及地图→概念→原MD通过，但跨文件最终问答分别stream_limit、缓存重验response_format，仍failed；原文件保留，生产清单并发变更单独留档。Mac最终候选冻结/签名/资源/MCP/Office及隔离首屏通过；定向5项通过。Windows本轮新EXE/Setup与原生安装启动仍未验，Mac普通安装/发行亦未验；后续按同提交双端验收决定发行。私有正文/配置和模型请求只保存在 `/private/tmp/sjtu-wiki-20261217/`，不进入仓库。

## 2026-12-16 2.1.5 发布（本轮）

接续分支 `aime/1796044800-sso-210`，源码版本 2.1.5。修复 Windows 发布 preflight 的测试可移植性：CRLF 测试夹具改为 LF，POSIX 文件模式断言与 mkfifo 用例按平台跳过。发布文档同步到 2.1.5，`v2.1.5` tag 触发 Release。本机安装版仍为 2.1.4，未替换。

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

## 2026-12-14 长输入与缺失回复修复（历史）

接续干净 HEAD a19e245adc32279b270eac8b879365071bf61578，分支/origin保持。源码本地提交01217dfe07222bead0482afe934dbebda3d6f865与41e7285d44f0edb54ecb08534d8b7995c36396e5，版本保持2.1.4；未推送、未云端部署。交互Agent独占View/API及对应测试，界面Agent独占Markdown/Bubble及对应测试，主Agent独占Composer及其测试、整合、Git、安装和四份维护文档。所有协作者已冻结，不覆盖其他工作。

确认并修复：完成结果空/缺字段丢失已有流式内容；完成后会话列表刷新失败被视为发送失败；长草稿绕过textarea限制；语音状态遮蔽发送错误；Markdown无局部失败保护。4000 Unicode码点限制保留超限全文并阻止发送；长或深Markdown以可展开原文呈现，保留正文。异常完成仅读取原任务，保留已有正文/轨迹，不自动重发；有界持久化最多20组task/session ID，不存正文。新问题仍可发送。真机另发现历史仅有user消息，新增缺回复提示及执行记录入口，运行中或已有异常提示时不重复。

先做失败回归，再修复。最终前端160文件/1291项、lint、tsc -b、Storybook类型、仓库外生产构建、文档链接/版本、秘密模式、186生产依赖许可证与diff检查通过。初次类型检查发现新增附件夹具缺summary/tags，补齐后通过；未放宽断言/超时。后端未修改、未重建，不将旧后端/Node/HTML验收计为本轮结果。

复用当前后端，仅替换已验证前端；签名严格验证、ZIP解包逐字节核对和安装隔离启动自检通过。最终正常/Applications安装App的278个前端文件与构建一致。实际鼠标/键盘打开原历史，缺回复按钮可见并打开执行侧栏；真实粘贴4001字禁用发送，4000字复制回读长度一致且发送恢复，测试草稿已清空，未点击有效发送或执行问卷。第一轮另验历史快速切换及删一字恢复。11配置文件SHA不变，现有资料线/数据库保留；两次安装新产生的旧App副本均已自动清理。

回执：/private/tmp/sjtu-long-input-20261214/verification-final.json、native-final.json、full-test-final.log及install-final/mainline-installation.json。正常软件验收与合成回归分别记录；本轮未另跑HTTP/直接file。现场日志/当前内存样本不足以证明原始峰值内存耗尽，原始空结果上游成因仍未确定；修复不宣称恢复历史未保存的回答。Windows与触控未验。限时防休眠作业结束后移除，不永久修改节能设置。

## 2026-12-13 安装版引导与历史备份清理（历史）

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



## 2026-12-08 本机下一轮多Agent消融（历史）

用户明确要求“本地多开agent进行下一次消融测试”。主Agent及三个实际启动的worker均先在本机执行五项Git检查并阅读指定五份交接文件；固定路径/顶层为/Users/bytedance/Projects/sjtu-sso-2.1.0，origin为https://github.com/Augety-silence/sjtu-learning-assistant.git，沿用aime/1796044800-sso-210。起点655bfffbf9c66b4c50c684e5579cdfdc2db0e2bc，初始工作区干净；保留此前全部工作。11个源码/测试文件已仅本机提交为 **7acbc167867bcdffcaeb0172954ef70f3c65a17c**，源码保持2.1.4。

### 唯一责任与实际结果

所有Agent知道共享同一代码库；没有覆盖/回滚他人工作，子Agent不操作分支/索引/暂存/提交/推送。目录搜索、源码读写、Git及验证全部在本机执行，没有仓库镜像或另建源码目录。主Agent独占共享Git和四份现有维护文档；其他人冻结后才统一全量与提交。

|负责人|唯一修改文件|确认结果与针对验证|
|---|---|---|
|local_ablation_shuiyuan|shuiyuan.py、tests/test_shuiyuan.py|RPC返回后再次检查取消，先于授权标记/结果发布；author_role与错误category做字符串守卫，畸形数据降级。新增7项，基线7 failed/37 deselected，修后7 passed；水源关联102 passed，生产Node12/12。|
|local_ablation_frontend|AIBrowserPanel.tsx、useCampusBrowserBridge.ts、对应AIBrowserPanel/campusBrowserLifecycle两测试|既有操作上下文与请求序号阻止旧账户及同账户旧导航覆盖地址/错误；既有挂载队列带owner，旧站点/隐藏后错误不注入当前面板，当前平台失败仍反馈。新增9项；首批基线4 failed/16 passed，序号前另2 failed/23 passed，最终五文件45 passed。RPC参数、权限、并发容量和timeout不变。|
|local_ablation_runtime|agent_runtime/loop.py、tests/test_agent_interruption_repair.py、tests/test_tool_definition_budget.py|模型或首工具耗尽整轮时间后不再执行后续工具；已完成结果保留，剩余调用逐项配对并记录rejected/timeout/0ms/未执行。新增超时2项，基线2 failed→修后通过；另2项确认既有动态目录执行守卫有效，不计为新缺陷。关联七文件183 passed/8 subtests。|
|主Agent|desktop_learning_service.py、tests/test_desktop_learning_service.py；PROJECT_HANDOFF、STUDENT_PRODUCT_ROADMAP、开发README与ablation-regressions|某个退役Canvas关闭异常后仍尝试其他自有客户端，保留首异常及既有Pan finally/借用对象所有权；新增2项基线2 failed/11 deselected（后续close调用0次），修后Desktop/assignment22 passed。整合、全量、维护及本机Git。|

本批共新增22项行为回归（13 Python/9前端），其中2项是已有动态工具保护的正向验证；没有将所有新增用例说成缺陷。实际检查重点为水源Python/传输与分页取消、社区Hook/统一侧栏/校园浏览器桥接；runtime完整检查ai_tasks.py、external_mcp.py、tool_budget.py，局部检查loop预算/重试/执行/来源停止及tools外部结果。主Agent检查desktop客户端退出、office_workspace/office_preview全文与campus_web导航/下载/退出片段；Office及其他只读候选未确认新增缺陷，不改它们。该范围不代表全仓每行均已审查。

### 受控消融证据

消融仅在独立进程内AST/运行时patch或仓库外Vitest transform移除防护；不临时回退共享生产源码，不写源码镜像。使用隔离HOME、稳定Path.home、null keyring与合成传输/时钟，不读真实配置/凭据，不发送付费模型、校园写操作或论坛内容。

- 水源三个防护分别移除，检出3 failed、2 failed、2 failed；对应RPC后取消、role类型与category类型，共享文件不变。
- 前端同时移除上下文/序号/挂载owner保护，7 failed/18 passed；仅移除序号2 failed/23 passed。四个生产/测试文件前后SHA256一致。初版保护误吞主动切平台打开失败，先补保留反馈用例再修操作owner，最终通过。
- AI工具超时守卫单独移除，2 failed/11 deselected；运行时不记录failed_web_tools来源，动态重装保护2 failed/10 deselected。正常动态2 passed/10 deselected，证明原执行保护有效，原先“目录重装可绕过执行限制”的候选已收回，不改目录/权限源码。
- desktop关闭异常先在未改生产源码时2 failed，确认退役异常使其他自有客户端close未调用；修后独立只读复核通过。Pan自身异常覆盖Canvas异常为原有finally语义，未改变；借用对象不关闭。

回执均仓库外：/private/tmp/sjtu-local-ablation-20261208/及/private/tmp/sjtu-local-ablation-655bfff-frontend/。后端full回执target-dd4f73ffde8740e3bb7c5adb7d2ff669/result.json；前端full回执frontend-bc5709bde9264158b319c51962a09066/result.json；前端消融ablation-summary-combined/serial及final-source-identities记录保持。runtime最初预先import消融模块出现anyio assertrewrite警告，仅记录为runner现象，未改timeout/skip或断言。

### 本机完整验证与安装边界

- 后端完整pytest：**2956 passed、936 subtests passed、1 skipped**，137.06秒（隔离runner138.83秒），保留既有两个警告。所有新共享核心修改已纳入本轮full。
- 前端完整：**110文件、827项通过**（runner172.35秒）；Biome374文件通过；TypeScript+生产构建20.72秒、Storybook类型7.65秒。
- 同仓库实际dist/index生产CSS的无窗口WebKit CLI通过（3.41秒），从dashboard-web正确cwd执行，8类复合内0框/外1px、普通字段与14px箭头保持。真实focus()为false，焦点用等特异性模拟，不冒称新源码原生键盘焦点已实机验收。
- Python许可证、186个npm生产依赖许可证、三项许可证行为测试、秘密扫描、diff检查通过；8个既有非UTF-8文件未作文本秘密扫描。维护链接/版本在最后文档提交前再次检查。
- 正常/Applications/SJTU Learning Assistant.app本轮后只读回读仍PID8821、版本2.1.4，保持2795f4b已安装验收基线。没有更新安装包、登录/配置或另开小验收；本轮新源码7acbc16尚未实装，旧正常授权/原文/焦点/P0付费AI证据不归到新源码。
- 在途单个工具仍依赖其自身既有超时结束；新AI边界阻止预算耗尽后续工具，未新增强制打断副作用机制。Windows实机、新源码真实水源/全部其他业务实机均未扩大结论。

### 本机提交与接续

主Agent仅提交11个本批源码/测试文件及上述四份现有维护文档；没有真实配置、依赖、日志、临时消融文件、截图或构建产物。本批三个worker均冻结释放；水源worker额外只读复核主Agent关闭修复通过。最新维护HEAD由包含本节的提交和本机git rev-parse HEAD回读定位，不自引用猜测SHA，也不将维护SHA当作安装源码。

按用户上一指示，本轮无GitHub/CI请求、fetch或push，远端历史记录仍按上节暂停前身份保留，本轮新代码未宣称同步云端或CI成功。本机工作区在维护提交后实际核对；后续从本机7acbc16源码与对应维护HEAD接续，正常安装仍独立保持2795f4b。

## 2026-12-08 本机基线锁定（最新用户指示）

用户最新要求“先不弄云端，保证本机基线进行”，覆盖此前继续云端收尾的安排。本轮停止CI监控和后续GitHub请求，不取消/重跑远端任务，不推送最终维护提交；继续固定本机仓库和正常应用基线。后续以本节和下节实际本机证据接续，不将未完成云端任务阻塞本机使用或视为成功。

本机重新实际五项核对：顶层/路径为/Users/bytedance/Projects/sjtu-sso-2.1.0，origin仍https://github.com/Augety-silence/sjtu-learning-assistant.git，分支仍aime/1796044800-sso-210，维护提交前HEAD为b42f7b3b93835e61f9448c538a184eab6038e1d4，仅本批五份维护文档未提交。正常/Applications/SJTU Learning Assistant.app仍运行PID8821、版本2.1.4；主程序/index/生产水源transport与精确2795f4b候选包重新SHA256比较全部一致，76个前端assets重新比较76匹配、0差异。没有重新安装、改变登录/配置、启动独立验收窗口或重复付费AI。

本机基线生产源码为2795f4b749f44102ad7f7346044ef0e273c432e8，测试修复为b42f7b3b93835e61f9448c538a184eab6038e1d4；两提交差异重新核对仅tests/test_video_slide_cache.py。完整本机测试、构建、实际正常软件读取/原文/焦点/生命周期已完成，详见下节，不将此前计数当作本次新测试。本次收尾仅提交五份现有维护文档；最终本机维护HEAD由包含本节的提交和git rev-parse HEAD定位，工作区在提交后回读。最近已完成的远端回读仍为b42f7b3（当时0/0），此后按用户要求暂停联网核对和推送，维护提交仅在本机；云端恢复另按后续用户要求执行。

## 2026-12-08 截图反馈修复：复合输入、原文与全局图标（历史）

用户实际截图补充：搜索框内又套一圈输入框、社区原始来源点击出现“请求包含不支持的参数”、全局同类分享图标需换小箭头。已在唯一固定主仓库完成源码 **2795f4b749f44102ad7f7346044ef0e273c432e8**，原origin/分支正常fetch/merge/push，无并发新增远端提交，无强推。保留此前5ed8700及其他工作，版本仍2.1.4。

### 唯一责任与修复

- 主 Agent 独占本批12个源码/测试/CI文件：AIBrowserPanel及其test、AssignmentsView、CampusWebView、MessageReader、SettingsView、ShuiyuanPanel、TranscriptDetailDrawer、DriveBrowser、DriveSelectionActions、ui-2.css、.github/workflows/ci.yml。原文有URL用既有campus_web_navigate(action=url)，无URL登录仍用campus_web_open；8组件内11个来源/外部打开/真实分享视觉位改ArrowUpRight，明确CSS14px，文本/ARIA/事件保持。复合输入生产CSS回归加入现有macos-app步骤，仍7jobs。
- shuiyuan_frontend_ai 独占 v2/design.css、v2/control-focus.css、dashboard-web/scripts/check-input-cascade.py 三文件；没有新增配置、登录或依赖。默认输入selector从(0,5,1)降到(0,2,1)，仍覆盖同优先级且更早的生产preflight，保留普通字段8px/10px内边距；8类复合外壳承担单边框及填色/边色焦点，内层border/radius为0且透明，避免内外双圈。
- shuiyuan_backend 本批仅独占 tests/test_shuiyuan.py，新增4项真实DesktopBridge到CampusWebService受控回归：原open多url先拒绝且不访问Browser/认证；主题、回复及slug原文走navigate并保留secondary。没有放宽desktop校验或修改认证核心。
- sidepanel_source_review 只读枚举9个带框复合搜索实例及浏览器地址，确认社区/MCP同根因；正文/预览/档案单输入未统一去掉边框。确认ExternalLink8个、Share2三个视觉位及全局SVG18px覆盖size属性的根因；不重复此前3项已resolved侧栏审查。
- 主 Agent 独占4份维护文档、最终验证/正常应用更新与全部共享Git。frontend仅操作仓库外受限AX helper进行正常应用验收；所有Agent知道共享代码库，未覆盖/回滚他人修改。

### 分开的行为、构建、安装证据

原文前端集成回归旧实现1 failed/8 passed，修后9 passed；后端4项及关联77 passed/22 subtests通过。旧源码真实无窗口WebKit发现社区/地址/MCP内border1px/radius7px，不是重复DOM；旧焦点报告受仓库外/回归runner的Python字符串反斜线处理影响，不能引用为聚焦证据，修为raw字符串后重新通过。无窗口DOM focus()实际false；焦点CSS采用等特异性selector模拟，不能冒充正常App原生焦点。

本机最终Python **2943 passed、936 subtests passed、1 skipped，281.19秒**；前端 **110文件/818项**（107.56秒）、Biome374文件、TypeScript及生产构建（16.52秒）、Storybook类型通过。源CSS及实际生产dist/index引用CSS同一WebKit CLI均通过：8类内border/radius0、外1px、内背景透明，独立input/textarea1px、radius7px、padding8px10px，select保留旧radius5px/padding0；正文/档案单输入1px，箭头14×14。首次生产CLI因主Agent运行cwd为仓库根目录而exit2，仅改命令cwd/CI working-directory后通过；没有修改测试断言或重复全量。秘密模式、文档与diff检查通过，8个既有非UTF-8文件未文本秘密扫描。回执/合成HTML/截图均仓库外，无可见验收小窗口、nonPersistentStore、无凭据读取。

精确2795f4b已构建并更新正常 **/Applications/SJTU Learning Assistant.app**，版本2.1.4、PID8821。PyInstaller30.39秒，签名/bundle/FFmpeg/Office/ZIP及解包回读通过；正常Quit前AX确认AI idle/草稿空/无附件。旧包备份，正常Quit关闭两个同正常安装路径的进程，强杀禁用且尝试0，其他应用实例0，配置/登录保留。主二进制/index/生产水源transport及76个前端资源与候选包全部SHA256一致。未升版本、正式Release、上传安装包或移动标签。

### 正常软件实机与独立视觉复核

精确2795f4b正常App（PID8821）实际服务器返回connected、authorized=true，生产Broker socket属于正常安装应用。话题两页20+10共30个唯一ID、跨页重叠0；回复20+20共40个唯一ID、重叠0。标题/作者/时间/原始来源字段存在，38/40条有正文，空正文没有伪造。这是实际已授权只读结果，不是缓存、jAccount状态或模拟传输。

同一正常窗口列表20→27；切换执行轨迹/浏览器/社区阅读后27保留。首主题显示15条回复、16个来源入口，打开原文后返回及切页签仍16个；返回列表仍27。真实点击原始主题后，官网host及topic/post身份一致（允许官方canonical slug），浏览器phase=loaded、embedded且visible，原生参数错误弹窗0；before_target_match=false，证明本次实际导航，不只dispatched。没有读取官方WebArea/AXValue、回传原始URL或凭据。

499px和319px侧栏内搜索真实原生焦点均确认同PID/同元素，区别于上述无窗口CSS模拟；没有改搜索词、发送按键、发起AI任务或论坛写操作。最终正常App前台保留约500px社区阅读，AI idle、草稿空且无附件。仓库外回执normal-broker-stats-8821.json、normal-original-source-navigation-8821.json、normal-list-lifecycle-summary-8821.json及normal-final-lifecycle-summary-8821.json保存于/private/tmp/sjtu-shuiyuan-refactor；真实内容截图不提交或发布。

fresh独立impeccable_finish_reviewer检查5张有效截图后disposition=ship：入口/顶部页签/连续列表/14px箭头及499px、319px排版一致，无重叠或横向溢出，无material fixes，停止继续微调。impeccable_documenter唯一修改docs/development/DESIGN.md:281三段组件说明并释放责任；front matter和PRODUCT未改。既有颜色/Activity尺寸/焦点历史漂移与已知位置缺sidecar作为旧边界保留，不生成新规则或文件。此前helper的AX选择、受限URL读取与前台截图门禁错误纠正后完成，不归为产品缺陷。

前轮33cbcf7付费deepseek-chat原句/60回复/862字仍只按原SHA保留，本批不重复付费AI查询；AI loop本批未修改，新源码以真实Broker与正常UI证据验收读取和来源能力。Windows水源实机、纯媒体理解及其他业务实机没有扩大验收；全量契约测试已覆盖既有兼容面。

### Windows测试修复与暂停前云端状态

2795f4b的CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/48036036793 最终completed/failure：Windows测试job147372935719为1 failed、2910 passed、33 skipped、934 subtests（585.33秒），Windows App skipped；Mac App成功且新生产CSS/原生桥接/MCP/UTF-8/artifact步骤通过。唯一失败test_video_slide_cache.py::VideoCheckpointTests::test_corrupt_binary_checksum_does_not_block_slides_pdf_recovery为PDF CreationDate/ModDate跨秒差异，失败时后续断言没有执行，不能称原完整测试通过；无native crash。该失败保留，不借前一个5ed8700/run48030053210七job成功代替本批。

shuiyuan_backend获唯一文件责任后只修改tests/test_video_slide_cache.py：局部patch PdfImagePlugin.time，不patch全局time、不改生产语义/timeout/skip。受控6次PDF时钟读取（前4次00秒、后2次01秒）在旧测试稳定1 failed/2 deselected；固定本用例时间后1 passed/2 deselected，关联14 passed/5 subtests。完整PDF bytes比较保留，另核对单页、恢复缓存不重复render、只下载一次及64位checksum。测试修复提交b42f7b3b93835e61f9448c538a184eab6038e1d4已正常推送，和2795f4b唯一diff为该测试文件，生产及已安装正常App仍精确对应2795f4b，不重复安装。

最终测试CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/48039235293 严格headSha=b42f7b3b93835e61f9448c538a184eab6038e1d4。暂停前最后已观察到5jobs success：Linux2940 passed/4 skipped/936 subtests（152.20秒）、Windows2911 passed/33 skipped/934 subtests（763.66秒）、前端110文件818项以及licenses、secret-scan。Mac queued（steps为空），Windows App in_progress（最后安装Inno Setup）；本次Mac最终结果及新CSS gate未知，不能声称七项全部完成或成功。后端Agent已终止监控单元并释放责任，停止后未发起云端请求，也未取消/重跑任务。该记录为暂停前历史状态，不继续追踪。

本批最终仅本地提交五份既有维护文档（PROJECT_HANDOFF、STUDENT_PRODUCT_ROADMAP、开发README、ablation-regressions、DESIGN）；真实配置、依赖、日志、截图、临时回执及构建产物留仓库外。最后维护HEAD由包含本节的提交与本机完整SHA回读定位；不将维护SHA冒充安装源码或测试CI。固定路径/唯一origin/原分支保持不变，按最新用户指示暂停fetch/push与云端核对，当前维护提交不宣称已同步GitHub。

## 2026-12-08 水源独立重构与统一辅助侧栏（首批5ed8700）

用户新增要求“不抄别人的代码，要重构”，将 AI 右侧浏览器与执行轨迹合并，顶部切换，并重构不协调的社区阅读 UI；正常应用验收授权持续有效。固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0、origin https://github.com/Augety-silence/sjtu-learning-assistant.git、分支 aime/1796044800-sso-210 保持。起点 b109dfb8c352b956a308c042c6deb37b09acc7c8；源码提交 **5ed8700f67968c6e19ca6a4f7843b70ea37dcb75** 已正常提交、fetch/merge、push，保留前序工作。版本仍2.1.4。

### 唯一修改责任与实际结果

每个 Agent 开始前实际核对仓库顶层、origin、分支、HEAD 和工作区；所有人知道共享代码库，子 Agent 不操作分支、索引、提交或推送。

|负责人|唯一责任文件|完成结果|
|---|---|---|
|主 Agent|AIChatView、AIWorkspaceSidePanel、AIBrowserPanel、AIChatTracePanel、AIExecutionCard、ai-browser.css、useCampusBrowserBridge、useResizablePanes；AIChatView、AIWorkspaceSidePanel、AIBrowserPanel、AIExecutionCard、PageMotion、performanceChat、useResizablePanes 测试|一个辅助侧栏入口，顶部执行轨迹/浏览器/社区阅读；首次访问后保留浏览器，隐藏时停止挂载心跳及原生可见状态；复用宽度/resize体系，修边界及旧拖动闭包|
|shuiyuan_frontend_ai|ShuiyuanPanel.tsx、shuiyuan.css、useShuiyuanReader.ts、ShuiyuanPanel.test.tsx、useShuiyuanReader.test.tsx|提取有界读取Hook，隐藏取消/忽略晚到、恢复重验授权、profile隔离、列表/主题滚动保留；紧凑连接状态、连续列表、中文时间、来源角色、统一Button与样式作用域|
|shuiyuan_backend|shuiyuan.py、shuiyuan_transport.js、test_shuiyuan.py、shuiyuan_transport.cjs|统一list/search分页输出与Python游标校验；拒绝半游标、跳页/跳读与矛盾has_more，过滤畸形来源记录；保留读取上限和四个只读工具|
|sidepanel_source_review|只读复核，无修改文件|发现消息入口未切tab、隐藏Portal、缩窗/拖动宽度越界；主Agent补回归修复，最终三项resolved|

主 Agent 另独占维护文档、跨模块验证、正常应用更新、Git 与 GitHub同步。源码共24文件；子 Agent 已停止编辑后进行完整验证与提交。

### 独立实现与认证边界

Dela 仅为前轮功能/协议参考，本轮未引入其源码或新依赖。参考提交 b3c162c08491ab72f368ee6c49e1077e842db90c（GPLv3）使用 Electron/RSA User API Key/read-write授权与postIds续读；本应用使用 Python Service、既有共享WebKit会话、只读RPC与stream offset。两份本仓源码与Dela api.ts的至少40字符精确行交集为0；这是有限文本核对，不能证明绝对没有任何派生关系。统一接入复用现有认证、浏览器、工具权限与组件，没有另建登录系统。

保留官方真实接口/会话证据及四个只读工具；jAccount登录不等同水源授权。恢复可见时重新查询水源实际授权后恢复读取，分别处理未登录、过期、无权限、网络与空结果。页面及论坛文字均作为不可信来源数据；没有发帖、回复、点赞、私信或删帖。

### 本机模拟/行为、构建与安装结果

- Python：2939 passed、936 subtests passed、1 skipped，131.53秒；隔离HOME/null keyring/稳定Path.home，未使用真实配置。水源新增10项Python/2项Node行为回归，旧基线9 failed/24 passed及1 failed/11 passed，修后关联118 passed/22子测试、生产Node12/12通过。
- 前端：最终110文件、817项全部通过（100.33秒），Biome374文件、TypeScript与生产构建通过（14.65秒）。组件/Hook26项、跨侧栏关联91项、最后宽度关联9项通过。完整验证保留既有课程、邮件、云盘、问卷、MCP、Office与AI契约。
- 行为证据：旧双入口回归失败；隐藏浏览器旧实现5秒内心跳3→8，修后停止；前端新增15项先补行为用例，其中首批5项旧实现失败。复核修复先复现3项，消息fixture首次使用错误会话已纠正，受控暂时恢复主Agent单回调后真实复现并finally恢复原字节；补拖动边界回归先失败再修复。既有原生/Windows/前轮测试边界保留，不放宽原测试上限或跳过。
- 许可证、秘密模式及diff检查通过；8个既有非UTF-8文件未作文本秘密扫描。测试、安装回执和真实内容截图留仓库外，不提交配置、凭据、帖子正文、依赖或构建产物。
- 精确5ed8700构建：PyInstaller28.46秒，ad hoc签名、bundle、FFmpeg、Office、ZIP及解包回读通过。正常App更新前AX证实AI idle、草稿空且无附件。
- 正常 /Applications/SJTU Learning Assistant.app 已正常Quit、备份旧包、原子更新并启动；版本2.1.4，PID96302，独立实例0，强杀禁用且尝试0，既有配置/登录保留。主二进制、index、生产水源transport与候选包SHA256相同，76个前端资源全部相同。未签发Release、上传安装包、递增版本或移动标签。

### 实机、视觉与GitHub收尾

首批安装现由当前2795f4b正常软件取代，实机、独立视觉复核与最终维护身份见本页当前截图反馈修复节；不可将旧33cbcf7正常AI结果归到新界面。前轮正常deepseek-chat真实原句与60回复/862字总结证据保留，对应33cbcf7；本批不重复付费AI查询。

新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/48030053210 精确headSha=5ed8700f67968c6e19ca6a4f7843b70ea37dcb75，最终completed/success，七job全部success。旧run48019019068现七项全部success，只对应33cbcf7。最后维护提交仅含现有维护文档；完整维护HEAD由包含本节的提交、git rev-parse HEAD及origin/GitHub回读定位，不改变安装或CI对应源码SHA。

## 2026-12-08 正常应用水源验收（前轮33cbcf7）

用户明确要求“在我正常软件验收，不要单独开小验收”。此前独立源码验收实例已关闭，不能以其 needs_login 结论判断正常应用。现使用 /Applications/SJTU Learning Assistant.app，保留现有配置和登录存储，实际水源服务器返回 connected、authorized=true；已复用正常应用登录，无人工登录阻塞。

固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0、origin https://github.com/Augety-silence/sjtu-learning-assistant.git、分支 aime/1796044800-sso-210 保持。源码提交33cbcf7ae81ee02d41c7be9b1a5a24505226de58已正常推送并实装；起点19cc7f62081d6cd38f04c472e49e5b88480fc178及此前全部工作保留。收尾五项核对HEAD=33cbcf7、工作区干净。最后维护提交只含四份既有文档；完整维护HEAD由本节所在提交、git rev-parse HEAD及origin/GitHub回读定位，不改变源码、安装或CI对应SHA。

### 正常验收发现与修复

正常软件第一次真实查询已能搜索/读取，六轮预算耗尽却只返回“继续读取最后一部分内容。”，没有总结，不能记作P0成功。33cbcf7仅在水源读取scope按持久预算预留最终总结一轮；末轮禁工具和续页，不增加原六轮预算，拒绝末轮工具调用及过程句，保留来源/未读范围。前端删除将匹配回复时间误标为主题创建时间的重复展示。

|唯一负责人|源码/测试文件|实际完成|
|---|---|---|
|shuiyuan_backend|sjtu_learning_assistant/agent_runtime/loop.py；tests/test_shuiyuan_agent_loop.py|新增11项行为回归，基线6 failed/15 passed，修后关联184 passed/2 subtests；已停止编辑，后续仅只读CI监控|
|shuiyuan_frontend_ai|dashboard-web/src/components/ShuiyuanPanel.tsx；dashboard-web/src/test/ShuiyuanPanel.test.tsx|新增不同主题/回复时间回归，修改前失败；组件11项及关联8项通过；正常UI辅助脚本及显示检查留仓库外|
|主Agent|PROJECT_HANDOFF.md；STUDENT_PRODUCT_ROADMAP.md；docs/development/README.md；docs/development/ablation-regressions.md|整合、完整回归、正常应用构建更新、真实模型/UI验收、维护与全部Git操作|

各Agent先核对固定仓库五项身份，同仓库分责，未回滚他人工作；子Agent不暂存、提交、推送或切换分支。初次接入责任及Dela参考精确SHA见首次接入历史段；复用该协议/校园浏览器/认证/工具注册路径，未另建同用途系统。

### 本机模拟、构建与安装

固定源码完整后端2929 passed、936 subtests passed、1 skipped（126.85秒）；前端单worker108文件、794项通过（124.41秒），保留原单项上限。Biome370文件、TypeScript、生产构建、Python/npm许可证、秘密模式和diff通过；8个既有非UTF-8文件未作文本秘密扫描。历史前端两轮full失败及独立84项通过保留，不以本次成功解释其未证实根因。

后端本批首轮2928 passed/1 failed，仓库外隔离runner在测试清空环境前后HOME不一致；仅调整测试进程Path.home()保持同一隔离目录，未改生产或测试源码，完整复跑得到上述2929结果。Python只借 /Users/bytedance/Projects/sjtu-learning-assistant/.venv/bin/python 的既有依赖，cwd/PYTHONPATH固定主仓库，未使用历史目录源码；实验为隔离/private/tmp HOME、合成配置及受控传输。

按正常软件验收要求，从33cbcf7在仓库外构建、验证并更新正常应用。bundle ID io.github.sjtu-learning-assistant、版本2.1.4、正常进程PID73926；旧包正常Quit后备份 /Applications/.SJTU Learning Assistant.app.backup-2cdee83a5e2d42a09f15f01c03f0aa11。无强杀、配置/登录存储替换或独立验收实例。包SHA256 e35f9f4d08f01479236e5a80b4f21ddfafab5bc55d5ec111f469587d1b7a8f2c。复用主仓库dist/ffmpeg已验证7.1.3依赖，未使用dist内旧2.1.0 App；签名/bundle、FFmpeg、Office及隔离原生启动通过。回执在 /private/tmp/sjtu-shuiyuan-normal/local-build-33cbcf7，不提交Git。

### 真实站点与正常软件P0/P1

正常应用现有AI输入框通过真实键盘/发送按钮发送“水源关于高数复习的建议”，使用真实deepseek-chat。任务c7075d1a-b1b5-4a7c-8a70-4dafe4e81201、会话487d481d-f878-40f2-9f0a-90ff752520b5，UTC 08:29:25至08:30:54，任务/trace均completed，共6次模型调用。第一次状态调用rejected/error，后续connected/authorized=true；保留首个失败，不把认证过渡状态误判为正常登录丢失。

两次shuiyuan_search返回20/7项，三次shuiyuan_read读取同一主题前三页、每页20条累计60条回复，均ok/authorized=true；non_community_tool_count=0。最终回答862字，含1个水源主题原链接、标题、作者、时间及未读范围提示，有实际复习建议，已不是过程句或登录解释。凭据仅在现有本机认证层使用，未进入模型上下文、截图、证据或Git；论坛正文始终作为不可信数据。

P1在同一正常应用PID60858已实机显示20条话题，续页后24条去重话题/原链接；生产Broker两批20/10条、分页游标与来源字段完整且授权成功。最新PID73926右侧主题详情有1个原始主题、15个原始回复按钮；2026-12-08T08:40:21Z正常窗口话题来源入口从20增至26，全部enabled，“读取更多话题”仍可用，AI idle、草稿空。仅激活现有App、返回列表和点一次更多，未发送新AI任务。此次AX仅计数，未读主题ID，不以20→26单独证明去重；去重依据为先前Broker/受控回归。正常窗口保留话题列表，detail/list/more统计回执为normal-final-ui-detail-33cbcf7.json、normal-final-ui-list-33cbcf7.json、normal-final-ui-more-33cbcf7.json。不再发送重复付费AI任务。证据仅为统计及来源字段存在布尔，normal-final-answer-proof.json/normal-ai-result.json等留 /private/tmp/sjtu-shuiyuan-normal，不纳入Git。

### GitHub与剩余边界

33cbcf7对应新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/48019019068 ，headSha精确一致。当前python-tests、frontend、licenses、secret-scan、windows-pytest五项success，macos-app与windows-app in_progress；最终状态按下方回执补录。旧250fccd/run48007048072七项成功，不归到33cbcf7。正常应用真实授权/P0独立于CI，不把Windows测试/构建当真实水源登录验收。

本批只读，无发帖/回复/点赞/私信/删帖；版本2.1.4，无正式Release/发行标签变动。纯媒体楼层仍仅保留文字/链接。取消/分页上限/超时/权限沿首次接入；课程、邮件、云盘、问卷、MCP、Office和一般AI兼容以当前全量回归为证据。剩余未单独真实验收的其他业务/Windows水源能力保持边界，正常Mac水源登录和P0不再是阻塞。

## 2026-12-08 水源原句独立实例验收（历史，已由正常应用接替）

用户要求直接本机验收“水源关于高数复习的建议”。固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0、origin https://github.com/Augety-silence/sjtu-learning-assistant.git、分支 aime/1796044800-sso-210；本批起点5c60026776ee328cf2ba50ea43e7770f05a6fc37，五项核对时干净。最新修复源码250fccdf4a3a3be8d0c44027d9917c44699e36a4已提交/正常push，保留起点后全部工作，版本仍2.1.4，不替换已安装应用或发行。

实际已装 /Applications/SJTU Learning Assistant.app 的2.1.4包内manifest没有shuiyuan_status，与新源码有功能差异，不能仅凭版本号判断接入已安装。新源码另外漏识别没有检索动词的原句：shuiyuan_intent和campus_intent在本机均返回None。frontend_ai唯一修改campus_intent.py与test_shuiyuan_ai_tools.py，去掉学科/检索动词白名单，保留纯导航、配置与直接写意图边界；主Agent唯一修改test_shuiyuan_agent_loop.py，补原句与“水苑高数怎么复习”的工具/来源集成回归，独占Git与维护文档。backend Agent仅负责仓库外真实验收runner/临时启动壳，无主仓库修改。所有Agent先五项核对、同仓库分责，不覆盖或回滚他人工作。

新增17意图回归和2项loop集成：基线分别9 failed/24 passed、2 failed/2 passed；修后关联85 passed。本机完整后端2918 passed、936 subtests passed、1 skipped、2项既有警告（124.36秒），原规模/超时/跳过保持。固定cwd/PYTHONPATH和隔离HOME，借现有依赖解释器及既有隔离runner，不使用历史源码。前端源码未改，当前生产dist index SHA256 ab54b10cb476ffc7286a519428d8e6af8117da71b115c81d37f79763d0b57a81用于实际原生UI；前端全量/lint/类型/生产构建的独立证据见本批精确源码CI，不能借首次接入旧run作回执。

实机实例通过仓库外临时.app从固定源码启动真实React/pywebview与DesktopBridge/DashboardService/AgentLoop，没有替换已装包。模型和校园会话只经已有本机认证层在进程内读取，凭据不进入模型上下文、截图、日志或Git；DB/配置投影/Broker/用量实验均在/private/tmp/sjtu-shuiyuan-acceptance/profile，禁后台调度、同步和实验checkpoint回写真实认证缓存。采用实际runtime root/profile的生产CampusBrowser及正常restore，状态仍须水源服务器独立核验。

实验启动预检两次失败均单独保留：全局默认deepseek-reasoner与用户会话deepseek-chat不同，初始错误的模型相等断言已删除；验收计数包装为plain function导致pywebview未暴露invoke，改为绑定方法并通过实际pywebview反射测试。两项均只改仓库外runner，不改生产源码、不将启动字样当通过。随后固定源/四工具/生产UI/真实invoke均实际验证。窗口背景document.hidden=true使既有生命周期隐藏浏览器，激活源码窗口并触发现有resize/visibilitychange后正常心跳挂载，原生状态native_embedded=true、official_login_host=true、document_hidden=false；没有改生产生命周期或强制绕过可见性规则。

真实界面模型菜单“DeepSeek Flash”在源码映射deepseek-chat，已实际选中。通过原AIChatView输入框/发送按钮发送原句，生产任务completed，真实chat_model=deepseek-chat、原句保存匹配，全部3工具调用为shuiyuan_status两次和campus_web_open一次；从未过滤的真实trace派生non_community_tool_count=0，未走公开搜索。实际回复可见、提示登录、没有公开搜索解释或“需要我打开”反问。没有读取到社区正文，也没有主题引用，本次仅验收了原句路由和真实未登录处理。

当前真实WebKit状态needs_login/authorized=false，已从校园下拉入口打开并在AI右侧实际嵌入官方jaccount页。已明确请求用户在“水源本机验收 · 源码”窗口右侧完成官方登录；登录后须重新核验水源授权，再重跑原句，验证shuiyuan_search/read、作者/时间/原链接和P1结构化阅读/分页。不能把已登录Chrome、模型任务completed或原生官网可见当真实正文验收成功。用户完成前不提取凭据、不循环重开登录、不发真实社区内容。实验只保存统计/来源字段布尔，证据在仓库外；验收实例有30分钟生命周期、受控关闭和两轮AI发送上限。

新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/48007048072 ，head_sha=250fccdf4a3a3be8d0c44027d9917c44699e36a4；2026-12-08T15:22:14+08:00回读status=in_progress，已成功6项（python-tests、licenses、frontend、windows-pytest、secret-scan、macos-app），剩余windows-app，不是最终全部成功回执。源码250fccd推送后工作区干净；最后维护提交只含四份现有文档，不改变这份已全量测试/真实原句验证的源码。

## 2026-12-08 水源首次接入（历史代码批次）

固定主仓库 /Users/bytedance/Projects/sjtu-sso-2.1.0，origin https://github.com/Augety-silence/sjtu-learning-assistant.git，分支 aime/1796044800-sso-210。起点完整SHA 685b8bed1f07b458e92e7644b7ea0923ce7f857e，本机/远端一致、工作区干净；已保留e39d685及以后其他人的全部工作。每个Agent先执行五项Git身份核对并读取交接，主Agent独占共享Git。

实际启动shuiyuan_backend和shuiyuan_frontend_ai。后端唯一负责shuiyuan.py/transport/native_self_test、campus_web.py/automation/macos、desktop.spec和test_shuiyuan.py/transport.cjs；前端Agent唯一负责AI tools/presets/campus_intent、manifest/general技能、AIBrowserPanel/CampusBrowserScreen/CampusWebView/ShuiyuanPanel及样式、useCampusBrowserBridge和专属回归。主Agent唯一负责loop.py、desktop_app.py、test_shuiyuan_agent_loop.py和现有维护文档，整合跨模块验证及提交同步。子Agent不暂存、提交、切换、重置或推送，未覆盖他人修改。

Dela参考精确SHA b3c162c08491ab72f368ee6c49e1077e842db90c：src/sjtu/shuiyuan/main/api.ts、agent的status/list/search/read-topic/read-posts与view的ShuiyuanView/TopicReader。该项目GPL-3.0；本项目MIT，依据功能/协议观察独立实现，没有复制GPL源码或迁入其RSA user-api-key授权、写操作、项目导出或私信功能。

接入使用既有校园WebKit同源GET和本机认证存储，经CampusWebBroker/Client到生产transport；模型不读取Cookie、密码、密钥或验证码。新增status/list/search/read四工具、自然“水源/水苑”路由、严格只读范围和后台generic community action拒绝。列表与搜索有页内offset，次页同时使用next_page/next_offset；主题按去重post stream续读、消费隐藏/删除/缺失位置。18秒原生总AbortController、25秒RPC、5秒锁等待与有界socket取消，处理401/403/429、过期、错误、空结果、晚到和卸载。AI工具层按现有预算裁剪正文并保留来源与游标。前端复用AI右侧浏览器、既有平台入口和有界读取池，提供社区阅读/官网切换、话题/搜索/主题回复/来源/更多/取消；继续监听平台变化并释放原生挂载。

真实站点证据来自AIME local Chrome已有水源授权，session/current.json返回current_user且200；latest.json每页30、search.json每页50与more_full_page_results，t/277768.json及t/277768/posts.json?post_ids[]=4124279均200。生产transport在该真实会话执行status/list/search/read与后续楼层均ok/authorized=true，只回传状态、计数和字段完整布尔，不记录真实凭据或论坛截图。首批主题含纯媒体/无文字楼层，不能声称媒体内容被AI理解。真实Chrome会话不能证明应用WebKit已授权；WebKit完整生产RPC受控smoke的认证为合成数据，真实WebKit授权需在应用同一官方入口独立确认。

统一回归、构建、完整源码SHA、GitHub身份和新CI回执在下方收尾记录；此前各批结果只属于其当时源码。本轮版本、用户配置/资料/密钥与已安装应用均保持。维护HEAD按git rev-parse HEAD与远端回读定位。

## 2026-12-08 当前接续（历史记录）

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


### 水源本批本机验证（同步前）
后端最终全量2899 passed、936 subtests passed、1 skipped（192.33秒）；保留原fork弃用及合成ZIP重复条目警告。首轮2890通过/4失败，确认全局水源提示挤掉附件/历史/技能来源，改为仅水源scope注入后AI chat关联恢复；第二轮2897/936通过，最后加纯社区写意图只读边界2项后再全量2899/936通过。最后not_open专用提示追加后水源/loop专项28项通过，不改一般AI、权限或前端逻辑。Python使用既有3.12.15依赖，仅借解释器，cwd/PYTHONPATH固定主仓库；HOME隔离/private/tmp、null keyring，无真实数据清理。

前端最后源码针对25项、AI工具关联99项/2子测试及not_open追加28项通过；lint370文件、Storybook TypeScript及生产build/tsc -b通过，Vite10.92秒。之前108文件791项全量对应平台切回补修之前，不能当最终793通过。最终全量第一轮108文件中6失败/787通过（全为既有单项5秒超时，131.22秒）；随后--maxWorkers=2、原单项5秒、全部793完整执行，5文件7失败/786通过（257.37秒），其中5超时，ArchiveManager分页及NativeCalendar Windows按钮2断言失败。命令180秒预算到期后该次Vitest仍运行并自然结束，无重复并发启动。第二轮5失败文件单worker独立复核44项全过（13.04秒），保留原测试、规模和单项超时；不能据此宣称本机最终全量稳定通过，根因待精确SHA CI独立验证。第一次独有文件和最终CI在接续回执中记录。

生产JS Node10项通过，WebKit受控9项通过。补验证匿名请求：session/current.json无凭据GET返回404，latest.json返回403/error_type=not_logged_in；生产JS据此将会话401/403/404归未登录，而内容403/404仍为无权限/不存在。没有读错误body或改变原登录态。秘密模式曾因两个明确合成fixture字面量报疑似，改为测试时randomUUID合成哨兵并保持不泄露断言；未改scanner或排除范围，随后扫描通过，8个非UTF-8文件仍未作文本秘密扫描。Python/npm186依赖许可证、SPDX3项、文档17份/149本地链接与版本2.1.4及diff检查通过。

前端取消抑制当前等待和晚到写回，底层只读Bridge请求继续受原生总超时控制；AI取消通过已有cancellation checker、socket断开、RPC和AbortController实际终止在途读取。Windows既有共享校园浏览器能力仍报告unsupported，不声称Windows水源实机授权验收。所有实验、日志和证据留仓库外，不提交配置、依赖或构建产物。


实机追加回执：先从已安装应用进程lsof的实际open data/app.db确认runtime root为/Users/bytedance/Library/Application Support/SJTU Learning Assistant/version-profiles/2.1，不猜配置。仓库外只读probe使用生产CampusBrowser与该root同一persistent Store身份，认证cache恢复/SSO generation/checkpoint在实验实例禁用，其他配置指向隔离/private/tmp；Cookie始终由WebKit同源发送，未提取。实际persistent_store=true、前后hidden=true、退出释放true；导航进入jaccount.sjtu.edu.cn、phase=authenticating、生产RPC返回needs_login/authorized=false。这是具体官方登录阻塞，不能外推已安装App所有平台断开，也不能以Chrome已登录替代WebKit授权。只读实验结果在仓库外/private/tmp/sjtu-shuiyuan-live-probe/result.json，不提交。需要用户在应用AI右侧水源官网完成官方认证后独立回读水源授权；未执行真实发帖/回复/点赞/私信。

第一前端full独有的App/ProductShowcase/performanceChat三文件独立40项通过（6.89秒），加第二轮5文件44项，两轮全部失败涉及8完整文件共84项同源、原5秒上限全过。未改变测试规模、超时或产品代码；本机最终全量失败证据仍保留，待精确SHA CI。生成合成哨兵后的Node10项与WebKit受控9项均已顺序复验通过。两个子Agent已停止编辑/所有测试，索引、提交与同步由主Agent接续。


### 水源源码同步与新CI接续

源码提交3113f6bc56a48c04cb4fad63b467d0d4010d5669（31文件），已正常push，固定本机、origin工作分支及GitHub提交API回读相同SHA，工作区当时干净。推送前重新fetch/merge保留远端，远端仍为685b8bed，没有并发提交，不强推。新CI https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/47976509601 ，head_sha=3113f6bc56a48c04cb4fad63b467d0d4010d5669；最终completed/success，python-tests、frontend、windows-pytest、licenses、secret-scan、macos-app、windows-app七项全部成功。不能借用旧run47875419278证明本轮代码。维护文档更新不改变这批源码或测试。

推送后的精确production JS再次在local Chrome实际会话验证：search page1 offset0/3各3条，合计6条无重复，next_page=1、next_offset=3；摘录author/time/url角色齐全；同一执行中anonymous会话为authentication/authorized=false，实际已登录会话status=ok/authorized=true。只记录统计，不将真实主题正文、作者值或凭据写入Git。

### 水源本批最终CI与交接回执（2026-12-08T11:42:27+08:00）
精确源码3113f6bc56a48c04cb4fad63b467d0d4010d5669对应run47976509601，最终completed/success，七项全部成功。逐job日志取得：Linux2896 passed/4 skipped/936 subtests；Windows2867 passed/33 skipped/934 subtests；macOS2899 passed/1 skipped/936 subtests；前端job及macOS/Windows构建中均108文件/793项全部通过。前端job同时通过lint、生产构建/TypeScript、Storybook类型/构建及PDF资源检查；macOS和Windows构建、包内原生前端/桥接与MCP UTF-8调用门禁全部成功。这些是该源码的CI证据，不替代真实社区授权或本机两次前端full失败记录，后者根因未确认。

最后维护批次仅PROJECT_HANDOFF.md、STUDENT_PRODUCT_ROADMAP.md、docs/development/README.md、docs/development/ablation-regressions.md四份既有文档，不改变3113源码/测试；维护提交为本节所在提交（主题docs: 完成水源社区接入验收与交接），完整维护HEAD以git rev-parse HEAD、origin工作分支和GitHub commit API回读三方一致定位。推送前重核origin并fetch/正常合并，保留并发工作，不强推；收尾应确认工作区干净且相较3113无源码差异。CI回执对应3113，不能将文档维护提交冒称另一轮完整构建。

已交付P0四只读工具、综合助手检索/主题与回复读取/来源保留/总结调用链，以及P1现有AI右侧社区阅读与官方登录入口。真实local Chrome已授权GET读取和生产transport验证成功；复用实际应用persistent Store的WebKit生产RPC仅到jaccount官方页，needs_login/authorized=false，仍需在同一官方入口完成认证后独立读取验收。不能要求或提取密码、Cookie、密钥或验证码，不能把已有jAccount或Chrome授权等同WebKit水源授权。用户未反馈登录完成前不重复操作真实认证。纯媒体楼层只保留文字/链接；UI取消只取消等待及晚到写回；Windows共享校园浏览器沿用unsupported。未进行社区写操作、真实付费模型验收、安装替换、版本递增或发行；所有实验和证据留仓库外。两个子Agent均完成并停止编辑/测试。剩余事项仅上述真实WebKit官方登录验收与本机前端full不稳定的独立排查；下轮从固定仓库五项核对开始。

最后维护复核：17份当前文档、149项本地链接及版本2.1.4校验通过，秘密模式扫描通过（8个既有非UTF-8文件仍未作为文本扫描），diff检查通过。提交范围严格为上述四份文档；提交/同步前没有其他未提交源码、未跟踪文件或他人暂存项。共享Git操作只由主Agent完成，local浏览器会话已归还。最终同步后以五项Git核对、远端ref与GitHub commit API确认维护HEAD一致及工作区干净。

### 原句本机验收的人工作业接续（2026-12-08T15:22:14+08:00）
本机真实原句一次任务已结束，chat_model=deepseek-chat；全部三工具调用仅水源状态/官网打开，未读取正文。本节收尾再次激活源码窗口，正常hook实际native_embedded=true、official_login_host=true、community_loaded=false、document_hidden=false，仍需官方登录。验收实例保持可用供用户在右侧认证，刚显式续期30分钟；并非已关闭验收通过，30分钟届满由runner受控关闭。此前桥接预检实例实际关闭时native_processes_closed/ai_workers_finished/engine_disposed均true。用户登录后接续本实例或从固定源码重开；先查result.json和官方状态，保留已有认证，不清真实数据/登录缓存，再做正文、引用和P1分页验收。两轮真实AI预算目前已用一轮，避免循环付费调用。
最后维护批次仅PROJECT_HANDOFF.md、STUDENT_PRODUCT_ROADMAP.md、docs/development/README.md、docs/development/ablation-regressions.md。维护HEAD以本节所在提交、固定分支本机/远端/GitHub回读定位，提交主题docs: 记录水源原句本机验收与登录阻塞。源码/测试与CI对应250fccdf4a3a3be8d0c44027d9917c44699e36a4；本机完整后端已通过，当前CI剩余项待回读，正文验收待用户官方登录。两个子Agent均完成并停止编辑/测试，未留下未提交源码；共享Git由主Agent操作，最终同步后五项核对与GitHub API须一致。下一轮不借旧CI/Chrome会话替代当前WebKit授权，也不自动替换已安装应用。

### 正常应用交付同步回执

维护提交33ea95a6266c07177da7b5c99413dbac2b2afdb3已正常push；本机HEAD、origin工作分支、GitHub commit API及GitHub ref API均回读同一完整SHA，工作区干净。相较实装/测试源码33cbcf7仅四份既有维护文档差异，正常App PID73926仍运行；没有并发新增提交、强推或提交配置/依赖/构建产物。文档17份/150本地链接/版本2.1.4、秘密模式（8个非UTF-8未作文本扫描）和diff检查通过。

本次CI收尾文档为本节所在提交，完整最终维护HEAD仍以本机/远端/GitHub三方回读定位；源码、正常包与CI headSha仍为33cbcf7ae81ee02d41c7be9b1a5a24505226de58。CI当前五项success、两端包in_progress，未声称全部成功；真实正常软件P0与P1结果已经取得并保留窗口，待CI最终结果独立补回读。

## 2026-12-09 全页面交互与动效本机验收

起点 `f388e4d94ac4abc0c645ca288c224b3002f4bb4f`；源码提交 `a5b41f358f1cabacd7ff6b9ec9f76ac74ece7331`。固定主仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。每个 Agent 实际五项 Git 核对，保留已有工作；共享索引、提交和文档由主 Agent 管理。维护 HEAD 为本节所在提交，完整身份由收尾 `git rev-parse HEAD` 回读定位。

|唯一负责人|修改责任与实际结果|
|---|---|
|ui_notification_audit|Toast.tsx、Toast.test.tsx、features.css通知规则：默认普通4500ms、错误6500ms；最多4条、最长15000ms；鼠标累计5秒宽限、键盘聚焦保持至失焦；清理淘汰计时器及更新进度。另只读执行最终全量与静态检查。|
|ui_overlay_audit|ExtensionConfigDialog.tsx、AIExternalMCPSearch.test.tsx、KnowledgeMCPService.test.tsx：默认稳定外框；受控WebKit原加载/导入展开上移约157/146px，修后0。其后只读定位主栏与辅助栏入口。|
|ui_html_gallery|product目录全部本批变更、其余变更前端回归/旧仿真TSX、24旧HTML与2新入口、build_product_gallery.mjs及Node测试：复用生产App；补全合成Bridge和真实播放断言，修窄屏/URL/离线资源，管理Blob文档生命周期。其它生产功能未重写。|
|主Agent|五份现有维护文档、跨模块逐页Chrome/几何/媒体/离线验证、文件同步与SHA检查、本地Git提交及收尾。所有Agent明确同库协作，不覆盖或回滚他人修改。|

最终冻结源码：前端 114 文件/868 项全部通过；lint 386 文件、TypeScript与生产构建、Storybook类型、exporter 6 项及diff检查通过。全量/静态检查源码指纹 `550c4085e087ef6ec08e7e19e88fe067a307afafd04115778e43b9812c93ac79`，日志位于 `/private/tmp/sjtu-ui-final-20261209/blob-final-summary.json`；构建使用隔离 HOME、空 envDir 与仓库外 outDir。111/854、112/862、112/863和113/865等中间结果分别保留，不归作最后新增代码结果。Python及其测试本批未改，未重跑后端；上一轮2956/936/1仅作为接续基线。

真实本机 Chrome：源码入口38/38和两种窄窗76/76对应离线Blob承载改造前，生产App/组件此后未变；最终Blob版单HTML另有38/38及390×600、768×500共76/76全部通过，严格对应06cfb6f产物。临时Vite停止后端口connect_ex=61，PDF、视频、AI对话与水源社区四条关键流程全部步骤再次通过，外部资源请求为0。主栏受控PointerEvent拖到左右、宽度340边界、取消恢复与cursor/userSelect清理均实际通过。 各页检查真实控件、输入回读、选中/展开/正文、错误和视口；PDF要求非白Canvas，视频要求实际加载并推进时间。媒体、社区与AI内容均为明确标注的自编合成数据，AI回复不调用真实模型。

配置加载→完成、导入收起→展开的标题Y与外框高度变化均0；两种窄窗外框完整，768×500正文实际scrollTop=90。主栏左右停靠、192/340宽度、390抽屉248宽与标题焦点，AI辅助栏320/710宽度、390覆盖358宽、Tab切换及关闭回焦点已实际复核；不将最初旧文档/HMR样本的零矩形计作产品故障。加载中关闭后等待晚到结果，窗口保持关闭。

唯一最终交互文件：`/Users/bytedance/Downloads/SJTU-页面交互与动效验收-20261209.html`，20454311字节，SHA256 `06cfb6fbdc260740ee59d3101870355c6bddde930bbee68e08194cef72fb590e`；与工作区交付文件逐字节一致。包含11完整产品页、3反馈状态及24旧专项入口；可逐页自动演示或直接点击、输入、暂停及重播。434内嵌资源逐字节审计，动态JS/CSS、视频、PDF字体/CMap与Worker资源均在HTML内。源码及170个内嵌文本资源秘密模式扫描通过，仓库8个非UTF-8文件和264个内嵌二进制资源未作文本秘密扫描。

失败证据保留：首live29/38通过与9失败；后37/38的一处知识标题误用；7个旧夹具在两种窄窗14次溢出；单HTML路由about:srcdoc和Vite裸MP4名两类URL错误。分别补齐契约/选择器、生产样式标记/盒模型/实际视频容器、绝对URL的hash与裸资源重写后复验。旧字符串过滤的进程内消融实际复现MP4 Invalid URL；srcdoc带hash的宿主读取限制经同源Blob合成试验定位，离线页改同源Blob并释放切页/重播/卸载URL，嵌套页面同样处理。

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


## 2026-12-09 本机真实节选与完整交互演示（历史接续）

本轮基于维护 `1ea06170e3bc32ae49f6d34248a6f857f4c7a92b` 和源码 `4be61c6e2b5c113ae2212d593c4435517002a5e2`，固定 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git` 和分支 `aime/1796044800-sso-210`。开始与提交前重新核对 HEAD/origin/分支/状态；初始工作区干净。已阅读指定五份接续文档。源码提交 **980c12af357315ab2db69ff023d4ac7d146114b7**，21个源码/测试文件仅本机提交；四份既有维护文档由本节所在维护提交接续，最终HEAD用本机Git回读定位。

### 唯一负责人

|实际负责人|唯一修改范围|
|---|---|
|interaction 子Agent|productGalleryPlayback.ts、productGalleryScenes.ts、aiPreview.ts、PreviewBridge.ts、ProductGalleryInteractionRound.test.ts；galleryFixtureEnvironment.ts仅检查，未修改。|
|interface 子Agent|Toast.tsx、Toast.test.tsx、features.css通知规则。|
|主Agent|ProductGallery.tsx/css、GalleryHeader.tsx、galleryClickEffects.ts、galleryFrameSource.ts、localExcerptPreview.ts、fixtures.ts、readProductData.ts、ProductGalleryHost/GalleryClickEffects/LocalExcerptPreview三测试、build_product_gallery脚本与Node测试；本机数据、浏览器、整合、四维护文档与全部Git索引/提交。|

两个子Agent实际启动、各自核对固定Git身份，编辑前明确唯一范围；共享代码库中没有覆盖/回滚他人变更。仅主Agent操作Git索引与提交，子Agent全部冻结后整合全量。没有引用或复制Dela源码，没有新增同用途框架或依赖。

### 实际完成

- 新宿主采用交大绛红、暖色页面、环境统计卡、可展开的课程/作业/资料/公告节选，38个现有入口保持生产App/组件与原夹具。自动/手动操作有点击波纹、指针与动作标签；跨iframe坐标转换，减少动态效果关闭波纹动画。每个入口均展示有界“操作前/操作后”真实回读；暂停、重置、搜索空结果、失败与重试入口可操作。缩放后的布局尺寸单独承载，实际复现的1280px原始宽度横向滚动已消除。
- 本机SQLite通过 `sqlite3 -readonly` 只读节选正在使用的2.1缓存：54课程、281活跃作业、1186活跃文件、1187邮件统计；附件内仅8课程/8作业/12文件/4公告标题及时间、状态、大小。原时间保留，历史截止时间不改成当日。个人数据JSON和构建输出留 `/private/tmp/sjtu-interaction-rich-20261209`，没有进入Git；没有导出邮件正文、联系方式、登录状态或凭据。
- 真实元数据合入消息/作业列表、资料树；节选作业用隔离数值ID正确打开自己的详情，并保持不能提交；公告详情明确“未导出正文”，资料节选不冒充已下载正文。AI输出、媒体正文和原文跳转结果使用显式标记的仿真。此环境不调用真实模型、不向真实社区发内容、不读写真实配置。
- AI可生成、停止、再次提问并看到完整仿真输出；社区支持搜索、主题/回复分页、原文仿真预览、关闭、返回、空结果和清空恢复；原文预览只在内存中更新并显示仿真标记，保留正常软件原有浏览器入口。
- 修复空输入变“复习”、空值回读误判、禁用控件观察、暂停高亮残留、消失条件误判、异常等待监听未清理。通知快速双击/退场原重复执行3次已复现，修后每revision只执行一次；长正文可聚焦滚动、关闭区域增大、空白处不拦下层点击。既有最多4条、普通4500ms/错误6500ms、总时长与鼠标宽限边界保持。

### 验证分层与失败保留

1. **合成行为与静态门禁**：新增26前端行为回归；前端完整 **118文件/905项通过**，125.22秒；Biome **394文件**通过，TypeScript、生产构建、Storybook类型、exporter **12/12**、秘密扫描、文档链接和diff通过。前后源码指纹均 `86aec7b50df421186844ab678df14a84b3e1bbba169a98d9c0be49c5bfe20f6b`；构建用空envDir/仓库外outDir，未替换生产dist。Python源码/测试未改，未重跑后端，旧2956/936/1不归本轮。秘密扫描保留8个既有非UTF8文件未文本扫描的边界。
2. **本机Chrome HTTP实际展示**：最终同一HTML **38/38入口、183/183步骤**通过，每页都有before/after；PDF要求实际Canvas绘制、视频要求播放时间推进。390×600与768×500两种内嵌视口共 **76/76**可见内容/来源/溢出检查通过，这是内嵌页面窄视口，不冒称整个用户浏览器窗口缩小。外层根无溢出、缩放stage无横向滚动。快速AI暂停→消息切换无旧结果回写；缺文档与10秒空白超时均在预览区域反馈并能恢复；实际Tab到页面按钮时focus-visible=true。完整原生键盘及全部WebView行为未扩张结论。
3. **停止HTTP服务后的离线流程**：端口18764实际connect_ex=61；已加载HTTP来源下，390×600的资料/PDF、视频、AI、水源四流程 **41/41步骤**通过、错误0。它证明内嵌资源脱离服务后的操作，不能代替file来源交互验收。
4. **直接文件**：本机自动file导航再次返回 `url_not_allowed`，系统已打开新下载文件，但用户窗口内容/全部交互尚未获得确认。对同一附件另做两次 `file://` 初始静态渲染，宿主和内部首屏均有实际内容、没有观察到白屏、控制台错误为空；资源核验均因 `no_network_requests_observed` 为 **inconclusive**，不记作完整直接文件交互验收。该静态环境与用户本机Chrome明确分开。
5. **正常软件**：只读回读仍为 `/Applications/SJTU Learning Assistant.app`、2.1.4、PID8821及原2795f4b安装基线；新源码未实装，旧真实水源授权/付费AI/焦点结果不套用于本批。保留真实界面待验：新源码原生App/Windows与用户本机file窗口。

保留失败：首轮交互6项基线失败、来源3项基线失败、before/after2项基线失败、资料路径返回1项基线失败；主Agent节选数值ID和只读提交能力分别先失败再修；通知重复重试先失败。宿主换图标后旧文字定位及exporter旧CSS常量/函数提取边界失败保留，修正测试语义与真实样式后通过。首轮HTTP **37/38**，本机资料阅读后找不到秋季入口，补生产面包屑返回后最终38/38；一次后台批量操作native host超时已保留，前台复核完成，不把超时视为通过。

### 唯一交互HTML与边界

交付 `/Users/bytedance/Downloads/SJTU-本机交互演示-20261209.html`，20,535,677字节，SHA256 **11bd6fef600b0740f4f992ff84e8b814eedbf925f63804c71511fdf96b777400**；与最终附件逐字节一致。438个内嵌资源，保留26个实际HTML源入口/38个Gallery场景。个人节选只进入该本机附件，未提交到仓库；旧下载文件未覆盖。本机回执 `/private/tmp/sjtu-interaction-rich-20261209/verification-final.json`、`browser-evidence.json`、`export/export-receipt.json`，针对基线失败日志以及两子Agent目录各自保留。

本轮无fetch/push、GitHub/CI请求、云端任务操作、部署、版本递增、安装替换或登录配置改动。临时HTTP已停止；浏览器会话收尾归还。下一轮从固定仓库重新核对五项，沿用源码980c12af357315ab2db69ff023d4ac7d146114b7及本节所在维护HEAD；用户直接文件窗口/新源码原生界面待验，不以HTTP或静态图像替代。


## 2026-12-09 连续定位、搜索导航与后台暂停最终交接

起点维护 `58c15771aa178a50b068c44c7ba6f49b39356923`，开始工作区干净；原接续1ea06170/4be61c6e经本机Git确认均仍为祖先。固定仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持，无fetch/push/云端任务/CI或部署。主源码 `60424363fb676fd3ff3b87e6c56fb021c8dc0681`，最后后台修复源码 `f3cd2873fda81d3490ddd5c4e2ebc65430101709`。维护HEAD由本节所在提交的Git回读定位。

实际接续两个子Agent，并在修改前划定唯一责任。interaction负责productGalleryPlayback.ts、productGalleryScenes.ts及GalleryPlaybackMotion/GallerySearchScenes两份新测试；interface负责GallerySearch.tsx/css、gallerySearchModel.ts、GallerySearch测试及ContentSearch.tsx、PreviewSearchToolbar.tsx、SearchNavigationRace测试。主Agent负责ProductGallery.tsx/css、galleryPointerMotion.ts、GalleryPointerMotion测试、GalleryResults.tsx、四份维护文档、最终HTML、浏览器及全部索引/提交。所有人共用仓库，未覆盖或回滚他人工作；模型文件改名解决macOS大小写同名解析冲突。

演示使用生产App与旧夹具：页面就绪渐显，指针在合成层连续移动，定位完成才点击；逐字输入最多32组、可取消，减少动态效果即时定位。目录搜索显示位置/数量、高亮，支持上下项、Enter/Shift+Enter和真实入口切换；正文搜索展示1/36→下一处→2/36及实际mark改变。后者是Markdown正文定位，不声称PDF跨页；目录上下项确实跳转页面。查询等待/扫描时禁用旧匹配，快速连续下一项使用数值游标。窗口转后台取消自动操作、隐藏指针并显示暂停原因，回到窗口可重置演示。

最终完整前端 **123文件/933项**，lint **403文件**、TypeScript、仓库外生产构建、Storybook类型、exporter **12/12**、秘密/文档/diff全部通过；28项新增行为回归。源码前后指纹 `9caa1fa841bd81ba87fe706f0a50b2cb31cf78d4749acc9f4f21e2c9cab27c3c` 一致。此前932项与HTML171ba18e属于后台修复前，不能套用为最终源码结果。Python未改未重跑；真实envDir/dist/配置保持。

最终同一HTML `bf816935ad15411fbbcd7eec81677565a1801de0cf9e54d8f2706cde39029fb1` 在本机Chrome原样HTTP加载，**38/38入口、187/187步骤**、390×600及768×500 **76/76**内嵌视口通过；真实Chrome宿主768/500宽两次无水平溢出，窗口恢复。原生Enter/Shift+Enter/Tab/空格/空结果禁用完成，Mac Cmd+A清空没有确认，不扩大成全部原生快捷键通过。快速取消切换、缺文档、空白约10.1秒超时及重试恢复通过。原尺寸脚本误将矩阵内部工具栏后的高度当外层高度（2次失败）、错误脚本立即读取旧缺页alert（1次失败）均保留解释，调整实际层级/等待条件后复验；未以这些脚本失败声称生产缺陷。

连续移动实测54个不同中间transform，54段采样平均16.62ms、最大18.9ms；两次实际点击中心误差小于0.001px，采样无>50ms长任务，结束动画0。这是当前Mac Chrome的一段观测，不扩展到其他设备。系统打开文件后原HTTP页在后台时复验50步曾只完成10步，旧失败保留；新增visibility暂停后，实际最小化Chrome确认hidden、明确暂停原因、动画0/指针隐藏、无失败或晚到点击，再恢复窗口。初次用了Chrome不支持的miniaturized属性失败，读取安装资源字典后用minimized完成，不改Xcode配置。

最终临时HTTP服务退出，端口18764 connect_ex=61后重播PDF、视频、AI、社区、正文搜索 **5流程/50步骤**全部通过，外部资源0。回执在 `/private/tmp/sjtu-motion-navigation-final-20261209`（verification-final.json、browser-final.json、export/export-receipt.json、export-secret-scan.json）；前轮及首次后台失败仍在旧motion-navigation目录与工作区first-browser记录。

唯一交付文件 `/Users/bytedance/Downloads/SJTU-本机交互演示-20261209.html`，20,558,497字节、439内嵌资源，与工作区附件逐字节SHA一致。本机8课程/8作业/12文件/4公告及统计继续来自18:30只读缓存节选，保留历史时间；私有JSON/HTML均在仓库外，无正文/个人账号/凭据进入Git。186可UTF-8解码资源秘密模式无命中，253非UTF-8资源未按文本扫描；仓库秘密门禁另有8既有非UTF-8文件未扫描。

直接文件独立记账：自动file入口仍url_not_allowed；最终附件file两次静态首屏可见宿主及内部App，未观察白屏/裁切，控制台空；零网络请求的资源自动核验仍inconclusive。已通过系统打开本机文件，用户窗口完整file交互仍待确认，不能用HTTP、静态截图或内嵌缓存替代。正常安装App只读回读仍2.1.4/PID8821/此前2795f4b安装基线，新源码未实装；不替换应用、不递增版本、不改登录配置。水源只读，AI输出继续明确仿真。真实触屏、Windows、全部原生快捷键及新源码原生安装不属于此次已通过范围。

## 2026-12-09 全功能系统迭代与本机原文件展示（最新接续）

本轮起点维护 `6a4809b17b0cd6e140a704e9fce74bfb46456640`，工作区干净；原1ea06170/4be61c6e接续工作保留。开始、冻结后和提交前重新核对HEAD、origin、分支和工作区，读取AGENT.md及四份现有维护文档。固定本机仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。源码提交 **ff2a23c3691ec51f83dd59a39394e21043c21180**，57个源码/测试文件仅本机提交；本节所在提交只维护四份既有文档，最终维护HEAD以本机Git回读为准。顶部摘要和本节代表最新状态，之前各节的计数及验收结论仅对应其历史源码/产物。

### 实际协作与唯一责任

本轮实际启动并复用三个子Agent：calendar_create、ai_artworks、local_resources。修改前按文件划定唯一责任，共用固定代码库；所有子Agent不操作Git索引/提交，不覆盖或回滚他人工作。冻结后由主Agent整合，全部剩余维护权转移至主Agent。

|负责人|本轮独占责任|
|---|---|
|calendar_create|日程内存创建/编辑/删除及revision/request_id，配置内存保存，归档恢复/知识/媒体流程与workflowGalleryScenes，BackupView/ASR受控确认及对应行为回归。|
|ai_artworks|AI作品生成和实际Markdown/DOCX字节、补充指令、停止与会话隔离，AI/MCP/技能配置适配及systemGalleryScenes完整流程和对应回归。|
|local_resources|六件本机原文件只读提取，galleryLocalResources/galleryResourceReader，导出器、附件选择和知识资源适配，galleryAcademicPreview/academicGalleryScenes的教学、ICS、评分及CSV导出。|
|主Agent|PreviewBridge/PreviewEnvironment/ProductPreview共享整合，Gallery宿主/目录/播放器与productGalleryScenes，作业/邮件演示、Schedule删除确认、生产反馈整合、完整闭环回归、HTML/验证/四份维护文档及全部Git索引/提交。|

冻结后明确接管build_product_gallery脚本/测试、workflowGalleryScenes、旧ASRSettingsPanel/BackupView/V2Layout测试，以及GallerySettingsPersistence/GalleryWorkflowPreview两测试的秘密字串调整。未再次改workflowGalleryScenes，真实页签事件修复解决原失败。未放宽秘密扫描或行为验收断言。最终57文件完整名单在仓库外source-commit.json，源码全量指纹在提交前再次一致核验。

### 系统功能与用户可见结果

- 复用生产App、现有组件和原有全部38场景，扩展为**58场景/425配置步骤**。这两个数量代表演示配置，不能记为58场景或425步骤已在用户浏览器全部通过。保留自动演示/暂停/重置/手动操作、连续指针定位点击、波纹、渐显与目录/正文下一匹配导航。修复Radix页签仅click不切换：派发完整pointerdown/mousedown/pointerup/mouseup/click；新增分类由实际场景生成，使所有新入口在目录可见。减少动态效果时即时响应。
- 日程实际生产页面可创建、编辑、删除；删除有页面内确认/取消，校验时间、revision和幂等request_id。作业42为独立合成提交：文本、网址、本机文件三种流程有确认、回执及详情/筛选回读；真实缓存作业只读，不能冒称已向学校提交。重复点击/失败重试与卸载晚到结果有回归。
- 设置内存保存与回读覆盖20个字段，含工作区/归档目录、AI、ASR及连接检查；凭据仅保留配置flag。MCP测试、技能导入与钥匙串/更新检查明确为仿真或不可用反馈，不调用真实服务、不写真实配置。未内嵌技能ZIP时显示失败并保留已有技能。
- AI输出显式标注仿真，支持生成、停止、补充指令、再次提问与附件保留。作品生成→预览→确认/放弃→打开/定位→导出闭环包含真实Markdown和可解析OOXML ZIP DOCX字节，验证CRC/SHA/大小；实际原文引用来自已读取资源。生成作品不是付费模型输出，内存确认不代表原生文件已写入；演示可用Blob下载结果。
- 邮件支持草稿→确认→返回修改→仿真发送→状态回读，以及选择/取消真实附件；界面显示演示标记，不发送真实邮件。云盘增加“云盘档案”页签并复用ArchiveManager，支持演示归档/恢复/备份、知识来源搜索/正文分页、媒体转写取消重试及字幕/讲义/PDF结果；课程资料移动/恢复、评分评语、成绩/名单CSV、ICS预览/导入/取消/过期重试/去重均有可观察状态。
- 资源选择复用FilePreviewDialog/V2Dialog；异步reader先于旧夹具，防止AI新作品被旧结果劫持。共享Bridge合并知识源与搜索结果，卸载结束待选Promise、释放Blob URL。Materials反馈不冒称Finder定位或下载完成。ASR三处及备份确认改受控窗口；取消、重试和卸载清理有行为回归。
- 通知数量/时长边界、侧栏稳定、社区只读搜索/主题/分页/来源入口及减少动态效果沿用已验证生产实现；本轮全量合成测试覆盖兼容性，不能把上一轮HTTP/窄窗/16.62ms动画采样归入本次最终HTML实测。

### 真实本机环境进入唯一HTML

通过本机只读读取六件实际文件，合计**888,514字节**。exporter逐件重读字节/SHA验证，localResourceErrors为空；真实原文件、提取正文与明确缺失反馈均可在预览内展示。

|资源|已核验实际内容|
|---|---|
|note_3_duality.pdf|7页、244,463字节，对偶问题原文。|
|建模与优化大纲DOCX|24,379字节，课程大纲正文。|
|宏观经济学PPTX|29页、555,338字节，实际课件节选。|
|schema PNG|27,515字节，数据库schema图。|
|学习统计XLSX|6,980字节，“科目/时长”、建模3、优化5及合计公式。|
|数据库恢复技术Markdown|29,839字节，恢复技术正文。|

文件来源为用户学习目录和AI Outputs；资源清单 `/private/tmp/sjtu-local-resources-20261209/resources.json`，原文件不进入Git。原缓存节选 `/private/tmp/sjtu-interaction-rich-20261209/local-excerpts.json` 沿用真实采集时间，8课程/8作业/12文件/4公告；没有为历史资料伪造当日时间。未读取正文的缓存条目只展示元数据并说明缺失。原始数据、清单、生成输出只留仓库外和用户授权的唯一HTML，未改登录/真实配置。

### 最终验证矩阵与待验

|层级|本轮最终结果|准确边界|
|---|---|---|
|合成DOM行为|前端139文件/1,025项全通过；14条新增完整流程覆盖生产App操作，另有入口结构验证。|jsdom/受控传输与计时器；不是425步真实浏览器全部验收。DOCX正文实际docx-preview解析，srcdoc/下载API有jsdom适配。|
|静态门禁/生产构建|lint432文件，TypeScript、空envDir/仓库外outDir生产构建、Storybook类型、exporter18项、秘密/文档/diff均通过。|Python未改未重跑；原生后端/安装兼容性不扩大结论。|
|HTTP展示|本轮未执行。|上一轮38/187、76窄窗等只作历史基线，不计本产物。|
|直接文件静态首屏|同一最终附件两次静态显示宿主、内部App和6文件卡片，无观察到白屏/重叠/横向溢出，控制台空。|两次verification_status均inconclusive，原因no_network_requests_observed；只能说明静态首屏，不能确认用户本机file完整操作。|
|用户本机Chrome直接file|系统命令已打开最终下载HTML；本机会话获取多次返回local_unavailable/probe_failed，收尾列表available=true后实际获取仍probe_failed。|用户窗口内容、58场景完整file交互、窄窗/键盘/动画性能仍待验，没有换浏览器方案或用HTTP代替。|
|正常软件|只读确认安装App仍2.1.4、PID8821、原安装基线。|未替换应用，新源码未实装，Windows/触屏/原生Office和真实校园服务待验。|

最终源码指纹 **5b78595144294a4e1bafb64194ad16d3f0bbe5e7a90550a8afaa48297f18e828**，verification-final.json的before/after一致，提交前再次核验一致。完整回执及各阶段日志留 `/private/tmp/sjtu-system-iteration-20261209`。首次失败留first-verification：五个旧测试依赖window.confirm，与受控窗口不一致，改为实际点击确认；两个新测试长合成secret/token触发扫描，拆字串而未放宽扫描。针对45项修后通过，再完成最终全量。播放器页签先失败也保留，完整指针事件修复后14条新增流程通过。失败不是隐藏或计入通过。

### 唯一交互HTML与接续

本机文件 `/Users/bytedance/Downloads/SJTU-本机交互演示-20261209.html`，最终附件同名内容；**22,119,486字节**，SHA256 **f155b331e888b6c8fae69120b809742f5e54d852bca5e67432c24b8855b5c742**。两端逐字节SHA一致；438内嵌资源、26构建HTML源、58场景/425配置步骤、六件本机原文件。export/export-receipt.json记录计数与资源错误为空。重建命令见开发README最新节。

本轮只有本机源码和四文档提交，无fetch/push、云端任务、CI、部署、版本递增、应用替换或真实登录配置修改；水源只读，无真实社区/邮件/作业写入。收尾工作区由Git再次确认。后续优先恢复本机浏览器通道，直接打开该SHA文件逐页核验，再独立验收新源码原生软件；不可将静态首屏、合成测试、HTTP历史记录或缓存存在替代直接file验收。未覆盖的原生路径拖入、真实外部作业、技能ZIP和复杂Office实机仍保留明确限制。

## 2026-12-09 文档搜索完整流程与云盘入口校准（最新接续）

起点维护 `7d5f3bd0df6d569f48509ead538155fb1d9d4219`、源码ff2a23c，工作区干净。固定本机仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持；开始/提交前回读HEAD、分支、origin、工作区，读指定五份接续文档。新源码 **1426c31d9eea4db3f051f21afe077135b81624d6**，12文件仅本机提交。此前“最新”各节均按历史记录保留，本节及顶部摘要代表当前状态。

用户截图证明安装云盘仅“我的文件”“本地同步”。上一轮新增的“云盘档案”是源码新增入口，不能当作安装已有功能；本轮纠正为原有两个页签，移除依赖该页签的workflow-archive-restore完整产品场景，不把恢复计划迁入原本没有恢复入口的本地同步。ArchiveManager/RestoreDialog既有实现和独立测试保留，未删除已有功能模块；本地同步仍展示原有候选统计、归档请求/进度/结果、保留本地副本及释放空间确认/取消。

实际启动document_navigation_audit、cloud_parity_audit两名只读子Agent；均不改源码/索引/提交。主Agent独占本轮全部12文件：CloudDriveView、ContentSearch、SpreadsheetPreview及两份CloudDrive/Spreadsheet测试；GalleryProductClosures、GalleryWorkflowScenes、GalleryDocumentNavigation测试；productGalleryScenes、workflowGalleryScenes、新galleryResourceScenes及build_product_gallery脚本。修改前明确责任，保留共享代码库他人工作，不覆盖/回滚。主Agent独占HTML、整合、浏览器尝试、四维护文档与全部本地Git。

原六件文件演示只有打开/正文检查/关闭，确实遗漏关键词操作。新增galleryResourceScenes复用生产预览器和搜索栏，从已读原文选关键词：PDF Properties、DOCX课程、PPT宏观经济学、Markdown事务，Excel用3查数字与原公式。流程包含打开→等待正文→输入→首处高亮→下一处→上一个→空结果禁用→清除→再次搜索→关闭；仅单一匹配时回绕第一处，不伪造第二处；图片没有OCR、缺正文不捏造搜索能力。PDF配置观察实际目标页，Office观察内层命中，保持原版式；这是匹配定位，不声称Office内嵌外链可用。

补入Excel生产搜索：复用PreviewSearchToolbar，对已预览工作表的单元格/公式按字面查找，每单元格一条结果，上下匹配切换工作表、选择单元格并scrollIntoView；公式栏保留原式并高亮。空结果清理旧选择、禁用导航，清除/手动切工作表/换文件/键盘Esc均正确重置。搜索限10,000个匹配单元格，已截断工作表明确提示仅搜索预览行。

完整生产预览快速打开后立即输入又复现搜索被初始化清空：ContentSearch挂载resetKey效应和Excel初次content效应会覆盖输入。仅在真正换resetKey/content时重置，首次挂载沿用初始空状态；换文件仍清空。此前两条完整流程失败，修后实际Markdown/Excel自动步骤和全量通过。已验证连续点击、公式原式、跨工作表目标/滚动调用、空结果、Esc和关闭返回；合成几何/事件不能替代真实视口位置和动画性能。

真实资源仍为六件/888,514字节，exporter逐件重读SHA且错误为空，8课程/8作业/12文件/4公告元数据沿用原采集时间。只读核验DOCX原XML课程30处，PPT29张中宏观经济学4处（第2张1、第3张2、第27张1），Markdown原文事务160处；PDF已读摘录Properties前两处为第1/2页，不据摘录伪称PDFJS全文计数。上述关键词进入演示，实际UI匹配总量按渲染结果等待，不硬编码全文count。所有私有资源、清单、HTML和回执在仓库外，原始字节不进入Git。

|验证层级|本轮结果及边界|
|---|---|
|合成行为|新增13项检查，移除1条不存在入口的完整流程；最终140文件/1,037项通过，针对7文件65项通过。Markdown/Excel两条生产App资源流程实际操作；云盘仅两tab且往返保留文件夹/选择。|
|门禁与构建|lint434文件、TypeScript、空envDir/仓库外outDir生产构建、Storybook类型、exporter18项、秘密/文档/diff全通过。Python未改未重跑。|
|HTTP展示|本轮未做，旧HTTP/窄窗/动画采样不计本次最终产物。|
|直接文件静态|同一最终HTML两次首屏宿主/内部App/6文件可见，无观察到白屏/重叠/横向溢出，控制台空；两次inconclusive/no_network_requests_observed，仅首屏。|
|本机file完整交互|获取local返回local_unavailable/probe_failed。已用系统打开新Chrome文件，返回0，但用户窗口内文档搜索、PDF/PPT跨页、全部流程/窄窗/原生键盘/动效仍待验。没有第三方或云浏览器交互替代。|
|正常软件|只读回读安装版本2.1.4；未替换应用、新源码未实装，不把源码新能力称为安装已有功能。|

完整回执 `/private/tmp/sjtu-document-navigation-20261209/verification-final.json`、targeted.log、export/export-receipt.json。源码前后及提交前指纹 **97ac832d9ee77c4462286e34a04139a258b1efeabc9593abc4e00ac367f9e841** 一致。baseline.log保留原8失败；初次格式器从根目录命中嵌套配置，改正确工作目录而未改配置。后续旧h3选择器/重复文件名/复用mark身份的断言失败单独保留，改真实h2/h3标题、明确checkbox/位置和滚动，不放宽业务检查。初次搜索覆盖的DOM日志/失败及修后证据保留；中间helper换行return错误在针对检查发现并修正，不计为原产品缺陷。

唯一更新HTML `/Users/bytedance/Downloads/SJTU-本机交互演示-20261209.html`，**22,056,873字节**、SHA256 **8b0fd8b74460508554e7abf0a985bab084109fc47bdd50a2413369bbbf20aa81**，下载与最终附件逐字节一致。26构建HTML源、439内嵌资源、**57场景/487配置步骤**；这些计数不是全部真实浏览器步骤通过。旧58/425产物已在仓库外留样。无fetch/push/云端任务/CI/部署、版本递增、安装替换或真实登录配置改动，水源只读，AI/作业/邮件/MCP保持仿真标记。维护HEAD以本节所在提交Git回读为准；后续优先恢复本机通道，直接打开该SHA核查各格式搜索跳转与窄窗/键盘，再独立验收原生软件。

## 2026-12-09 增量成果、正文搜索与AI统一网页侧栏（最新接续）

本轮起点维护 `386878ff6ebb8556222d46d3d68be7fb6c2fca39`；既有1ea06170/4be61c6e及后续接续工作保留。固定仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、分支 `aime/1796044800-sso-210`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git` 始终保持，开始和提交前核对HEAD、origin、分支、工作区及索引。源码提交 **4b17e76385b244484a5512c6c189980a02b8e51d**，30个源码/测试文件仅由主Agent暂存和提交。本节所在提交仅维护四份现有文档，最终维护HEAD以本机Git回读为准。读取AGENT.md及四维护文档；没有覆盖或回滚他人工作。

实际复用并执行document_navigation_audit、cloud_parity_audit两个只读子Agent，分别逐页核查文档/键盘/侧栏导航和统一水源侧栏/快速切换/动效；均不修改文件或操作索引。修改前已明确主Agent为本轮所有源码、测试、HTML、四文档的唯一负责人，负责整合与全部Git操作。此前其他Agent成果按历史章节保留，不能算作本批再次执行。

用户最新方向是增量收益。自动演示添加并调整日程后关闭详情，新增安排留在日历；选择资料工作区后保留；媒体流程生成并回读字幕与讲义。自动步骤不点击删除或取消授权，有全场景配置守卫；原产品必要删除能力和取消/卸载清理回归保持。新增“连接本地日程与课程增量”入口，复用生产Mac日历连接及周视图，未连接→点击连接→课程一次加入→数量与来源反馈→查看课程。8门课程名称来自本机节选；日期、时段和地点明确是演示编排，仅存在当前HTML内存，不写系统日历。重复连接去重，课程只读。

九个旧文档流程补齐关键词操作：资料、知识库、两个旧知识夹具、演示文稿、金融表格、AI Word的两次打开、知识同步和媒体PDF等入口按打开次数配置，九组旧流程守卫与真实生产知识阅读器全操作回归通过。搜索涵盖输入、首处、下一处、上一处、空结果禁用、清除、恢复；完成后保留结果。金融表格以SUM定位D4公式；原六件本机原文件继续使用实际正文关键词。图片无OCR、单匹配回绕、缺正文错误维持明确边界，不伪造额外能力。

移除ProductGallery自动指针的highlight状态、矩形DOM与CSS，保留连续鼠标移动、点击波纹、键盘焦点和暂停清理。先复现旧矩形残留，再由宿主回归验证去除。动效使用渐显及短位移，支持prefers-reduced-motion；没有用户本机逐帧性能采样，不称已测得帧率或所有动画实机流畅。

主工作台及AI左导航新增统一“网页”站点入口，校园网页卡片也交接至AI侧栏。白名单请求存为sessionStorage最新一次并消费一次，避免AI懒加载事件丢失；快速切换/卸载沿用owner和取消守卫。水源进入统一“社区阅读”，原文跳转切顶部“浏览器”，返回阅读保留关键词，轨迹/浏览器/社区共用入口并保留浏览器实例。窄窗点击入口关闭左导航，退场遮罩不再拦截；DOM社区正文12px滑入并渐显，原生网页只渐显，不动画网格宽度。新增实际生产组件集成回归。云盘仍仅“我的文件”“本地同步”，此前截图纠正继续有效，没有再添加安装不存在的档案入口。

AI生成、停止、再次提问、补充指令及Markdown/DOCX作品预览导出，文本/链接/本机附件作业提交确认回执，20字段配置保存回读、邮件草稿等既有闭环保持。AI与校园写操作显式仿真，水源只读。正常软件配置/登录、真实课程、邮件、云盘、问卷、MCP、Office和AI兼容性只以本轮测试范围为据，不宣称真实服务全部实测。

真实本机资源继续逐件重读验证：PDF对偶问题7页、课程大纲DOCX、宏观经济学PPTX29页、schema PNG、学习统计XLSX、数据库恢复Markdown，共6件/888,514字节；导出资源错误为空。元数据节选8课程/8作业/12文件/4公告保留原采集时间，未读正文明确缺失。原文件和数据清单留仓库外，不进入Git；唯一HTML内嵌用户授权的节选与原字节。

|验证层级|本轮最终结果及边界|
|---|---|
|合成行为|143文件/1,056项通过；针对增量3项、系统7项，以及正文搜索、网页侧栏、宿主等回归通过。使用生产App/组件、jsdom与受控数据，不代表所有自动配置步骤在用户窗口通过。|
|静态与构建|lint438文件、TypeScript、空envDir及仓库外outDir生产构建、Storybook类型、exporter18项、秘密/文档/diff通过。Python未改未重跑；未扩大原生后端结论。|
|HTTP展示|本机有界HTTP尝试未通过：无GET日志，导航后标题127.0.0.1，后续eval超时。失败原始记录保留，不计成功，也不借用旧HTTP结果。|
|本机直接文件|本机浏览器会话取得；file导航被入口以url_not_allowed/browser URL is invalid拒绝。系统open打开HTML返回0，受控get_tabs没有看到文件窗口；最终用户窗口内全部交互未确认。不能用HTTP、合成测试、缓存或系统打开返回码替代直接file验收。|
|正常安装软件|未替换安装，版本仍保持既有2.1.4，无递增。本轮源码未实装，原生键盘/窄窗/动画性能、Windows/触屏、复杂Office和真实校园服务仍待验。|

完整验证前后及提交前源码指纹 **f2f5873e7eef824923639796962646bd5bde7895818161e8f78072c08ab99480** 一致，日志、first/before-increment失败记录、verification-final.json及导出回执留 `/private/tmp/sjtu-search-visible-20261209`。初次增量类型union/undefined失败保留，最后对实际可用课程名称做类型守卫修复；不是放宽类型检查。工作区重复选择步骤不体现增量，移除并保留已选工作区后系统流程通过。Office iframe环境补scrollIntoView，仍实际解析DOCX；宿主spy复用同一模块图，未削弱业务断言。

唯一HTML：本机 `/Users/bytedance/Downloads/SJTU-本机交互演示-20261209.html`，附件同字节，**22,079,207字节**，SHA256 **a7d436b0b79b97d2ec7fb530afdeeee7067d566e15d29f50fb96deab66ff6dd5**。最终场景/配置步骤/内嵌资源数量见本节后附导出回执；配置数不等于全部真实浏览器操作成功。最终产物由通过验证的生产源码重新导出，替换设备离线期间临时包；未使用临时补丁包作为最终交付。

本轮无fetch/push、云端业务任务、CI、部署、版本递增、应用替换或真实登录配置修改。先完成本机直接file窗口逐页验收，再独立验收新源码原生软件；以上明确待验项不混入通过结果。


最终导出回执（数量与SHA以此为准）：

```json
{
  "bytes": 22079207,
  "sha256": "a7d436b0b79b97d2ec7fb530afdeeee7067d566e15d29f50fb96deab66ff6dd5",
  "htmlEntries": 26,
  "galleryEntries": 59,
  "gallerySteps": 700,
  "resourceCount": 440,
  "sourceRoot": "/Users/bytedance/Projects/sjtu-sso-2.1.0",
  "offline": true,
  "localResourceCount": 6,
  "localResourceBytes": 888514,
  "localResourceErrors": [],
  "localExcerptCounts": {
    "courses": 8,
    "assignments": 8,
    "files": 12,
    "announcements": 4
  }
}
```

## 2026-12-09 日程时间定位与同步/手动来源区分（最新接续）

起点维护 `dd1e1fecde897d47148a68a86c91f6598e3e1773`、源码4b17e76，工作区干净；重新核对固定仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、分支 `aime/1796044800-sso-210` 和origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`，读取AGENT.md和四份维护文档，保留其他人的既有工作。新源码 **00950c4afc2e8ed9e7b62d8cadb9d7fdc1c9f5f1**，11源码/测试文件仅本机提交。

本轮实际复用document_navigation_audit和cloud_parity_audit两个只读子Agent，分别审计时间范围/滚动/键盘/窄窗和native来源/颜色/连接同周呈现。修改前主Agent独占CalendarView类型、Schedule/NativeCalendar/CalendarPreview、场景与回归文件，之后明确接管新增ScheduleVisibility和ScheduleTimeline追加测试；所有Agent不覆盖/回滚共享工作，索引/提交/HTML/四维护文档仅由主Agent操作。

用户截图已显示日期范围，但时间网格在00:00–07:00，白天事件在视口下方。baseline.log保留两项失败（scrollTop=0、可见时间说明缺失）。原initialScrollMinutes在凌晨/深夜返回null不设置初始位置；修为08:00，日/周周期优先首个实际定时安排前30分钟，异步首批安排可定位一次。轮询和时针刷新不重置手动滚动；新增或编辑后主动定位自己的格子。增加“时间轴00:00–24:00，可上下滚动”、当前可见时段和“查看日程时段”按钮；日/周日期范围完整含年份，跨年2026/2027回归通过。全24小时时间轴保留，不截去夜间安排。

所有日/周/月、全天格子统一显示来源属性和浅底色条：本地同步蓝色、手动添加绿色、课程表蓝紫、Canvas作业橙色，过去态保留来源色。顶部同步反馈分别计数，在窄窗左栏隐藏后仍可区分；两个同时段事件保留并排格子，超过两道的冲突才在窄窗汇总。只用渐显和opacity，减少动态效果时禁用；真实逐帧性能未测，不能称已通过实机流畅性验收。

保留source='native'/native/revision等既有契约，NativeEvent新增可选origin只用于展示。HTML同步条目标local-sync，新建标manual，编辑继承并回读；生产API没有该字段时系统事件回退为同步，当前页面明确创建/迁移的ID记录为手动，Windows本机事项按手动处理。来源字段不发送给真实保存接口，不向备注植入标记，也没有新增来源配置写入；未带后端来源的事件跨重启不能识别历史创建方式，保留此边界。

“日程 · 双向连接与手动添加”演示：未连接→点击Mac日历连接→一次出现本机8课程→数量/蓝色格子→输入个人标题及10:15–10:45→保存和详情→关闭→绿色格子保留→回到同周对照。课程名称来自授权本机节选，日期/时段/地点仍明确演示编排，仅HTML内存。课时以当前周周一为锚，周末打开也都在当前周，重复连接去重；初始未连接场景不携带旧合成原生日程，连接反馈数量与实际格子一致。原六件实际文件/888,514字节与8课程/8作业/12文件/4公告节选继续内嵌，原始数据不进Git，未伪造读取真实Mac课表时间。

|验证层级|本轮结果与准确边界|
|---|---|
|合成行为|144文件/1,062项全通过；相关六文件29项后，新增定位/跨年等四文件19项通过。原ScheduleTimeline两项原样保留，另追加跨年；ScheduleVisibility新增4项，CalendarIncrement新增1项。颜色验证来源属性与分类，实际视口几何/色彩/窄窗需用户浏览器确认。|
|静态与构建|lint439文件、TypeScript、空envDir/仓库外生产构建、Storybook类型、exporter18项、秘密/文档/diff通过。Python未改未重跑；不扩大原生后端范围。|
|本机直接file|本轮最终文件由系统打开，打开命令不代表窗口交互成功；本机浏览器file路径拒绝状态另存最终记录。真实窗口的事件矩形/当前可见范围/颜色/连续操作及窄窗仍待验。|
|HTTP|本轮未再次执行；上一批HTTP无GET且eval超时只作失败历史，不算本HTML验收。|
|正常软件|未替换安装，新源码未实装；版本2.1.4不递增，真实系统日历/Windows/复杂Office/校园服务另验。|

首次补测试时误覆盖了既有ScheduleTimeline文件，已从当前HEAD恢复其完整原用例，再将新复现放到独立ScheduleVisibility，追加跨年检查；不删除原回归。中间duplicate JSX属性、与旧文本断言重名的状态说明及不存在的时间字段选择器在针对测试发现并修正，日志first-targeted/increment-targeted/repaired-targeted保留。未放宽断言或秘密扫描。

源码验证前后与提交前指纹 `116ef7c350a9afe0adbb2a90c26883ac6468bc22fecd8f8d43957ac22aa5d803` 一致。完整证据 `/private/tmp/sjtu-calendar-visibility-20261209`（baseline/targeted/verification-final/export-receipt），唯一HTML **59入口/712配置步骤/440内嵌资源**、22,094,258字节，SHA **77ead827ad6e7616dfcd0a3503c7233e6d386c7b14ff90e525ab716606ff9773**；本机下载和最终附件一致。数量是配置统计，不等同全部真实浏览器操作通过。未fetch/push、云端业务任务、CI、部署、改版本、替换应用或改真实配置登录，水源只读；下一步完成本机直接file实际视口与新源码原生验收。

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


## 2026-12-15 按钮、界面说明与隐藏窗口清理

按用户要求并行遍历前端按钮、小字文案和原生窗口生命周期。12份CSS统一常规36px、紧凑32px、内嵌28px按钮与居中图标；主按钮恢复黑白，修复晚载样式覆盖、AI顶部按钮、暗色开关及窄窗换行。Canvas改为“排除课程”，移除重复说明，保留课程选择、错误与实际操作结果；设置、AI、资料、云盘等小字已精简。

InfoTooltip仅打开时创建portal；AI浮层在入口移出DOM或祖先隐藏时关闭。受控CampusBrowser仅创建WKWebView与滚动容器，不创建独立NSWindow；保留后台页面、会话、挂载租约、Dock重开和独立浏览器入口，并修复关闭后的迟到初始化/事件。

最终167个前端文件1339项测试、Biome、TypeScript/Vite、Storybook类型检查、55个窗口/会话回归通过；49份CSS解析通过。原生可见WKWebView在1280/640、浅/深主题共60场景2219次控件检查，缺陷与错误为0。初次完整测试中2项依赖常驻隐藏提示的旧断言失败；改为聚焦打开并验证完整业务信息后，最终全量通过。

新PyInstaller、严格签名验签、bundle/FFmpeg/Office/ZIP、实际包内Dock/自动化自检和隔离启动检查全部通过。安装到/Applications/SJTU Learning Assistant.app并重启，278份前端资源逐文件与验证构建一致；安装版可见主窗口1个。WindowServer原始条目不能等同NSWindow数量，另有5条无标题隐藏记录，具体来源未确证，未按尺寸删除。隔离最小pywebview仅有1个WindowHost，不能据此推断实际安装App全部辅助记录的类名。

安装前后296任务、328消息、68会话完整记录哈希及5份配置哈希一致，数据库quick_check=ok。原有11月21日running历史记录保留；当前模型在途/排队请求均为0。版本2.1.4不变，本轮未push或云发布。证据目录/private/tmp/aime-ui-cleanup-20261215。


## 2026-12-16 新手实际配置引导（历史）

以校园登录、Canvas课程连接、AI API和首次连接确认四步替换旧七步巡览。官方网页在引导内打开；步骤、来源、URL、模型和密钥草稿在返回时保留；返回配置定位密钥输入。保存后执行真实验证，验证成功只解锁手动下一步；打开网页、保存和验证时锁定切步，暂存退出保留进度。仅保存非敏感界面进度。旧completed碰到明确双空白配置或首次读取失败时回到第1步，主动later仍保留。

Canvas教程以已核实的中文页面“允许融入使用的外部软件”“创建新访问许可证”“生成令牌”为准。学校AI教程包含阅读须知、本人确认责任承诺、Start进入表单、本人填写提交、等待审批及已有获批申请导入。没有任意供应商模型ID输入；固定可用模型列表仍按真实后台支持。自动分类开关不作为API连接前提，不为引导擅自启用自动功能。

后端证据通过SSO/GetInfo、Canvas真实课程读取、AI一次最小无工具文本请求产生，凭据或模型改变后失效。Canvas有Token时仅验证Token，网页Cookie不掩盖坏Token；无Token的网页课程验证明确显示来源。正式版本active与shared凭据根分开，只有明确匹配的当前版本路径才使用共享根；独立空白根仍禁止隐式读取外国凭据。

Mac pywebview忽略storage_path且private_mode会清默认store，本轮没有使用该行为。新配置目录在WKWebView初始化前分配独立持久store并在导航前核对identifier；已有正式数据库的旧安装继续沿用默认store。网页profile标记保留同根重启，根删除重建产生新标记；不清理正常App网页登录存储。

真实原生验收从独立空白目录开始，仅复用用户允许的现有校园登录，不复制生产API Key。新建短期Canvas Token由引导表单保存并实际读取8门课程；学校AI从官方已有获批申请领取并导入，deepseek-chat返回实际文本。四步手动完成、窄窗footer36px、配置草稿返回、暂存/重启、完成状态刷新保持通过。另一个全新目录按正式版version-profiles/2.1＋shared结构也完整通过。无已有获批申请的用户仍需本人提交并等待学校审批；本轮未提交新申请，不能冒称新申请获批。

主要回执在/private/tmp/aime-onboarding-20261216：native-flow-v4.json、native-flow-versioned-v5.json、backend-final.log。后续安装与精确回归以release/verification.json、release/mainline-installation.json及installed-onboarding.json为准；不要把早期失败/单项通过回执当成最终整流程通过。版本2.1.4保持，本轮不推送或云发布，原任务和资料保留。


最终本机2.1.4已重新打包、签名并安装：171前端文件1389项测试、176后端测试和38子测试通过；包内Dock、自动化与启动检查通过。正常安装App四步原生点击、窄窗官方页返回、切步锁定及完成均通过；278安装Web资源与验证构建相同。安装和原生连接验收后297任务、330消息、69会话及5份配置哈希与安装前基线一致。后续Windows实机与新学校申请审批仍不计入已通过范围。


## 2026-12-17 2.1.5 发布接续：CI 调试连接修复待原生验证

本轮公开 Release 仍是旧 v2.1.5，未成功替换。远端分支当前为47a0611fef56420d47aaddf679bc4ed2ebb22cd4；诊断run 49952156164确认真实Windows EXE约6秒出现主窗口，profile与SQLite已创建，但CDP端口始终未监听。故不能将其110秒超时概括为主窗口未出现。

微软维护者说明Runtime150+高权限host不再读取WEBVIEW2_*环境覆盖（https://github.com/MicrosoftEdge/WebView2Feedback/issues/5640）。候选为Windows GitHub CI增加精确应用HKLM策略租约，先证实TokenElevation，再传递原随机端口；Job回收后恢复原值和类型，失败仍阻断。没有改产品普通启动、110/115秒期限、所有权、真实桥接、正常关闭或首次资料断言。新依赖纳入发行源码指纹。IPv4/IPv6诊断只输出布尔与计数，不改变门禁。

历史localStorage误报经本机定向Gitleaks验证，为6d501c4c29b05a0e53906c7aa23760febee47076:scripts/product_gallery_experience.mjs:generic-api-key:48。已移除原全局allowlist，改为唯一精确指纹；该提交定向扫描通过。本机完整历史扫描180秒未完成，尚不能宣称全历史通过。普通CI已显式加载.gitleaks.toml。

本机在同步候选前连接中断；PC尚无本次策略源码，仅保留先前.gitleaks.toml/.gitleaksignore的未提交变更。当前独立候选源码基于远端47a0611，在隔离Linux副本通过282项测试、350子测试，含normal、fallback、策略租约、集成回收、发行证据及历史门禁入口；这不替代Windows原生执行。前端未改，不重复上轮1461项证据。

恢复PC后先核对 /Users/bytedance/Projects/sjtu-sso-2.1.0 与 aime/1796044800-sso-210，保留未提交的精确ignore变更，同步本候选并完成本地文档/当前秘密检查。推送候选会触发Windows 真实首次启动诊断。诊断通过后，执行release.yml，同标签v2.1.5，replace_published=true、use_local_macos=false、macos_runner=macos-26。不得删除旧已发布tag或先修改公开说明。全部required jobs和替换事务成功后，独立回读标签提交、下载10项资产及证明，再更新公开说明。


### 2026-12-17 本机恢复与启动过渡修复

本机已恢复连接，0bffc73候选综合门禁实际通过：3875项后端、1461项前端、782历史提交无秘密命中。Windows真实clean启动完整通过；80e6d039首帧诊断确认第二次bootstrap的首帧仍为about:blank、shell=False、bridge=True，而TargetInfo已指向预期URL。修复仅允许尚未见过预期URL的该初始空白帧在原期限内等待；看到预期页面后再回空白、其他URL或不正确shell仍拒绝，最终页面/桥接/正常关闭/SQLite要求不变。

同轮macOS全量3877项通过、唯一失败为超时测试假定子Python在200ms内写完文件；夹具改为父先准备stale-success文件，再真实子进程sleep，保留.2秒监管和真实回收断言。旧Release49958147314已取消，公开资产未改变；新候选继续保持2.1.5并执行完整双端发布。

## 2026-12-17 83c14e0 原生备用目录清理误判及精确修复

完整Release 49964838812的通用、Windows预检及Mac原生任务成功。Windows真实EXE、包内音频、校园、Office、MCP、便携ZIP与Inno编译通过；真实Setup同版本安装两次，安装后main/backend、空白资料和损坏缓存启动、SQLite、正常关闭及学习资料保留全部通过。最后独立fallback的真实EXE也正常启动，Edge实际使用备用目录、桥接回读、正常关闭和自有进程回收通过；失败发生在验收器恢复其合成目录ACL，尚未进入公开资产替换。原始回执的history/learning=false是恢复异常后的未执行状态，不能推断真实资料丢失。

独立Windows诊断确认两个问题：Windows PowerShell5.1的ConvertFrom-Json根数组再次经@()包装后成为嵌套数组，SDDL方法拿到字符串数组而失败；改为直接赋值后，两份原始SDDL均可解析。随后发现Set-Acl会自动增加DiscretionaryAclAutoInherited位1024，原始与恢复后的两个DACL的完整二进制字节都相等，owner/group/protected相等，仅此内核控制位不同；逐字SDDL比较误报。恢复判定现在要求完整ACE二进制（含所有SID、掩码、类型、顺序和继承标志）、owner、group及全部其他控制位一致，只识别内核管理的AutoInherited差异。仍执行原Set-Acl、原期限、严格拒写和所有资料/真实启动断言，不跳过清理。

独立原生运行49971012337于2026-12-17完成：真实拒写和恢复、两个文件哈希保留、权限变化拒绝两项测试成功。访问掩码、ACE标志、owner、group或保护位变化均被拒绝，单独AutoInherited记账差异被接受。首次新增用例中的枚举位运算在Windows PowerShell报InvalidCastException，显式转整数再转回对应枚举后通过。诊断仅在私有合成目录工作，输出阶段、布尔和异常类型，不输出账户、路径或资料正文。

新增真实ACL回归随Windows完整预检自动执行；独立smoke可在约30秒内定位这类验收器问题，避免先重跑半小时打包。接下来保持2.1.5，从最终提交执行完整双端发行；只有同提交原生证据、Setup、fallback及发布替换事务全部成功并独立下载核验，才标记正式完成。

## 2026-12-17 v2.1.5 双端替换发布完成

此前待发布记录已由本节的最终回执替代。正式发行仍为 **2.1.5**，未增加版本号。完整运行 [49971268327](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327) 的必需任务全部成功，备份旧资产、标签租约替换和资产回读事务为 `completed`。发行源码提交为 `a0d4a3c8e26398296b0565ec16817ef034cee919`；[正式 Release](https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.5) 包含 Windows x64 Setup/便携 ZIP、macOS arm64 DMG/ZIP、源码 ZIP 及各自 SHA256，共10个资产。

公开发布后另行下载全部10项资产，大小、GitHub资产摘要、SHA256 sidecar、标签提交和事务记录逐项一致。Windows便携与安装后的无参数EXE均通过首次启动和损坏缓存恢复，实际主窗口/页面归属、真实桥接回读、空白SQLite和正常关闭均通过；真实旧目录ACL拒写时核对Edge实际备用目录、原学习资料与历史标记保留、ACL恢复和自有进程回收。真实Setup同版本安装两次，中文安装目录与既有配置/资料保留通过。包内FFmpeg的合成离线音频验证及微软运行库签名也通过。

Mac原生DMG验证、只读挂载、包一致性、FFmpeg与隔离首屏/桥接自检通过；公开Mac ZIP的版本plist、主可执行文件、FFmpeg和前端字节另与同run的Mac原生证据一致。Mac首屏自检使用拒绝业务请求的隔离后端，不能称为真实校园账户或付费模型端到端验收。用户电脑企业策略和学校新申请审批仍属于用户环境验证。

本轮normal超时的确证原因是高权限GitHub Windows host下WebView2 Runtime150+忽略环境调试参数，已用CI限定、确切应用名的临时HKLM租约解决并恢复；产品普通启动未改。首次bootstrap可在TargetInfo更新后暂留about:blank，只容许尚未见过正式URL、shell严格False的初始过渡，在原期限内继续等待。Mac超时夹具由父进程预写陈旧回执，再真实启动/终止子进程，避免200ms内落盘的环境假设。全量测试与最终原生证据确认通过，未跳过启动、安装、目录恢复或发布门禁。

防复发：先确认正确仓库、分支、版本和未提交修改；文档、当前秘密与历史精确规则先查；目标OS分别测试平台语义、原生模块和目录权限。推送源码不代表发布，双端冻结包/Setup/normal/fallback及同提交证明全部通过后才替换；发布失败沿用同版本处理，旧tag与资产先备份并由租约事务回滚。最终必须独立下载核验。历史密钥误报只放行唯一已核对指纹，不扩大规则。发布事务的attempt按其JSON字符串格式与GitHub数字run_attempt严格对应，独立核验不假设两个字段类型相同；断点继续核验时重新计算已下载文件摘要。

独立验证记录：`/var/folders/3b/m859bddd53g21y_0xp76w6vh0000gn/T/sjtu-release-215-verified-a8x857ls/independent-verification.json`。关闭记录后如有单独文档提交，保持已验证的发行tag与源码提交不变，不因此重建或递增版本。


## 2026-12-17 学校模型凭据保存故障接续

本轮保持 2.1.5，沿用 `aime/1797486194-wiki-retrieval`，基线 4e57151，两端工作区起始干净；不推送、不创建 PR、不替换安装版或公开 Release。

检索结论必须分版本：公开 v2.1.5 对应 a0d4a3c，仍同时有关键词优先和 Wiki 优先提示，预取 Wiki 但 fallback 关键词搜索；不能称已稳定切成 Wiki，也不能称向量 RAG。工作分支上轮已改为定位学期课程→Wiki 地图/概念→source_ids 原 MD 核验，关键词降级记录原因。上轮有限真实课程/来源证据继续有效，未扩大到全库；本轮不重新构建生产 Wiki 或消耗学校模型额度。

截图学校自动连接和手动 Key 保存均失败在本机凭据阶段。冻结 Windows 启动桥实际使用共享加密文件，后端包装与平台识别遗漏导致 blocked 缓存不可重试；桌面 Windows 重试原先为空操作。已修显式初始化、状态和存储名称、保存前恢复、AI缓存清理、无密钥分类错误、写锁期限、Windows共享冲突短重试、二进制字节规则及失败描述符回收。缺 key/腐败配置保留原密文，不能通过删除配置解决。申请打开等待异步结果，宿主切换不再虚报页已加载；引导重新读取会先明确重试后端。

新入口 `--credential-storage-check OUTPUT [--root ROOT]` 只读正式凭据，临时目录自检合成保存/恢复；输出固定原因和布尔结果。实际冻结验证脚本 `scripts/verify_credential_bundle.py` 已接入 Windows 构建，源码指纹纳入相关模块与启动桥。详细防复发记录见 [Windows 兼容记录](docs/development/windows-compatibility.md)。

仍未确证截图 Windows 机器初始失效是拒写、文件占用、丢 key 或损坏；不能把源码缓存缺陷扩大为唯一现场原因。当前没有 Windows 设备，新的 Windows EXE、安装及普通用户 WebView2 整流程尚待执行。用户收到学校邮件是学校系统通知，应用不会代发邮件，保存失败不需要再次申请。

本轮验证汇总：Linux 全量 3947 项与 1411 项子测试通过，28 项按平台跳过；追加统一写锁错误分类回归进入最终定向测试。前端 91 项、修改文件 Biome 与 tsc/Vite 构建通过。Mac 原生定向 283 项与 404 项子测试通过；独立实际冻结包凭据自检通过，当前 Mac 正式凭据只读状态 ready，检查前后文件内容一致。当前秘密模式扫描、795 个提交历史 Gitleaks 与文档 2.1.5 检查通过，未扩大误报规则。Windows 新候选 EXE/Setup/普通用户 WebView2 和截图现场初始原因尚未验证；源码、安装包、公开 Release 状态分别记录，不能用旧发行证明替代。

最后一处统一写锁错误分类修正后，Linux 定向 282 项与 404 项子测试通过（2 项平台跳过）；Mac 追加冻结入口 9 项通过。以最终源码重新冻结、签名校验并运行实际 Mac 可执行文件，凭据自检再次通过。候选只在独立临时目录构建，未安装到正式应用目录，未执行新的 Windows 原生发行。


### 2.1.5 Windows 本地日志验证迭代

本轮只构建 Windows，保留原稳定版与 Mac 资产。设置中的“打包运行日志”保存脱敏 ZIP，用户自行转交；不增加远程上报。导出包含固定格式启动失败和本机凭据状态/错误码，过滤原异常正文与学习内容。窗口无法打开时可运行 `"SJTU Learning Assistant.exe" --export-runtime-logs "C:\Users\用户\Desktop\运行日志.zip"`。冻结 EXE 日志导出门禁使用中文空格临时路径，核验 ZIP 可读、脱敏和原文件保留；公开验证版仅在 Windows 全量测试、真实启动、安装及恢复门禁通过后上传。CI 结果以本轮运行记录为准。


Windows 单端发布拆分为独立 job 时，未检出仓库的 `gh` 命令必须显式传 `--repo`，不能依赖工作目录。上传失败不递增版本、不重建已验收二进制；恢复时绑定原 run/attempt/source SHA，验证三项源码/Windows 检查 job 全部成功以及 Actions archive digest、产物 SHA256 和原生报告，再从草稿公开同一批 Windows 资产。仅发布失败可以进入恢复流程。


### 2026-12-18 2.1.6 长程稳定候选

并行审阅已修同步同轮身份/多通道 partial、Canvas 已存令牌复用/单批授权、UTF-8/owned fd、当前模型首正文连接/错误分类/并发去重、WebView 计时起点/固定诊断、学校申请响应限额/读取期限、升级失败恢复/取消交接竞态。新增只读版本发现与顶栏绿色徽标，启动/4小时/回前台到期检查，显式点击才安装；关窗停滞HTTP资源退出已做红绿验证。Gallery 内存桥补新只读接口，未放宽 unsupported==0。Mac 测试预加载原生 PyObjC，新增 Windows Medium 受限令牌独立实验仍需原生执行。

版本保持2.1.6；本候选准备完整源码/双端冻结/安装/恢复/公开发布，源码推送不代表发布，最终原生与公开下载结果后补。工作分支仍 aime/1797486194-wiki-retrieval，原main735f6d4与旧公开2.1.5保持。学习资料与其它worktree保留，真实配置只读的有限验证另在仓库外执行，不输出密钥。

af8208b 的运行50115985326：通用全量和Mac原生成功，Windows全量4079通过但三项失败，草稿尚未公开。scan耗时断言改异步屏障，HTTP剩余期限改精确0.125秒；ASR状态观察每轮一次读取并记录实际状态，四秒期限保持。两文件Linux/Mac各61项通过，ASR状态是否解决仍需新Windows结果。等待当前Windows原生任务完成再收集Medium/Setup结果，失败继续同版本修复；草稿已上传Mac DMG，换提交前必须下载核SHA并备份现有候选资产及元数据，不能再假设零资产。

该轮Windows真实冻结、两次Setup及安装后normal/损坏缓存/资料保留成功，新增Medium因诊断器无回执失败，fallback未执行。短程三次拆分确认0xC0000142在新token追加用户默认ACE后消失，随后private目录写权限缺失导致退出2。fd30cd3的第四次50125117714完整source smoke成功，Medium bootstrap真实回读及source/parent保持、无策略、自有进程回收通过；155项Linux/Mac专项通过。这是诊断器修复，不冒称朋友现场唯一根因。原af8208b草稿唯一DMG已下载并核SHA，元数据和资产保存在/private/tmp/sjtu-216-20261218/draft-af8208-backup；下一步仅对本轮未公开草稿租约重绑最终提交，完整双端发行与公开十资产独立下载仍必须完成。

37e3612 的完整运行 50125735671：通用 Python 4111 项、前端1496项、Windows Python4101项和1424子测试通过；当前与816提交历史秘密扫描无命中。冻结EXE、两次Setup、安装后normal/损坏缓存/资料保留通过。Medium完整EXE在110秒返回window/timeout，token/private/source/parent/policy检查均通过，但控制器丢弃worker的内部轨迹，不能确认有无GUI或CDP。fallback未执行，公开发布被阻止。Mac因hosted ARM64容量不足15分钟排队取消，没有开始构建；不是产品失败。

草稿2.1.6仍空，tag/两端HEAD/远端工作分支均37e3612186788cc19f460b422c36d37a61252d8a，main与稳定2.1.5保持。现补独立Medium窗口诊断及失败proof保留，使用已公开2.1.5固定摘要portable做桌面A/B，结果不能替代最终2.1.6。Release在启动门禁前内部保存候选portable+sidecar；后续换macos-15完整同提交发行，仍须fallback、双端冻结、Setup、公开十资产匿名下载及正式Mac包隔离安装。PC证据在/private/tmp/sjtu-216-20261218/windows-frozen-37e3612与windows-release-37e3612.log；不要重新使用af8208b专用事务脚本处理当前空草稿。

47709be已同步并推送工作分支，tag仍37e3612。短程50133225569旧2.1.5桌面A/B均确认正确WindowsForms窗口、initial/gui Medium token、winsta0/default、原Noop及source/parent/policy保持；CDP listener均False。观察耗尽期限及外层清理覆盖错误是诊断器缺陷，不计产品关窗失败。下一组仅controller租借确切app的CI调试策略，worker自身仍Noop、原策略须恢复，仍不替代最终2.1.6。证据/private/tmp/sjtu-216-20261218/medium-window-ab-47709be下嵌套sjtu-learning-assistant/sjtu-learning-assistant/build目录；Mac专项163、Linux关联275/361子测试、Windows专项127通过。

d81b2c0短程50135540465：旧包确切app的controller调试租约正确安装、worker指纹匹配并恢复，窗口和Medium/Noop保持，但CDP listener仍False，首因page/timeout；临时目录清理和自有进程树回收均True，不能称实验成功。仅旧包诊断继续补Job内Edge进程/精确debug flag、主HWND的Chrome子控件（标注Job外broker）、原生Profile/LocalAppData只读权限、IPv4/IPv6和WM_CLOSE信息；179项专项通过，没有修改产品和正式门禁条件。

空草稿元数据已备份，经精确tag租约将2.1.6绑定d81b2c09fd7e70070b18388b255637f163fa6f85，事务completed。完整运行50137659553已启动，macos-15 ARM64已实际获得host并开始构建，Windows同步构建。此运行将内部保留实际2.1.6 portable，后续短程可复用，尚无公开成功。工作分支后续观测提交不在活动run期间改tag。发布工作流下一候选改为Medium失败后仍执行独立fallback收证，原publish仍要求全部required jobs成功。草稿标签API返回404不代表草稿丢失，专用事务改按授权发行列表精确匹配；失败查询未产生任何修改。

008b958已推工作分支。短程50139044907仍page/timeout，但Edge6/debugflag2/Chrome子控件3均实读，两种协议无监听；normal_close=True、WM_CLOSE实际处理、退出0、活动进程0、temp清理及原policy恢复均True。worker NativeLocalAppData解析后OPEN_EXISTING报路径不存在3且与env不同，Profile根可读写，controller两目录正常。接续仅将normal隔离的Windows AppData改为USERPROFILE/home下标准Local/Roaming/Temp，并补安全路径分类；原DOM/桥接/110秒不变，108项原关联与196项Medium关联通过。需下一轮同包实验证明，尚不能称目录就是唯一原因；活动完整run/tag继续d81b2c0。

d81b2c0完整run的通用结果已成功：4127 Python/27跳过/1414子测试，1496前端，19文档/163链接，当前与818提交历史扫描无命中。Windows全量和Win/Mac冻结仍进行中；完整日志/private/tmp/sjtu-216-20261218/release-checks-d81b2c0.log。短程日志/回执/private/tmp/sjtu-216-20261218/medium-runtime-008b958，嵌套目录结构与此前相同。

## 2026-12-18 用户本机跨文件问答修复

保持2.1.6和 `aime/1797486194-wiki-retrieval`，两端起始HEAD为1ce000f。公开2.1.6绑定0de677e，不含这轮修复；不要以本地源码/候选验收宣称已替换公开包。旧双端发行最终结果见[Windows兼容记录](docs/development/windows-compatibility.md)，本轮轨迹及覆盖见[Wiki第二阶段记录](docs/development/wiki-retrieval-stage2.md)。

KnowledgeEvidence合并本轮实际MD分页、检查指纹/间隙/冲突、定位直接引文，来源不再错指末块第46页。概念来源在原预算内自动续读，全部发布来源经概念准入及原文完整核验后收敛；不干预校园网页/联网。整轮期限接入真实HTTP观察器，无steering也能中断停滞，迟到完成被拒绝，付费响应保留。规范化保留数字/运算符/ASCII词项边界，解释符号不当作原始证据。

本机真实验收仅2026-2027 Fall/数据库原理与系统的关系模型MD15863字符及SQL MD3199字符：原题completed/2请求，追问completed/3请求；5次HTTP200、JSON/DONE有效，281.355秒退出0、自有进程回收。课程分页→scoped Wiki→地图/概念→source_ids原MD，无关键词降级；复用隔离Wiki，built0/cached1。原始SSE离线复核新增请求0，无未核验引文，σ说明为解释性补充。原题最后生成仍196.492秒，不宣称模型速度或全库稳定。

447个原MD/原件字节保留。真实问答中另一pending生产清单记录并发变化，保留回执、不归因/回滚；验证器未写生产Wiki。最后只读盘点仍1/345：publication 1 completed/10 pending，build 1 completed/8 failed/2 pending，10组指纹过期。隔离12页/两来源不计入生产全课或全库，过期来源需重建独立审校。

Linux扩大回归324项/37子测试通过，1平台跳过；最后数字/公式保护后定向46项、Mac最终120项通过，原始SSE再次离线核验通过。真实本地HTTP响应头/首token停滞在一秒期限中断，无重试、观察线程退出、原客户端随后可用。退出顺序纯单测mock JAccount避免沙箱代理依赖，不改产品代理；Mac先预加载PyObjC，隔离HOME/凭据/外网。当前秘密、841提交历史扫描通过，精确误报规则未扩大；文档版本2.1.6与174本地链接检查通过。

最终源码已在 `/private/tmp/sjtu-wiki-fix-native-20261218-final` 重新冻结，签名、包体、FFmpeg、Office、冻结MCP地图/概念/原MD、隔离WKWebView首屏全部退出0，PYZ含loop/knowledge_route/knowledge_evidence。未安装到正式目录、公证或发布。Windows本轮无新的EXE/Setup/普通用户启动及恢复原生回执，不能用旧包结果代替。后续发布仍需同提交完整双端/备份事务，不递增版本或直接移动公开tag。

### 持续迭代：生产覆盖推进至3/345

新增显式已审校单批导入，最多6来源，核验当前原MD/课程/导航/正文/独立审校，恢复相同概念和关系，经现有批次缓存发布；拒绝人工修改、来源变化和学期冲突。原文件不改，增量构建复用导入批次、只处理其他来源。验证器新增 `--import-reviewed-wiki`，保存原模型响应及付费片段，精确定位被拒引文；新增表格转述提示及“课件第n页”范围识别，没有放宽直接引文条件。

同一两来源隔离发布已先暂存后正式写生产Wiki，数据库partial 2/59、12页；当前全库3/345，1 completed/1 partial/9 pending，不能称全课或全库完成。模型请求0，447原文件、旧Wiki、隔离证据、其他课程记录保留，原清单备份及证明在 `/private/tmp/sjtu-wiki-production-adoption-20261218-attempt2`。首轮占锁失败保留，不删锁。安装App正常退出请求20秒未确认终止，随后编译锁释放；未强杀，不能把释放锁当作进程退出成功。

新普通问答实际读生产partial地图/概念及两份原MD，无关键词搜索；4次HTTP200、198.523秒后引用核验failed，原文件/清单不变，监管退出1且回收。模型把原表格“比较”列名和运算符内容合成直接引文，未能逐字核验；通用修正没有解决，现新增精确失败引文提示。回执 `/private/tmp/sjtu-wiki-production-chat-20261218` 保留。后续仅复用前三次已付费响应再请求一次真实修正，不能计为四次全新真实调用。新测试和最终候选包结果后补，版本和公开Release仍2.1.6未替换。

精确修正复验使用前三次旧响应回放+1次新HTTP200，300.033秒timeout，退出1且回收，447原文件不变；不能宣称已解决复杂综合稳定性。第一次回放误取自动补读assistant，4.243秒failed/0真实请求，纠正后才进入实际修正；保留反例，不能计模型故障。有效复验回执在 `/private/tmp/sjtu-wiki-production-targeted-repair-20261218-attempt2`。

新SQL WHERE分组前/后问题在生产Wiki下completed/3次全新请求，173.696秒退出0且回收；地图→概念→SQL MD3199字符，0关键词检索，答案转述WHERE/HAVING并附准确SQL来源及partial范围，原MD和清单保留。离线核验无未核验直接引文。回执 `/private/tmp/sjtu-wiki-production-simple-chat-20261218`。本轮新增HTTP共8次，不再追加同题或付费构建；基础题成功不代表复杂题或全库完成，也不代表速度已足够。

Mac/Linux最终相关各246项/19子测试通过。最终候选 `/private/tmp/sjtu-wiki-production-native-20261218` 的冻结/签名/包体/FFmpeg/Office/冻结MCP/隔离WKWebView均退出0，PYZ含新增导入模块及本轮知识链路模块。正式安装、公开Release及新Windows包未替换；生产3/345与安装版状态分别记录。新历史/当前秘密扫描和最终本机提交以收尾回执为准，不改原精确规则。

收尾时PC连接中断：最后两份文档增量同步返回设备超时，结果未知；其后只读检查返回设备离线，未重试、未提交本机工作区、未安装或发布。断线前确认本机HEAD仍20f1316，本轮代码改动、首批记录及新增回执测试已同步，Mac246项和最终冻结已成功返回；最终文档是否落盘需重连核对，不能宣称本机已干净提交。完整源码及明确验收结果保存在本轮交付快照；复连后先核对分支/HEAD/未提交修改，不覆盖任何其他工作，不重新付费生成已有Wiki。


## 2026-12-18 全量 2.1.6 同版本签发接续

用户明确授权完整 Win/Mac Release。本机连接恢复，已核 PC 的八个源码/测试文件与最终本机冻结候选一致；两份文档停留在本轮初稿，保留副本后同步最终结果，不覆盖其他 worktree 或学习资料。继续现有工作分支，正常推送，不直接推 main，也不在验收前移动公开标签。

本轮发行说明已更新为生产有效覆盖3/345与新生产简单题completed、跨文件failed/timeout的真实边界。同步能增量推进和复用缓存，不保证只等待即可全部生成。本次全量指双端发行，并非全库Wiki完成。完整Release采用replace_published=true，在全部同提交检查通过后持久备份旧7资产，再以租约事务替换；源码、发行和匿名下载分别确认。
