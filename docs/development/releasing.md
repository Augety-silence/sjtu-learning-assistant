# 正式发行检查

## 唯一身份

2.1.5 使用固定标签 `v2.1.5`。Python 版本、前端 package 与 lock 根包、Mac plist、Windows 版本资源、文件名均须一致。源码 ZIP 使用 `git archive` 从该次发行解析的不可变提交生成（同版本替换准备阶段为候选提交，旧 tag 尚未移动），不从工作目录打包。

失败时修复原因并保持应用版本 2.1.5。默认流程对固定标签重跑，不移动已存在标签；公开版本不覆盖。用户明确授权的同版本替换遵循下述独立事务流程。已发布旧版本保持可追溯。

## Mac 运行器容量与重试

默认 `macos_runner=macos-15`，显式重试可选择 `macos-26`；初始化只接受这两个白名单，并映射固定 ARM64 label。官方说明这两个 label 均为 ARM64 标准运行器，Mac 在高需求时可能等待更久；本轮实际告警为 hosted runner 未获取和 ARM64 capacity constraints。候选改用另一个已支持的 ARM64 系统继续验收，同 run、attempt、SHA 的双端证据要求保持。[官方运行器说明](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

Windows 真实浏览器目录 ACL 和原生窗口工作区检查在完整测试前单独执行，步骤上限三分钟。平台排队和源码编译警告不当作应用运行通过；故障修复后继续固定2.1.5重试，不移动旧公开 tag，直至全部候选与备份就绪。

## 门禁与产物

Release 工作流执行完整后端/前端检查、许可证与秘密扫描、Windows 预检、双端原生构建、冻结包启动和确定性 Office 自检。全部构建与检查 required jobs 成功后，默认发行才从 Draft 晋升正式 Latest；已授权的公开同版本替换执行下述备份与替换事务。

正式产物包括 Mac DMG/ZIP、Windows Setup/portable ZIP、对应 source ZIP。下载回读校验文件大小、GitHub digest、SHA-256、内部版本及同轮原生证据。源码应与全部跟踪文件的提交内容一致。

真实模型自检需单独说明模型、预算、实际格式和失败场景；不能把确定性生成器或原生门禁通过写成所有模型场景通过。

## 经授权的同版本替换

仅在用户明确要求覆盖已公开版本时，使用 Release workflow_dispatch 的 `replace_published=true`，从已经提交和推送的候选分支执行。`tag=v2.1.5`、源码与双端包仍保持 2.1.5；`use_local_macos=false`。普通发行默认不覆盖公开版本。

候选阶段保留旧 tag 和公开下载：同一提交完成完整检查、Windows 源码预检、Windows/macOS 原生冻结包验收，以及 Mac ZIP 与已验 bundle 的一致性检查。Windows ASR 另用生产源码调用包内 FFmpeg，在中文空格目录做离线 AAC/WAV 验收，报告不宣称冻结应用完整 ASR 或付费请求通过。真实 Setup 验证两次安装与安装后的 GUI；如运行器已具备 WebView2，不能据此宣称在无运行时的干净机器上验证了引导程序实际安装。准备三种主安装资产、Mac ZIP、精确源码 ZIP 和各自 SHA256。然后下载全部旧资产，校验元数据、大小和已有 digest，并将旧资产、元数据及事务计划保存为 90 天 Actions artifact。

仅在备份已持久保存后，以精确旧对象的 `force-with-lease` 更新该单一 tag，并逐个替换资产；不强推分支，不删除 Release，也不把公开版本提前改为 Draft。每个上传回读 digest，保留未涉及资产和原 Release 身份。失败恢复已涉及的旧资产和旧 tag；恢复不完整时保留备份与失败清单，禁止声称发行完成。所有步骤仍认证同一个 Release run、attempt、actor 和源码提交的两端原生证据。

如果任务硬中断且仅剩持久备份的 prepared 计划，先解压同 run 备份并使用该候选提交的脚本，以 `restore --replace-published --recover-interrupted --directory <备份目录>` 显式恢复。入口核验备份字节、发布身份、tag 和当前资产，只恢复可证明属于本事务的修改；未知并发上传或无 digest 新资产拒绝覆盖。普通 restore 不接受 prepared 计划。

替换后从 GitHub 再核对版本、tag 提交、完整资产集和 SHA256。原生合成页面通过不等于真实用户校园账户登录成功；用户 Windows 环境的登录和特定权限仍需分别验收。

## 本机替换

使用已核验的公开下载包替换 `/Applications/SJTU Learning Assistant.app`，先检查同步及 AI 任务是否空闲。通过正常退出、备份、原子替换与启动确认完成，已有目标版本线配置和共享凭据保留；不得默认恢复旧数据库或覆盖新增资料。

`scripts/install_mainline_macos.py` 用于经过验证的候选包安装；本机自动化回执留在仓库外。版本线行为见[迁移说明](../user-guide/version-migration.md)。

## 文档维护

更新首页、文档索引、当前发行说明和交接入口，并运行 `scripts/check_docs.py`。历史报告归档并修正链接；本机证据、原始诊断、构建输出不提交。不要为修正编号删除旧 tag、Release 或用户配置。

## 本机成功安装后清理旧包

2026-12-13 起，install_mainline_macos.py 在稳定启动、签名和版本核验通过后调用精确 UUID 旧包清理；自动更新同样在成功启动和核验后执行。清理仅匹配同目录同身份，失败独立记录，安装失败仍可恢复。用户明确要求的历史包及恢复快照按精确清单单次清除，当前配置、版本资料线和学习原件保留。源码与实际安装结果见当前交接。
