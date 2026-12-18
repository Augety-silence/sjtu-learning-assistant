# Windows 兼容性与启动排障

## 2026-12-18 最新2.1.6全量签发完成

发行源码与tag为 `0ee436852169123c49458e501b6d45d89e5f9f36`，[完整运行50274115429](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50274115429)成功，全部同提交必需任务通过，旧7资产备份后transaction completed，公开新10资产。文档收尾不移动标签。下面旧0de677e及待验状态只指当时。

Windows全量4484项/1463子测试、38平台跳过，前端1496项通过。新frozen EXE无参数normal clean/corrupt-cache/bootstrap实际主屏/bridge、退出与回收通过；Inno实际编译、中文空格路径两次同版本安装、安装后启动、资料及配置保留通过；Medium三次启动与source/parent/policy保持通过。真实旧WebView2目录ACL拒写恢复、actual userdata匹配fallback、历史/学习保留、真实ACL恢复及自有进程回收通过。包内CLR/pythonnet/加载器、FFmpeg、ASR、Office、Wiki MCP、凭据和日志导出通过。

独立下载10公开资产，摘要/大小、4ZIP CRC、5sidecar、源码commit均通过；Win主EXE2c008c58a7508a0f46ed31fa11c8962a65109244cec0cfcce687c3a6d230b4c4和前端c70e85f27d0d59d801ce31c65d6ca73a11d1a7d827da300a79e03a3839c9a592与本轮原生报告一致，PYZ含新知识模块。Mac4498项/1453子测试、24跳过，公开ZIP/DMG在用户PC实际复核及中文空格隔离安装三次启动成功。准确课程覆盖3/345及复杂问答失败边界见[Wiki记录](wiki-retrieval-stage2.md)，真实学校账户不在CI合成范围。

旧/var临时路径别名和Windows ZIP根路径导致的私有复验误报已定位并复核，原链接边界与产品不变；当前/843发行历史及846本机合并历史秘密扫描通过，未扩大规则。最终公开摘要和回执见[发行说明](../releases/v2.1.6.md)及[交接](../../PROJECT_HANDOFF.md)。


## 2026-12-18 Wiki跨文件修复的封装边界

本轮版本仍2.1.6，知识证据模块经loop/knowledge_route静态导入。实现纯Python分页/引用核验，夹具使用UTF-8明确字节写入，覆盖LF/CRLF；无新增mkfifo或POSIX 0600断言，未修改Inno/CLR/WebView2/ACL/CI策略。真实本地HTTP停滞的期限与资源回收回归通过；这不是Windows原生验收。最终Mac源码重新冻结，PYZ已核对新模块，签名/包体/冻结MCP/隔离WKWebView全部通过，Mac最终相关120项通过。

公开2.1.6的0de677e及下节完整Windows发行证据继续有效，但未含这轮修复。新Windows EXE/Setup、普通用户与拒写目录恢复须在本轮最终提交另验，不复用旧包证明。完整检索范围与生产1/345边界见[Wiki记录](wiki-retrieval-stage2.md)。

## 2026-12-18 最终同提交发行通过

发行源码/公开标签0de677e、完整运行[50202618252](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50202618252)、attempt1全部8作业success。Windows全量4449项/1463子测试通过、38跳过；Linux4460项/1453子测试、前端1496项、Mac4463项/1453子测试通过。当前及840 commits历史扫描通过；两项新固定build指纹误报仅按完整提交/文件/规则/行精确排除。

真正冻结EXE的无参数normal clean/corrupt-cache/bootstrap、Inno实际编译与2次中文空格路径安装、安装后浏览器/bootstrap/normal启动全部通过。Medium三次实际启动成功，父权限/策略保持；fallback对旧WebView2目录制造真实拒写，实际userdata匹配可写目录，正文/bridge、历史/学习保留、真实ACL恢复、子进程回收全部true。旧轮URL mismatch本轮未复现，未证明唯一机理；normal和canonical spec指纹保持，未采用备用失败分支改造。两个Windows原生归档已核digest/CRC，公开ZIP中EXE/前端摘要与同轮报告一致，具体摘要和完整范围见[交接](../../PROJECT_HANDOFF.md)。

Mac本轮DMG一次创建并完成原生核验；公开ZIP在正确PC匿名下载后，CRC/签名及隔离中文空格安装的三种无参数启动均通过，AX正文可读、退出0、进程和历史保留。7公开资产独立匿名下载的摘要/字节数、4ZIP CRC及2sidecar均通过；Release2.1.6已公开，稳定2.1.5不动，工作分支已推送、main尚未合并。Windows此轮是CI原生验收，朋友机器的真实校园账户及凭据授权仍需其实际验证；下方为历史失败和修复，不能当作最终仍未通过。

## 2026-12-18 新同轮封装阻断与被动诊断

完整运行[50198412175](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50198412175)、SHA5119a99/attempt1最终failure。Windows全量4410项/1463子测试通过、38项跳过；之前配置确认SQLite夹具失败本轮已通过。真冻结EXE的manifest、资源、ASR、Office、Wiki MCP、凭据、日志、校园浏览器通过。normal clean及corrupt-cache bootstrap成功，正式corrupt-cache在page/wrong_target停止：TargetInfo mismatch=url、initial_blank=false，正文与bridge均未读，自有进程回收。便携ZIP、Setup、Medium及fallback位于阻断之后，均未执行，不拼接旧轮成功。

独立被动TargetInfo分类新增响应形状、协议、同主机/同源、路径/查询类别，不保留原URL或查询值，不增加请求或修改门禁。33定向、196关联通过，旧33定向31失败/2通过。normal SHA仍 `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b`，canonical spec SHA仍 `4083dfde71403f00bb4966cb3ce1870c096bdb6c11005e7c51e0c73a0cc00d94`。独立instrumented运行[50201439717](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50201439717)、SHA7c840cc三次真正冻结启动均成功，TargetInfo均精确预期https同源，正文、bridge、正常退出与进程回收通过，trace未丢失/未失败。渲染首次空白过渡在原期限内恢复。回调记录partial，第三次错PID过滤32项，不能声称全量回调证据完整。没有复现旧URL mismatch，根因仍未确定，instrumented成功不替代正式Release。

同轮Mac全量4424项/1453子测试通过、24项跳过，DMG因hdiutil Resource busy阻断。最小构建修复仅对该精确错误最多3次重试、每次120秒，校验成功后原子替换旧包。双环境100项/390子测试通过，Mac实际创建、完整性、只读挂载与应用树比对、FFmpeg和卸载成功；本地包应用仍5119a99。当前无公开2.1.6资产，完整双端发行仍需新同提交原生结果，稳定2.1.5不动。详细本地目录、摘要与资料边界见[交接](../../PROJECT_HANDOFF.md)，下方为先前记录。

## 2026-12-18 重新授权的本地验收

用户要求自动编译先做Mac验收和Windows原理测试，再打包。正确PC已同步87f0429；Mac178项/9子测试通过，原Dashboard后台在隔离回归分析课程中完成Wiki生成、独立审校、10页面发布与重启缓存。首次两次真实请求完成构建，但总体保留夹具返回false且未保存差异，因此保留失败回执；随后缓存自动复验和全新根完整构建逐项核454文件全部保留，无新增HTTP，worker回收。实际课程、来源及限制见[交接](../../PROJECT_HANDOFF.md)。

本轮Windows原理集356 passed/6 skipped/100 subtests，另6项字节/长路径/盘符/锁重试/取消/msvcrt/Wiki指纹探针通过，禁止真实外网请求。测试执行于Linux；5项真WindowsACL/junction/PowerShell和1项Mac目录专项跳过。已满足本轮进入打包条件，不替代新的Windows冻结包和安装验收；旧fallback page/wrong_target根因仍待新证据。版本保持2.1.6，稳定2.1.5及其他worktree保留。

## 2026-12-18 收敛后的边界（历史）

最后完整候选为 `2eb1448bfcea70a962822ebf71783f7ed42ec787`，运行 [50190985058](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50190985058)，attempt 1、最终 failure。main 和稳定 2.1.5 保留，2.1.6 仍为草稿（id `486752485`），已核仅一项 Mac DMG。停止新增流水线，最后源码修复不计入本候选已核原生结果。

Windows 全量为 1 failed / 4385 passed / 38 skipped / 1463 subtests，899.66秒。唯一失败为配置确认拒绝后的 SQLite 状态读取锁冲突。原夹具使用 DELETE journal 且 close 后未 join；生产工厂每次 connect 已配置 WAL、foreign_keys、5000ms busy_timeout，默认 SQLite 也通常有5000ms timeout，不能归因于单纯缺超时。夹具改用生产工厂并在 dispose 前有界回收 worker，保留全部业务断言；旧夹具三条新回归全红，新文件8项、关联146项/66子测试通过，尚无新 Windows 复验。

同轮真实冻结 EXE 的 normal clean/corrupt-cache、Inno 实际编译与中文空格路径安装及安装后启动通过；Medium 已真实通过（26.7秒）。原生 fallback 约6秒失败于 `page/wrong_target`，proof=null，未拿到正文/bridge。ACL denial、真实 ACL 恢复、history 与 learning 保留为 true；目录字段默认 false 不证明实际目录选择。未匹配 CLR 事件不能证明不存在所有原生故障。

收尾独立修复 fallback 消费器未接纳新成功 bool 的缺口，以及失败时丢失已有净化状态的缺口。成功严格校验 `target_info_initial_blank`；失败仅保存固定 target bool/enum、已验证 userdata bool 和 `listener/job/command_line/userdata_switches/userdata_selection` 调用边界，原异常原样抛出，不增加查询、权限或时间预算。2个成功消费旧红例和3个丢证旧红例转绿；最终关联421项/384子测试通过，2项原生ACL跳过。消费器应产生 invalid_response，不能解释已经报告的 page/wrong_target；新证据代码尚未在 Windows 实际运行，具体现场原因仍未知。

normal SHA `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b` 与 canonical spec SHA `4083dfde71403f00bb4966cb3ce1870c096bdb6c11005e7c51e0c73a0cc00d94` 保持；产品普通启动不引入 CI 调试策略。当前源码仅在沙箱保存，本机连接超时，未确认收尾推送或完整 Mac 最终回执。发行仍须同提交通过 Windows 全量、fallback、双端封装与独立公开下载。下方为各历史轮回执，不能拼接成新候选完整通过。

## 2026-12-18 2.1.6 回执与待验收边界（历史）

工作分支 `aime/1797486194-wiki-retrieval` 已推送 `b6954872323e022b147df22e33d72c11c6a8ea4b`，仅补测试中的真实未启动 Window；产品修复及 `v2.1.6` 标签仍为 `571e119`。main 保持 `735f6d4`、尚未合并，2.1.6 为无资产草稿（id `486752485`），稳定 2.1.5 未改。后续候选的最终 SHA 和新 run 尚未核定，不以旧 `16c7e24` 代称当前候选。

完整运行 [50185979746](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/50185979746)，attempt 1、SHA `571e119`，最终 failure，三个发布作业 skipped。三端完整测试的失败均为旧 `test_client_lifecycle` 替身缺少 `run_js`：Linux 1 failed / 4373 passed / 27 skipped / 1417 subtests，Mac 1 failed / 4376 passed / 24 skipped / 1417 subtests，Windows 2 failed / 4361 passed / 38 skipped / 1427 subtests。补齐后本地完整 4373 passed / 28 skipped / 1417 subtests，309.79 秒，关联 92 项 / 59 子测试通过；最终三端仍须重跑。当前扫描通过，834 个历史提交无秘密命中，文档 19 份 / 164 链接通过，均不代替后续候选的检查。

同轮 Windows 构建成功：原 canonical spec 与 `normal` 门禁指纹保持，真实冻结 EXE 无参数 clean、corrupt-cache 均读到主屏正文与真实 bridge，正常关窗退出 0、自有子进程回收。Inno Setup 实际编译 19.891 秒，中文空格路径首装与同版本覆盖共两次安装，安装后 `normal` 两场景通过；旧资料、配置和资源匹配保留。包内 Office、MCP、credential、runtime_logs、campus 检查及独立拒写目录 fallback 恢复通过。这些结果证明本轮的对应路径，不代表全部原生门禁通过。

唯一原生失败为 Medium：clean 和 corrupt-cache 的 bootstrap 通过，第三次 corrupt-cache 在 `page/wrong_target` 退出，正文和 bridge 未读到。三个 EXE 真实 token=8192、非管理员/非提升，主窗可见，未匹配 CLR 事件；空事件不能证明不存在所有故障。自有进程已回收，父权限和策略保持，不把 CI 专用权限策略带入产品。该轮失败目录内容未保存，不能据退出分类推断原 URL 或唯一现场根因。

另已独立确证验证器首次目标回读的竞态：目录精确发现预期 URL 后，`Target.getTargetInfo` 的同 ID/type 首次 `about:blank` 被立即报为 `wrong_target`，只一次调用且仍余 2999ms。已有渲染期等待未覆盖该前置分支。最小源码修复与关联验证已完成并冻结：仅在原 deadline 内等待同 ID、`page` 类型的首次空白过渡，补固定布尔/枚举净化状态，严格 identity/type、foreign URL、正文/bridge 条件及预算保持。Medium 只保存精确白名单，发行消费器严格核新增布尔证据，缺字段、错误类型和 unknown 继续拒绝。

最后关联 349 passed / 384 subtests，10.02 秒，保留一条旧 ZIP warning；11 项定向用例旧红新绿。真实本机 WebSocket/CDP 已按空白→精确 TargetInfo→正文→bridge→正常关闭与回收完成，但不等于新同轮 Windows 原生结果。新 `normal` SHA256 为 `2fec058104b33eaeb748fbe2efc35cd3dfe7f708fd30d3e726938b651aae016b`，诊断 pin 同步，canonical spec 未改；`571e119` 旧轮原指纹保持历史事实。新候选仍待同轮原生验收；独立红例不能证明旧 Medium 失败必由空白过渡引起，也不能宣称朋友机器已修复。

正确 PC 已保留完整日志 `/private/tmp/sjtu-216-20261218/final-571e119-50185979746/` 和 Windows 内部归档 `/private/tmp/sjtu-216-20261218/individual-571e119-50185979746-windows-release/`。`windows-campus-frozen-release` 已核 Actions digest、CRC，SHA256 为 `54c5cab59378e7e72d5d9b278cdbd53924446c912ad64b5515ae149c685f374a`；内部归档不等于公开资产。447 原 MD/原件保留，Wiki 实际覆盖仅 1/345，跨文件最终模型回答仍 failed。最终同提交 Win/Mac、安装与恢复、资料保留及公开资产独立下载全部通过后才发布，同版本失败重试不递增版本。

下面均为历史记录，旧“当前”或“下一候选”只对应记录当时状态。

## 2026-12-18 2.1.6 候选 16c7e24 的关闭异常（历史）

同提交 16c7e24 的完整运行 50162470549 最终 failure。Windows 源码宿主全部 15 项、完整测试 4232 项与 1426 子测试通过；冻结 EXE 的校园浏览器、Office、MCP 通过。正常无参数 clean 主窗已读到正文与 bridge，但关窗退出 0xE0434352；message=1、Wait=0、active_processes=0、退出码可读且仍余 104406ms，排除本次消息失败或期限不足。Setup、Medium、拒写目录检查尚未执行，具体 CLR 栈仍未知，文件拖放专项修复不能视为整个退出问题已解决。

采集器本轮未查询事件：windows-release 没有自己的作业时间，windows-preflight 的 GITHUB_ENV 不会传入另一个 job，空 --since 在查询前失败并被误归为 unsupported_context。防复发须在实际采集 job 初始化时间，分别报告缺失时间、无效时间、平台和查询失败；无事件不证明无故障。独立冻结诊断与正式 Release proof 分开，所有退出条件和原期限保持。两端完整验收和公开下载仍待下一候选；Mac 本轮未取得 runner，没有构建结果。

d11a6e9 / 50167003944 独立诊断已确认事件查询能完成，但冻结前因 FFmpeg 复用固定旧发行 ZIP 摘要失效而阻断。正式 2.1.5 同版本替换后，应先以官方资产身份、公开 sidecar 和两处匿名独立下载核验新固定摘要，再核六个指定文件和当前配方字节；不得取消摘要检查或动态信任未知包。当前 ZIP 为 82,188,515 字节、c8d6da5b28738adc21278b08d2d54970b04098ac8ec3bc458c02cebe1fe44f6d，完整 CRC 和配方核验通过，原生 FFmpeg 仍须在 Windows 执行。这一失败发生在 EXE 执行前，不算产品 CLR 复测。

97e013d / 50168122113 在独立冷启动的 target 匹配阶段超时，主窗已可见且端口 owned，未进入正常关窗；b833c40 / 50170665874 则记录 about:blank→预期 HTTPS 页面在11.625秒内完成，正文/bridge通过，关窗仍0xE0434352。当前 PID 的1026事件确证 System.NullReferenceException 和 Python.Runtime.Invoke 两帧，未知帧仍需细化，不能将前者超时归因于后者或认定唯一模块。被动目录观测复用原响应、不新增HTTP、不放宽匹配或期限。

另两个已用红例确证的 loader 缺口已最小修复：completion 必须匹配已捕获目标 NavigationId，避免旧空白页抢先推进状态并吞掉目标失败；原错误HTML线程先排队，再调用同步 native report。保留30秒、严格正文/URL/bridge、关闭与线程启动失败保护。105项/83子测试及真实生产报告的受控 MessageBox 验证通过；同步弹窗不可强制撤销，不能声称全部线程已经回收，也不能用这次源码修复宣称 CLR 根因已解决。

下一取证已限定精确 Python.Runtime owner/method、Reflection 和 Control/Form/Application 方法，未知帧只计数；不输出原始事件正文、签名或路径，不改变发布门禁。与 loader 修复联合365项/110子测试通过。测试继承的无效代理曾使旧 Desktop 用例在初始化时失败；同源基线同环境也7失败，子进程隔离代理后通过，产品和真实Windows环境保持。秘密误报仅按准确历史测试行指纹处理并复验。

bea3dfd / 50173331407 的独立冻结在11.125秒读到精确预期页面、正文及真实bridge回读，关窗仍退出0xE0434352且尚余98500ms。当前PID=7440的1026事件已识别System.NullReferenceException与MethodBinder.Invoke、MethodObject.Invoke、MethodBinding.tp_call；没有Control、Hide、Finalizer确证帧。这些帧只能证明managed绑定入口，不能确定被调用方法或卸载是唯一根因。下一取证限于独立instrumented冻结包的固定回调进入/返回/异常及Python帧，原样重抛、原清理前收取；普通spec、启动顺序、期限和退出0门禁保持。诊断不算Release proof。

58828f3 / 50176555443 的instrumented实测中on_closing、on_close、hide、clear_user_data均正常返回，随后仍发生同一CLR退出异常。10条固定记录没有异常、坏记录或错PID；最新8条输出截断明确omitted=2/partial，不能误报日志缺失或回调失败。正文/实际bridge通过、关窗仍余83766ms，PID=2592的事件匹配成功。下一取证转向回调之后的线程和managed调用，不对已正常返回的4回调做未证修复。

24eab87 / 50179652950 的clean正常退出成功，corrupt-cache则在run_desktop_app清理与returned之后崩溃，尚余74077ms。当前CLR事件已精确识别InternalPythonnetException、NRE和ReflectedClrType.GetOrCreate→Exceptions.SetError→MethodBinder链，类型转换失败成为确证；原始触发方法仍未知。最新8记录全为main清理，遮蔽28/32条中的早期快照，不能推断全部后台线程结束。下一读取优先保留2次快照和非main调用；首次通过与后续失败分别记录，instrumented的调度变化不作为产品修复或Release proof。

a1e64fc / 50181973357的完整sidecar确认关窗时util._call业务线程、EdgeChrome.evaluate_js原生调用均仍在途，主清理阶段又有新的JS回复，最后桌面主函数返回后发生CLR类型转换崩溃。32条已保存、遗漏4、坏记录/错PID均0；准确InvalidAsynchronousStateException字面未观察到，原始managed异常类型仍未知。修复需在本Windows窗口接受退出后阻止新调用，并解除无法取消的Python/native等待；不能仅固定延时或catch整个CLR。5.4源码中的局部semaphore无超时、ContinueWith读取失败可能不release是确证缺口，新的窗口级Task路径须核JSON/Promise、取消退出与真实包正常关闭，仍不能以instrumented结果替代正式发行。

## 2026-12-17 Wiki 检索改造验收边界

第二阶段记录见 [Wiki 检索改造](wiki-retrieval-stage2.md)。新路由为 Python 静态依赖；两端冻结规格已有知识资源、技能提示、AGENT.md、迁移文件，Windows 规格保留 WebView2 的架构 loader、pythonnet/CLR。MCP 冻结检查已扩展为合成 Wiki 地图→概念→原 MD，并继续拒绝越权调用；Mac本轮新冻结二进制已实际完成；Windows新冻结EXE仍待原生执行。

新增夹具固定 UTF-8 字节和 LF，不依赖 Windows 文本写入换行；报告只在 POSIX 设置/检查私有权限，不引入 mkfifo。长任务由自有进程组回收；Mac 测试预加载原生模块，避免重复导入。路径/权限/缓存/运行库/安装器/CI 策略源码测试通过不能替代新 Windows 冻结包。Inno、ACL、初始 about:blank、CI 临时策略和产品普通启动本轮未改；既有 2.1.5 发行成功不作为新代码的原生证据。

## 以下为既有 v2.1.5 双端发行记录

该次发行版本保持 **2.1.5**。当时用户要求替换现有发行资产，因此采用显式同版本替换；默认发行仍不覆盖已公开版本。

## 已定位的问题

| 现象 | 原因与修复 | 防止再次出现 |
| --- | --- | --- |
| 主窗口能打开，校园登录页面空白或提示不支持 | 原宿主只装配 macOS WKWebView。新增主 Form 内独立 WebView2、账户隔离、私有 Cookie 回传、挂载隐藏恢复与退出处理。 | Windows 源码和冻结 EXE 均执行本地页面原生检查，不能仅用 macOS 测试代替。 |
| Edge 提示无法读写浏览器数据目录 | 只创建上层目录，无法发现旧 EBWebView 子目录的权限或文件占位问题。启动前以随机独占文件实际创建、写入、读取、删除探针；只对最多三次名称碰撞重试，权限错误立即转入当前用户的可写备用目录。 | 覆盖父目录、EBWebView、Default、符号链接、备用目录隔离与全部候选失败。学习资料与配置保留，浏览器缓存不直接删除。 |
| 一直停在加载界面，失败后没有反馈 | 原加载器只等待 loaded，映射、渲染或桥接未就绪时没有完整时间边界。新增就绪探针、30 秒边界、关闭取消与迟到回执保护。 | 独立错误报告和失败页面不依赖已经卡住的渲染调用；UI 映射异步排队。 |
| 自检全失败并超时，无法区分宿主和校园控件问题 | pywebview 的 worker 先于主 Form 创建；旧自检开始过早，失败清理还可能阻塞 UI。 | 等待 shown、宿主和主 Core 后再创建子控件；关闭有限等待；报告保留第一个失败阶段。 |
| 源码正常，安装包的网页操作失败 | Windows spec 遗漏项目 JS，运行时读取不到校园页面脚本。 | 校验 CPython、stdlib、WebView2/pythonnet、三项项目 JS，以及前端真实 imports、lazy chunks 和 CSS。 |
| 带空格的附件路径定位到错误文件夹 | Explorer 的 /select 和路径拼成单一参数。拆分参数，保留受控副本路径校验。 | 覆盖中文、空格路径和不同平台，不能只检查命令启动返回值。 |
| 音频转换弹出黑色控制台窗口 | windowed 应用启动 FFmpeg 时未使用 CREATE_NO_WINDOW。Windows 分支抑制控制台；ASR 子进程输出明确用 UTF-8 解码并容错。 | 覆盖平台分支、中文路径、标准输入输出、超时及错误脱敏。 |
| 窄矮窗口里登录页面几乎没有可见高度 | 引导在上下布局中挤占网页。操作指引可收起，展开时合理使用左右布局并允许内部滚动；保留手动检查入口和用户选择。 | 960×640、800×600、760×512、640×480 初始网页高度为 354、244、156、124px；键盘和按钮可见性另做回归。 |
| 异常后临时文件持续被占用 | 文件描述符创建后，流初始化失败没有回收。为 fingerprint、临时下载、受控附件副本增加 owned-fd 回收。 | 4 项红测复现后，81 项关联测试、6 个子测试通过；保留原异常、检查点、原件与重启恢复。 |
| 小屏初始窗口超出屏幕 | 固定 820px 外框已超过 1366×768 屏幕。shown 后按实际原生工作区异步约束窗口、最小尺寸与位置；不额外乘 DPI。 | 几何与 Desktop 相关 56 项测试、36 子测试通过，真实 WinForms 工作区测试随 Windows 发行预检执行。 |

## 安装器补齐运行时

Setup随包提供在构建阶段从微软HTTPS获取并验证有效Microsoft Corporation Authenticode签名的Evergreen bootstrapper。已有运行时直接跳过；缺少时在安装流程中说明并请求一次安装同意，静默安装也执行同一运行时复核，不能把“文件复制结束”当作安装成功。下载用自有Python子进程整体90秒边界，安装签名检查30秒、bootstrapper210秒、注册表复核20秒，Inno外层自有进程句柄再限定总300秒；失败阻止文件安装及启动。

检测用户级HKCU与机器级HKLM32，保留非管理员安装。真实Windows构建将运行生成的Setup，在中文空格目录安装两次，核对全部冻结文件、清理旧_internal，并在隔离资料根首装、覆盖及安装后程序运行的三个阶段比对配置和学习文件。Mac上的12项准备/失败测试和4子测试通过，6项Windows原生PowerShell检查跳过；不能描述为已完成Windows安装验收。原生报告和已验签来源清单随本轮Actions留档。运行中的应用、企业策略及用户自己的Windows环境仍须分别验证。

运行时受微软许可条款约束，构建同时生成通知文件。分发方法和每用户安装见[微软官方分发说明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution)，许可见[WebView2下载与许可](https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download)。

## 启动失败分类

Windows backend 失败根据明确的异常组件区分 WebView2 Runtime、冻结包加载器、pythonnet/CLR、.NET Framework、VC 运行库及架构错误。不能确定原因时给出本地 logs/desktop.log 诊断入口，不将所有故障归为运行时缺失。界面使用固定文案，日志只记录异常类型与分类，避免直接展示原始异常路径或秘密。独立30秒启动边界在 webview.start 前启动，仍覆盖未发出 loaded 的异步内核失败。

## 字体编码与秘密扫描

候选66e8e5f的完整Python及前端测试通过，但官网字体的Base64编码9处偶然符合AWS access-key格式，秘密扫描因此阻止发布。已核这些命中全部来自合法SFNT字体，解码内容不命中秘密规则。修复将59个CSS/KaTeX字体作为静态二进制资源按需读取，4个PDF离线字体保留原内嵌数据协议，保持内容哈希和官网引用一致；不能简单允许整个JSON文件或放宽密钥规则。

## 为什么容易在 Windows 才暴露

问题集中在平台边界，而不是业务接口：原生控件生命周期、文件权限、Windows 路径与子进程、冻结包的数据文件。macOS 开发环境里成功的源码运行，不能证明 Windows 的冻结 EXE 具备相同资源和行为。windowed 应用没有终端，还会让异常看起来只是“打不开”。

以后先用 Windows 原生预检发现宿主与编码问题，再验证冻结包的主页面、桥接、校园子控件、资源和退出，最后制作安装器。失败报告必须区分启动、内核、脚本、挂载和关闭阶段；安装包、源码和证据绑定同一提交。禁止把合成校园页面通过描述成真实学校账户登录成功。

## 真实权限测试发现的二次问题

首版探针使用 tempfile.mkstemp。Windows 实机 ACL 回归在完整测试的 98% 阶段停住，120 秒线程栈直接指向 tempfile 的 PermissionError 重试：os.access(W_OK) 未反映真实 ACL，造成大量无效重试。首轮合成浏览器和模拟权限测试通过，仍不足以证明这条路径正常。

改为最多三次随机文件名的独占 os.open，只有真实碰撞才重试，拒写立即返回备用目录；流初始化失败也回收裸 fd。碰撞保护、拒写次数和 fd 清理回归通过，关联 82 tests、36 subtests；Mac 跳过两项真正 Windows 检查。Windows ACL 和 WinForms 窗口检查提前到独立三分钟步骤，随后仍运行完整测试。下一候选29e5536的真实Windows先行步骤在2.88秒完成：权限错误成功切换备用目录，真实WinForms工作区测试通过；唯一失败是测试在拒权仍生效时读取旧历史。将历史内容核验移至恢复ACL后，生产探针和窗口逻辑保持；修正断言顺序后，候选66e8e5f的独立真实Windows检查28项全部通过，无跳过，包括拒写子目录恢复与真实WinForms工作区。该轮完整发行因官网字体编码被秘密扫描误判而取消，不能将其描述为完整Windows验收完成；最终源码与安装包仍由下一轮同一提交的双端原生流程确认。

## 提交后发现的平台测试问题

候选c73b727的完整Linux检查通过：Python3513项、1098子测试，前端1423项，历史扫描752个提交无泄露。Windows独立28项与新增6项原生PowerShell检查全部通过；全量3489项通过、35项跳过、1092子测试，唯一失败为测试将“中文 空格/bootstrap.exe”固定写成正斜杠，而真实Windows参数正确使用反斜杠。断言改用str(Path(...))，完整参数边界与时长要求保留。

安装器/启动诊断测试独立放到全量前，五分钟上限，失败直接阻断；全量仍继续作为发行门禁。真实Setup进一步从中文空格安装目录复用严格的校园原生浏览器与资源检查，覆盖GUI、CLR及JavaScript，而不是只验证Office命令行能够运行。此追加结果由下一轮同一提交的双端原生流程确认。

## 本轮验收边界

截至当前整合，本机完整 Python 回归为 3413 passed、1041 subtests passed、1 skipped；新增音频回归及相关测试为 112 passed，附件定位相关测试为 9 passed、2 subtests passed。Windows 源码原生校园预检已经通过 15 项检查，48 个 UI 请求均完成，报告 schema 2。此结果仍是本地合成页面；第一批 Windows 完整单元测试已通过：3388 passed、34 skipped、1039 subtests passed。最终提交增加的恢复与工作区测试由双端正式发行继续验收。上述本机回归不等同 Windows 实机通过。

同版本替换先验证全部候选资产和两端原生证据，再备份旧资产与元数据；公开版本保持可下载，替换失败恢复受影响资产；硬中断仅剩 prepared 备份时须显式 recover-interrupted，先核备份、tag 和当前资产，未知并发修改拒绝覆盖。用户日常校园登录、学校审批和真实模型请求不属于合成发行检查。

## c8eb80e 发行门禁与音频补充修复

Actions 49875978398 在同一提交完成 Linux Python 3516 项、1098 子测试、前端 1423 项及 753 个历史提交的秘密扫描；Mac 构建和冻结包通过，Mac Python 3519 项通过、9 项跳过。Windows 独立权限与窗口 28 项、运行时/安装/诊断 34 项及 30 子测试、6 项原生 PowerShell 全部通过；Windows 全量 3493 项通过、35 项跳过、1092 子测试通过。

该轮 Windows 打包仍被 MaterialsView 一项 5000ms 测试超时阻断，未生成 Windows 安装器，备份和公开替换均未开始。分类与恢复分类测试无须加载 PDF 引擎，已显式提供文本预览夹具，保留文件身份和原断言，不提高超时。Linux 追踪确认无关 PDF 工作被移除；不能将 Windows 用例总耗时 50.8 秒全部归因于 PDF 导入，修复有效性由下一轮 Windows 构建确认。

手动 ASR 上传另发现两个真实缺口：Windows 非 WAV 使用 macOS afinfo 得不到时长，小体积长音频因而绕过本地 3600 秒分段策略；WAV 分段只按 PCM 数据计算 50MiB，额外 44 字节文件头触发自身上传拒绝。Windows 改用应用 FFmpeg 本地探测，30 秒期限、无控制台、UTF-8 容错和有限诊断读取；未知时长先转 WAV 再分段。分段预算扣除文件头并按完整帧取整，原 50MiB/3600 秒限制保留。

关联 62 项回归通过：真实 4000 秒 16k 单声道音频分为三段，首段含文件头恰为 52,428,800 字节，64,000,000 帧及 PCM 哈希完整保留，真实 multipart MockTransport 通过。新增 Windows 离线门禁用 bundle 内 FFmpeg 在中文空格目录编码一秒 AAC/M4A，调用生产探测、转换和分段，再核解码后的 PCM。该检查是生产源码 Python 配合冻结包 FFmpeg，不宣称执行了冻结应用 ASR 或真实远程模型请求；AAC 有损解码仅允许一帧填充，不与原 PCM 强行比同一哈希。门禁失败阻断打包，报告 windows-asr-native.json 与本轮原生证据一起留档。

这类问题说明平台检查须覆盖所有业务入口，不能仅验证录播转写就推断手动上传也正常；字节限制须包含完整封装，不能只计算有效载荷。下一轮同一提交必须重新通过双端构建、冻结包及真实 Setup，才能替换公开 2.1.5。

## 正常首次启动与安装后空白配置

正常 frozen 无参数启动在进入 desktop_app 前先执行版本 bootstrap。损坏的 profile 元数据或目录访问失败可能在应用日志与启动分类建立前抛出异常；Office 与校园自检的命令行模式会跳过这条普通启动路径。故障注入确认了该边界，不能把 PyInstaller 默认错误窗口概括成必然静默。

Windows version runtime hook 现为这类初始化失败显示固定中文窗口，安全日志仅记录阶段、白名单异常类型与时间，不保存原始异常或凭据。日志追加上限 16KiB，非阻塞锁限制并发写入，无法保存或窗口失败仍退出失败状态；原 profile 保留，不以空白替代配置掩盖故障。Mac、开发启动和命令行 helper 行为保持。该边界不覆盖更早的 FFmpeg hook。

真实 Setup 增加安装后 EXE 的现有 --version-compat-check --step read：使用全新中文空格资料根、隔离用户目录、禁用系统凭据兜底和 legacy 迁移，核当前版本 profile、加密本地存储、无 probe、SQLite 完整性与迁移版本。报告明确 normal_gui_invoked=false；原有安装后浏览器 GUI、Office 和原资料哈希检查继续执行。两份整合回归 31 项、17 子测试通过，Windows msvcrt 锁和实际安装后 bootstrap 由下一完整发行验证。

## c20d3a3 原生崩溃的调查边界

Actions 49884229634 的 Windows Full 在 2000 文件备份续传用例、SQLite do_execute/do_commit 阶段出现 0xC0000005，故全量未完成，Windows 打包和公开替换均未发生。旧 c8eb80e 同一用例约 83.9 秒通过；本轮在目标前 400 项耗时约 264.5 秒，旧轮约 124 秒。两轮 Python 3.12.10、SQLAlchemy 2.1.10 和 pytest 9.2.0 相同，runner 镜像分别为 20261207.335.1 与 20261213.340.1；实际 SQLite DLL 版本当时未记录。

本轮 120 秒 faulthandler 转储后约 72ms 出现访问冲突，两份栈属于同一线程；这些是时间相关证据，不能据此认定扫描或 SQLite 本身为根因，也没有共享连接并发的证据。用例同步执行约 4000 次持久事务，旧临时 fixture 使用默认 DELETE journal，而生产数据库工厂已配置 WAL。已将 fixture 对齐实际生产工厂，保留 2000/1200/800 和重复运行零远端请求等全部断言，不缩减规模、不跳过用例；原生过程必须再次通过。发行预检补记 Python/SQLite/线程安全等级/SQLAlchemy 和 SQLite DLL 哈希，以便复发时区分环境与源码。

夹具整合验证：同一 Linux 沙箱顺序计时 39.4381 秒降至 12.4972 秒；两次均为 8015 条 SQL 和 4000 次提交，busy_timeout=5000、synchronous=2 保持。两个完整相关文件 31 项、2 子测试通过；PC 整合回归同样 31 项、2 子测试通过。该结果说明夹具与生产策略对齐及回归通过，不能替代 Windows 原生 AV 复测。

## 2e5ee57 完整检查与 PDF 用例边界

Actions 49888189235 的 Linux 完整检查为 3574 项、1122 子测试、前端 1423 项通过，756 个历史提交无泄露；Mac 构建、DMG/ZIP 和冻结包通过，Mac Python 3577 项、1122 子测试通过、9 项跳过。Windows Full 为 3551 项、1116 子测试通过、35 项跳过，2000 文件续传用例明确通过；这轮仍使用 20261207.335.1 镜像。原生身份为 Python 3.12.10、SQLite 3.49.1（threadsafety=3）、SQLAlchemy 2.1.10，SQLite DLL SHA256 为 8daa45684bf6688fca28d956b2e8942f2fa98f656675ce68e6d61dd869848a7a。此次通过不等于已确认前轮访问冲突的唯一根因。

Windows Build 在前端 FilePreviewDialog 的 PDF ready reveal 用例被阻断：预期错误正文尚未出现，DOM仍是“正在加载 PDF…”，对话框与关闭按钮存在；其他 1422 项通过。该用例依赖真实 pdfjs 动态加载、worker 和无效 test 字节解析时序，单独基线运行通过、CI则耗时约17秒。后续控制外部引擎与资源读取回执，保留 Dialog、NativePreviewBody、PdfSearchPreview 真实组件，分别验证正文完成及解析失败的显现与关闭，不能据此宣称产品 PDF 解析有缺陷。该轮尚未执行 Windows frozen/ASR/真实 Setup，所有发布步骤跳过。

## 校园浏览器终止状态与过期登录

Windows native_launcher 返回同进程 NativeCampusProcess，initialize 的 win32 分支创建 WindowsCampusBrowser/CoreWebView2。初始化失败或事件通道 EOF 原先不能及时释放上层 pending；登录界面还可能保持 opening。现对当前宿主的普通及私有回执及时结束等待，保留第一次结果，迟到成功不覆盖失败。EOF 即使 poll 暂时为空也标终态；状态元数据和最近已验证的 signed_in/reused 保留。隐藏挂载不重新启动失败宿主，用户显式重试才关闭旧宿主并新建，关闭等待有界。对象 terminate/kill 仅处理本浏览器控件，不终止主应用。

前端所有登录模式都处理 failed/closed/blocked，停止自动挂载和轮询并显示重试；opening/clearing 时不以旧 connected 完成登录。实际 SSO 校验已标 needs_login 后，enable_login 和旧缓存恢复保留该标记。同 JAAuthCookie 的 JATrustCookie 新增、变化或省略只更新 Cookie 内容，保留过期标记与 login_revision；新认证 Cookie 和有效登录继续原行为。没有缓存邮箱 token 时，校园门户和邮箱两个步骤遇到5xx返回网络错误，保留登录信息，不误判为过期。

这些缺口均有基线红例。整合后 PC 后端七文件 145 项、22 子测试通过，前端六文件61项与三文件Biome通过；原生 Windows 运行继续由下一候选发行确认。检查仅使用合成账户与HTTP回执，不操作用户凭据、Cookie或网络设置。

PDF 用例修正的相关四文件22项通过，外部引擎使用受控回执，关闭与ready绑定继续由真实产品组件执行；移除产品onReady的变异检查使两个PDF用例均失败，随后恢复原产品。独立扫描未发现其他Vitest非PDF行为用例有同样的未控制引擎冷加载依赖。Windows前置步骤增加校园失败/SSO回归，全量仍保留，最终原生结果由下一同提交发行确认。


## 私有回执与 EOF 的分阶段回归

候选9888131的Linux全量出现一项失败：学校模型私有Cookie测试在StringIO读取完毕后仍断言通用请求未结束。新宿主生命周期在EOF时必须释放等待者，不能为旧断言恢复无限等待。测试改为在私有事件已处理、EOF尚未到达时确认通用请求未完成且结果为空；EOF后再确认它只取得固定invalid_response失败回执，不含私有Cookie，私有请求保留原回执。未修改产品路由、期限或秘密隔离规则。该修正由下一同版本完整发行重新验证。


## 失败后的重试按钮锁

9888131原源码新增两条回归确认：校园连接或OAuth同步在途时收到原生failed，started变为false并清理原effect；旧finally因active保护不再清理connecting，导致“重新打开登录页”永久禁用。失败处理及时释放当前connecting，保留请求去重和旧active保护。回归同时验证失败后立即重试、旧成功回执不解除新连接锁、不触发完成回调及新请求实际完成后恢复按钮。独立八文件100项和两文件Biome通过；最终由下一同版本双端发行验证。


## 终止入口统一恢复与失效链接

后续扫描确认原生phase、挂载拒绝、状态拒绝及返回unavailable四个入口都可能终止当前连接。统一失败处理释放connecting、停止started并只回调一次；新打开上下文重置失败标记。两处连接/sync的await返回后同时核active和nativeFailed，避免同批微任务里失败已经发生但React尚未cleanup时误报成功。回归分别覆盖校园登录与OAuth、立即重试、旧请求不解锁新连接，以及同批失败/成功；独立8文件108项通过。

目录Default使用exists会将目标已删除的链接当成不存在，跳过链接约束。改用lstat仅对真正FileNotFound跳过，其余交给既有目录校验或备用机制。沙箱复现并验证备用目录、原链接/历史保留和PermissionError不重试；追加Windows原生symlink与junction两种检查，放入现有三分钟权限预检。非Windows跳过原生用例不等于Windows已验收，最终由下一候选完整发行确认。


## 4f470de 主宿主超时与发行基础设施

Actions 49899754629 的 Windows 源码预检在host_core超时：主Form已解析，405次UI请求全部完成，主Core在20秒共享期限内未就绪，随后关闭时出现0x80004004 E_ABORT。未创建校园子浏览器，未执行新目录原生回归、Full或打包；lstat改动在该失败前尚未执行。E_ABORT可为清理关闭的结果，不能凭它断定原生初始化唯一根因。新增仅stdout的安全阶段耗时和主Core完成观察，保留schema2、15项检查、20/75秒期限和原处理，不自动重试、不扩大期限；诊断本身不能描述为已修复启动。

同轮Linux为3604项Python与1122子测试通过、14项平台跳过，前端173文件1438项通过，lint/build/docs/license和当前源码秘密扫描通过。历史秘密扫描未启动：Docker Hub认证端429导致镜像拉取退出125，没有秘密命中证据。下一候选去除该镜像拉取依赖，以固定官方发行文件和SHA256验证后运行同一扫描命令，规则与失败门禁保留。


历史扫描启动器固定Gitleaks8.28.0官方Linux x64发行包；SHA256 a65b5253807a68ac0cafa4414031fd740aeb55f54fb7e55f386acb52e6a840eb经官方checksum、asset digest和实际下载交叉核对。仅允许三项常规tar成员，拒绝链接、重复和越界；下载自有子进程90秒整体边界。使用私有临时目录与已验绝对binary，保留原detect/config/redact参数及非零退出；不再依赖Docker Hub认证端。独立新增27项及发行四文件103项共130项、247子测试通过。该启动方式仍由下一完整发行实际扫描全部历史。

## 自动更新缓存异常隔离

持续扫描在 cba2c0f 后发现：普通 frozen 启动会构造 AutomaticUpdater，合法 JSON 但错误的根类型或 phase 类型能抛出 AttributeError/TypeError，深层 JSON 能抛出 RecursionError，缓存路径拒权也可能在读取保护之外抛出 OSError。此处为非关键更新状态缓存，不是用户学习资料；尚无正常写入会生成错误类型的证据，不能称为普通安装必现问题。

修复限定缓存文件检查、解析与字段验证边界：仅接受已定义状态及界面使用字段的合法类型，保留有效更新记录、备份信息和活跃状态恢复；无效或不可读缓存保持默认可用状态，不修改或删除原文件，不捕获未知程序异常。合成红例复现后，整合五个相关文件为83 passed、6个真正Windows/PowerShell检查跳过、94子测试通过。新提交仍保持2.1.5，须由下一同提交双端原生发行重新验收；不能计入正在构建的cba2c0f候选。

## cba2c0f 安装器签名失败与真实首次启动门禁

Actions49903459044在同一提交通过Linux3637项/1122子测试、Windows3615项/1116子测试、前端1438项、Windows源码15项及冻结校园15项/72个UI回执；Mac任务完整成功，两次Python均3640项/1122子测试。Windows冻结EXE、包内FFmpeg、Office、知识MCP与1516文件便携ZIP通过；随后微软引导器验签进程返回1。真实Setup与后续冻结前端门禁未执行，发布job跳过，旧tag与7项资产保持。原日志不足以区分API、证书或publisher，不能把该失败归因于签名不合法。

追加053e771安全诊断与下载声明长度完整性回归，保留35秒验签/90秒下载和Valid+Microsoft条件，不回显原异常或路径，不发布未验签EXE。独立Windows run49912452986的26项PowerShell检查通过；真实下载为1993952字节，SHA256 aa0d34bc63ae42c4f6164c2ee6ecfdf573004a2d073234ef23394a8d8ada2577，诊断为文件存在且api_error，故继续定位查询/字段边界，不猜证书状态。

新的CI首次启动门禁直接无参数运行真实冻结EXE并使用真实后端；空白资料根场景核页面、窗口/调试端口/进程Job归属、settings_status与overview回读、版本profile及SQLite空库；损坏缓存场景先普通启动创建有效资料线，写入合成null更新缓存后再次普通启动，保留缓存原字节。115秒verifier worker期限与最多4秒自有回收，成功必须正常WM_CLOSE、主进程0退出并回收全部自有子进程；强制清理、旧成功报告和进程存活都不算通过。仅WindowsCI开启本地调试端口，不改变普通生产启动入口或本地手工打包；报告明确无真实校园账户或付费操作。整合六文件195passed/357subtests，9项Windows签名原生检查在本机跳过；此门禁真实Windows结果仍待下一完整发行。

## PowerShell 模块继承冲突

独立Windows run49916772405的33项原生检查通过，实际引导器与系统PowerShell两个对象都在Get-AuthenticodeSignature之前报CouldNotAutoloadMatchingModule。安全对照显示Security模块加载时ObjectSecurity的AuditToString/AccessToString/Sddl重复；它不是签名Status=NotTrusted，也不是下载不完整。微软[PSModulePath官方说明](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_psmodulepath?view=powershell-7.6)及[原始问题18681](https://github.com/PowerShell/PowerShell/issues/18681)给出完全匹配的pwsh7→Python→WindowsPowerShell5.1继承Core模块路径机制。NoProfile不会修复这种模块路径继承。

修复只隔离自有验证子进程的模块环境：Python移除大小写无关的继承变量并设置目标5.1内置Modules；PowerShell helper在首次自动加载前使用目标PSHOME下内置模块，OwnedProcess也传入5.1模块路径。父进程、系统注册表与网络保持。Valid+Microsoft Corporation判定、下载90秒、验签35秒、失败清理均保留。追加真正系统签名PE及中文空格未签名脚本对照，并检查污染父环境不被修改；整合六文件189passed/385subtests，17项真正Windows检查本机跳过，目标引导器修复仍由下一独立Windows检查确认。

发行预检已把微软运行库准备前置到依赖、校园检查和全量测试之前，失败证据复用always上传；关联98项/241子测试通过。教训是进程环境也是平台边界：需要测试真实Windows内置cmdlet，单纯用伪签名对象覆盖状态分支仍会漏掉模块自动加载失败。完整同提交Win/Mac与真实首次启动、Setup检查通过后，才替换公开2.1.5。


## 安装路径下普通启动与配置拒读

后续审阅确认便携目录有真实无参数启动门禁，而Setup安装目录原先仅有校园自测与CLI初始化。两者不能互相替代：同一EXE可能因安装目录、默认资料根、路径编码或资源解析不同而出现不同结果。Setup新增在中文安装目录下复用正常启动worker，独立空白资料与合成损坏缓存两种状态均需真实main/backend、窗口/调试端口归属、SQLite与正常关闭通过；嵌入完整proof，绑定安装EXE/index哈希并再次核学习资料保留。额外验证不改变用户登录态或资料根。

合成拒读复现另一条无提示退出：SettingsStore.load将读取OSError转为SettingsError后，服务构造或main二次读取没有对应启动提示。在桌面入口捕获这一明确配置错误，显示固定读取权限/配置检查提示，保留原配置，并继续关闭已创建的服务和数据库。界面与日志不含原始异常、私人路径或凭据；不以空配置掩盖真实拒权。两相关文件53项与42子测试通过，真实Windows仍以最终同提交发行报告为准。

f0843b4原生run49919180637中，污染父模块路径下的系统签名PE已返回Valid+Microsoft，中文空格未签名脚本仍被拒绝；37项中一项新OwnedProcess测试失败，因为WindowsPowerShell启动会添加官方默认模块路径。测试改为核内置模块存在、污染路径与实际PS7模块不存在、其他环境和父环境保持，不要求整条模块路径等于一个目录。不能把该次未执行的实际引导器准备计为成功。最新历史扫描覆盖769个提交、约86MB，无命中，最终CI仍重扫最终提交。


## 原生修复确认与发布证据归并

2cded94的独立Windows run49920236347全部37项检查通过，实际引导器下载1993952字节、SHA256 aa0d34bc63ae42c4f6164c2ee6ecfdf573004a2d073234ef23394a8d8ada2577；安全报告为prepared/publish，签名Valid、Microsoft发布者与时间戳均通过，异常链为空。修复现已在原生环境确认；完整双端与安装后主界面仍由后续最终提交发行执行。

Windows aggregate归并无参数启动、Setup、校园、ASR四份原始报告及SHA sidecar。消费端严格核报告有限格式、当前版本与SQLite迁移、真实正常关闭与学习资料保留、同run/commit、EXE/index/FFmpeg/Setup实际哈希；缺失、旧结果、失败、篡改或错误作用域不能发布。报告不进入公开下载资产，作为同run审计证据传递。不重复执行已通过的原生检查；整合六文件198项/430子测试通过。

本轮教训：Windows的WebView2、CLR与原生控件初始化、真实目录ACL、PowerShell子进程模块环境、中文安装路径和无控制台异常提示都是独立边界。源码单元测试或helper模式不能代表用户双击EXE。防复发需要在目标系统、同一冻结包与实际安装路径走main/backend和正常关闭，再将报告与最终下载文件绑定；无法读取的重要配置保留并提示，非关键损坏缓存隔离，拒绝靠扩大期限或递增版本掩盖失败。


## 关闭窗口后的可选拖放线程

继续深扫确认pywebview5.4的EdgeChrome.evaluate_js在异步Task失败时，continuation读取Result抛出而未释放局部Semaphore；WinForms关窗释放的是另一信号量。桌面初始化入口及DOM事件回调由第三方非daemon线程执行，二者都可能经同步evaluate_js无限等待，使窗口关闭后旧进程仍无窗存活。run_js(False)仍经过同一局部信号量，不能作为修复。纯合成复现使用未修改第三方方法和真实桌面初始化/DOM入口，故障与模拟关窗后仍能复现阻塞；合成线程均由测试回收。

修复限定Windows可选拖放：每窗口仅一个自有daemon worker，初始化与后续脚本串行执行；DOM回调即时快照本次可信路径/能力token，仅非阻塞提交到最多8项队列。关闭只发停止信号并停止接收，重复初始化不累积线程。Mac及其他平台保留同步路径。故障回归要求初始化和真实第三方DOM非daemon线程都及时返回、测试子进程正常退出；正常可信路径转发、满队列和关闭后拒绝也覆盖。它隔离可选拖放的第三方无界等待，不改变主后端、校园连接或付费任务。

发现此问题后取消尚未发布的候选49920873329，公开tag与7项旧资产保持。下一同提交完整发行重新验收真实Windows主界面和Setup，仍复用v2.1.5，不将取消run计为通过。


## e473e97主宿主Core阶段再现与独立验证

Actions49922531964同提交Linux3711项/1380子测试通过、25项平台跳过，前端1438项通过，772个历史提交扫描无命中。Windows运行库准备通过，source宿主shown/host_resolved在5.859秒，407次UI请求全部完成；22.437秒关闭请求后，26.765秒Core完成回调为COMException/E_ABORT。报告failure_stage=host_core、reason=shutdown_failed，尚未创建校园子浏览器；Windows全量/打包/Setup未执行，不能归因于已改的可选拖放或子浏览器目录。Mac仍在执行，其结果另以最终回执记录。

为区分environment创建、同期continuation和Ensure返回后的Core等待，selftest增加有限stdout阶段观察：独立await起点/剩余时间、单一已识别pywebview5.4callback被动trace、task状态/有限异常类型及HResult、主profile与控件布尔状态。before_show只挂观察，不再调用Ensure，未知callback/已有调试trace仅报告不可观察并继续；保存/恢复原线程trace，不改变20秒期限、poll、schema2或重试。未观测callback不代表未调用，profile布尔不替代真实ACL验收。新增独立Windows source smoke复用发行依赖、执行原生宿主与15项导航并保留合成报告，缩短失败诊断等待；完整双端发行仍是公开替换前提。关联五文件127项/379子测试通过。native报告生产源加入发行代码哈希绑定。


## 独立宿主通过与代理配置启动保护

8b6a63c的Windows source smoke49924758430通过全部15项检查。实际trace显示environment callback在1.672秒进入、task completed且未fault，Ensure调用正常返回；6.531秒Core完成成功，8.375秒关闭，138次UI请求全部完成，配置路径匹配/存在/普通写访问布尔为true。它证明该新runner上的宿主与校园控制流通过，不证明e473超时原因已被修复；保留20秒与75秒门禁，最终同提交完整发行继续执行该原生检查。

独立合成复现HTTPX构造遇坏代理端口或不支持协议会在JAccountService创建时抛InvalidURL/ValueError，发生在GUI创建前。明确HTTPX构造边界归类为proxy_configuration，其他ValueError原样传播；启动只捕获对应code，给固定代理/网络配置提示与仅类型日志、return2，保留原代理、配置、凭据及finally关闭。有效代理的连接失败继续归network，不误报配置解析错误，不绕过trust_env。测试使用真实HTTPX parser与阻止网络的transport哨兵，并核原文件字节和全部组件关闭。Mac上的合成Windows分支将临时根resolve为真实路径，避免固定/var系统别名被测试错当自定义链接；未改变产品目录校验。关联七文件229项/435子测试通过，文档与秘密扫描通过。


## Windows 夹具必须遵守目标系统的关闭语义

完整候选 8f2a6fb / Actions 49925610924 的 macOS 任务和 Linux 全量通过；Windows 源码原生 15 项、运行库准备与目录权限检查通过，全量为 3708 passed、37 skipped、1398 subtests，仅两项测试夹具失败，打包和发布未执行。SQLite 连接上下文只提交而不关闭，Windows 删除缺库场景的数据库触发 WinError 32；假 WebSocket 服务发送 ping 与响应后未读取真实客户端 Pong 即关 socket，Windows 触发 WinError 10053。二者不是本次产品启动异常，不能通过忽略异常或改产品期限掩盖。

夹具明确关闭 SQLite 连接，保留缺库拒绝及库不存在检查；假服务实际读取并验证 masked Pong，再有界等待客户端正常 EOF，确保服务线程回收。产品正常启动脚本、异常处理、重试与客户端期限不变。本机关联两文件 53 passed；独立 Windows source smoke 加入正常启动夹具与 push 路径，先在目标系统确认，再重跑同一提交双端发行。最终冻结 EXE 与安装后无参数 gate 尚需通过后才可替换公开 2.1.5。


## TLS 初始化与另一处 SQLite 夹具

持续扫描用 HTTPX 0.28.1 真实构造器复现：SSL_CERT_FILE 指向丢失文件、损坏证书或目录时分别抛出 FileNotFoundError、SSLError 或 IsADirectoryError，原入口在窗口创建前退出且没有提示。仅未注入 client 时显式通过 HTTPX 公开 create_ssl_context(verify=True, trust_env=True) 建立 TLS 窄边界；其中 OSError 给固定安全提示并返回 2，再把有效 context 交给原 Client。证书验证、主机名验证、环境代理、15 秒请求期限与禁止自动跳转均保留；不移除 SSL 变量、不降级验证，其他 Client IO 或非 IO 构造错误原样传播。有效证书文件、证书目录、默认 CA、注入 client、真实 parser 失败及组件清理均有隔离回归。此证据不表示用户当前机器具有坏证书变量。

SQLiteIntegrationTests 的 read_alembic_revision 同样只使用提交上下文：实际 helper 返回后 FD 从 0 到 1，GC 后回到 0；独立连接不属于 engine.dispose 管理。该只读 helper 改为 closing，正常与缺表提前返回均即时关闭；不更改产品事务。Mac 合成 Windows 测试的临时根先 resolve，避免系统 /var 别名被误判为用户链接；产品路径验证不变。整合五文件 149 passed、141 subtests，本机文档与秘密扫描另作检查；最终 Windows 与双端发行仍需同提交重新验证。


## 截图对应的旧 EBWebView 拒写必须独立验收

现有 clean/corrupt-cache 正常启动两场景不制造旧 WebView2 拒写；即使通过，也不能单独证明截图的目录失败已恢复。新增独立冻结 EXE 检查，不改原两场景和22文件证据合同：私有中文资料根预建有效版本 metadata、历史与学习资料标记，仅对旧 EBWebView 施加当前用户拒写 ACL；确认真实拒写后，复用原 Job、窗口/端口/CDP归属、main/backend回读和正常 WM_CLOSE。仅查询本次私有 Job 中已核身份的 Edge 主进程，读取实际 user-data-dir，必须匹配备用路径并避开旧目录。

控制进程在成功、失败或 worker 超时后恢复精确原 ACL，并核历史与学习标记字节；报告绑定实际 EXE/index 哈希，不记录私人路径。worker115秒/回收4秒、每次ACL操作15秒，发行独立步骤3分钟，失败不能发布。系统PS5子进程移除继承模块变量后固定自身内置Modules，父环境保持。独立30项及发行110项/361子测试通过；NtQuery与真实ACL、最终冻结/安装路径仍由下一同提交完整Windows发行确认。有效TLS与代理8场景及MemoryBIO无网络握手另证行为保持，默认不受信CA与错误主机名继续拒绝。


## a1f59c8：断言通过仍可能被异步收尾阻断发行

完整候选 Actions49932323896 的 Linux 3760项/1408子测试、前端1438项、776个历史提交秘密扫描通过；Windows预检3748项/1418子测试通过，macOS原生构建成功。Windows打包前的前端173文件1438项断言全部通过，但Vitest另外记录1个未处理 ReferenceError：测试环境销毁后 runSubmission.finally 调 useChatSessionTasks.finish，React状态派发访问已不存在的window；命令非零退出，后续冻结EXE、安装器和旧目录拒写验收未执行，公开tag与7项旧资产保持。不能只引用passed数量宣称构建成功。

原ProductGallery AI用例在500ms首片段出现时便结束，合成任务在1500ms才完成；诊断确认旧断言结束时仍有停止按钮。用例改为等精确发送入口恢复与停止按钮消失，不加固定sleep。任务hook补卸载标记、清本地map与晚到API无操作；仅停止pollController。后端controller的abort会触发真正取消，必须保留给显式停止，后台任务与持久ID不因页面离开丢失。6项hook红例原4失败2通过，修后全部通过；本机整合hook与Gallery27项通过。组件其余success/catch/finally/refresh与焦点收尾仍须一并回归后再发布。

增加独立Windows对话生命周期快速检查，复用发行Node/npm/依赖，先核任务分离、后台恢复与演示完整收尾，再重跑同提交完整双端发行。该快速检查不取代全量、真实EXE或Setup；版本仍为2.1.5。教训是平台速度和调度差异会暴露未等待的异步任务，UI卸载和后台取消必须分别建合同，测试需要等待真实完成且不能忽略unhandled错误。

本轮组件修复及本机回归完成：卸载、Activity/StrictMode重建、迟到完成/失败、列表刷新和焦点/定时器收尾均检查生命周期所有权；迟到task ID仍保留，显式停止才取消后端。额外实证旧flushSteering接受/失败/不确认响应会删除新实例的待提交缓存，补充请求现在在await前后核同一epoch，清理仅针对本地执行标记，保留未确认队列与幂等request ID；隐藏但仍挂载的页面继续串行处理。新5项回归通过，本机整合hook6、AIChatView118、Gallery21、Preview17共162项通过，无未处理异步异常。

ProductPreview在普通动态模式未证实提前结束，但减少动态效果下原正文断言通过时停止按钮仍存在；同样补真实idle等待与停止入口消失检查，不改变产品动画或添加固定sleep。两处Gallery测试删除ByRoleOptions不支持的exact字段，字符串name仍精确匹配；完整TypeScript/Vite编译及项目Biome检查在最终整合后再确认。快速Windows门禁同步覆盖四文件并执行完整前端编译，之后仍需同提交双端原生发行验收。

最终前端六文件Biome检查及TypeScript/Vite完整编译通过；本机162项关联测试通过。动态导入与大chunk为现有构建提示，不影响编译成功；目标Windows仍必须以快速检查和完整发布的退出码及unhandled记录为准。

## 目录恢复门禁的退出竞态与路径同一性

229811d的Windows快速检查Actions49941615828正式成功，完整前端编译及四文件162项通过，无unhandled。最终目录门禁复核发现两个具体误判：正确主进程存在时，一个Job内Edge子进程在命令行读取前退出会让NtQuery失败立即阻断；CPython Windows resolve保留已有长路径前缀，同一路径带前缀仍与无前缀预期不等，旧拒写目录也可能被单独错误判为避开。路径原回归3失败1通过，退出竞态隔离回放拒绝有效main。

仅独立fallback门禁改正，不修改normal脚本或ACL恢复：Windows解析后明确规范化驱动器和UNC长路径前缀，设备/Volume前缀不宽泛剥离；Job内已核Edge观察仅在确证退出时可忽略，活进程权限错误、未知响应仍失败，最终仍要求唯一正确main和全部目录证据。NtQuery失败检查真实exit code，OpenProcess无效PID仅对已观测的Job身份处理，所有句柄关闭。候选本机关联49项通过，覆盖顺序、无main、错误目录、活进程拒绝、驱动器/UNC/拒写/Volume与查询两个阶段。真实Windows冻结EXE及完整双端发行仍待同提交确认；不把门禁修正描述为截图根因已治愈。

## f6e7c94 完整发行验收与本轮收口

用户要求收敛后，候选 f6e7c944c6cfddd0cfacd3620e3c6960e54072a4 执行完整 Release：
https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49942703210 。Linux后端3779项/1408子测试、前端174文件1461项、编译、文档与778个历史提交秘密扫描通过；Windows预检3767项/1418子测试通过；macOS原生构建成功，两轮后端各3782项/1408子测试及前端1461项通过。

Windows已成功冻结EXE，清单、内置FFmpeg、中文路径音频时长、Office、知识MCP及校园原生窗口检查通过。真实无参数normal clean场景失败：报告stage=window、reason=timeout，normal_gui_invoked=true，整体期限110秒，supervisor115秒。阶段在每轮窗口/CDP等待开始时重新设为window，因此该报告不能证明始终未出现窗口；normal_gui_invoked仅证明进程对象创建，不能证明GUI就绪。检测已允许同EXE的私有Job子进程，不应误归为只识别PyInstaller父PID。静态核对未证实标题/隐藏选项或Windows校园broker提前创建Edge/STA造成阻断；真实根因尚未确认。

此失败发生在Setup和独立旧EBWebView拒写门禁之前；二者未执行，不能宣称截图问题已在冻结包修复。发布任务全部跳过，旧tag与公开7项资产均未替换。按用户收敛要求结束扩展扫描与无证据重构，保留原期限、身份/目录/后端/关闭门禁；下一次针对同问题的验证应先被动记录首次匹配HWND、Job窗口/端口和CDP target，以及版本初始化到webview.start的固定阶段，避免凭stage=window推断原因。

## 2026-12-17 cd8bde6 Setup 编译阻断与修复

完整Release 49960472508中通用检查3910项/1411子测试、前端1461项、784历史提交秘密扫描通过；Windows完整3898项/1421子测试通过，真实冻结EXE的normal两场景、校园、Office、MCP、包内FFmpeg与ASR、1516文件便携ZIP均通过。Mac完整原生任务成功。Windows随后在Inno Setup 6.7.1编译第180行报Unknown preprocessor directive；真实Setup安装和独立fallback尚未执行，发布任务跳过，旧公开tag与资产未变。

确证根因是Pascal的#13#10换行字面量出现在续行行首，Inno会先将该行按预处理指令解析。仅将换行字面量移至上一行末尾，提示内容、实际换行、许可链接及运行库安装逻辑不变。新增回归在旧源码识别4个非法续行并失败，修后通过；该回归进入Windows运行库前置检查，不再等全量测试和打包之后才发现。实际ISCC编译与安装依然必须通过，不以静态检查替代。

本机正确测试环境确认45项与124子测试通过，17项真正Windows原生检查按平台跳过；文档、当前秘密与diff检查通过。候选保持2.1.5，下一完整Release从同一新提交重新执行双端与全部安装发布门禁。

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

### release-checks

[查看本轮任务回执](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327/job/154029929962)；状态：success。完整结果已与公开下载资产及原生 JSON 回执交叉核验。

### macos-release

[查看本轮任务回执](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327/job/154029930003)；状态：success。完整结果已与公开下载资产及原生 JSON 回执交叉核验。

### windows-preflight

[查看本轮任务回执](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327/job/154029930004)；状态：success。完整结果已与公开下载资产及原生 JSON 回执交叉核验。

### windows-release

[查看本轮任务回执](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327/job/154036889902)；状态：success。完整结果已与公开下载资产及原生 JSON 回执交叉核验。

### publish-release

[查看本轮任务回执](https://github.com/Augety-silence/sjtu-learning-assistant/actions/runs/49971268327/job/154046551934)；状态：success。完整结果已与公开下载资产及原生 JSON 回执交叉核验。


## 2026-12-17 学校 API 保存失败：冻结凭据入口和恢复

版本保持 2.1.5。本节对应工作分支接续改造，不表示公开安装包已经替换。

截图中“本机加密配置文件”可来自 Windows：正常冻结启动由 `version_bridge.bootstrap` 安装 `SharedLocalKeyring`，Windows 也使用共享根下 `local-config/credentials-v1.key` 与 `.bin`，版本数据库放在 `version-profiles/2.1`。源码直接启动 Windows 默认走系统凭据管理器；不能按 OS 名称推断冻结包实际后端，也不能把目录拒写或文件损坏统称凭据授权失败。

确证缺陷：`platform_keyring` 在 Windows 返回 keyring 模块，包装后端没有公开 initialize/status；统一存储初次读取失败后缓存 blocked，学校导入无法重置，手动保存不重试，桌面显式“重试连接”又因 Windows 不满足 enabled() 而直接返回。引导“重新读取配置”只查询状态，也不能解除缓存。这可由真实临时加密文件、实际 SharedLocalKeyring 和合成凭据复现；截图机器最初的文件系统错误尚未取得回执，不能称唯一现场根因。

修复按已配置后端识别冻结入口，包装器代理状态和初始化；显式保存及按钮重试才重置失败缓存，后台查询不循环重试。学校 Key 格式错误单独提示；固定错误代码区分 missing_key、invalid_data、permission_denied、file_busy，禁止输出原始异常、路径或密钥。两个本机凭据写锁分别最多等待 5 秒，Windows 共享冲突仅短重试；拒写立即返回。二进制 UTF-8 写入与显式 O_BINARY 避免换行转换；流初始化失败也关闭描述符，替换失败保留旧密文。缺 key、损坏或链接目录不能用创建空配置“恢复”。

学校申请按钮等待宿主异步结果，失败可见，重复操作在途禁用。同步宿主只确认切换浏览器，因此文案不声称官方页已经加载；真实加载失败仍由 CampusBrowserScreen.onUnavailable 返回配置。自动连接只读取本人已办结申请、取签发 Key、保存、测试模型并接入当前配置；不提交申请或发送邮件。

新增冻结诊断（仅新候选包支持）：

```powershell
& '.\SJTU Learning Assistant.exe' --credential-storage-check "$env:TEMP\sjtu-credential-status.json"
```

输出文件必须不存在；也可用 `--root` 指定确切共享根。正式凭据只读，隔离自检仅在临时目录写合成配置，输出平台/版本/布尔结果及固定原因，不含密钥、账户、服务、学习资料或原异常。`scripts/verify_credential_bundle.py` 用真实冻结程序验证中文空格路径、显式重试、已有条目保留、缺 key/损坏拒绝覆盖；已接入 Windows 构建并保存回执。Windows 预检增加冻结入口和学校导入测试。

当前可连接设备为 macOS；Linux 的 win32 入口模拟与错误码注入不是 Windows 原生验证。新 Windows 冻结/Setup/普通用户 WebView2/拒写及 junction 场景尚待执行，旧发行回执不替代本候选。安装器未修改。后续发布仍须通过原有真实无参数 normal、安装后启动、fallback、ACL恢复和资料保留门禁，继续同版本备份与事务替换。

本轮验证汇总：Linux 全量 3947 项与 1411 项子测试通过，28 项按平台跳过；追加统一写锁错误分类回归进入最终定向测试。前端 91 项、修改文件 Biome 与 tsc/Vite 构建通过。Mac 原生定向 283 项与 404 项子测试通过；独立实际冻结包凭据自检通过，当前 Mac 正式凭据只读状态 ready，检查前后文件内容一致。当前秘密模式扫描、795 个提交历史 Gitleaks 与文档 2.1.5 检查通过，未扩大误报规则。Windows 新候选 EXE/Setup/普通用户 WebView2 和截图现场初始原因尚未验证；源码、安装包、公开 Release 状态分别记录，不能用旧发行证明替代。

最后一处统一写锁错误分类修正后，Linux 定向 282 项与 404 项子测试通过（2 项平台跳过）；Mac 追加冻结入口 9 项通过。以最终源码重新冻结、签名校验并运行实际 Mac 可执行文件，凭据自检再次通过。候选只在独立临时目录构建，未安装到正式应用目录，未执行新的 Windows 原生发行。


### 2.1.5 Windows 本地日志验证迭代

本轮只构建 Windows，保留原稳定版与 Mac 资产。设置中的“打包运行日志”保存脱敏 ZIP，用户自行转交；不增加远程上报。导出包含固定格式启动失败和本机凭据状态/错误码，过滤原异常正文与学习内容。窗口无法打开时可运行 `"SJTU Learning Assistant.exe" --export-runtime-logs "C:\Users\用户\Desktop\运行日志.zip"`。冻结 EXE 日志导出门禁使用中文空格临时路径，核验 ZIP 可读、脱敏和原文件保留；公开验证版仅在 Windows 全量测试、真实启动、安装及恢复门禁通过后上传。CI 结果以本轮运行记录为准。


Windows 单端发布拆分为独立 job 时，未检出仓库的 `gh` 命令必须显式传 `--repo`，不能依赖工作目录。上传失败不递增版本、不重建已验收二进制；恢复时绑定原 run/attempt/source SHA，验证三项源码/Windows 检查 job 全部成功以及 Actions archive digest、产物 SHA256 和原生报告，再从草稿公开同一批 Windows 资产。仅发布失败可以进入恢复流程。


## 2026-12-18 2.1.6 同步、引导与启动专项（进行中）

用户实机反馈 Setup 安装可正常启动，直接 EXE/便携路径失败，现场最初原因尚未唯一确认。新候选只升一次到 2.1.6。同步回执改按本轮 operation_id 与稳定终态判断，null/running/partial 不再统一视为失败；新手引导复用已保存 Canvas API，仍要求真实验证。AI 测试使用当前模型的首段可见正文，保留错误分类与流关闭；并发测试只合并在途请求，配置变化不接受旧成功。

专项发现 loader 计时早于 webview.start，后台准备会占用 30 秒预算；失败 INFO 也被冻结版 WARNING 日志门槛过滤。修复正进行，后续需验证延迟 arm、关闭后不启动、重复 arm 不延期，以及脱敏 ZIP 中的固定阶段/错误码。不能据这两个代码缺口宣称朋友机器唯一根因已修复。

引导状态文件固定 UTF-8 二进制，流初始化失败关闭 owned fd。Mac 全量测试提前加载 AppKit/Foundation/WebKit/AVFoundation/EventKit/Security，防止 sys.modules 模拟恢复造成原生扩展重复导入。新 Release 的 Windows 全量预检和构建并行，但 publish 显式要求二者成功；Mac 原生、真实 Setup/normal/fallback、原资料保留、完整扫描与公开下载校验均不得省略。


### 2.1.6 版本发现、退出和额外原生验证

版本发现单独使用只读接口；启动/4 小时/回到前台到期检查，成功缓存和失败冷却均有界。绿色徽标展示候选，用户明确点击才调用安装。新 HTTP 测试先复现关窗后头/正文等待线程无法退出，再证明取消只影响本轮 discovery、socket 关闭、等待者结束和旧缓存不写回。DNS 未进入可追踪 socket 时不能硬抢占，关闭至多等待 1 秒后保留明确失败状态。

升级准备失败修复覆盖设置拒写、scheduler.stop 失败、helper 启动或关窗失败，逐项恢复且保留首次异常；成功 handoff 不重新启动后台。取消与进入不可取消阶段在同一锁中确认，防止已接受的取消仍继续安装。学校申请读取改有界流并共享原总期限；Canvas 引导只读一个授权首批，分页完整度明确，完整课程同步逻辑保持。

新增 `verify_windows_medium_startup.py` 独立实验，真实回读受限 Medium worker/EXE 令牌、核 Noop 策略与原注册表指纹、正常及损坏缓存启动和退出；源码回归不算原生成功，更不等于普通账户现场。该实验随本轮 Windows 发行执行，原 normal、Setup、fallback 与资料保留门禁继续保留。全部候选代码加入双端源码指纹；文档、秘密、许可证和公开下载核验仍是发布条件。

版本发现补齐 UI 的失败恢复调度：临时错误沿用服务端剩余冷却、至多五分钟；手动检查完成后重排自动计时器。三项交互回归覆盖前台持续打开时断网恢复、原候选保留和恢复成功后四小时周期，未改变产品 Windows 启动策略或安装权限。b6656e3 之后的最终提交必须重跑同提交原生发行，不能沿用首轮产物冒称已含此修复。

fb20867 的 Mac 原生 CI 先在前端取消恢复断言失败：正文子组件更新早于父组件 effect 回传。改为等待同一按钮实际 enabled，默认期限与业务条件保持，不通过放宽条件消除失败。最终提交仍须重跑双端流程。本地隔离 Mac 冻结候选已验普通无参数启动、中文空格路径安装、更新缓存与设置损坏恢复，正常退出码0且合成历史保留；红色关窗保留后台属于既有设计，真正退出另以 Cmd-Q 验证。此项不替代 Windows 原生报告或正式 CI Mac 包。

### 2.1.6 Windows 全量预检的三项失败

af8208b 的完整运行 50115985326 中，通用检查成功：4092 项 Python、1414 子测试及1496项前端通过，当前扫描和809提交历史扫描无命中；Mac 原生构建与 DMG 检查成功。Windows 全量预检为4079通过、37跳过、1424子测试，三项失败阻止公开发布。原生 Windows 构建继续收取结果，不能称同轮发行成功。

两项已确定为测试假设：scan 的小于0.5秒断言遇到1.141秒的原生线程/持久写调度；改为发现仍阻塞时调用已经返回的屏障，保留同意和无请求断言，finally释放线程。HTTP剩余预算的0.2秒浮点值为0.20000000000004547；改为固定可精确表示的0.125秒严格相等，真实阻塞期限测试保持。

第三项在后台任务尚未达到completed时超时，旧回执未记录实际状态。观察器每轮只读取一次jobs，减少双重锁和磁盘读取，并在失败时记录实际状态及固定错误码；四秒期限保持。Linux与Mac的两文件专项均61项通过，但第三项是否解决必须以新的Windows全量回执确认，不能只据Mac通过宣布修复。产品ASR流程、fsync、检查点及原始资料未改。

增加独立手动Windows storage/protocol smoke，在真实Windows文件系统先运行三文件回归及Medium证据结构检查，便于在长时间冻结前复核失败；它不替代Release全量或EXE、Setup、Medium原生启动。

同轮Windows真实冻结、无参数EXE、两次Setup安装、安装后启动及损坏缓存恢复已成功，资料保留为true；新增Medium实验因worker无回执失败，后续fallback及发布未执行。追加启动前的固定异常类型和退出码诊断，单独的bootstrap-only结果具有不同check名且不能通过完整EXE证据校验。短程诊断复用已注册的windows-campus-smoke工作流，先核对Medium Python worker，再独立执行ASR/协议回归，避免把验证子进程缺失回执断言为产品打不开。

短程50121638787的三文件103项Windows回归通过，原ASR状态失败未复现；Medium bootstrap实际退出3221225794（0xC0000142），还未执行Python入口。Microsoft将此码定义为DLL初始化失败，并说明跨令牌桌面访问权限是可能原因（[原生说明](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessasuserw)、[错误背景](https://learn.microsoft.com/en-us/archive/blogs/winsdk/what-is-up-with-the-application-failed-to-initialize-properly-0xc0000142-error)）。验证器原先强制指定提升宿主的winsta0默认桌面，第二次50122345465改为继承默认桌面，仍在Python入口前退出同一码；不能据None排除桌面权限问题。下一实验仅修复新restricted token的owner/defaultDACL并回读，与parent token原指纹比较；不改系统桌面ACL、产品、令牌限制或EXE门禁，结果尚待真实回执。

新restricted token设置owner为其TokenUser，保留原defaultDACL并为该user追加GENERIC_ALL允许ACE；原NULL DACL保持NULL，linked token不做此修正。父令牌owner/DACL指纹前后相等及Medium/elevated/admin全部继续严格核验，输出只含布尔与摘要。Medium/normal/policy专项147项通过；成功及固定失败均保存安全回读证据，原句柄释放和策略恢复逻辑保留。此代码结果尚须下一短程Windowsbootstrap和完整EXE实验核实。

第三次短程50124110040的111项Windows回归通过。原生回读确认新token的owner=user、user默认允许ACE及Medium/非提升/非管理员组均正确，source和parent保持原指纹；退出码从0xC0000142变为2，但仍无report，不能称完整bootstrap通过。临时目录由提升parent创建，Medium标签本身不授予用户写入权限。追加仅对本次新建private目录的user `(OI)(CI)M` 权限，无递归、无替换ACL，不动外部资料目录；后续合成目录由它继承。155项专项通过，实际worker能否保存回执仍待下一Windows实验。

第四次短程50125117714全部成功。worker自身与controller对worker的原生回读均为Medium、非提升、管理员组禁用，restricted方法与新token用户ACE有效；private目录写入回执成功，提升的source/parent指纹保持、策略缺席且未变化、自有worker树回收均为true。由前后实验确认，诊断器新token默认DACL缺用户ACE及其合成目录缺写权限是两处自身故障；这不等于朋友机器现场EXE失败根因。Mac同范围155项通过。最终提交仍需完整Win/Mac发行，真实EXE、Setup、fallback及公开资产下载不得沿用早期候选冒称成功。

### 37e3612 完整发行与 Medium 窗口诊断

运行 50125735671 的通用检查为 4111 项 Python、1496 项前端通过；当前秘密检查和 816 个历史提交扫描无命中。Windows 全量为 4101 项通过、37 项跳过、1424 项子测试。Windows 冻结构建、真实无参数 EXE、两次 Setup、安装后正常和损坏更新缓存启动通过，中文空格路径、原配置和合成资料保留均为 true。

新增 Medium 完整 EXE 实验在原 110 秒期限内返回 `window/timeout`，失败阻止发布，后续 fallback 未执行。worker 已实际写出回执，new token 的 Medium/非提升/管理员组禁用、用户默认 ACE、private 目录授权以及 source/parent/policy 保持均已确认。控制器在失败分支只保留 native_proof 的 stage/reason，丢弃窗口与 EXE 令牌轨迹；而原窗口循环每轮重设 window 阶段，CDP 未就绪也可能最终记为 window/timeout。因此不能由此推断“GUI 完全没出现”，也不能断言朋友现场根因。

补充诊断保存安全的内部轨迹，并以已公开 2.1.5 便携包进行继承桌面/显式交互桌面对照；下载必须核对固定 SHA256、公开资产 digest、sidecar 和 ZIP CRC。诊断使用不同 check 名，不作为 2.1.6 完整发行证据。后续完整构建在启动门禁前内部保留冻结 portable ZIP 与 sidecar，避免每个诊断重复冻结。Mac 同轮因 hosted ARM64 容量不足排队取消，未进入构建；改选已有准入的 macos-15 资源池重跑完整同提交流程，不递增版本。

47709be 的短程 50133225569：两组旧 2.1.5 便携包摘要及真实 PE 版本核对通过，继承和显式桌面均实际为 winsta0/default。两组都有正确归属的可见 WindowsForms 主窗口，initial/gui token 为 Medium、非提升、管理员组禁用，elevation_type=1、logon SID enabled；CDP 拥有监听为 false。原 Noop、source/parent/policy 保持与自有进程树回收为 true。不能再按该回执推断主窗口不存在，也没有证据支持继续更换桌面。

两组均未成为诊断成功：观察阶段用完 30 秒后关窗无剩余时间，外层清理异常又覆盖此前 page/timeout。修复仅为诊断预留原期限内的关窗时间，保留首次错误并增加固定异常类型；正式 110/125 秒不变。下一组仅验证 controller 对确切应用借用已有 CI 调试租约能否使 listener 出现，worker 自身仍需真实 Noop，租约关闭后原快照必须相等。此实验不进入普通产品、不以旧包证明新版本发布。Mac 163 项相关测试、Linux 275 项/361 子测试及 Windows 127 项 storage/protocol/Medium 测试通过。

d81b2c0 的 50135540465 仍为 page/timeout：确切 app 的临时 controller 调试租约实际安装、指纹匹配且恢复，主窗口/Medium/Noop/source/parent 保持，CDP listener 仍 false。临时目录清理和进程树回收均 true；不能只按“已有窗口”宣称前端可用，也不能据调试租约失败认定普通产品必须写策略。新增旧包诊断的 179 项专项通过，补 Edge 进程/精确参数、Chrome 后代控件、只读原生目录权限、IPv6 与 WM_CLOSE 回执；原文、命令行和路径不输出。完整 2.1.6 运行 50137659553 已绑定 d81b2c0，Mac 15 ARM64 已开始实际构建；后续观测提交不改活动标签。

验收器失败应继续收取独立恢复结果：后续 Release 的 fallback 以实际 Windows build 成功且未取消为条件，即使 Medium 实验失败也执行；保留所有失败状态，publish 的全部 required jobs 成功条件不变。源码推送、诊断、冻结、安装和公开发行各自记账。

008b958 的 50139044907 已读到更细证据：Edge 进程从 0 增至 6，精确 debug flag 命中 2 个进程，严格主 HWND 下有 3 个 Chrome 子控件；两种协议均无对应监听。正常关窗消息实际发出、退出码 0、Job 活动数 0、目录清理与原策略恢复均 true，不能再将早期 close=false 当作产品关窗缺陷。worker 原生 LocalAppData 已解析但目录打开报 winerror=3、与显式环境不一致；原生 Profile 本身可列目录/申请添加文件权限，controller 两目录均正常。

Windows 隔离器此前同时设置 `USERPROFILE=private/home` 与独立的 `private/local`、`private/roaming`，未建立 KnownFolder 可按 USERPROFILE 展开的标准 AppData 子目录。本轮只调整测试隔离环境为 home/AppData/Local、Roaming 和 Local/Temp；不动用户真实目录或 ACL，不改变原 DOM、桥接、110 秒条件。原 normal 源码 hash 锁按真实新字节更新，108 项原相关测试通过。KnownFolder 补三项 Windows 词法布尔分类，含盘符/中文空格/UNC/长路径边界，196 项关联测试通过；词法匹配不声称解析 junction。该目录调整是否恢复 WebView2/CDP 必须由下一次同包原生结果确认，尚不作根因归结。


### 021daeb 同轮最终门禁的新关闭失败

完整运行50149969160实际取得macos-26 ARM64 runner，Mac冻结前后两轮4157项通过，App/DMG原生门禁通过；Windows全量4144项通过。Windows Medium实验clean启动完整成功，corrupt-cache第三次启动拥有Medium/非提升/非管理员initial/gui回读且到达close，最终normal_close_failed，发布被阻止。独立fallback成功。上一同源码50143984419的Windows完整成功不能替代本轮失败，也不能与本轮Mac拼接称最终发行通过。

normal_close_failed当前合并SendMessageTimeoutW返回0、WaitForSingleObject零时等待失败、GetExitCodeProcess失败和非零退出；8秒排空和110秒耗尽会报timeout，不能由本次错误推断预算不足。增加原调用点固定枚举/数字/布尔证据，保留已有bootstrap和真实DOM/bridge进度、即时错误及退出码，清理强杀不能覆盖首因或算正常退出。保持原2秒/8秒/110秒及所有权限、目录、资料与退出0条件。下一候选结果尚待原生核验。


### 5d703ac 的确证 CLR 退出与独立源码对照

50155324810 Windows冻结clean正常启动已经实际显示正文并完成bridge，close消息返回1、进程等待返回0、Job为空，但退出3762504530（0xE0434352），剩余103780ms。由此排除本次消息发送/期限/零时等待误判；CLR具体异常与栈仍待只读事件采集。Mac同轮App/DMG及4173项前后两轮测试通过，整轮仍failure，不可拼接旧Windows绿灯发布。

高权限源码宿主在50155324810和50156304551失败，170c242的50158512093旧检查15项全部通过；不得称始终失败或简单归因权限。Medium独立诊断只验证了token/Job/父权限和policy保持，启动回执缺失，尚无页面成功。修正诊断器的bootstrap与真实目录身份，并保留缺回执和首因。file-drop专用有界Script桥消除原同步局部semaphore等待及关窗后继续初始化的代码缺口，89项/77子测试通过；原生新包及唯一CLR根因仍须确认。
