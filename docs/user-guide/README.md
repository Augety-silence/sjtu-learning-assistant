# 安装与使用

## 安装

从 [Latest](https://github.com/Augety-silence/sjtu-learning-assistant/releases/latest) 下载适合本机的包。

| 设备 | 文件 |
| --- | --- |
| Apple Silicon Mac | macOS-arm64.dmg，拖入 Applications |
| Windows 10/11 x64 | Windows-x64-Setup.exe |
| Windows 免安装 | Windows-x64-portable.zip，完整解压后启动 |

当前 Mac 包未经过 Apple 公证，Windows 未使用商业代码签名证书。首次打开受系统拦截时，使用系统提供的“打开”或“仍要运行”入口；不要直接在 ZIP 中运行程序。

## 连接与第一次同步

进入设置中的校园账户与连接，按对应卡片完成认证。Canvas、邮箱、云盘和官方校园 API 的权限与会话分别生效，单一网页登录成功不代表全部业务已经授权。

顶部“使用引导”按七步完成初始化，每步可跳过并继续。设置首位为“账户与连接”，配置后可返回原步骤，完成后自由探索。已有旧配置时先使用迁移入口；不要删除原配置后重新开始。

Canvas 的正式多用户接入需要学校管理员登记 OAuth 应用，当前尚未接入。个人测试/已有令牌仍兼容 [Canvas 账户设置](https://oc.sjtu.edu.cn/profile/settings) 的令牌连接；详见[AI 与连接指引](ai-and-extensions.md)。邮箱和云盘按当前应用连接流程操作，旧客户端凭据仍保留兼容迁移。

没有学校 AI 密钥时在模型设置选择“致远一号”，一键打开官方申请；本人提交、学校审批后返回一键连接。也可连接自己的模型服务。引导试用只预填问题，由你主动发送。未配置 AI 不影响已有同步与资料浏览。资料目录在归档偏好中设置。

完成所需连接后点击“立即同步”。首次同步可能较慢；检查概览、截止事项、消息、课程资料及最后成功时间。失败时保存版本、错误代码和脱敏诊断包，不在公开 Issue 上传密码、令牌或课程原件。

## 常见问题

- 页面为空：先确认所需连接和同步是否成功。
- 某一课程失败：核对该课程的服务器权限与跳过课程设置，不因此清空其他已同步内容。
- 迁移失败：保留旧凭据，使用应用迁移入口重试；详见[迁移说明](version-migration.md)。
- MCP 连接失败：检查官方安装方式、运行命令与认证要求；详见[AI 与扩展](ai-and-extensions.md)。
- 更新失败：从正式 Release 手动下载并覆盖应用，保留用户数据目录。

旧功能专题仍可查阅[历史课程](../course-history.md)、[课程讲义](../knowledge-study-v3.md)和[Windows 打包兼容](../windows-packaging.md)。
