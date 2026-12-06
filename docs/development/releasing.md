# 正式发行检查

## 唯一身份

2.1.4 使用固定标签 `v2.1.4`。Python 版本、前端 package 与 lock 根包、Mac plist、Windows 版本资源、文件名均须一致。源码 ZIP 使用 `git archive` 从该标签的精确提交生成，不从工作目录打包。

失败时修复原因并保持应用版本 2.1.4。标签已存在时不强推、不移动；流程支持对固定标签重跑。已发布旧版本保持可追溯，误编号的 2.0.3 重发需注明由 2.1.4 替代。

## 门禁与产物

Release 工作流执行完整后端/前端检查、许可证与秘密扫描、Windows 预检、双端原生构建、冻结包启动和确定性 Office 自检。全部 required jobs 成功后才从 Draft 晋升正式 Latest。

正式产物包括 Mac DMG/ZIP、Windows Setup/portable ZIP、对应 source ZIP。下载回读校验文件大小、GitHub digest、SHA-256、内部版本及同轮原生证据。源码应与全部跟踪文件的提交内容一致。

真实模型自检需单独说明模型、预算、实际格式和失败场景；不能把确定性生成器或原生门禁通过写成所有模型场景通过。

## 本机替换

使用已核验的公开下载包替换 `/Applications/SJTU Learning Assistant.app`，先检查同步及 AI 任务是否空闲。通过正常退出、备份、原子替换与启动确认完成，已有目标版本线配置和共享凭据保留；不得默认恢复旧数据库或覆盖新增资料。

`scripts/install_mainline_macos.py` 用于经过验证的候选包安装；本机自动化回执留在仓库外。版本线行为见[迁移说明](../user-guide/version-migration.md)。

## 文档维护

更新首页、文档索引、当前发行说明和交接入口，并运行 `scripts/check_docs.py`。历史报告归档并修正链接；本机证据、原始诊断、构建输出不提交。不要为修正编号删除旧 tag、Release 或用户配置。
